"""A file-backed adapter for the single-order simulator."""

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Iterator

from order_flow import Event, Order, OrderFlowError, OrderSnapshot


class StaleVersionError(OrderFlowError):
    """A new event was based on a different order version."""


class SQLiteStore:
    """Store the complete journal of each order in one SQLite row."""

    def __init__(self, path: str | Path) -> None:
        if str(path) in ("", ":memory:"):
            raise ValueError("Use a file shared by independent SQLite connections")
        self._path = Path(path).resolve()
        with self._connection() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS checkout_journals ("
                "order_id TEXT PRIMARY KEY NOT NULL, journal TEXT NOT NULL)"
            )

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        # A separate connection per call also keeps worker threads independent.
        with closing(sqlite3.connect(self._path, isolation_level=None, timeout=10)) as db:
            db.execute("PRAGMA synchronous=FULL")
            yield db

    @staticmethod
    def _read(db: sqlite3.Connection, order_id: str) -> Order:
        empty = Order(order_id)  # validate before SQLite can coerce a key
        row = db.execute(
            "SELECT journal FROM checkout_journals WHERE order_id = ?", (order_id,)
        ).fetchone()
        if row is None:
            return empty
        order = Order.from_journal(row[0])
        if order.order_id != order_id:
            raise ValueError("Journal does not match its order key")
        return order

    def load(self, order_id: str) -> Order:
        """Return a detached order, at version zero for an unused key."""
        with self._connection() as db:
            return self._read(db, order_id)

    @staticmethod
    def _write(db: sqlite3.Connection, order: Order) -> None:
        db.execute(
            "INSERT INTO checkout_journals(order_id, journal) VALUES (?, ?) "
            "ON CONFLICT(order_id) DO UPDATE SET journal = excluded.journal",
            (order.order_id, order.export_journal()),
        )

    @staticmethod
    def _commit(db: sqlite3.Connection) -> None:
        """The process-exit experiment instruments this boundary."""
        db.execute("COMMIT")

    def apply(
        self, order_id: str, event: Event, *, expected_version: int | None = None
    ) -> OrderSnapshot:
        """Resolve a known ID before checking a new event's version precondition."""
        if expected_version is not None and (
            type(expected_version) is not int or expected_version < 0
        ):
            raise ValueError("expected_version must be a non-negative integer or None")
        with self._connection() as db:
            # Acquire the writer slot before reading. Closing rolls back on errors.
            db.execute("BEGIN IMMEDIATE")
            order = self._read(db, order_id)
            if event.event_id in order.consumed_events:
                return order.apply(event)  # replay or conflict, no change to persist
            if expected_version is not None and order.version != expected_version:
                raise StaleVersionError(
                    f"Expected version {expected_version}, found {order.version}"
                )
            snapshot = order.apply(event)
            self._write(db, order)
            self._commit(db)
            return snapshot
