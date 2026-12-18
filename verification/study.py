"""Conformance study over fresh, deterministic executions, ordered by length."""

import json
from collections import Counter
from fractions import Fraction
from functools import lru_cache
from itertools import product
from math import comb
from typing import NamedTuple

from order_flow import Event, EventConflictError, InvalidTransitionError, Order
from .faults import MUTANTS, fault_memory
from .spec import ALPHABET, RESTORE, Action, Word, state, step

DEPTH = 4
ORDER_ID = "campus-42"


class Snapshot(NamedTuple):
    order_id: str
    order_state: str
    payment_state: str
    version: int
    last_event_id: str | None


def project(snapshot):
    return Snapshot(snapshot.order_id, snapshot.order_state.value, snapshot.payment_state.value,
                    snapshot.version, snapshot.last_event_id)


@lru_cache(maxsize=None)
def reference(commits: Word):
    """Only cache pure spec projections. The implementation is always re-executed."""
    history = [
        Snapshot(ORDER_ID, *state(commits[:i]), i, commits[i - 1].event_id if i else None)
        for i in range(len(commits) + 1)
    ]
    index = {action.event_id: action for action in commits}
    journal = dict(schema_version=1, order_id=ORDER_ID, events=[a.as_dict() for a in commits])
    return history, index, journal


def deliver(order: Order, action: Action):
    if action == RESTORE:
        recovered = type(order).from_journal(order.export_journal())
        return recovered, "restore", recovered.current_snapshot
    event = Event(action.event_id, action.event_type, dict(action.payload))
    version = order.version
    try:
        receipt = order.apply(event)
    except InvalidTransitionError:
        return order, "invalid", order.current_snapshot
    except EventConflictError:
        return order, "conflict", order.current_snapshot
    return order, "commit" if order.version != version else "replay", receipt


def compare(word: Word, implementation=Order):
    """Check one nonempty word at its last operation. Each suite is prefix closed."""
    order = implementation(ORDER_ID)
    commits = ()
    for action in word:
        prediction, commits = step(commits, action)
        order, outcome, receipt = deliver(order, action)

    history, index, journal = reference(commits)
    expected = dict(outcome=prediction, **history[-1]._asdict())
    observed = dict(outcome=outcome, **project(receipt)._asdict())
    differences = [key for key in expected if expected[key] != observed[key]]
    if project(order.current_snapshot) != history[-1]:
        differences.append("current_snapshot")
    if (order.order_id, order.order_state.value, order.payment_state.value, order.version) != history[-1][:4]:
        differences.append("order_properties")
    if [project(item) for item in order.history] != history:
        differences.append("history")
    consumed = {
        key: Action(event.event_id, event.event_type.value, event.payload)
        for key, event in order.consumed_events.items()
    }
    if consumed != index:
        differences.append("consumed_events")
    if json.loads(order.export_journal()) != journal:
        differences.append("journal")
    row = dict(**word[-1].as_dict(), expected=expected, observed=observed,
               differences=differences)
    return order, commits, row


def bounded():
    for size in range(1, DEPTH + 1):
        yield from product(ALPHABET, repeat=size)


def legal_prefixes():
    """Every journal reachable using this alphabet, including the empty journal."""
    queue = [()]
    for commits in queue:
        for action in ALPHABET:
            outcome, candidate = step(commits, action)
            if outcome == "commit":
                queue.append(candidate)
    return queue


def detects(implementation, words):
    return any(compare(word, implementation)[2]["differences"] for word in words)


def exercise_order():
    by_depth = [Counter() for _ in range(DEPTH)]
    journals = set()
    contexts = Counter()
    for word in bounded():
        _, commits, row = compare(word)
        if row["differences"]:
            raise AssertionError(json.dumps(dict(word=word, failure=row), indent=2))
        outcome = row["expected"]["outcome"]
        by_depth[len(word) - 1][outcome] += 1
        journals.add(commits)
        if outcome == "commit" and word[-1] in word[:-1]:
            contexts["commit_on_retry"] += 1
        if outcome == "conflict":
            prior = next(a for a in commits if a.event_id == word[-1].event_id)
            if prior.event_type == word[-1].event_type:
                contexts["payload_conflict"] += 1
            else:
                contexts["type_conflict"] += 1
        if outcome != "restore" and RESTORE in word[:-1]:
            contexts["delivery_after_restore"] += 1

    outcomes = sum(by_depth, Counter())
    summary = dict(
        depth=DEPTH, alphabet_size=len(ALPHABET), traces=sum(outcomes.values()),
        mismatches=0, journals=len(journals),
        state_pairs=len({state(commits) for commits in journals}),
        outcomes=dict(outcomes), contexts=dict(contexts),
    )
    rows = [dict(depth=i, traces=sum(counts.values()), outcomes=dict(counts))
            for i, counts in enumerate(by_depth, start=1)]
    return summary, rows


def exercise_mutant(key, implementation, merge=True, depth=DEPTH):
    """Count words with *any* discrepancy and retain a shortest witness."""
    # Each frontier entry stores a passing representative and its multiplicity.
    frontier = {(): ((), 1)}
    witness = []
    new_failures = []
    failed = total = 0
    for size in range(1, depth + 1):
        next_layer = {}
        first_here = 0
        for prefix, weight in frontier.values():
            for action in ALPHABET:
                word = prefix + (action,)
                order, commits, row = compare(word, implementation)
                if row["differences"]:
                    first_here += weight
                    if not witness:
                        witness = [compare(word[:i], implementation)[2]
                                   for i in range(1, len(word) + 1)]
                elif size < depth:
                    label = (commits, fault_memory(order)) if merge else word
                    rep, count = next_layer.get(label, (word, 0))
                    next_layer[label] = (rep, count + weight)
        # A failed prefix remains a detection under every extension.
        failed = len(ALPHABET) * failed + first_here
        total += failed
        new_failures.append(first_here)
        frontier = next_layer
    return dict(id=key, description=implementation.__doc__, depth=len(witness) or None,
                differences=witness[-1]["differences"] if witness else [],
                trace=witness, first_mismatches_by_depth=new_failures, detected_traces=total)


def random_control(population, budget, mutants):
    """Exact finite-population probabilities, rounded once for display."""
    draws = comb(population, budget)
    probabilities = {
        item["id"]: 1 - Fraction(comb(population - item["detected_traces"], budget), draws)
        for item in mutants
    }
    return dict(traces=budget, expected_detections=float(round(sum(probabilities.values()), 6)),
                detection_probability={k: float(round(v, 6)) for k, v in probabilities.items()})


def study(merge=True):
    summary, by_depth = exercise_order()
    prefixes = legal_prefixes()
    controls = {
        "commit_only": prefixes[1:],
        "commit_then_any": [p + (a,) for p in prefixes for a in ALPHABET],
    }
    suites = [
        dict(id=name, traces=len(words), detected=[
            key for key, implementation in MUTANTS.items() if detects(implementation, words)
        ]) for name, words in controls.items()
    ]
    mutants = [exercise_mutant(key, impl, merge) for key, impl in MUTANTS.items()]
    random_baselines = [
        random_control(summary["traces"], len(words), mutants)
        for words in controls.values()
    ]
    detected = [item["id"] for item in mutants if item["trace"]]
    suites.append(dict(id="bounded", traces=summary["traces"], detected=detected))
    summary.update(mutants=len(mutants), detected=len(detected))
    return dict(schema_version=1, alphabet=[a.as_dict() for a in ALPHABET], summary=summary,
                by_depth=by_depth, suites=suites, mutants=mutants, random_baselines=random_baselines)
