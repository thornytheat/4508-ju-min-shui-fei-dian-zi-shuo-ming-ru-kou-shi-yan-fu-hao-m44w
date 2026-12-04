from ..textscan import tokens
from .contracts import Candidate, Retrieval
from .matching import fuse, lexical, limits, matched_ratio


def domain_lanes(valid, demand, text):
    layer = demand.facets.get('layer', 'statement')
    candidates = {key: 2 + (item['attrs']['arm'] == 'default')
                  for key, item in valid.items() if item['attrs']['layer'] == layer}
    return {'isolation-layer': candidates}


def shortlist(index, cards, query, settings):
    if len(cards) == 0:
        return Retrieval(ordered=(), lane_sizes={}, reason='NO_ELIGIBLE_ENTRY')
    keyword_scores, words = lexical(query.terms, index['postings'], cards)
    routes = corroborate(query, cards, domain_lanes(cards, query, keyword_scores))
    eligible = limits(routes, keyword_scores, max(query.limit * 5, 15))
    sources = {'register': keyword_scores}
    sources.update({kind: {key: points for key, points in values.items() if key in eligible} for kind, values in routes.items()})
    voting_power = dict(settings['channels'], register=1.0)
    pool = fuse(sources, constant=settings.get('rank_constant', 14), channel_weight=voting_power)
    rank_cap = settings.get('recall_budget', 90)
    records = tuple(Candidate(key=key, ranks=positions, lexical_matches=words.get(key, ()), strength=rank, card=cards[key])
                    for key, rank, positions in pool[:rank_cap])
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
