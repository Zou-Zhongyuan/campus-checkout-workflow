"""Exact probe-budget curves and maximum-coverage baselines on the frozen graph."""
import argparse
from collections import Counter
from functools import reduce
from itertools import combinations
import json
from math import comb
from operator import or_
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODES = {"full": {}, "merged_errors": {"invalid":"error", "conflict":"error"},
         "replay_only": {"invalid":"other", "conflict":"other", "commit":"other"},
         "status_only": {"conflict":"error", "invalid":"error", "commit":"ok", "replay":"ok"}}


def curve(masks):
    """Count every subset. For greedy follow every maximum-gain tie to saturation."""
    n = len(masks)
    total = reduce(or_, masks, 0).bit_count()
    frontier = {0}
    rows = []
    for k in range(n + 1):
        dist = Counter(reduce(or_, subset, 0).bit_count() for subset in combinations(masks, k))
        scores = [x.bit_count() for x in frontier]
        rows.append(dict(size=k, best=max(dist), optima=dist[max(dist)],
                         random_mean=round(sum(x*y for x,y in dist.items()) / comb(n,k), 6),
                         greedy_worst=min(scores), greedy_best=max(scores)))
        following = set()
        for union in frontier:
            # At saturation every extra choice preserves this same union.
            options = {union | mask for mask in masks}
            best = max(x.bit_count() for x in options)
            following.update(x for x in options if x.bit_count() == best)
        frontier = following
    return {"ceiling": total, "min_for_ceiling": next(r["size"] for r in rows if r["best"] == total),
            "curve": rows}


def study():
    graph = json.loads((ROOT.parent / "results/histories.json").read_bytes())
    pairs = [(a, b) for a,b in combinations(graph["states"], 2)
             if a["order"] == b["order"] and a["payment"] == b["payment"]]
    out = {"pairs": len(pairs)}
    for mode, projection in MODES.items():
        def observe(hist, i):
            value = hist["steps"][i][0]
            return projection.get(value, value)
        masks = [sum(1 << j for j,(a,b) in enumerate(pairs)
                     if observe(a,i) != observe(b,i))
                 for i, act in enumerate(graph["actions"]) if act["event_type"] != "RESTORE"]
        out[mode] = curve(masks)
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    report = study()
    data = (json.dumps(report, indent=2, sort_keys=True)+"\n").encode()
    path = ROOT / "probes.json"
    if parser.parse_args().check:
        if path.read_bytes() != data:
            raise SystemExit("Probe study changed")
    else:
        path.write_bytes(data)
    for mode in MODES:
        d=report[mode]
        print(mode, d["ceiling"], d["min_for_ceiling"], d["curve"][7])
