# A lost reply at the commit boundary

A vendor rejects an order at version 1. The database commits version 2, then
the worker dies before acknowledging the rejection. The caller retries the
same event with `expected_version=1`. Checking the version first would reject
that retry. Checking the event ID first recovers the committed decision.

## Run the experiment

From the repository root, use Python 3.10+ with SQLite 3.24+.

```sh
python3 -m unittest -v test_durable
python3 -m durable.experiment --check
```

The experiment uses a new temporary database. Omit `--check` to regenerate
[the observations](../results/durable.json). The report excludes timings and
which caller won so that scheduling differences can produce identical reports.

## Experiment 1 · Two callers, one order

Can one serial execution explain **both replies and the stored journal**?
Each scenario starts from a new key. Two threads submit one event each
through separate SQLite connections. The atomic adapter releases both
workers at a barrier before their calls. A deliberately broken control
splits the read and write into separate transactions, placing the barrier
after both reads to force a stale write. In both arms SQLite serializes
writes. Only the atomic arm acquires the writer slot before reading.

| Simultaneous submissions | Required second response | Atomic matches | Split matches |
| --- | --- | ---: | ---: |
| Same payment twice, both expecting v0 | Current snapshot | 8/8 | 8/8 |
| Same payment ID, 1250 vs 1251 cents, both expecting v0 | Conflict | 8/8 | 0/8 |
| Accept vs reject after payment | Invalid transition | 8/8 | 0/8 |
| Accept vs reject, both expecting v1 | Stale version | 8/8 | 0/8 |

For either caller going first, the sequential `Order` supplies the first
snapshot and journal. The table fixes the second response. The checker
compares each caller's full snapshot or exception class and the final JSON
against both possible orderings. For example, if both vendor decisions
succeed, the final row alone looks legal even though one acknowledged
decision has vanished. The control passes the duplicate case because
replacing a row twice with identical content is invisible to this test.

These eight repetitions exercise the harness under different scheduling
opportunities. No failure probability can be inferred from the forced
schedule. The check ignores invocation timestamps and covers two callers
only. A general [linearizability](https://doi.org/10.1145/78969.78972)
argument would also need to respect real-time precedence across histories.

## Experiment 2 · Process exit and redelivery

For each of the five legal transitions a spawned process calls `os._exit`
after writing the row, either immediately before or immediately after
`COMMIT`. The parent checks the exit code, reopens the database, validates
the complete journal and retries the original event with its original
version precondition.

| Exit point | Reopened state | Result after retry |
| --- | --- | --- |
| Before commit | Original prefix in 5/5 cases | One new event in 5/5 |
| After commit, before reply | Extended prefix in 5/5 cases | Unchanged in 5/5 |

All ten retries returned the snapshot expected from one uninterrupted
delivery. This covers process exit at two specific boundaries. Power loss,
failure during the commit itself and effects at an external payment provider
are outside the experiment.

## Adapter contract

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from durable import SQLiteStore
from order_flow import Event, EventType

with TemporaryDirectory() as folder:
    store = SQLiteStore(Path(folder) / "checkout.sqlite")
    pay = Event("p", EventType.PAYMENT_SUCCESS, {"amount_cents": 1250})
    reject = Event("r", EventType.VENDOR_REJECT)
    store.apply("order", pay, expected_version=0)
    store.apply("order", reject, expected_version=1)
    assert store.apply("order", reject, expected_version=1).version == 2
    assert store.load("order").version == 2
```

Use a dedicated local file. Each order occupies one row containing its
complete v1 journal, including the original payloads. `load` returns a
detached order and treats absent keys as version zero. Only `apply` writes.
After validating argument types, each call uses
[`BEGIN IMMEDIATE`](https://www.sqlite.org/lang_transaction.html#deferred_immediate_and_exclusive_transactions)
and restores the journal via `Order.from_journal`.

1. A committed event ID returns the **current** snapshot on exact replay or
   raises `EventConflictError` for a changed type or payload.
2. For a new ID, a supplied version must match or `StaleVersionError` is raised.
3. `Order.apply` validates the transition. A successful new event and its
   replay record persist in the same row. Rejected calls leave the ID available.

All writers share SQLite's single writer slot, including writers to different
keys. Each connection requests `synchronous=FULL` and a ten-second lock
timeout. SQLite errors propagate to the caller. The adapter is intended for
short, simulated histories and stores plaintext data.
