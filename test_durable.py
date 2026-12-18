"""Contract and failure-injection checks for the SQLite adapter."""

import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from durable import SQLiteStore, StaleVersionError
from durable.experiment import ACCEPT, CANCEL, CHANGED, PAY, REFUND, REJECT, run_exits, run_races
from order_flow import EventConflictError, InvalidTransitionError, Order, PaymentState


class SQLiteTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "checkout.db"
        self.store = SQLiteStore(self.path)

    def test_detached_reads_and_scoped_event_ids(self):
        key = "订单'42"
        self.store.load(key).apply(CANCEL)
        self.assertEqual(self.store.load(key).version, 0)
        self.store.apply(key, PAY)
        self.store.apply("another", CHANGED)
        reopened = SQLiteStore(self.path)
        self.assertEqual(reopened.load(key).consumed_events, {"p": PAY})
        self.assertEqual(reopened.load("another").consumed_events, {"p": CHANGED})

    def test_id_then_precondition_then_transition(self):
        self.store.apply("o", PAY, expected_version=0)
        latest = self.store.apply("o", REJECT, expected_version=1)
        self.assertEqual(self.store.apply("o", PAY, expected_version=0), latest)
        with self.assertRaises(EventConflictError):
            self.store.apply("o", CHANGED, expected_version=0)
        with self.assertRaises(StaleVersionError):
            self.store.apply("o", ACCEPT, expected_version=1)
        with self.assertRaises(InvalidTransitionError):
            self.store.apply("o", ACCEPT, expected_version=2)
        with self.assertRaises(StaleVersionError):
            self.store.apply("o", REFUND, expected_version=1)
        self.assertEqual(self.store.load("o").consumed_events, {"p": PAY, "r": REJECT})
        done = self.store.apply("o", REFUND, expected_version=2)
        self.assertEqual(done.payment_state, PaymentState.REFUNDED)

    def test_invalid_transition_retries_with_original_id(self):
        with self.assertRaises(InvalidTransitionError):
            self.store.apply("o", REJECT)
        self.store.apply("o", PAY)
        self.assertEqual(self.store.apply("o", REJECT).version, 2)

    def test_malformed_arguments(self):
        for path in ("", ":memory:"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                SQLiteStore(path)
        self.store.apply("1", PAY)
        with self.assertRaises(ValueError):
            self.store.load(1)
        for version in (-1, True, 0.0, "1"):
            with self.subTest(version=version), self.assertRaises(ValueError):
                self.store.apply("1", PAY, expected_version=version)

    def test_wrong_order_under_valid_key_is_rejected(self):
        self.store.apply("o", PAY)
        with closing(sqlite3.connect(self.path, isolation_level=None)) as db:
            db.execute("UPDATE checkout_journals SET journal = ?", (Order("x").export_journal(),))
        with self.assertRaises(ValueError):
            self.store.apply("o", ACCEPT)

    def test_exception_after_write_rolls_back(self):
        self.store.apply("o", PAY)
        with patch.object(self.store, "_commit", side_effect=sqlite3.OperationalError):
            with self.assertRaises(sqlite3.OperationalError):
                self.store.apply("o", ACCEPT)
        self.assertEqual(self.store.load("o").consumed_events, {"p": PAY})
        self.assertEqual(self.store.apply("o", REJECT).version, 2)

    def test_two_writer_control_exposes_lost_updates(self):
        rows = run_races(self.store, rounds=1)
        self.assertEqual([r["atomic_serial_matches"] for r in rows], [1, 1, 1, 1])
        self.assertEqual([r["split_serial_matches"] for r in rows], [1, 0, 0, 0])

    def test_process_exit_around_refund_commit(self):
        before, after = run_exits(self.path, paths=((PAY, REJECT, REFUND),))
        self.assertEqual((before["reopened_version"], after["reopened_version"]), (2, 3))
        self.assertEqual((before["retried_version"], after["retried_version"]), (3, 3))


if __name__ == "__main__":
    unittest.main()
