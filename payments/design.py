"""Fixed, matched schedules and summaries, with no SDK dependencies."""

import csv
import io
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SDKS = ("stripe", "square")
PATHS = {"stripe": "/v1/payment_intents", "square": "/v2/payments"}
SCENARIOS = (
    "ok", "400", "409", "429",
    "503_before", "503_after", "drop_before", "drop_after",
    "503_before_all", "503_after_all", "drop_before_all", "drop_after_all",
)


def design():
    """One row is one business request in a fresh receiver."""
    for sdk in SDKS:
        for budget in ("default", 2):
            for case in SCENARIOS:
                yield "automatic", sdk, budget, case, "stable", "remember"
        for event in ("503_after", "drop_after"):
            for case in (event, event + "_all"):
                yield "receiver", sdk, 2, case, "stable", "ignore"
            for caller in ("stable", "fresh"):
                yield "resubmit", sdk, 0, event, caller, "remember"
            yield "resubmit", sdk, 0, event, "stable", "ignore"
            if sdk == "stripe":
                yield "resubmit", sdk, 0, event, "generated", "remember"
                yield "automatic_key", sdk, 2, event, "generated", "remember"


def schedule(case, number):
    """Return the instruction for a 1-based, fully received POST."""
    if number > 1 and not case.endswith("_all"):
        return "ok"
    return case.removesuffix("_all")


def summarize(rows):
    stream = io.StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(["block", "sdk", "budget", "schedule", "caller", "receiver", "calls",
                     "posts", "keys", "effects", "client", "receipt"])
    for row in rows:
        posts, calls = row["posts"], row["calls"]
        writer.writerow([*row["design"], len(calls), len(posts),
                         " ".join(p["key"] for p in posts), posts[-1]["effects"],
                         " ".join(str(c["outcome"]) for c in calls), calls[-1].get("receipt", "")])
    return stream.getvalue()
