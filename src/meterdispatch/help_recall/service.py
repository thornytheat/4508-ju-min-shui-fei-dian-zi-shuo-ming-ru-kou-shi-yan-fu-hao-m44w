from collections import defaultdict

from ..activities import activity_of, arms_complete, is_baseline
from ..textscan import tokens
from .contracts import Candidate, Retrieval
from .matching import fuse, lexical, limits


def domain_lanes(valid, demand, text):
    layer = demand.facets.get('layer', 'statement')
    candidates = {key: 2 + (item['attrs']['arm'] == 'default')
                  for key, item in valid.items() if item['attrs']['layer'] == layer}
    return {'isolation-layer': candidates}


def truncate(pool, cards, budget, layer):
    """Admit whole activities only: a partial arm set may not enter allocation.

    Completeness is judged against every eligible card of the activity, not just
    the cards that scored into the pool: an arm that is eligible but did not
    recall still counts as missing, so such an activity is skipped.  The standard
    entry of the requested layer always reserves its slot, even when it ranks
    past the cutoff, so the caller can fall back to it.

    When the budget is tight, topping up the single most relevant activity must
    not crowd out several other activities that could also be deployed.  Among
    the deployable activities we therefore admit the largest number of whole
    activities first, then prefer the more relevant ones, passing over any
    activity whose arms do not fit intact.
    """
    budget = max(0, budget)
    order = [key for key, _, _ in pool]
    positions = {key: index for index, key in enumerate(order)}
    pooled = set(order)

    arms = defaultdict(list)
    for key, card in cards.items():
        if card['attrs'].get('layer') == layer and not is_baseline(card):
            arms[activity_of(card)].append(key)
    complete = {group: arms_complete([cards[key]['attrs'] for key in keys])
                for group, keys in arms.items()}
    routable = {group: all(key in pooled for key in keys) for group, keys in arms.items()}

    baselines = {key for key in order
                 if is_baseline(cards[key]) and cards[key]['attrs'].get('layer') == layer}
    selected = set(baselines)
    room = budget - len(baselines)

    candidates = [(min(positions[key] for key in keys), group, tuple(sorted(keys)))
                  for group, keys in arms.items()
                  if complete[group] and routable[group] and len(keys) <= room]
    candidates.sort(key=lambda item: (item[0], item[1]))

    for _, _, keys in _pack(candidates, room):
        selected.update(keys)

    used = len(selected)
    for key in order:
        if key in selected:
            continue
        card = cards[key]
        if card['attrs'].get('layer') == layer:
            continue
        if used + 1 <= budget:
            selected.add(key)
            used += 1
    return [item for item in pool if item[0] in selected]


def _pack(candidates, capacity):
    """Choose whole activities that fit, maximizing count then summed relevance."""
    states = {0: (0, 0, ())}
    for index, (rank, group, keys) in enumerate(candidates):
        size = len(keys)
        for fill in range(capacity, size - 1, -1):
            earlier = states.get(fill - size)
            if earlier is None:
                continue
            trial = (earlier[0] + 1, earlier[1] - rank, earlier[2] + (index,))
            current = states.get(fill)
            if current is None or trial[:2] > current[:2]:
                states[fill] = trial
    best = max(states.values(), key=lambda state: (state[0], state[1]))
    return [candidates[index] for index in best[2]]


def shortlist(index, cards, query, settings):
    if len(cards) == 0:
        return Retrieval(ordered=(), lane_sizes={}, reason='NO_ELIGIBLE_ENTRY')
    keyword_scores, words = lexical(query.terms, index['postings'], cards)
    routes = corroborate(query, cards, domain_lanes(cards, query, keyword_scores))
    eligible = limits(routes, keyword_scores, max(query.limit * 5, 15))
    layer = query.facets.get('layer', 'statement')
    eligible.update(key for key, card in cards.items()
                    if is_baseline(card) and card['attrs'].get('layer') == layer)
    sources = {'register': keyword_scores}
    sources.update({kind: {key: points for key, points in values.items() if key in eligible} for kind, values in routes.items()})
    voting_power = dict(settings['channels'], register=1.0)
    pool = fuse(sources, constant=settings.get('rank_constant', 14), channel_weight=voting_power)
    rank_cap = settings.get('recall_budget', 90)
    admitted = truncate(pool, cards, rank_cap, query.facets.get('layer', 'statement'))
    records = tuple(Candidate(key=key, ranks=positions, lexical_matches=words.get(key, ()), strength=rank, card=cards[key])
                    for key, rank, positions in admitted)
    counts = {lane: len(values) for lane, values in sources.items()}
    return Retrieval(records, counts, 'RECALLED' if records else 'NO_MATCHING_TERM')

def corroborate(request, board, proposed):
    primary_route = proposed.get('isolation-layer', {})
    compatible_route = proposed.get('isolation-layer', {})
    label = request.facets.get('layer')
    method = request.facets.get('language')
    if label is None and method is None:
        return proposed
    evidence = batch_evidence(request, board, primary_route, compatible_route)
    selected = {}
    for lane, scores in proposed.items():
        adjusted = {}
        for identifier, point in scores.items():
            datum = evidence[identifier]
            penalty = datum['conflicting'] * 0.30
            excess = datum['alignment'] * 0.18
            if point > 0:
                adjusted[identifier] = point * (1.0 + excess - penalty)
        selected[lane] = adjusted
    return selected


def batch_evidence(request, approved, primary, compatibility):
    ideal = request.facets.get('layer')
    variant = request.facets.get('language')
    wanted = set(request.terms)
    evaluated = {}
    for key, offer in approved.items():
        profile = offer['attrs']
        common = len(wanted.intersection(tokens(profile['statement'])))
        expected = ideal is not None and profile['layer'] != ideal
        selector = variant is not None and variant not in profile['languages']
        agreement = ((key in primary) + (key in compatibility)) / 2
        room = max(0, profile['quota']) / (1 + max(0, profile['quota']) + profile['priority'])
        evaluated[key] = dict(alignment=agreement + min(common, 4) / 4 + room / 4,
                              conflicting=expected + selector)
    return evaluated
