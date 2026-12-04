from dataclasses import asdict, dataclass

from ..storage import Fault, integer, record, sequence, string
from ..textscan import normalize


@dataclass(frozen=True, slots=True)
class Card:
    key: str
    title: str
    content: str
    aliases: tuple[str, ...]
    region: str
    family: str
    source: str
    starts: int
    ends: int
    roles: tuple[str, ...]
    attrs: dict

    @classmethod
    def decode(cls, key, raw, fields):
        start = integer(raw.get('starts'), 'starts')
        end = integer(raw.get('ends'), 'ends')
        if start >= end:
            raise Fault('EMPTY_WINDOW', '目录条目须有独立的开始与结束时刻')
        aliases = sequence(raw.get('aliases', []), 'aliases', 26)
        roles = sequence(raw.get('roles', ['public']), 'roles', 12)
        if not roles:
            raise Fault('EMPTY_AUDIENCE', '条目须明确声明公开或允许的身份')
        return cls(key, string(raw.get('title'), 'title', 145),
                   string(raw.get('content'), 'content', 6400),
                   tuple(dict.fromkeys(string(alias, 'alias', 85) for alias in aliases)),
                   normalize(string(raw.get('region'), 'region', 65)),
                   normalize(string(raw.get('family'), 'family', 65)),
                   normalize(string(raw.get('source'), 'source', 65)), start, end,
                   tuple(sorted({normalize(string(role, 'role', 40)) for role in roles})),
                   ExplanationArm.from_wire(raw.get('attrs'), fields).to_wire())

    def as_entry(self):
        result = asdict(self)
        result['aliases'] = list(result['aliases'])
        result['roles'] = list(result['roles'])
        return result


@dataclass(frozen=True, slots=True)
class ExplanationArm:
    arm: str
    campaign: str
    quota: int
    layer: str
    statement: str
    delivery: str
    priority: int
    experiment_bps: int
    salt: str
    destination: str
    large_print: int
    languages: tuple[str, ...]
    quarters: tuple[str, ...]

    @classmethod
    def from_wire(cls, row, spec):
        fields = record(row)
        unknown = fields.keys() - spec.keys()
        if unknown:
            raise Fault('UNKNOWN_ATTRIBUTE', '含有该业务登记册未声明的字段：' + ', '.join(sorted(unknown)))
        return cls(
            arm=normalize(string(fields.get('arm'), 'arm', 92)),
            campaign=normalize(string(fields.get('campaign'), 'campaign', 92)),
            quota=integer(fields.get('quota'), 'quota', spec['quota']['min'], spec['quota']['max']),
            layer=normalize(string(fields.get('layer'), 'layer', 92)),
            statement=normalize(string(fields.get('statement'), 'statement', 92)),
            delivery=normalize(string(fields.get('delivery'), 'delivery', 92)),
            priority=integer(fields.get('priority'), 'priority', spec['priority']['min'], spec['priority']['max']),
            experiment_bps=integer(fields.get('experiment_bps'), 'experiment_bps', spec['experiment_bps']['min'], spec['experiment_bps']['max']),
            salt=normalize(string(fields.get('salt'), 'salt', 92)),
            destination=normalize(string(fields.get('destination'), 'destination', 92)),
            large_print=integer(fields.get('large_print'), 'large_print', spec['large_print']['min'], spec['large_print']['max']),
            languages=normalized_set(fields.get('languages'), 'languages'),
            quarters=normalized_set(fields.get('quarters'), 'quarters'),
        )

    def to_wire(self):
        return {
            'arm': self.arm,
            'campaign': self.campaign,
            'quota': self.quota,
            'layer': self.layer,
            'statement': self.statement,
            'delivery': self.delivery,
            'priority': self.priority,
            'experiment_bps': self.experiment_bps,
            'salt': self.salt,
            'destination': self.destination,
            'large_print': self.large_print,
            'languages': list(self.languages),
            'quarters': list(self.quarters),
        }


def normalized_set(values, label):
    allowed = {normalize(string(item, label, 85)) for item in sequence(values, label, 16)}
    return tuple(sorted(allowed))
