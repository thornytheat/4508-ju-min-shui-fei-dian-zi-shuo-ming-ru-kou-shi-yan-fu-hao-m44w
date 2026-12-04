"""Experiment activity boundaries shared by recall and allocation.

An activity is the set of mutually exclusive arms that share a layer and
campaign.  It is directly deployable only when every arm is present, the
allocation quotas add up to the full 10 000 basis points, and all arms use the
same front-door budget.
"""


def activity_of(card):
    attrs = card['attrs']
    return attrs.get('layer', ''), attrs.get('campaign', '')


def is_baseline(card):
    return card['attrs'].get('arm') == 'default'


def arms_complete(attrs):
    return (len(attrs) >= 2
            and sum(max(0, item.get('quota', 0)) for item in attrs) == 10000
            and len({item.get('experiment_bps') for item in attrs}) == 1)


def complete_activity(arms):
    """Check a list of candidates (objects with ``.card``) or card dicts."""
    attrs = [item.card['attrs'] if hasattr(item, 'card') else item['attrs'] for item in arms]
    return arms_complete(attrs)
