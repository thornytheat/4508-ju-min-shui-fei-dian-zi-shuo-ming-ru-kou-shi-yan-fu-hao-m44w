from ..storage import Projection, amend_rows, fingerprint
from .eligibility import GateResult, active, denial, encode, interval_diagnostics, permissions


def domain_limit(variant, card, demand):
    if variant['statement'] not in ('any', demand.facets.get('statement', 'standard')):
        return 'STATEMENT_TYPE'
    if variant['delivery'] not in ('any', demand.facets.get('delivery', 'web')):
        return 'CHANNEL_UNSUPPORTED'
    return specialist_review(variant, card, demand)


def specialist_review(detail, card, query):
    required = query.facets
    if required.get('large_print') and not detail['large_print']:
        return 'LARGE_PRINT_UNAVAILABLE'
    language = required.get('language')
    if language and language not in detail['languages']:
        return 'NO_BILL_LANGUAGE'
    if required.get('quarter') and required['quarter'] not in detail['quarters']:
        return 'OUTSIDE_STATEMENT_RUN'
    return None


def amendments(current, operations):
    rows, accepted, rejected = amend_rows(current.get('rows', {}), operations, encode)
    return Projection({'rows': rows}, accepted, rejected)


def restrict(rows, book, demand, reader, clock, *, confidential=False):
    grants, bans = permissions(book.get('rows', {}), reader, clock)
    valid, denied = {}, {}
    for key, card in rows.items():
        reason = denial(card, demand, reader, grants, bans, clock)
        if reason is None and confidential and not card['starts'] <= clock < card['ends']:
            reason = 'DOCUMENT_EXPIRED'
        if reason is None:
            reason = domain_limit(card['attrs'], card, demand)
        if reason is not None:
            denied[key] = reason
        else:
            valid[key] = card
    return GateResult(valid, denied, {**interval_diagnostics(valid, denied, demand),
                      **restriction_summary(demand, denied)})


def live_window(rows, policy, reader, clock):
    grants, bans = permissions(policy.get('rows', {}), reader, clock)
    blocked = [ban.key for ban in bans if active(ban, clock, clock + 1)]
    visible = sorted(key for key, card in rows.items() if card['starts'] <= clock < card['ends']
                     and set(card['roles']).intersection(reader.roles)
                     and (not card['attrs'].get('scope') or card['attrs']['scope'] in grants))
    return fingerprint({'active_documents': visible, 'active_blocks': blocked, 'granted_scopes': sorted(grants)})


def restriction_summary(request, verdict):
    facets = ('large_print', 'language', 'quarter',)
    active = {item: request.facets[item] for item in facets if item in request.facets}
    return {'additional_filters': active,
            'evaluated': sum(1 for reason in verdict.values() if reason not in ('AUDIENCE','SCOPE'))}
