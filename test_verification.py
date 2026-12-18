"""Independent counts and witness replay for the bounded checkout study."""

import json
import unittest
from collections import Counter
from itertools import permutations, product

from verification.__main__ import REPORT
from verification.faults import MUTANTS, NegativeCache
from verification.spec import ALPHABET, RESTORE, Action, step
from verification.study import compare, exercise_mutant, legal_prefixes, random_control


class VerificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(REPORT.read_text(encoding="utf-8"))

    def test_identity_checks_precede_transition_checks(self):
        pay, changed, reject = ALPHABET[:3]
        paid = (pay,)
        self.assertEqual(step((), reject), ("invalid", ()))
        self.assertEqual(step((), pay), ("commit", paid))
        self.assertEqual(step(paid, RESTORE), ("restore", paid))
        self.assertEqual(step(paid, pay), ("replay", paid))
        self.assertEqual(step(paid, changed), ("conflict", paid))
        self.assertEqual(step(paid, reject), ("conflict", paid))

    def test_control_populations_are_nested(self):
        journals = legal_prefixes()
        self.assertEqual(Counter(map(len, journals)), {0: 1, 1: 9, 2: 24, 3: 12})
        controls = {p + (a,) for p in journals for a in ALPHABET}
        self.assertEqual(len(controls), 874)
        self.assertLess(set(journals[1:]), controls)
        self.assertEqual(max(map(len, controls)), 4)
        self.assertTrue(all(word[:-1] in controls or len(word) == 1 for word in controls))

    def test_independent_counts_by_commit_depth(self):
        # Compute word multiplicities by lifecycle position alone. Each used ID
        # has exactly one replay and five conflicts regardless of the position.
        edges = {
            "empty": (0, {"paid": 6, "cancel": 3}),
            "paid": (1, {"accept": 2, "reject": 2}),
            "cancel": (1, {}),
            "accept": (2, {}),
            "reject": (2, {"refund": 1}),
            "refund": (3, {}),
        }
        populations = Counter(empty=1)
        totals = Counter()
        for depth, row in enumerate(self.data["by_depth"], 1):
            counts, following = Counter(), Counter()
            for source, n in populations.items():
                used, transitions = edges[source]
                commits = sum(transitions.values())
                counts["restore"] += n
                counts["commit"] += n * commits
                counts["replay"] += n * used
                counts["conflict"] += n * 5 * used
                counts["invalid"] += n * (18 - 6 * used - commits)
                following[source] += n * (19 - commits)
                for target, ways in transitions.items():
                    following[target] += n * ways
            self.assertEqual(sum(following.values()), 19**depth)
            self.assertEqual(+counts, row["outcomes"])
            populations = following
            totals.update(counts)
        self.assertEqual(sum(totals.values()), 137_560)
        self.assertEqual(self.data["summary"]["outcomes"], totals)

    def test_shortest_witnesses_replay_against_both_targets(self):
        for mutant in self.data["mutants"]:
            with self.subTest(mutant=mutant["id"]):
                word = ()
                for i, row in enumerate(mutant["trace"], 1):
                    word += (Action(row["event_id"], row["event_type"], tuple(row["payload"].items())),)
                    self.assertEqual(compare(word)[2]["differences"], [])
                    actual = compare(word, MUTANTS[mutant["id"]])[2]
                    self.assertEqual(actual, row)
                    self.assertEqual(bool(row["differences"]), i == mutant["depth"])
                self.assertEqual(len(word), mutant["depth"])
                self.assertEqual(mutant["differences"], mutant["trace"][-1]["differences"])

    def test_negative_cache_grouping_retains_failed_attempts(self):
        merged = exercise_mutant("negative_cache", NegativeCache, depth=3)
        expanded = exercise_mutant("negative_cache", NegativeCache, merge=False, depth=3)
        self.assertEqual(merged, expanded)
        self.assertEqual(merged["first_mismatches_by_depth"], [0, 0, 24])

    def test_recovery_witnesses_require_three_distinct_ids(self):
        # Pay, reject, restore, refund is the only type pattern that can expose
        # this fault within four operations. Both payment amounts are relevant.
        impl = MUTANTS["lost_refund"]
        words = {
            (ALPHABET[6 * a + amount], ALPHABET[6 * b + 2], RESTORE, ALPHABET[6 * c + 4])
            for (a, b, c), amount in product(permutations(range(3)), range(2))
        }
        self.assertEqual(len(words), 12)
        self.assertTrue(all(compare(word, impl)[2]["differences"] for word in words))
        result = exercise_mutant("lost_refund", impl)
        self.assertEqual(result["first_mismatches_by_depth"], [0, 0, 0, 12])
        self.assertEqual(result["detected_traces"], len(words))

    def test_without_replacement_estimator(self):
        mutants = [dict(id=str(k), detected_traces=k) for k in (0, 1, 2, 5)]
        result = random_control(5, 2, mutants)
        self.assertEqual(result["detection_probability"], {"0": 0, "1": 0.4, "2": 0.7, "5": 1})
        self.assertEqual(result["expected_detections"], 2.1)


if __name__ == "__main__":
    unittest.main()
