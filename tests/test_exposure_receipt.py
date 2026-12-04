from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from meterdispatch.storage import CHANNELS, Database, Fault
from meterdispatch.launch_guard.contracts import Reader
from meterdispatch.exposure_receipt.audit import load, previous, retry
from meterdispatch.exposure_receipt.contracts import Binding, audience
from meterdispatch.exposure_receipt.service import persist


class TestReceiptGuard(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = Database(Path(temporary.name)/'proof.db')
        self.actor = Reader('operator', ('public','reader'))
        self.raw = {'text': '本日事项', 'id': 'receipt-origin'}
        with self.store.transaction(write=True) as ledger:
            heads = {name: ledger.append(name, 0, 20, {}, 'start') for name in CHANNELS}
            self.binding = Binding.for_editions(heads)
            from meterdispatch.storage import fingerprint
            ledger.put_receipt('receipt-origin', audience(self.actor), fingerprint(self.raw), self.binding.digest(),
                               {'id':'receipt-origin','query':{'normalized':'本日事项'},'context':{'sector':'east'}}, 32)

    def test_readback_binds_reader_and_role(self):
        with self.store.transaction(read=True) as ledger, self.assertRaises(Fault) as error:
            load(ledger,'receipt-origin',Reader('operator'),self.binding)
        self.assertEqual(error.exception.reason,'RECEIPT_MISSING')

    def test_reverification_rejects_changed_document_window(self):
        # TRAP-54
        fresh = Binding(self.binding.catalog,self.binding.dictionary,self.binding.policy,self.binding.signals,'access-window-moved')
        with self.store.transaction(read=True) as ledger, self.assertRaises(Fault) as error:
            load(ledger,'receipt-origin',self.actor,fresh)
        self.assertEqual(error.exception.reason,'RECEIPT_EXPIRED')

    def test_missing_label_is_not_reused_as_dialogue_context(self):
        with self.store.transaction(read=True) as ledger:
            self.assertEqual(previous(ledger,'missing-id',self.actor,self.binding),(None,'unavailable'))

    def test_exact_same_input_is_replayed(self):
        with self.store.transaction(read=True) as ledger:
            view = retry(ledger,'receipt-origin',self.raw,self.actor,self.binding)
        self.assertEqual(view['query']['normalized'],'本日事项')

    def test_new_body_cannot_overwrite_previous_receipt(self):
        with self.store.transaction(read=True) as ledger, self.assertRaises(Fault) as error:
            retry(ledger,'receipt-origin',dict(self.raw,text='明日事项'),self.actor,self.binding)
        self.assertEqual(error.exception.reason,'REQUEST_ID_CONFLICT')


class TestActivityReceiptWindow(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = Database(Path(temporary.name)/'proof.db')
        self.actor = Reader('operator', ('public','reader'))
        self.raw = {'text': '本日事项', 'id': 'arm-origin'}
        self.guard = {'statement/usage-explain': {'layer': 'statement', 'campaign': 'usage-explain', 'arms': [
            {'key': 'arm-a', 'starts': 10, 'ends': 100},
            {'key': 'arm-b', 'starts': 10, 'ends': 100},
        ]}}
        with self.store.transaction(write=True) as ledger:
            heads = {name: ledger.append(name, 0, 20, {}, 'start') for name in CHANNELS}
            self.binding = Binding.for_editions(heads)
            from meterdispatch.storage import fingerprint
            ledger.put_receipt('arm-origin', audience(self.actor), fingerprint(self.raw), self.binding.digest(),
                               {'id': 'arm-origin', 'query': {'normalized': '本日事项'}, 'context': {},
                                'activity_guard': self.guard}, 32)

    def test_arm_in_window_reads_back(self):
        # TRAP-61: an activity still delivering keeps its receipt usable.
        with self.store.transaction(read=True) as ledger:
            self.assertEqual(load(ledger, 'arm-origin', self.actor, self.binding, 50)['audience'],
                             audience(self.actor))

    def test_any_arm_past_window_expires_receipt(self):
        # TRAP-61: once any arm leaves its delivery window the receipt is refused.
        with self.store.transaction(read=True) as ledger, self.assertRaises(Fault) as error:
            load(ledger, 'arm-origin', self.actor, self.binding, 100)
        self.assertEqual(error.exception.reason, 'RECEIPT_EXPIRED')

    def test_expired_activity_is_not_offered_as_prior_context(self):
        with self.store.transaction(read=True) as ledger:
            self.assertEqual(previous(ledger, 'arm-origin', self.actor, self.binding, 101),
                             (None, 'expired'))
