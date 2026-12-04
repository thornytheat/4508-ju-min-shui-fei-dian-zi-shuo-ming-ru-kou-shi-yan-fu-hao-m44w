import json
from collections import Counter

from ..storage import Fault, fingerprint
from .contracts import audience


def load(db, identifier, reader, live):
    row = db.receipt(identifier)
    if row is None or row['audience'] != audience(reader):
        raise Fault('RECEIPT_MISSING', '未找到当前身份的回执', 404)
    if row['live_fingerprint'] != live.digest():
        raise Fault('RECEIPT_EXPIRED', '索引、词典、限制或观测已更新，请重新查询', 409)
    return row


def previous(db, identifier, reader, live):
    if identifier is None:
        return None, 'none'
    try:
        row = load(db, identifier, reader, live)
    except Fault as error:
        return None, 'expired' if error.reason == 'RECEIPT_EXPIRED' else 'unavailable'
    stored = json.loads(row['body'])
    return {'query': stored['query'], 'context': stored.get('context', {})}, 'current'


def retry(db, key, query, reader, live):
    if db.receipt(key) is None:
        return None
    found = load(db, key, reader, live)
    if found['requested'] != fingerprint(query):
        raise Fault('REQUEST_ID_CONFLICT', '查询标识已经绑定到其他输入', 409)
    return json.loads(found['body'])


def evidence(gates, retrieval, measures, *, confidential):
    if confidential:
        return {'retrieval': retrieval.stats(), 'availability': 'VISIBLE_SCOPE_ONLY'}
    sources = Counter((measure[0] if isinstance(measure, tuple) else measure).source for measure in measures.values())
    return {'admission': gates.totals(), 'retrieval': retrieval.stats(), 'observation_sources': dict(sources)}


def version_receipt(editions, live):
    checked = live.summary()
    scopes = []
    for label, observed in sorted(editions.items()):
        effective = checked[label]
        reference = observed.stamp()
        scopes.append({
            'register': label,
            'used_revision': reference['revision'],
            'observed_revision': effective['revision'],
            'as_of_revision': reference['revision'] != effective['revision'],
            'content_digest': reference['digest'],
        })
    return scopes
