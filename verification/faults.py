"""One defect per experimental adapter. The real Order remains untouched."""

from order_flow import EventType, InvalidTransitionError, Order, PaymentState


class RefundNoop(Order):
    """A refund acknowledgement returns success without settling a pending refund."""

    def apply(self, event):
        if (event.event_type == EventType.PAYMENT_REFUND_SUCCESS
                and self.payment_state == PaymentState.REFUND_PENDING
                and event.event_id not in self.consumed_events):
            return self.current_snapshot
        return super().apply(event)


class PayloadBlind(Order):
    """Deduplication ignores the payload when the ID and type match."""

    def apply(self, event):
        prior = self.consumed_events.get(event.event_id)
        if prior and prior.event_type == event.event_type:
            return self.current_snapshot
        return super().apply(event)


class TypeBlind(Order):
    """Deduplication ignores the type when the ID and payload match."""

    def apply(self, event):
        prior = self.consumed_events.get(event.event_id)
        if prior and prior.payload == event.payload:
            return self.current_snapshot
        return super().apply(event)


class LateDedup(Order):
    """A lifecycle guard rejects exact duplicates before replay handling."""

    def apply(self, event):
        if self.consumed_events.get(event.event_id) == event:
            raise InvalidTransitionError("Already past this transition")
        return super().apply(event)


class StaleReplay(Order):
    """A replay returns the original receipt even after later commits."""

    def apply(self, event):
        if self.consumed_events.get(event.event_id) == event:
            return next(s for s in self.history if s.last_event_id == event.event_id)
        return super().apply(event)


class TruncatedRestore(Order):
    """Recovery omits the last commit."""

    @classmethod
    def from_journal(cls, journal):
        import json
        data = json.loads(journal)
        data["events"] = data["events"][:-1]
        return super().from_journal(json.dumps(data))


class NegativeCache(Order):
    """An invalid result is cached and blocks an identical retry after progress."""

    def __init__(self, order_id):
        super().__init__(order_id)
        self.failed = set()

    def apply(self, event):
        if event in self.failed and event.event_id not in self.consumed_events:
            raise InvalidTransitionError("Cached invalid transition")
        try:
            return super().apply(event)
        except InvalidTransitionError:
            self.failed.add(event)
            raise


class LostRefund(Order):
    """Recovery loses the auxiliary record required to settle a pending refund."""

    missing_pending = False

    @classmethod
    def from_journal(cls, journal):
        order = super().from_journal(journal)
        order.missing_pending = order.payment_state == PaymentState.REFUND_PENDING
        return order

    def apply(self, event):
        if (self.missing_pending and event.event_type == EventType.PAYMENT_REFUND_SUCCESS
                and event.event_id not in self.consumed_events):
            raise InvalidTransitionError("No pending refund record")
        return super().apply(event)


MUTANTS = {
    "refund_noop": RefundNoop,
    "payload_blind": PayloadBlind,
    "type_blind": TypeBlind,
    "late_dedup": LateDedup,
    "stale_replay": StaleReplay,
    "truncated_restore": TruncatedRestore,
    "negative_cache": NegativeCache,
    "lost_refund": LostRefund,
}


def fault_memory(order):
    """All extra state that can affect future steps after a matching prefix."""
    if isinstance(order, NegativeCache):
        return frozenset(order.failed)
    if isinstance(order, LostRefund):
        return order.missing_pending
    return None
