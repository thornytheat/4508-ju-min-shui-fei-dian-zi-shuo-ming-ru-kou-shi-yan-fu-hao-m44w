from hashlib import sha256
from collections import defaultdict
from collections import Counter

from ..activities import complete_activity
from .contracts import Decision, Offer


def slot(*parts):
    return int.from_bytes(sha256('\x1f'.join(parts).encode()).digest()[:8], 'big') % 10000


def guard(arms, measures, settings):
    feeds = [measures[item.key] for item in arms]
    if any(feed[2] for feed in feeds):
        return 'ACCOUNT_INTEGRITY_BREAK', None
    seen, total = set(), 0
    errors = 0
    for measured, subjects, _ in feeds:
        if seen.intersection(subjects):
            return 'CROSS_ARM_CONTAMINATION', None
        seen.update(subjects)
        total += len(subjects)
        errors += measured.value
    if total < settings['minimum_exposures']:
        return None, {'mature_count': total, 'sample_guard': 'WARMUP'}
    if errors * 100 > total * settings['failure_pct']:
        return 'RELIABILITY_BREAK', {'mature_count': total, 'error_count': errors}
    mismatch = 0.0
    for arm, feed in zip(arms, feeds):
        expected = total * arm.card['attrs']['quota'] / 10000
        mismatch += (len(feed[1]) - expected) ** 2 / expected
    metrics = {'mature_count': total, 'error_count': errors, 'allocation_chi_square': round(mismatch, 6)}
    return ('ALLOCATION_BREAK' if mismatch > settings['chi_square_threshold'] else None), metrics


def allocate(prospects, demand, measures, settings, reader):
    layer = demand.facets.get('layer', 'statement')
    baseline, campaigns = None, defaultdict(list)
    for prospect in prospects:
        variant = prospect.card['attrs']
        if variant['layer'] != layer:
            continue
        if variant['arm'] == 'default':
            if baseline is None:
                baseline = prospect
        else:
            campaigns[variant['campaign']].append(prospect)
    if baseline is None:
        return [], {'NO_STANDARD': 1}, 'NO_SAFE_CHANNEL'
    account = demand.facets.get('account')
    if not account:
        return [Offer(baseline, 1, 'ANONYMOUS_DEFAULT', {'layer': layer, 'arm': 'default'})], {}, 'DEFAULT_CHANNEL'
    if reader.name != account or 'billing-patron' not in reader.roles:
        return [Offer(baseline, 1, 'UNVERIFIED_ACCOUNT', {'layer': layer, 'arm': 'default'})], {}, 'DEFAULT_CHANNEL'
    selected, reason, details = baseline, 'HOLDOUT_DEFAULT', {}
    groups = sorted(campaigns.items(), key=lambda pair: (-max(item.card['attrs']['priority'] for item in pair[1]), pair[0]))
    draw = slot('layer', layer, account)
    for start, end, campaign, arms in allocation_grid(groups):
        if not start <= draw < end:
            continue
        profile = arms[0].card['attrs']
        details['campaign'] = campaign
        if sum(item.card['attrs']['quota'] for item in arms) != 10000 or len(arms) < 2:
            reason = 'INCOMPLETE_EXPERIMENT'
            break
        trip, report = guard(arms, measures, settings)
        if report:
            details.update(report)
        if trip:
            reason = trip
            break
        assigned = traffic_cell(arms, layer, profile['salt'], account)
        if assigned:
            selected, reason = assigned, 'STABLE_ARM'
        break
    props = selected.card['attrs']
    output = Offer(selected, 1.0, reason, {'layer': layer, 'arm': props['arm'], 'entry': props['destination'], **details})
    return [output], {}, 'TRIAL_CHANNEL' if selected != baseline else 'DEFAULT_CHANNEL'


def allocation_grid(groups):
    """Publish deterministic, nonoverlapping ranges for the configured front door.

    Only complete activities claim front-door traffic; an activity missing an arm
    is skipped rather than consuming a range it cannot deploy.
    """
    lower, ranges = 0, []
    for campaign, arms in groups:
        budget = arms[0].card['attrs']['experiment_bps']
        if any(node.card['attrs']['experiment_bps'] != budget for node in arms):
            continue
        if not complete_activity(arms):
            continue
        upper = min(10000, lower + budget)
        if lower < upper:
            ranges.append((lower, upper, campaign, arms))
            lower = upper
    return ranges


def traffic_cell(arms, layer, salt, account):
    ends = 0
    bucket = slot('arm', layer, salt, account)
    for item in sorted(arms, key=lambda option: option.card['attrs']['arm']):
        ends += item.card['attrs']['quota']
        if bucket < ends:
            return item
    return None


def batch_check(variant, offer):
    target = variant['destination']
    selected = {'statement_channel': variant['delivery'], 'entry': target, 'large_print': bool(variant['large_print']),
                'rollout_basis_points': variant['experiment_bps'], 'scheduled_quarters': variant['quarters']}
    if not target.startswith('/statement/') or '//' in target or '..' in target:
        return 'STATEMENT_ROUTE_NOT_ALLOWED', selected
    return None, selected


def contract_check(options):
    if len(options) > 1:
        return 'MULTIPLE_MUTUALLY_EXCLUSIVE_ENTRIES'
    for entry in options:
        active = entry.candidate.card['attrs']
        if entry.reason == 'STABLE_ARM' and active['arm'] == 'default':
            return 'MISLABELED_EXPERIMENT_ARM'
    return None
