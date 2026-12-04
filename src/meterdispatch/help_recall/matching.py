from collections import Counter, defaultdict
from math import log1p

from ..textscan import tokens
from .contracts import lane_order


def matched_ratio(have, needed):
    need = frozenset(needed)
    return len(need.intersection(have)) / len(need) if need else 0


def lexical(words, postings, eligible):
    evidence = defaultdict(list)
    term_scores = Counter()
    originals = {key: frozenset(tokens(row['title'])) for key, row in eligible.items()}
    for term in words:
        current = postings.get(term, {})
        keys = eligible.keys() & current.keys()
        scarcity = log1p(len(eligible) / (1 + len(keys)))
        for identifier in keys:
            has_title = term in originals[identifier]
            contribution = scarcity * (1 + 0.25 * min(6, current[identifier])) * (1.7 if has_title else 1)
            evidence[identifier].append(term)
            term_scores[identifier] += contribution
    for key, matched in evidence.items():
        term_scores[key] *= 0.55 + 0.45 * matched_ratio(matched, words)
    return dict(term_scores), {key: tuple(match) for key, match in evidence.items()}


def fuse(channels, *, constant, channel_weight):
    chosen = defaultdict(list)
    for name, raw in channels.items():
        ordered = lane_order(raw)
        if not ordered or channel_weight[name] <= 0:
            continue
        for offset, key in enumerate(ordered):
            percent = (len(ordered) - offset) / len(ordered)
            contribution = channel_weight[name] * percent
            chosen[key].append((contribution, name, offset + 1))
    view = []
    total_weight = sum(channel_weight.values()) or 1
    for item, ranked in chosen.items():
        winner = max(article[0] for article in ranked)
        support = sum(article[0] for article in ranked)
        bilateral = (0.25 * winner + 0.75 * support) / total_weight / max(5, constant)
        view.append((item, bilateral, tuple((lane, position) for _, lane, position in ranked)))
    return sorted(view, key=lambda found: (-found[1], -len(found[2]), found[0]))


def limits(tag_scores, keyword_scores, budget):
    admitted = set(keyword_scores)
    for scored in tag_scores.values():
        admitted.update(lane_order(scored)[:budget])
    return admitted
