from collections import Counter
from dataclasses import asdict, dataclass

from .contracts import Restriction


@dataclass(frozen=True, slots=True)
class GateResult:
    valid: dict
    denied: dict
    bounds: dict

    def totals(self):
        return {'considered': len(self.valid) + len(self.denied), 'eligible': len(self.valid),
                'blocked': dict(Counter(self.denied.values())), 'bounds': self.bounds}


def encode(key, row, previous):
    return asdict(Restriction.decode(key, row, previous))


def references(card, permit):
    return card['attrs'].get('scope') if permit.axis == 'scope' else card[permit.axis]


def active(rule, start, end):
    return rule.starts < end and start < rule.ends


def permissions(rules, reader, clock):
    subjects = {reader.name, *(f'role:{role}' for role in reader.roles)}
    bans = []
    grants = set()
    for rule in (Restriction(**row) for row in rules.values()):
        if rule.subject != '*' and rule.subject not in subjects:
            continue
        if rule.action == 'grant':
            if active(rule, clock, clock + 1):
                grants.add(rule.target)
        else:
            bans.append(rule)
    priority = {'key': 0, 'scope': 1, 'source': 2, 'family': 3, 'region': 4}
    return grants, sorted(bans, key=lambda rule: (priority[rule.axis], rule.starts, rule.key))


def denial(card, demand, reader, grants, bans, clock):
    if not set(card['roles']).intersection(reader.roles):
        return 'AUDIENCE'
    scope = card['attrs'].get('scope')
    if scope and scope not in grants:
        return 'SCOPE'
    if demand.region and demand.region != card['region']:
        return 'REGION'
    if not (card['starts'] < demand.stop and demand.start < card['ends']):
        return 'OUTSIDE_WINDOW'
    for rule in bans:
        if (active(rule, demand.start, demand.stop) or active(rule, clock, clock + 1)) and references(card, rule) == rule.target:
            return rule.reason
    return None


def interval_diagnostics(valid, dropped, demand):
    opening = None
    latest = None
    near = 0
    for card in valid.values():
        stamp = max(card['starts'], demand.start)
        close = min(card['ends'], demand.stop)
        opening = stamp if opening is None else min(stamp, opening)
        latest = close if latest is None else max(close, latest)
        near += close - stamp <= 600
    return {'first_opening': opening, 'last_close': latest,
            'less_than_ten_minutes': near, 'window_rejections': sum(reason == 'OUTSIDE_WINDOW' for reason in dropped.values())}
