from ..storage import Fault, Projection, amend_rows
from .contracts import Card
from .postings import overlap, revise


def ensure_domain_values(stock):
    if stock['quota'] > 10000 or not 0 <= stock['experiment_bps'] <= 10000:
        raise Fault('TRAFFIC_LIMIT_INVALID', '业务属性超出登记范围')


def authorize_change(card, old):
    ensure_domain_values(card['attrs'])
    cue = card['attrs']
    if cue['arm'] == 'default':
        if cue['campaign'] != 'standard' or cue['quota'] != 10000:
            raise Fault('MISSING_BASELINE_CONTRACT', '标准入口须常驻并开放全量')
    elif cue['campaign'] == 'standard' or not 0 < cue['quota'] <= 10000:
        raise Fault('BAD_TRIAL_ARM', '实验入口须登记独立活动与万分比分配')
    if old and (old['attrs']['campaign'], old['attrs']['arm']) != (cue['campaign'], cue['arm']):
        raise Fault('ARM_ID_REUSED', '实验编号不可转给新组别')


def collision(key, rows, previous):
    if key not in rows:
        return None
    original = rows[key]
    group = original['attrs']
    peers = [variant['attrs'] for id_, variant in rows.items() if variant['region'] == original['region']
             and variant['attrs']['campaign'] == group['campaign'] and variant['attrs']['layer'] == group['layer']
             and id_ != key and overlap(original, variant)]
    if any(peer['arm'] == group['arm'] for peer in peers):
        return 'DUPLICATE_ACTIVE_ARM'
    if any((peer['experiment_bps'], peer['salt']) != (group['experiment_bps'], group['salt']) for peer in peers):
        return 'INCONSISTENT_EXPERIMENT_CONFIG'
    return None


def warehouse_diff(current, changes, retired, touched):
    words, totals = revise(current.get('postings', {}), current.get('rows', {}), changes, touched)
    return dict(rows=changes, postings=words, retired=sorted(retired), index_delta=totals.summary())


def amendments(current, operations, settings):
    baseline = current.get('rows', {})
    tombstones = frozenset(current.get('retired', ()))

    def verify(identifier, form, former):
        entry = Card.decode(identifier, form, settings['attributes']).as_entry()
        authorize_change(entry, former)
        return entry

    candidate, accepted, invalid = amend_rows(baseline, operations, verify, tombstones=tombstones)
    approved = []
    failures = list(invalid)
    for identifier in accepted:
        code = collision(identifier, candidate, baseline)
        if code is None:
            approved.append(identifier)
            continue
        failures.append({'key': identifier, 'reason': code, 'message': '业务边界重叠，请调整更正单'})
        if identifier in baseline:
            candidate[identifier] = baseline[identifier]
        else:
            del candidate[identifier]
    withdrawals = tombstones.union(set(approved) - candidate.keys())
    return Projection(warehouse_diff(current, candidate, withdrawals, approved), tuple(approved), tuple(failures))


def restored(archived, present):
    withdrawn = set(present['retired']) | set(archived['retired'])
    view = {identifier: value for identifier, value in archived['rows'].items() if identifier not in withdrawn}
    replaced = [identifier for identifier, value in view.items() if value != present['rows'].get(identifier)]
    replaced.extend(present['rows'].keys() - view.keys())
    return warehouse_diff(present, view, withdrawn, replaced)
