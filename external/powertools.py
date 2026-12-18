"""Run Powertools' own function decorator and BasePersistenceLayer without AWS."""

import time
from importlib.metadata import version

from aws_lambda_powertools.utilities.idempotency import (
    BasePersistenceLayer, IdempotencyConfig, idempotent_function,
)
from aws_lambda_powertools.utilities.idempotency.exceptions import (
    IdempotencyAlreadyInProgressError, IdempotencyItemAlreadyExistsError,
    IdempotencyValidationError,
)


class Memory(BasePersistenceLayer):
    """Single-threaded dictionary backing. Keying and validation stay in the library."""

    def __init__(self):
        super().__init__()
        self.items = {}

    def _get_record(self, idempotency_key):
        return self.items[idempotency_key]

    def _put_record(self, data_record):
        old = self.items.get(data_record.idempotency_key)
        if old is not None and not old.is_expired:
            raise IdempotencyItemAlreadyExistsError()
        self._update_record(data_record)

    def _update_record(self, data_record):
        self.items[data_record.idempotency_key] = data_record

    def _delete_record(self, data_record):
        del self.items[data_record.idempotency_key]


class Context:
    def get_remaining_time_in_millis(self):
        return 30_000


CONFIGS = {
    "aws_default": {},
    "aws_key": {"event_key_jmespath": "key"},
    "aws_validated": {"event_key_jmespath": "key", "payload_validation_jmespath": "body"},
}


class AppError(Exception):
    pass


def trace(profile, steps, ttl=False, throw=False):
    """Pause at handler entry for an overlapping call, then complete the first."""
    store = Memory()
    opts = {"expires_after_seconds": 1} if ttl else {}
    config = IdempotencyConfig(lambda_context=Context(), **CONFIGS[profile], **opts)
    rows = []

    def send(req, overlap=None):
        nonlocal store
        if req.get("reset"):
            store = Memory()
        if req.get("age"):
            time.sleep(2.1)
        calls = 0

        @idempotent_function(data_keyword_argument="data", persistence_store=store, config=config)
        def handler(*, data):
            nonlocal calls
            calls += 1
            if overlap is not None:
                rows.append(["held"])
                send(overlap)
                return [200, 1]
            if throw and req["receipt"][0] != 200:
                raise AppError
            return req["receipt"]

        try:
            data = {k: req[k] for k in ("key", "body")}
            reply = handler(data=data)
            if overlap is None:
                rows.append(["run" if calls else "cache", *reply])
        except IdempotencyAlreadyInProgressError as exc:
            rows.append(["busy", type(exc).__name__])
        except IdempotencyValidationError as exc:
            rows.append(["conflict", type(exc).__name__])
        except AppError:
            rows.append(["raise", "AppError"])
        expected = 1 if overlap is not None or rows[-1][0] in ("run", "raise") else 0
        if calls != expected:
            raise AssertionError("Unexpected handler calls")

    if steps[0]["receipt"] is None:
        send(*steps)
    else:
        for req in steps:
            send(req)
    return rows


def study(fixtures):
    if version("aws-lambda-powertools") != "3.42.1":
        raise RuntimeError("Install the pinned Powertools release")
    reports = {}
    for profile in CONFIGS:
        matrix = []
        for steps in fixtures["grid"]:
            rows = trace(profile, steps)
            if rows[:-1] != [["run", 200, i + 1] for i in range(len(steps) - 1)]:
                raise AssertionError("A legal prefix did not run")
            matrix.append(rows[-1])
        cases = {name: trace(profile, **case) for name, case in fixtures["cases"].items()}
        cases["exception_retry"] = trace(profile, **fixtures["cases"]["returned_503"], throw=True)
        reports[profile] = {"matrix": matrix, "cases": cases}
    return reports
