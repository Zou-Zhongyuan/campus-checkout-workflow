"""Two-writer histories and abrupt process exits at the commit boundary."""

import argparse
import json
import multiprocessing
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from durable import SQLiteStore, StaleVersionError
from order_flow import (
    Event, EventConflictError, EventType, InvalidTransitionError, Order, OrderFlowError,
)

PAY = Event("p", EventType.PAYMENT_SUCCESS, {"amount_cents": 1250})
CHANGED = Event("p", EventType.PAYMENT_SUCCESS, {"amount_cents": 1251})
ACCEPT = Event("a", EventType.VENDOR_ACCEPT)
REJECT = Event("r", EventType.VENDOR_REJECT, {"reason": "sold out"})
REFUND = Event("f", EventType.PAYMENT_REFUND_SUCCESS)
CANCEL = Event("c", EventType.CANCEL_BEFORE_PAYMENT)
REPORT = Path(__file__).resolve().parents[1] / "results" / "durable.json"

# Both events are individually legal after the prefix. The last entry specifies
# the second response in either serial execution (None means exact replay).
RACES = (
    ("duplicate", (), (PAY, PAY), 0, None),
    ("same_id_changed_amount", (), (PAY, CHANGED), 0, EventConflictError),
    ("opposing_decisions", (PAY,), (ACCEPT, REJECT), None, InvalidTransitionError),
    ("opposing_decisions_at_v1", (PAY,), (ACCEPT, REJECT), 1, StaleVersionError),
)
PATHS = ((PAY,), (CANCEL,), (PAY, ACCEPT), (PAY, REJECT), (PAY, REJECT, REFUND))
EXITS = {"before_commit": 71, "after_commit": 72}


def serial_histories(key, prefix, pair, second_error):
    """Enumerate both allowed (caller A reply, caller B reply, journal) triples."""
    for first in (0, 1):
        order = Order(key)
        for event in prefix:
            order.apply(event)
        success = order.apply(pair[first])
        replies = [success, success]
        if second_error:
            replies[1 - first] = second_error
        yield (*replies, order.export_journal())


def race(store, pool, strategy, key, prefix, pair, expected):
    for event in prefix:
        store.apply(key, event)
    barrier = Barrier(2, timeout=15)

    def invoke(event):
        try:
            if strategy == "atomic":
                barrier.wait()
                return store.apply(key, event, expected_version=expected)
            # Negative control. Both readers finish before either writer starts.
            order = store.load(key)
            barrier.wait()
            if expected is not None and order.version != expected:
                raise StaleVersionError()
            reply = order.apply(event)
            with store._connection() as db:
                store._write(db, order)  # unconditional, autocommitted replacement
            return reply
        except OrderFlowError as error:
            return type(error)

    answers = tuple(pool.map(invoke, pair))
    return (*answers, store.load(key).export_journal())


def run_races(store, rounds=8):
    rows = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        for name, prefix, pair, version, error in RACES:
            row = {"scenario": name, "rounds_per_strategy": rounds}
            for strategy in ("atomic", "split"):
                matches = 0
                for i in range(rounds):
                    key = f"{strategy}-{name}-{i}"
                    observed = race(store, pool, strategy, key, prefix, pair, version)
                    matches += observed in serial_histories(key, prefix, pair, error)
                row[strategy + "_serial_matches"] = matches
            rows.append(row)
    return rows


def _interrupt(path, key, event, version, phase):
    """Run only in a child. Deliberately bypass rollback and Python cleanup."""
    class InterruptedStore(SQLiteStore):
        @staticmethod
        def _commit(db):
            if phase == "after_commit":
                SQLiteStore._commit(db)
            os._exit(EXITS[phase])

    InterruptedStore(path).apply(key, event, expected_version=version)


def run_exits(path, paths=PATHS):
    rows = []
    store = SQLiteStore(path)
    for steps in paths:
        event = steps[-1]
        for phase, code in EXITS.items():
            key = phase + "-" + event.event_id
            reference = Order(key)
            for prior in steps[:-1]:
                store.apply(key, prior)
                reference.apply(prior)
            version = reference.version
            before = reference.export_journal()
            reply = reference.apply(event)
            after = reference.export_journal()
            child = multiprocessing.get_context("spawn").Process(
                target=_interrupt, args=(path, key, event, version, phase)
            )
            child.start()
            child.join(20)
            if child.is_alive():
                child.kill()
                child.join()
                raise TimeoutError(key)
            if child.exitcode != code:
                raise RuntimeError(f"{key} missed exit point, got {child.exitcode}")

            recovered = store.load(key)
            target = before if phase == "before_commit" else after
            if recovered.export_journal() != target:
                raise AssertionError(f"{key} unexpected recovered journal")
            retried = store.apply(key, event, expected_version=version)
            if retried != reply or store.load(key).export_journal() != after:
                raise AssertionError(f"{key} diverged from a single delivery")
            rows.append({
                "event": event.event_type.value, "phase": phase,
                "expected_version": version, "reopened_version": recovered.version,
                "retried_version": retried.version,
            })
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare with the saved report")
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        path = Path(directory) / "experiment.sqlite"
        races = run_races(SQLiteStore(path))
        exits = run_exits(path)
    for row in races:
        n = row["rounds_per_strategy"]
        expected = n if row["scenario"] == "duplicate" else 0
        if row["atomic_serial_matches"] != n or row["split_serial_matches"] != expected:
            raise AssertionError(row)
    data = json.dumps({"races": races, "process_exits": exits}, indent=2) + "\n"
    if args.check:
        if REPORT.read_text(encoding="utf-8") != data:
            raise SystemExit("Results differ from results/durable.json")
    else:
        REPORT.parent.mkdir(exist_ok=True)
        REPORT.write_text(data, encoding="utf-8")
    n = sum(row["rounds_per_strategy"] for row in races)
    for strategy in ("atomic", "split"):
        count = sum(row[strategy + "_serial_matches"] for row in races)
        print(f"{strategy}: {count}/{n} histories matched a serial execution")
    print(f"{len(exits)} abrupt exits recovered and redelivered successfully")


if __name__ == "__main__":
    main()
