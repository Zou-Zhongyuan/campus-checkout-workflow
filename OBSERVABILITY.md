# Minimum callback sets for distinguishing checkout histories

## Problem

Two orders can show the same pair of lifecycle labels and still disagree on a retry. How much evidence is needed to tell their committed histories apart?

Fix a known set of **n ≥ 3** event IDs and **q ≥ 2** possible payment amounts. The commit language consists of prefixes of cancel, pay–accept, and pay–reject–refund. A history contains distinct IDs. Only a payment has variable payload. We observe the current order and payment labels for free. We exclude the journal, notes, last ID and any internal fields.

A probe submits one callback to a **fresh copy** of the unknown history. Its observable outcome is one of commit, invalid, replay or conflict. For any used ID the exact callback replays and every other callback conflicts. For an unused ID it either commits or is invalid. A probe set is fixed in advance, shared by all histories and all lifecycle labels. The probes do not run in sequence on one copy. This is a diagnostic experiment on clones of a simulator, never a recommendation to send speculative callbacks to live payments.

## Result

**The minimum number of distinct probes is n(q + 1) − 2.** This statement concerns the specified language and observation function. In particular, hiding the difference between conflict and invalid would change the problem.

### Upper bound by construction

For all IDs except the last, test every payment amount and the reject callback. For the last ID, test any q − 1 payment amounts. This costs (n − 1)(q + 1) + q − 1 probes.

1. Each ID has at least one probe. Replay or conflict identifies a used ID, so the set of used IDs is known.
2. The lifecycle pair determines the sequence of roles. If payment occurred, all amounts were tested for the first n − 1 IDs. Either a payment replay identifies its ID and amount, or the payment ID is the last ID. In the latter case the q − 1 probes identify the amount, by elimination if necessary.
3. Cancellation has one used ID. Acceptance or pending refund has one remaining ID after payment. For a completed refund there are two remaining IDs. At least one has a reject probe, so its outcome assigns reject and refund unambiguously.

### Lower bound by restriction and finite certificate

First consider three IDs, two amounts, and **only** the twelve completed refund histories. Every ID has been used. Accept and cancel probes always conflict. The useful probes are the twelve combinations of ID and role in {pay₀, pay₁, reject, refund}. A history is a binary vector with one replay per ID. Restricting that vector to the tested coordinates gives exactly the response.

Exhausting all C(12, 6) = 924 six-coordinate subsets gives at most **11 distinct vectors for 12 histories**. A smaller set can always be extended to size six. Here is the complete certificate, independent of the simulator.

```python
from itertools import combinations, permutations
H = [set(enumerate(roles)) for a in (0, 1) for roles in permutations((a, 2, 3))]
P = [(i, role) for i in range(3) for role in range(4)]
assert max(len({frozenset(h.intersection(s)) for h in H})
           for s in combinations(P, 6)) == 11
```

For q amounts, every ID needs at least q − 1 payment probes. Otherwise two untested amounts on that ID are indistinguishable with all other commits fixed. Choose **any three** IDs and restrict to histories using exactly those three. Probes on other IDs have constant outcomes. For each chosen ID, remove q − 2 of its tested payment amounts and restrict its payment role to the two amounts left. The removed probes now always conflict, so at least seven probes must remain on the triple by the certificate. The two retained amounts may differ by ID, which just relabels the coordinates.

Consequently any triple must carry at least 3(q − 2) + 7 = 3q + 1 probes. Sort the probe counts by ID. The three smallest sum to at least 3q + 1, so the third and all later counts are at least q + 1. Summing gives 3q + 1 + (n − 3)(q + 1) = n(q + 1) − 2, matching the construction.

## Replication at n = 3, q = 2

[`observability.py`](observability.py) explores the public API breadth-first, using the canonical committed journal as the key. It rebuilds a separate copy per action. There are 1 empty, 3 cancelled, 6 paid, 12 accepted, 12 rejected pending refund and 12 refunded histories. Within those six groups there are 216 unordered pairs. For each of 18 callbacks, a bit mask records the pairs on which the outcomes differ. Exhaustive subset unions give the following maxima.

| Callback budget | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Pairs separated | 0 | 122 | 172 | 192 | 204 | 211 | 214 | 216 |

There are 72 optimal seven-probe designs. One probes both payment amounts and rejection on IDs A and B, plus payment of 1250 on C. [Raw graph and witness](results/histories.json) · [Independent checks](test_observability.py)

```sh
python3 observability.py --check
python3 -m unittest -v test_observability
```

The independent checks also compare every graph edge against the reference language and test the construction for n = 3…7 and q = 2…5. The proof uses the explicit outcome model. An implementation with hidden state after invalid attempts may violate the journal projection, which is why the separate [bounded trace study](verification/) retains unsuccessful steps.
