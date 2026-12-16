"""Recovery tests using only the public order API."""

import json
import unittest

from order_flow import EventConflictError, InvalidTransitionError, Order, PaymentState


class TestJournal(unittest.TestCase):
    def test_round_trip_all_lifecycle_branches(self):
        for path in ("empty", "cancel", "paid", "accept", "reject", "refund"):
            with self.subTest(path=path):
                order = Order("订单-1")
                if path == "cancel":
                    order.cancel_before_payment("cancel")
                elif path != "empty":
                    order.record_payment_success("pay", 800)
                    if path == "accept":
                        order.vendor_accept("accept")
                    elif path in ("reject", "refund"):
                        order.vendor_reject("reject", "已售罄")
                        if path == "refund":
                            order.record_refund_success("refund")
                saved = order.export_journal()
                recovered = Order.from_journal(saved)
                self.assertEqual(recovered.history, order.history)
                self.assertEqual(recovered.consumed_events, order.consumed_events)
                self.assertEqual(recovered.export_journal(), saved)

    def test_continue_after_recovery_and_reject_conflicts(self):
        order = Order("o")
        with self.assertRaises(InvalidTransitionError):
            order.vendor_reject("reject")
        order.record_payment_success("pay", 123)
        order.record_payment_success("pay", 123)
        self.assertEqual(len(json.loads(order.export_journal())["events"]), 1)
        recovered = Order.from_journal(order.export_journal())
        recovered.vendor_reject("reject")
        self.assertEqual(recovered.record_payment_success("pay", 123).version, 2)
        with self.assertRaises(EventConflictError):
            recovered.record_payment_success("pay", 124)
        recovered.record_refund_success("refund")
        self.assertEqual(recovered.payment_state, PaymentState.REFUNDED)
        self.assertEqual(order.version, 1)

    def test_reject_invalid_envelope(self):
        data = json.loads(Order("o").export_journal())
        for key, value in (("order_id", " "), ("order_id", 4), ("schema_version", 2),
                           ("schema_version", True), ("events", {}), ("state", "PAID")):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                Order.from_journal(json.dumps({**data, key: value}))
        with self.assertRaises(ValueError):
            Order.from_journal('{"schema_version":1,"order_id":"o","order_id":"x","events":[]}')

    def test_reject_invalid_or_reordered_records(self):
        order = Order("o")
        order.record_payment_success("p")
        order.vendor_accept("a")
        data = json.loads(order.export_journal())
        pay, accept = data["events"]
        for events in ([accept, pay], [pay, pay], [{}], [None], [{**pay, "payload": []}],
                       [{**pay, "payload": {"amount_cents": True}}], [{**pay, "event_type": "UNKNOWN"}]):
            with self.subTest(events=events), self.assertRaisesRegex(ValueError, "Invalid events"):
                Order.from_journal(json.dumps({**data, "events": events}))
