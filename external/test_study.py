"""Offline checks of the six measured profiles. No third-party imports."""

import json
import unittest
from collections import Counter
from hashlib import sha256
from itertools import combinations, permutations, product

from .study import (HERE, HISTORIES, RESULTS, TABLE, fixtures, project,
                    summarise, tabulate)


VALIDATING = {"aws_validated", "node_core", "express_v3", "montreal"}
PROFILES = VALIDATING | {"aws_default", "aws_key"}


class CrossImplementation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.graph = json.loads(HISTORIES.read_bytes())
        cls.data = json.loads(RESULTS.read_bytes())
        cls.reports = cls.data["profiles"]

    def test_locks_and_table(self):
        for path in (HISTORIES, HERE / "package-lock.json", HERE / "requirements.txt"):
            self.assertEqual(self.data["sha256"][path.name], sha256(path.read_bytes()).hexdigest())
        self.assertEqual(tabulate(self.data, self.graph), TABLE.read_bytes())
        self.assertEqual(set(self.reports), PROFILES)

    def test_workload_and_raw_results(self):
        # Independent role/key classification. Check all dispositions and versions.
        rows = fixtures(self.graph)["grid"]
        self.assertEqual(len(rows), 828)
        self.assertEqual(sum(map(len, rows)), 2502)
        for i, steps in enumerate(rows):
            probe = steps[-1]
            matches = [j for j, r in enumerate(steps[:-1], 1) if r["key"] == probe["key"]]
            same = matches and steps[matches[0] - 1]["body"] == probe["body"]
            for name, report in self.reports.items():
                actual = report["matrix"][i]
                if not matches or (name == "aws_default" and not same):
                    self.assertEqual(actual, ["run", *probe["receipt"]])
                elif same or name == "aws_key":
                    self.assertEqual(actual, ["cache", 200, matches[0]])
                else:
                    self.assertEqual(actual[0], "conflict")

    def test_designs_and_projections(self):
        for name, report in self.reports.items():
            summary = summarise(report["matrix"], self.graph["states"])
            designs = report["projections"]
            self.assertEqual(summary["projections"], designs)
            self.assertEqual(summary["counts"], report["counts"])
            self.assertEqual(report["counts"]["earlier_original"], 48)
            if name in VALIDATING:
                self.assertEqual(designs["class"]["minimum_to_all"], 7)
                self.assertEqual(designs["class"]["optima"], 72)
            elif name == "aws_default":
                self.assertEqual(designs["class"]["minimum_to_all"], 11)
                self.assertEqual(designs["class"]["optima"], 162)
            else:
                self.assertEqual(designs["class"]["separable"], 111)
                self.assertEqual(designs["receipt"]["separable"], 195)
            self.assertEqual(designs["status"]["minimum_to_all"], designs["class"]["minimum_to_all"])
            self.assertEqual(designs["executed"]["separable"], 216 if name == "aws_default" else 111)

    def test_status_distinguishes_when_class_does_under_full_validation(self):
        states = self.graph["states"]
        for name in VALIDATING | {"aws_default"}:
            rows = self.reports[name]["matrix"]
            for a, b in combinations(range(46), 2):
                if any(states[a][k] != states[b][k] for k in ("payment", "order")):
                    continue
                for k in range(18):
                    first, second = rows[18 * a + k], rows[18 * b + k]
                    self.assertEqual(project(first, "status") == project(second, "status"),
                                     project(first, "class") == project(second, "class"))

    def test_independent_key_only_collision_counts(self):
        # For each group, count collisions without consulting any package output.
        sets, positions = Counter(), Counter()
        for s in self.graph["states"]:
            ids = tuple(self.graph["actions"][i]["event_id"] for i in s["prefix"])
            group = s["order"], s["payment"]
            sets[(group, frozenset(ids))] += 1
            positions[(group, ids)] += 1
        for counts, expected in ((sets, 105), (positions, 21)):
            self.assertEqual(sum(c * (c - 1) // 2 for c in counts.values()), expected)

    def test_whole_event_construction(self):
        # Model-level sensitivity check, independent of the single measured grid.
        for n, q in product(range(3, 8), range(2, 6)):
            ids = range(n)
            probes = {(i, a) for i in ids for a in range(q) if (i, a) != (0, 0)}
            probes.update(product(range(n - 1), range(q, q + (3 if n == 3 else 4))))
            self.assertEqual(len(probes), n * q - 1 + (3 if n == 3 else 4) * (n - 1))
            for roles in [(q,), (0,), (0, q + 1), (0, q + 2), (0, q + 2, q + 3)]:
                signatures = set()
                for used in permutations(ids, len(roles)):
                    for amount in range(q if 0 in roles else 1):
                        history = {(i, role or amount) for i, role in zip(used, roles)}
                        signature = frozenset(history & probes)
                        self.assertNotIn(signature, signatures)
                        signatures.add(signature)

    def test_busy_and_error_controls(self):
        for name, report in self.reports.items():
            cases = report["cases"]
            self.assertEqual(cases["inflight_same"][1][0], "busy")
            self.assertEqual(cases["new_store"][1], ["run", 200, 2])
            if name != "montreal":
                self.assertEqual(cases["expired"][1], ["run", 200, 2])
                self.assertEqual(cases["premature_reject"][-1], ["cache", 422, 0])
            else:
                self.assertNotIn("expired", cases)
                self.assertEqual(cases["premature_reject"][-1], ["run", 200, 2])
            if name.startswith("aws_"):
                self.assertEqual(cases["exception_retry"][1], ["run", 200, 1])


if __name__ == "__main__":
    unittest.main()
