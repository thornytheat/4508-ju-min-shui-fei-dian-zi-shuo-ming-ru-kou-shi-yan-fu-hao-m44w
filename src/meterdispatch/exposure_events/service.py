from dataclasses import asdict

from ..storage import Fault, Projection, amend_rows
from .contracts import Measure, Observation
from .history import History


def check_observation(event):
    if event.values['outcome'] not in ('ok', 'failed', 'wrong-account'):
        raise Fault('UNKNOWN_EXPOSURE_OUTCOME', '收到的结束状态未登记')


def observe(card, history, demand, settings):
    lower = demand.at - settings['signal_ttl']
    maturity = demand.at - settings['maturity_seconds']
    exposures = normalize_accounts(finalized_outcomes(history.past(card['key'], lower), maturity))
    if not exposures:
        return fallback(card, history, 0), frozenset(), 0
    bad = sum(row.values['outcome'] != 'ok' for row in exposures.values())
    affected = sum(row.values['outcome'] == 'wrong-account' for row in exposures.values())
    newest = next(iter(exposures.values()))
    return live(newest, bad, 'MATURE_OUTCOMES'), frozenset(exposures), affected


def finalized_outcomes(events, maturity):
    last = {}
    before = set()
    for signal in events:
        subject = signal.values['account']
        if signal.sampled > maturity:
            before.add(subject)
            continue
        actual = last.get(subject)
        if actual is None or (signal.sampled, signal.arrived) > (actual.sampled, actual.arrived):
            last[subject] = signal
    return {subject: result for subject, result in last.items() if subject not in before or result.values['outcome'] == 'wrong-account'}


def amendments(snapshot, operations, config):
    declarations = config['schemas']
    previous = snapshot.get('rows', {})

    def within_schema(key, entry, superseded):
        current = Observation.decode(key, entry, superseded, declarations)
        check_observation(current)
        return asdict(current)

    series, written, unresolved = amend_rows(previous, operations, within_schema, remove=False)
    return Projection({'rows': series}, written, unresolved)


def derive(recalled, snapshot, request, config):
    history = History(snapshot, request.at)
    return {choice.key: observe(choice.card, history, request, config) for choice in recalled}


def warehouse_quality(history, identifier, horizon):
    available = history.available(identifier)
    recent = history.past(identifier, horizon)
    stamps = {event.sampled for event in available}
    return {'observed_source_count': len({event.schema for event in recent}),
            'observation_count': len(recent), 'duplicate_sample_times': len(available) - len(stamps),
            'latest_recorded_sample': next(iter(available), None)}


def timely(card, history, demand, settings, *, valid_schemas=None):
    return [item for item in history.past(card['key'], demand.at - settings['signal_ttl'])
            if valid_schemas is None or item.schema in valid_schemas]



def fallback_age(card, history, value):
    candidate_id = card['key']
    series = history.available(candidate_id)
    if not series:
        return None
    latest_entry = series[0]
    if value < 0:
        return latest_entry.sampled, 'NEGATIVE_DECLARED_VALUE'
    return latest_entry.sampled, 'CATALOG_RESERVE_AFTER_STALE_OBSERVATION'


def fallback(card, history, value):
    status = warehouse_quality(history, card['key'], 0)
    expired = fallback_age(card, history, value) if status['observation_count'] else None
    reason = history.missing_reason(card['key']) if expired is None else expired[1]
    return Measure(value, 'catalog', reason, sampled=None if expired is None else expired[0])


def live(event, value, reason='MEASURED'):
    result = {'source': event.schema, 'key': event.key, 'sampled': event.sampled, 'value': value, 'reason': reason}
    return Measure(**result)



def normalize_accounts(confirmed):
    registrations = {}
    for account, item in confirmed.items():
        label = account.casefold().strip()
        older = registrations.get(label)
        if older is None:
            registrations[label] = item
            continue
        one = item.values['outcome'] == 'wrong-account'
        two = older.values['outcome'] == 'wrong-account'
        if one and not two or one == two and item.sampled > older.sampled:
            registrations[label] = item
    return registrations
