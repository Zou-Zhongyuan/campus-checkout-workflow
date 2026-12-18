"""Cross-check the probe theorem with a separate combinatorial encoding."""

from itertools import combinations, permutations, product
import unittest

from observability import build
from verification.spec import ALPHABET, state, step


class TestObservability(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.graph = build()

    def test_each_edge_matches_language(self):
        states = self.graph["states"]
        self.assertEqual(len(states), 46)
        self.assertEqual(len({tuple(s["prefix"]) for s in states}), 46)
        for s in states:
            word = tuple(ALPHABET[i] for i in s["prefix"])
            self.assertEqual(state(word), (s["order"], s["payment"]))
            self.assertEqual(len(s["steps"]), len(ALPHABET))
            for action, (outcome, to) in zip(ALPHABET, s["steps"]):
                result, next_word = step(word, action)
                self.assertEqual(result, outcome)
                self.assertEqual(next_word, tuple(ALPHABET[i] for i in states[to]["prefix"]))

    def test_optimal_designs(self):
        result = self.graph["separation"]
        self.assertEqual(result["pairs"], 216)
        self.assertEqual(result["best_by_size"], [0, 122, 172, 192, 204, 211, 214, 216])
        self.assertEqual((result["minimum"], result["optima"]), (7, 72))

    def test_lower_bound_certificate(self):
        # Three IDs, two amounts, terminal refunded histories only.
        # Bit i is 1 iff probe i would replay. All others conflict.
        histories = [sum(1 << (4 * i + role) for i, role in enumerate(assignment))
                     for p in (0, 1) for assignment in permutations((p, 2, 3))]
        self.assertEqual(len(set(histories)), 12)
        masks = (sum(1 << i for i in probes) for probes in combinations(range(12), 6))
        best = max(len({h & mask for h in histories}) for mask in masks)
        self.assertEqual(best, 11)

    def test_constructive_upper_bound(self):
        for n, q in product(range(3, 8), range(2, 6)):
            ids = range(n)
            probes = [(i, a) for i in ids for a in range(q + 1)
                      if i != n - 1 or a < q - 1]
            self.assertEqual(len(probes), n * (q + 1) - 2)
            for roles in [(q + 3,), (0,), (0, q), (0, q + 2), (0, q, q + 1)]:
                signatures = set()
                for used in permutations(ids, len(roles)):
                    for amount in range(q if 0 in roles else 1):
                        commits = dict(zip(used, roles))
                        if 0 in roles:
                            commits[used[0]] = amount
                        # Every unused ID produces an outcome outside {replay, conflict}.
                        signature = tuple(None if i not in commits else commits[i] == r
                                          for i, r in probes)
                        self.assertNotIn(signature, signatures)
                        signatures.add(signature)


if __name__ == "__main__":
    unittest.main()
