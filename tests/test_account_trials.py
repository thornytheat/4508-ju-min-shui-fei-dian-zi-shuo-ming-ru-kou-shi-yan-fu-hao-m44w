from dataclasses import replace
import unittest

from meterdispatch.settings import configuration, default_sample, read
from meterdispatch.launch_guard.contracts import Reader
from meterdispatch.launch_guard.service import amendments as policy_amendments, restrict
from meterdispatch.explanation_channels.service import amendments
from meterdispatch.account_trials.service import decide
from meterdispatch.statement_intent.service import amendments as dictionary_amendments, prepare
from meterdispatch.help_recall.contracts import Retrieval
from meterdispatch.help_recall.service import shortlist
from meterdispatch.exposure_events.service import amendments as signal_amendments, derive


class TestOperatingOutcome(unittest.TestCase):
    def setUp(self):
        data = read(default_sample())
        self.settings = configuration()
        self.actor = Reader.decode(data['reader'])
        self.demand = prepare(data['query'], clock=data['query']['at'], dictionary=dictionary_amendments({}, data['dictionary']).data, settings=self.settings)
        index = amendments({}, data['catalog'], self.settings).data
        policy = policy_amendments({}, data['policy']).data
        valid = restrict(index['rows'], policy, self.demand, self.actor, self.demand.at).valid
        self.candidates = shortlist(index, valid, self.demand, self.settings)
        signals = signal_amendments({}, data['signals'], self.settings).data
        self.measures = derive(self.candidates.ordered, signals, self.demand, self.settings)

    def options(self, view=None, demand=None):
        return decide(view or self.candidates, demand or self.demand, self.measures, self.settings, self.actor)

    def test_all_offers_include_operational_controls(self):
        decision = self.options()
        self.assertTrue(decision.offers)
        self.assertTrue(all(option.detail['controls'] for option in decision.offers))

    def test_maximum_results_is_enforced(self):
        outcome = self.options(demand=replace(self.demand, limit=1))
        self.assertEqual(len(outcome.offers), 1)
        self.assertEqual(outcome.offers[0].detail['placement']['original_position'], 1)

    def test_no_candidates_leaves_no_release_or_score(self):
        outcome = self.options(view=Retrieval((), {}, 'NO_ELIGIBLE_ENTRY'))
        self.assertEqual(outcome.offers, ())
        self.assertEqual(outcome.reason, 'NO_ELIGIBLE_ENTRY')

    def test_reordered_input_keeps_business_winner(self):
        changed = replace(self.candidates, ordered=tuple(reversed(self.candidates.ordered)))
        before = self.options()
        after = self.options(changed)
        self.assertEqual(before.offers[0].candidate.key, after.offers[0].candidate.key)

    def test_first_offer_contains_domain_constraint(self):
        answer = self.options().offers[0].detail
        self.assertIn('layer', answer['placement'])
        self.assertIsNotNone(answer['placement']['layer'])


def offer(campaign, arm, quota, priority, *, bps=10000, layer='statement', title=None):
    from meterdispatch.help_recall.contracts import Candidate
    attrs = {'campaign': campaign, 'arm': arm, 'quota': quota, 'layer': layer,
             'statement': 'any', 'delivery': 'any', 'priority': priority,
             'experiment_bps': bps, 'salt': 'stable-december', 'destination': f'/statement/{campaign}',
             'large_print': 1, 'languages': ['zh-cn'], 'quarters': ['2026q4']}
    card = {'key': f'{campaign}-{arm}', 'title': title or campaign, 'attrs': attrs,
            'starts': 1790000000, 'ends': 4000000000}
    return Candidate(key=card['key'], ranks=(('register', 1),), lexical_matches=(), strength=1.0, card=card)


class TestAllocationSkipsPartialActivity(unittest.TestCase):
    def test_partial_activity_does_not_consume_front_door(self):
        # TRAP-58: an activity missing one arm must not claim a traffic range; a
        # complete activity that follows it still routes.
        from meterdispatch.account_trials.selection import allocation_grid
        groups = [('broken', [offer('broken', 'a', 10000, 9)]),
                  ('whole', [offer('whole', 'a', 5000, 3, bps=2000),
                             offer('whole', 'b', 5000, 3, bps=2000)])]
        ranges = allocation_grid(groups)
        self.assertEqual([campaign for _, _, campaign, _ in ranges], ['whole'])
