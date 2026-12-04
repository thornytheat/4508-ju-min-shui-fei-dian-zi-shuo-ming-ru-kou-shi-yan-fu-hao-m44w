import json

from .storage import CHANNELS, Fault, fingerprint, integer, record, sequence, string
from .explanation_channels import service as index
from .launch_guard import service as filters
from .statement_intent import service as terms
from .exposure_events import service as counters


class Operations:
    def __init__(self, settings):
        self.settings = settings
        self.builders = (index.amendments, terms.amendments, filters.amendments, counters.amendments)

    def shape(self, topic, prior, rows):
        build = self.builders[CHANNELS.index(topic)]
        if topic == 'signals' or topic == 'catalog':
            return build(prior, rows, self.settings)
        return build(prior, rows)

    def seed(self, state, starter):
        date = integer(starter.get('effective'), 'effective')
        occupied = {name: latest for name in CHANNELS if (latest := state.edition(name)) is not None}
        if not occupied:
            for name in CHANNELS:
                seed = self.shape(name, {}, record(starter).get(name))
                if seed.rejected:
                    raise Fault('INVALID_REGISTER', f'{name} 有 {len(seed.rejected)} 条初始数据不符合规格')
                occupied[name] = state.append(name, 0, date, seed.data, 'initial')
        if len(occupied) != len(CHANNELS):
            raise Fault('PARTIAL_SEED', '请为同一登记库初始化 4 个业务册', 409)
        return {name: edition.stamp() for name, edition in occupied.items()}

    def apply(self, state, action, message):
        body = record(message)
        name = string(body.get('ticket'), 'ticket', 90)
        if action == 'rollback':
            return self.rollback(state, name, body)
        saved = state.draft(name)
        if action == 'stage':
            return self.intake(state, saved, name, body)
        if saved is None:
            raise Fault('UNKNOWN_DRAFT', '此工单尚未准备', 404)
        if action == 'cancel':
            if saved['state'] == 'released':
                raise Fault('ALREADY_PUBLISHED', '已签发的更改单须起新单回滚', 409)
            if saved['state'] == 'staged':
                state.transition(name, 'cancelled')
            return {'state': 'cancelled', 'ticket': name}
        if action != 'publish':
            raise Fault('UNKNOWN_ACTION', '单据不接受此动作', 404)
        return self.finish(state, saved, name, body)

    def intake(self, state, saved, name, body):
        channel = string(body.get('channel'), 'channel')
        if channel not in CHANNELS:
            raise Fault('UNKNOWN_CHANNEL', '工单未指定已登记的业务类型')
        version = integer(body.get('base'), 'base', 1)
        marker = fingerprint(body)
        items = sequence(body.get('operations'), 'operations')
        if saved:
            if saved['requested'] != marker:
                raise Fault('TICKET_CONFLICT', '同一工单不能更换明细', 409)
        else:
            if state.replay('rollback/' + name, marker):
                raise Fault('TICKET_CONFLICT', '单据号已有回滚用途', 409)
            head = state.require_base(channel, version)
            projection = self.shape(channel, head.data, items)
            state.put_draft(name, channel, version, marker, projection)
            saved = state.draft(name)
        info = dict(ticket=name, channel=channel, **json.loads(saved['line_items']))
        info['state'] = saved['state']
        if channel == 'catalog':
            info['index_delta'] = json.loads(saved['candidate'])['index_delta']
        return info

    def finish(self, state, sheet, name, body):
        supplied = integer(body.get('effective'), 'effective')
        status = sheet['state']
        stream = sheet['channel']
        review = json.loads(sheet['line_items'])
        if status == 'cancelled' or not review['accepted']:
            raise Fault('DRAFT_NOT_PUBLISHABLE', '已撤回或未通过的单据不能签发', 409)
        published = sheet['release_revision']
        if published:
            revision = state.edition(stream, revision=published)
            if supplied != revision.effective:
                raise Fault('TICKET_CONFLICT', '不能调整已生效单据的时间', 409)
        else:
            revision = state.append(stream, sheet['base_revision'], supplied,
                                    json.loads(sheet['candidate']), name)
            state.transition(name, 'released', revision.revision)
        review.update(state='released', channel=stream, ticket=name, edition=revision.stamp())
        return review

    def rollback(self, state, name, body):
        requested = fingerprint(body)
        token = 'rollback/' + name
        performed = state.replay(token, requested)
        if performed is not None:
            return performed
        if state.draft(name) is not None:
            raise Fault('TICKET_CONFLICT', '签发号与另一工作单重复', 409)
        base = integer(body.get('base'), 'base', 2)
        target = integer(body.get('target'), 'target', 1, base - 1)
        resume_at = integer(body.get('effective'), 'effective')
        anchor = state.require_base('catalog', base)
        source = state.edition('catalog', revision=target)
        if source is None:
            raise Fault('UNKNOWN_REVISION', '无法定位需回滚的目录', 404)
        repaired = index.restored(source.data, anchor.data)
        issued = state.append('catalog', base, resume_at, repaired, token, parent=target)
        summary = dict(ticket=name, channel='catalog', state='released', edition=issued.stamp(),
                       restored_from=target, index_delta=repaired['index_delta'])
        state.operation(token, requested, summary)
        return summary
