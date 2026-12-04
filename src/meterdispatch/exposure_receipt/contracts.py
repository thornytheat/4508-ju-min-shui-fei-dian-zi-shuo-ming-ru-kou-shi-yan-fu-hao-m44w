from dataclasses import asdict, dataclass
from uuid import uuid4

from ..storage import fingerprint, string


@dataclass(frozen=True, slots=True)
class Binding:
    catalog: dict
    dictionary: dict
    policy: dict
    signals: dict
    window: str = ''

    @classmethod
    def for_editions(cls, editions, *, window=''):
        return cls(**{role: edition.stamp() for role, edition in editions.items()}, window=window)

    def summary(self):
        return asdict(self)

    def digest(self):
        return fingerprint(self.summary())


def request_key(payload):
    return string(payload['id'], 'id', 90) if 'id' in payload else uuid4().hex


def audience(reader):
    return fingerprint({'subject': reader.name, 'roles': reader.roles})


def summarize_collection(records, keys):
    summary = {key: set() for key in keys}
    for record in records:
        for column in keys:
            cell = record.get(column)
            if isinstance(cell, (int, str)):
                summary[column].add(cell)
    return {column: sorted(values, key=str) for column, values in summary.items()}
