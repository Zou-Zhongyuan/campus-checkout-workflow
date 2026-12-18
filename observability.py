"""Enumerate committed histories and find minimum distinguishing callback sets."""
from __future__ import annotations

import argparse
import itertools
import json
from collections import Counter
from pathlib import Path

from order_flow import Event, EventConflictError, InvalidTransitionError, Order
from verification.spec import ALPHABET

OUTPUT = Path(__file__).with_name("results") / "histories.json"


def probe(journal: str, action: dict) -> tuple[str, str]:
    """Apply one action to an independent copy, returning outcome and next journal."""
    order = Order.from_journal(journal)
    if action["event_type"] == "RESTORE":
        return "restore", order.export_journal()
    version = order.version
    try:
        order.apply(Event(**action))
        outcome = "commit" if order.version > version else "replay"
    except EventConflictError:
        outcome = "conflict"
    except InvalidTransitionError:
        outcome = "invalid"
    return outcome, order.export_journal()


def explore(actions: list[dict]) -> list[dict]:
    """BFS by canonical journal, retaining a shortest input for each journal."""
    root = Order("campus").export_journal()
    ids = {root: 0}
    queue = [(root, [])]
    states = []
    for journal, prefix in queue:
        order = Order.from_journal(journal)
        steps = []
        for index, action in enumerate(actions):
            outcome, target = probe(journal, action)
            if outcome != "commit" and target != journal:
                raise ValueError("non-committing step changed the journal")
            if target not in ids:
                ids[target] = len(ids)
                queue.append((target, prefix + [index]))
            steps.append([outcome, ids[target]])
        states.append(dict(prefix=prefix, order=order.order_state.value,
                           payment=order.payment_state.value, steps=steps))
    return states


def separate(states: list[dict], actions: list[dict]) -> dict:
    """A probe is evaluated on fresh copies, never on the prior probe's output."""
    pairs = [(a, b) for a, b in itertools.combinations(states, 2)
             if (a["order"], a["payment"]) == (b["order"], b["payment"])]
    full = (1 << len(pairs)) - 1
    masks = {}
    for i, action in enumerate(actions):
        if action["event_type"] != "RESTORE":
            masks[i] = sum(1 << j for j, (a, b) in enumerate(pairs)
                           if a["steps"][i][0] != b["steps"][i][0])
    # Each bit represents a same-state pair separated by at least one probe.
    best = []
    for size in range(len(masks) + 1):
        count = max_seen = 0
        example = None
        for subset in itertools.combinations(masks, size):
            union = 0
            for i in subset:
                union |= masks[i]
            max_seen = max(max_seen, union.bit_count())
            if union == full:
                count += 1
                if example is None:
                    example = subset
        best.append(max_seen)
        if count:
            return dict(pairs=len(pairs), best_by_size=best, minimum=size,
                        optima=count, example=list(example))
    raise ValueError("Some histories cannot be distinguished by one-step responses")


def build() -> dict:
    actions = [a.as_dict() for a in ALPHABET]
    states = explore(actions)
    frequencies = Counter(s["payment"] + "/" + s["order"] for s in states)
    return dict(actions=actions, states=states, frequencies=frequencies,
                separation=separate(states, actions))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare with stored results")
    args = parser.parse_args()
    data = build()
    output = json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_bytes() != output.encode():
            raise SystemExit("Stale history graph. Run python3 observability.py")
    else:
        OUTPUT.parent.mkdir(exist_ok=True)
        OUTPUT.write_bytes(output.encode())
    print(len(data["states"]), "journals", data["frequencies"], data["separation"])
