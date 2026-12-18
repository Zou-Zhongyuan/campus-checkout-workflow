"""Offline checks for the captured HTTP experiment and sensitivity controls."""

import copy
import unittest
from collections import Counter

from .audit import audit_row, check_archive
from .design import SDKS


class RetryStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = check_archive()
        cls.index = {tuple(r["design"]): r for r in cls.rows}

    def test_complete_crosses(self):
        self.assertEqual(len(self.rows), len(self.index))
        self.assertEqual(Counter(r["design"][0] for r in self.rows),
                         {"automatic": 48, "receiver": 8, "resubmit": 14, "automatic_key": 2})
        self.assertEqual(sum(len(r["posts"]) for r in self.rows), 126)
        self.assertEqual(sum(len(r["calls"]) for r in self.rows), 86)
        self.assertEqual(sum(len(r["posts"]) > len(r["calls"]) for r in self.rows), 29)

    def test_indistinguishable_failures_do_not_identify_effects(self):
        for sdk in SDKS:
            before, after = [self.index["automatic", sdk, 2, f"503_{phase}_all", "stable", "remember"]
                             for phase in ("before", "after")]
            ignore = self.index["receiver", sdk, 2, "503_after_all", "stable", "ignore"]
            episodes = [before, after, ignore]
            self.assertTrue(all(r["calls"] == before["calls"] for r in episodes))
            self.assertTrue(all([p["response"] for p in r["posts"]] == [503] * 3 for r in episodes))
            self.assertEqual([r["posts"][-1]["effects"] for r in episodes], [0, 1, 3])

    def test_complementary_retry_decisions(self):
        for case, expected in (("429", [1, 2]), ("drop_after", [2, 1]),
                               ("400", [1, 1]), ("409", [2, 2]), ("503_after", [2, 2])):
            self.assertEqual([len(self.index["automatic", s, 2, case, "stable", "remember"]["posts"])
                              for s in SDKS], expected)

    def test_sdk_call_is_the_key_generation_boundary(self):
        for case in ("503_after", "drop_after"):
            automatic = self.index["automatic_key", "stripe", 2, case, "generated", "remember"]
            manual = self.index["resubmit", "stripe", 0, case, "generated", "remember"]
            self.assertEqual([p["key"] for p in automatic["posts"]], ["K1", "K1"])
            self.assertEqual([p["key"] for p in manual["posts"]], ["K1", "K2"])

    def test_application_redelivery(self):
        for row in self.rows:
            block, _, _, _, caller, receiver = row["design"]
            if block == "resubmit":
                unique = caller == "stable" and receiver == "remember"
                self.assertEqual(row["posts"][-1]["effects"], 1 if unique else 2)
                self.assertEqual(row["calls"][-1]["outcome"], 200)

    def test_checker_rejects_corrupted_evidence(self):
        source = self.index["automatic", "stripe", 2, "drop_after", "stable", "remember"]
        for group, field, corruption in (
            ("posts", "key", "K2"), ("posts", "body_sha256", "0" * 64),
            ("posts", "effects", 2), ("posts", "response", 503),
            ("calls", "receipt", "pi_2"), ("calls", "outcome", 503),
        ):
            with self.subTest(field=field):
                damaged = copy.deepcopy(source)
                damaged[group][-1][field] = corruption
                with self.assertRaises(ValueError):
                    audit_row(damaged)
        damaged = copy.deepcopy(source)
        damaged["posts"].pop()
        with self.assertRaises(ValueError):
            audit_row(damaged)


if __name__ == "__main__":
    unittest.main()
