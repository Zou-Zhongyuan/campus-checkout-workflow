"""Cross-implementation checkout probe experiment. See external/README.md."""

import argparse
import csv
import io
import json
import os
import subprocess
from collections import Counter
from hashlib import sha256
from itertools import combinations
from pathlib import Path

from order_flow import Event, InvalidTransitionError, Order

HERE = Path(__file__).resolve().parent
HISTORIES = HERE.parent / "results" / "histories.json"
RESULTS = HERE / "results.json"
TABLE = HERE / "observations.csv"


def request(action, receipt, **flags):
    key = action["event_id"]
    body = {"event": action["event_type"], "payload": action["payload"]}
    return {"key": key, "body": body, "receipt": receipt, **flags}


def scenarios(actions):
    """A shared normal-return contract plus controlled data transformations."""
    pay = request(actions[0], [200, 1])
    other = request(actions[1], [200, 2])
    later = request(actions[0], [200, 2])
    pause = request(actions[0], None)
    moved = dict(later, body=dict(reversed(list(later["body"].items()))))
    return {
        "returned_503": {"steps": [request(actions[0], [503, 0]), pay]},
        "premature_reject": {"steps": [
            request(actions[8], [422, 0]), pay, request(actions[8], [200, 2]),
        ]},
        "inflight_same": {"steps": [pause, later]},
        "inflight_changed": {"steps": [pause, other]},
        "reordered_body": {"steps": [pay, moved]},
        "new_store": {"steps": [pay, dict(later, reset=True)]},
        "expired": {"steps": [pay, dict(later, age=True)], "ttl": True},
    }


def fixtures(graph):
    """Make a domain-only response oracle so the middleware owns deduplication."""
    actions = graph["actions"][:-1]  # exclude RESTORE
    grid = []
    for s in graph["states"]:
        order = Order("campus")
        prefix = []
        for i in s["prefix"]:
            order.apply(Event(**actions[i]))
            prefix.append(request(actions[i], [200, order.version]))
        for probe in actions:
            clone = Order.from_journal(order.export_journal())
            try:
                clone.apply(Event(**dict(probe, event_id="fresh")))
                status = 200
            except InvalidTransitionError:
                status = 422
            grid.append([*prefix, request(probe, [status, clone.version])])
    return {"grid": grid, "cases": scenarios(actions)}


def project(row, mode):
    """Compare four observer projections on the same measured response."""
    origin, result, *version = row
    if mode == "class":
        return (origin, result)
    if mode == "status":
        return result
    if mode == "receipt":
        return (result, *version)
    if mode == "executed":
        return origin == "run"
    raise ValueError(mode)


def solve(matrix, states, mode):
    """Exact set cover for all distinguishable pairs, including partial cases."""
    pairs = [(i, j) for i, j in combinations(range(len(states)), 2)
             if (states[i]["order"], states[i]["payment"]) ==
             (states[j]["order"], states[j]["payment"])]
    masks = [
        sum(1 << k for k, (i, j) in enumerate(pairs)
            if project(matrix[18 * i + a], mode) != project(matrix[18 * j + a], mode))
        for a in range(18)
    ]
    reachable = 0
    for mask in masks:
        reachable |= mask
    example = None
    for size in range(19):
        count = 0
        for subset in combinations(range(18), size):
            covered = 0
            for a in subset:
                covered |= masks[a]
            if covered == reachable:
                count += 1
                if example is None:
                    example = list(subset)
        if count:
            break
    unresolved = [list(pair) for k, pair in enumerate(pairs) if not (reachable & (1 << k))]
    return {
        "separable": reachable.bit_count(), "minimum_to_ceiling": size,
        "minimum_to_all": None if unresolved else size,
        "optima": count, "example": example, "first_unresolved": next(iter(unresolved), None),
    }


def summarise(matrix, states):
    if len(matrix) != len(states) * 18:
        raise ValueError("Incomplete matrix")
    counts = Counter()
    for i, row in enumerate(matrix):
        s = states[i // 18]
        probe = i % 18
        expected, _ = s["steps"][probe]
        if expected == "replay":
            counts["exact_" + row[0]] += 1
            if probe != s["prefix"][-1]:
                if row == ["cache", 200, 1 + s["prefix"].index(probe)]:
                    counts["earlier_original"] += 1
                elif row == ["cache", 200, len(s["prefix"])]:
                    counts["earlier_current"] += 1
                else:
                    counts["earlier_other"] += 1
        elif expected == "conflict":
            counts["changed_" + row[0]] += 1
        else:
            counts["unused_" + row[0]] += 1
    designs = {mode: solve(matrix, states, mode)
               for mode in ("class", "status", "receipt", "executed")}
    return {"counts": dict(counts), "projections": designs}


def run():
    from .powertools import study
    graph = json.loads(HISTORIES.read_bytes())
    inputs = fixtures(graph)
    env = {"PATH": os.environ["PATH"], "TZ": "UTC"}
    node = subprocess.run(["node", "node.mjs"], cwd=HERE, env=env,
                          input=json.dumps(inputs).encode(), stdout=subprocess.PIPE,
                          check=True, timeout=90)
    reports = {**json.loads(node.stdout), **study(inputs)}
    for row in reports.values():
        row.update(summarise(row["matrix"], graph["states"]))
    return {"schema": 1, "profiles": reports,
            "sha256": {path.name: sha256(path.read_bytes()).hexdigest()
                       for path in (HISTORIES, HERE / "requirements.txt", HERE / "package-lock.json")}}


def tabulate(data, graph):
    """Expose each target decision side by side for inspection without scripts."""
    handle = io.StringIO()
    writer = csv.writer(handle, lineterminator="\n")
    profiles = sorted(data["profiles"])
    writer.writerow(["history", "prefix", "probe", "campus", *profiles])
    for i, s in enumerate(graph["states"]):
        for j in range(18):
            cells = [data["profiles"][key]["matrix"][18 * i + j] for key in profiles]
            writer.writerow([i, " ".join(map(str, s["prefix"])), j, s["steps"][j][0],
                             *(" ".join(map(str, row)) for row in cells)])
    return handle.getvalue().encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = run()
    out = (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode()
    table = tabulate(data, json.loads(HISTORIES.read_bytes()))
    if args.check:
        if RESULTS.read_bytes() != out or TABLE.read_bytes() != table:
            raise SystemExit("Mismatched external report. Inspect before regenerating.")
    else:
        RESULTS.write_bytes(out)
        TABLE.write_bytes(table)
    for key, row in data["profiles"].items():
        print(key, row["counts"], row["projections"]["class"])


if __name__ == "__main__":
    main()
