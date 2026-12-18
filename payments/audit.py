"""Check archived event traces with a separate, deterministic regression oracle."""

import hashlib
import json
import re

from .design import ROOT, design, summarize


def require(condition, message):
    if not condition:
        raise ValueError(message)


def expected_posts(sdk, budget, case):
    """Frozen replay counts for the two tested versions, per single SDK call."""
    if budget == 0 or (sdk == "stripe" and budget == "default"):
        return 1
    if case == "409" or (sdk == "square" and case == "429"):
        return 2
    if case.startswith("503") or (sdk == "stripe" and case.startswith("drop")):
        return 3 if case.endswith("_all") else 2
    return 1


def body_digest(sdk, key):
    # Stripe carries its key in a header. Square serializes it into the body.
    if sdk == "stripe":
        encoded = "amount=1250&currency=usd"
    else:
        encoded = json.dumps({"source_id": "local-fixture-only",
                              "idempotency_key": "order-fixture-" + key[1:],
                              "amount_money": {"amount": 1250, "currency": "USD"}},
                             separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def audit_row(row):
    block, sdk, budget, case, caller, policy = row["design"]
    calls, posts = row["calls"], row["posts"]
    require(len(calls) == (2 if block == "resubmit" else 1), "unexpected SDK call count")
    require(len(posts) == expected_posts(sdk, budget, case) + len(calls) - 1, "unexpected POST count")
    applied_keys = []
    for i, post in enumerate(posts, 1):
        call = i if block == "resubmit" else 1
        require(post["call"] == call, "delivery attributed to wrong SDK call")
        expected_key = "K2" if call == 2 and caller != "stable" else "K1"
        require(post["key"] == expected_key, "unexpected wire key")
        require(post["body_sha256"] == body_digest(sdk, expected_key), "POST bytes changed")

        if case == "ok" or (i > 1 and not case.endswith("_all")):
            response = 200
        elif case.startswith("drop"):
            response = "disconnect"
        else:
            response = int(case[:3])
        require(post["response"] == response, "wrong injected response")
        effect = None
        if response == 200 or "_after" in case:
            applied_keys.append(expected_key)
            effect = 1 if policy == "remember" and expected_key == "K1" else len(applied_keys)
        effects = len(set(applied_keys)) if policy == "remember" else len(applied_keys)
        require((post["effect"], post["effects"]) == (effect, effects), "receiver ledger mismatch")

    for j, result in enumerate(calls, 1):
        last = [p for p in posts if p["call"] == j][-1]
        status = last["response"]
        require(result["outcome"] == status, "SDK outcome differs from final delivery")
        if status == 200:
            prefix = "pi_" if sdk == "stripe" else "pay_"
            require(result.get("receipt") == prefix + str(last["effect"]), "wrong receipt")
        else:
            if sdk == "stripe":
                error = {400: "InvalidRequestError", 429: "RateLimitError",
                         "disconnect": "APIConnectionError"}.get(status, "APIError")
            else:
                error = "RemoteProtocolError" if status == "disconnect" else "ApiError"
            require(result.get("error") == error and "receipt" not in result, "wrong SDK error")


def audit(report):
    lock = (ROOT / "requirements.txt").read_bytes()
    require(hashlib.sha256(lock).hexdigest() == report["lock_sha256"], "wrong lock file")
    pins = dict(re.findall(r"^([\w-]+)==([\w.]+)", lock.decode(), re.M))
    require(pins == report["versions"], "wrong installed packages")
    rows = report["rows"]
    require([tuple(r["design"]) for r in rows] == list(design()), "incomplete or reordered design")
    for row in rows:
        try:
            audit_row(row)
        except ValueError as exc:
            raise ValueError(f"{row['design']} {exc}") from exc


def check_archive():
    report = json.loads((ROOT / "results.json").read_bytes())
    audit(report)
    require(summarize(report["rows"]).encode() == (ROOT / "summary.csv").read_bytes(),
            "summary does not match raw traces")
    return report["rows"]


if __name__ == "__main__":
    print("Verified", len(check_archive()), "archived episodes without payment SDKs.")
