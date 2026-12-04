import json

from ..storage import Fault, fingerprint
from .audit import evidence, load, previous, retry, version_receipt
from .contracts import Binding, audience, request_key, summarize_collection


def present(decision, demand, settings):
    picked = [item.summary() for item in decision.offers]
    return picked, {'assignment': {'selected_count': len(picked), 'mutex_layer': demand.facets.get('layer', 'statement')}}


def payload(key, demand, phases, live, gates, retrieved, measures, decision, settings):
    confidential = settings.get('confidential', False)
    results, extra = present(decision, demand, settings)
    extra['routing_audit'] = document_details(results, demand, settings)
    document_columns = ('layer', 'arm', 'entry')
    extra['routing_audit']['column_values'] = summarize_collection([row.get('detail', row) for row in results], document_columns)
    extra['routing_audit']['unset_fields'] = validate_projection(results)
    verdict = decision.summary()
    if confidential and not results:
        verdict = {'reason': 'INSUFFICIENT_EVIDENCE', 'omitted': {}}
    return {'id': key, 'query': demand.summary(), 'editions': Binding.for_editions(phases).summary(),
            'live_binding': live.digest(), 'version_record': version_receipt(phases, live), 'decision': verdict, settings['result']: results,
            'evidence': evidence(gates, retrieved, measures, confidential=confidential), **extra}


def persist(db, key, raw, reader, live, body, clock):
    body['trace'] = publication_history(body)
    body['trace']['result_digest'] = fingerprint(proof_data(body))
    body['trace']['business_digest'] = checkpoint(body)
    db.put_receipt(key, audience(reader), fingerprint(raw), live.digest(), body, clock)
    return body


def readback(db, identifier, reader, live):
    stored = json.loads(load(db, identifier, reader, live)['body'])
    expected = stored.get('trace', {}).get('result_digest')
    if not expected or expected != fingerprint(proof_data(stored)):
        raise Fault('RECEIPT_MISMATCH', '回执业务结果与发布摘要不一致', 409)
    return stored


__all__ = ['Binding', 'request_key', 'readback', 'retry', 'previous', 'payload', 'persist']


def document_details(issued, request, settings):
    target = request.facets.get('layer')
    picked = []
    for card in issued:
        attributes = card.get('detail', card)
        picked.append([attributes.get('layer'), attributes.get('arm'), attributes.get('entry')])
    voucher = {'layer': target, 'from': request.start, 'through': request.stop, 'rows': picked}
    return {'columns': ['layer', 'arm', 'entry'], 'entries': voucher, 'checksum': fingerprint(voucher)}


def publication_history(current):
    return {
        'id': current['id'],
        'query': current['query']['normalized'],
        'registered_scope': current['query']['region'],
        'edition_sources': {stream: edition['revision'] for stream, edition in current['editions'].items() if isinstance(edition, dict)},
        'decided': current['decision']['reason'],
    }


def checkpoint(data):
    quotient = data['routing_audit']
    stable = {key: value for key, value in quotient.items() if key != 'checksum'}
    return fingerprint(stable)


def validate_projection(rows):
    missing = []
    for value in rows:
        fields = value.get('detail', value)
        checked = set(fields)
        needs = ('layer', 'arm', 'entry')
        missing.extend(name for name in needs if name not in checked)
    return sorted(set(missing))


def proof_data(receipt):
    entries = receipt['channels']
    origin = receipt['query']['normalized']
    applied = receipt['version_record']
    frame = {
        'ordered_channels': entries,
        'resolved_query': origin,
        'sources': applied,
        'current_policy': receipt['live_binding'],
        'record': receipt['id'],
    }
    if 'answer' in receipt:
        frame['answer'] = receipt['answer']
    return frame
