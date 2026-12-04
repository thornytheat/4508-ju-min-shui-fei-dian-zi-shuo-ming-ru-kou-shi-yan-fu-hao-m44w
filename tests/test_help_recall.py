from dataclasses import replace
from types import MappingProxyType
import unittest

from meterdispatch.help_recall.service import shortlist, truncate
from meterdispatch.settings import configuration, default_sample, read
from meterdispatch.explanation_channels.service import amendments
from meterdispatch.statement_intent.service import prepare
from meterdispatch.help_recall.matching import fuse, lexical


class TestCandidateDiscovery(unittest.TestCase):
    def setUp(self):
        fixture = read(default_sample())
        self.config = configuration()
        records = amendments({}, fixture['catalog'], self.config).data
        self.index = records
        self.visible = records['rows']
        self.query = prepare(fixture['query'], clock=fixture['query']['at'], dictionary={}, settings=self.config)

    def test_empty_acl_mask_produces_no_rank_scores(self):
        # TRAP-35
        view = shortlist(self.index, {}, self.query, self.config)
        self.assertEqual(view.ordered, ())
        self.assertEqual(view.reason, 'NO_ELIGIBLE_ENTRY')
        self.assertEqual(view.stats()['agreement']['multi_source'], 0)

    def test_no_relevant_token_yields_empty_lexical_index(self):
        # TRAP-43
        results, words = lexical(('unlisted-8873',), self.index['postings'], self.visible)
        self.assertEqual((results, words), ({}, {}))

    def test_lane_scale_invariant_and_derived_from_ranks(self):
        # TRAP-50
        lanes = {'words': {'a': 20.0, 'b': 9.0}, 'semantic': {'b': .90, 'a':.17}}
        weights = {'words':1., 'semantic':.65}
        baseline = fuse(lanes, constant=12, channel_weight=weights)
        lanes['semantic'] = {k:v*10**6 for k,v in lanes['semantic'].items()}
        self.assertEqual(fuse(lanes, constant=12, channel_weight=weights), baseline)
        self.assertEqual([row[0] for row in baseline], ['a','b'])

    def test_mixed_query_sequence_does_not_poison_the_recall(self):
        # TRAP-53
        before = shortlist(self.index, self.visible, self.query, self.config)
        other = replace(self.query, terms=('unlisted-8873', 'nohit'), facets=MappingProxyType({}))
        shortlist(self.index, self.visible, other, self.config)
        self.assertEqual(shortlist(self.index, self.visible, self.query, self.config), before)

    def test_restricted_title_never_changes_authorized_lexical_weight(self):
        identifier = next(iter(self.visible))
        first = self.visible[identifier]
        allowed = {identifier:first}
        words = tuple(self.index['postings'])[:30]
        current = lexical(words, self.index['postings'], allowed)
        observed = {term:{key: value for key, value in entries.items() if key == identifier}
                    for term, entries in self.index['postings'].items()}
        self.assertEqual(lexical(words, observed, allowed), current)


def sample_card(campaign, arm, quota, *, layer='statement', bps=10000):
    return {'key': f'{campaign}-{arm}', 'title': '账单说明', 'content': '账单说明',
            'aliases': ['账单说明'], 'region': 'east', 'family': 'route-statement',
            'source': 'municipal', 'starts': 1790000000, 'ends': 4000000000,
            'roles': ['public'],
            'attrs': {'campaign': campaign, 'arm': arm, 'quota': quota,
                      'layer': layer, 'statement': 'any', 'delivery': 'any',
                      'priority': 1, 'experiment_bps': bps, 'salt': 's',
                      'destination': '/statement/x', 'large_print': 1,
                      'languages': ['zh-cn'], 'quarters': ['2026q4']}}


class TestRecallBudget(unittest.TestCase):
    def setUp(self):
        fixture = read(default_sample())
        self.config = configuration()
        self.index = amendments({}, fixture['catalog'], self.config).data
        self.visible = self.index['rows']
        self.query = prepare(fixture['query'], clock=fixture['query']['at'], dictionary={}, settings=self.config)

    def test_partial_activity_never_enters_recall(self):
        # TRAP-58: an activity with a missing arm cannot be routed.
        cards = {
            'std': sample_card('standard', 'default', 10000),
            'half': sample_card('half', 'a', 3000, bps=5000),
            'full-a': sample_card('full', 'a', 4000, bps=2000),
            'full-b': sample_card('full', 'b', 6000, bps=2000),
        }
        pool = [('std', .9, ()), ('half', .8, ()), ('full-a', .7, ()), ('full-b', .6, ())]
        admitted = [key for key, _, _ in truncate(pool, cards, 90, 'statement')]
        self.assertIn('full-a', admitted)
        self.assertIn('full-b', admitted)
        self.assertNotIn('half', admitted)

    def test_eligible_arm_missing_from_pool_blocks_the_activity(self):
        # TRAP-58: an arm that did not recall still makes the activity incomplete.
        cards = {
            'std': sample_card('standard', 'default', 10000),
            'full-a': sample_card('full', 'a', 5000, bps=2000),
            'full-b': sample_card('full', 'b', 5000, bps=2000),
        }
        pool = [('std', .9, ()), ('full-a', .8, ())]
        admitted = [key for key, _, _ in truncate(pool, cards, 90, 'statement')]
        self.assertEqual(admitted, ['std'])

    def test_oversized_activity_is_skipped_for_a_smaller_complete_one(self):
        # TRAP-59: filling the budget with the top activity can evict others that also fit.
        cards = {
            'big-a': sample_card('big', 'a', 3000, bps=3000),
            'big-b': sample_card('big', 'b', 3000, bps=3000),
            'big-c': sample_card('big', 'c', 4000, bps=3000),
            'small-a': sample_card('small', 'a', 5000, bps=2000),
            'small-b': sample_card('small', 'b', 5000, bps=2000),
            'std': sample_card('standard', 'default', 10000),
        }
        pool = [('big-a', .9, ()), ('big-b', .85, ()), ('big-c', .8, ()),
                ('small-a', .7, ()), ('small-b', .65, ()), ('std', .1, ())]
        admitted = [key for key, _, _ in truncate(pool, cards, 3, 'statement')]
        self.assertEqual(set(admitted), {'std', 'small-a', 'small-b'})

    def test_baseline_survives_past_the_cutoff(self):
        # TRAP-60: the standard entry must be available even when it ranks below the cutoff.
        cards = {
            'full-a': sample_card('full', 'a', 5000, bps=1000),
            'full-b': sample_card('full', 'b', 5000, bps=1000),
            'std': sample_card('standard', 'default', 10000),
        }
        pool = [('full-a', .9, ()), ('full-b', .8, ()), ('std', .05, ())]
        admitted = [key for key, _, _ in truncate(pool, cards, 1, 'statement')]
        self.assertEqual(admitted, ['std'])

    def test_baseline_stays_in_recall_when_outranked(self):
        # TRAP-60: a crowded lane must not push the standard entry out of recall.
        extra = {f'x{i}': sample_card(f'c{i}', 'a', 10000, bps=1000) for i in range(20)}
        cards = {'std': sample_card('standard', 'default', 10000), **extra}
        crowded = {**self.index, 'rows': {**self.visible, **cards}}
        view = shortlist(crowded, cards, self.query, self.config)
        self.assertIn('std', {item.key for item in view.ordered})
