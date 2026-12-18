"""Reference semantics over immutable commit words. No dependency on order_flow."""

from typing import NamedTuple


class Action(NamedTuple):
    event_id: str | None
    event_type: str
    payload: tuple[tuple[str, int], ...] = ()

    def as_dict(self) -> dict:
        return dict(event_id=self.event_id, event_type=self.event_type, payload=dict(self.payload))


PAY = "PAYMENT_SUCCESS"
REJECT = "VENDOR_REJECT"
ACCEPT = "VENDOR_ACCEPT"
REFUND = "PAYMENT_REFUND_SUCCESS"
CANCEL = "CANCEL_BEFORE_PAYMENT"
RESTORE = Action(None, "RESTORE")
ALPHABET = tuple(
    action
    for key in "ABC"
    for action in (
        Action(key, PAY, (("amount_cents", 1250),)),
        Action(key, PAY, (("amount_cents", 1251),)),
        Action(key, REJECT),
        Action(key, ACCEPT),
        Action(key, REFUND),
        Action(key, CANCEL),
    )
) + (RESTORE,)

Word = tuple[Action, ...]

# Prefixes of these three words are the entire legal commit language.
PATHS = ((CANCEL,), (PAY, ACCEPT), (PAY, REJECT, REFUND))
LEGAL = {path[:i] for path in PATHS for i in range(len(path) + 1)}
STATES = {
    None: ("PENDING_PAYMENT", "UNPAID"),
    PAY: ("AWAITING_VENDOR", "PAID"),
    REJECT: ("REJECTED", "REFUND_PENDING"),
    ACCEPT: ("ACCEPTED", "PAID"),
    REFUND: ("REJECTED", "REFUNDED"),
    CANCEL: ("CANCELLED", "CANCELLED"),
}


def step(commits: Word, action: Action) -> tuple[str, Word]:
    """Identity is scoped to successful commands, before checking the language."""
    if action == RESTORE:
        return "restore", commits
    for prior in commits:
        if prior.event_id == action.event_id:
            return ("replay" if prior == action else "conflict"), commits
    candidate = commits + (action,)
    if tuple(item.event_type for item in candidate) in LEGAL:
        return "commit", candidate
    return "invalid", commits


def state(commits: Word) -> tuple[str, str]:
    return STATES[commits[-1].event_type if commits else None]
