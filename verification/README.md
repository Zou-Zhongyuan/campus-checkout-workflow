# Does one extra callback expose every seeded fault?

**Six of eight defects** were visible after a valid commit history followed by any one operation. Two required an earlier non-commit in the trace. A cache can block a valid retry after a premature rejection. A restart can lose information needed to settle a pending refund.

Run from the repository root with Python 3.10+ and the standard library.

```sh
python3 -m unittest test_verification -v
python3 -m verification --check
python3 -m verification --check --unmerged
```

The first check compares the reproduced [report](../results/verification.json) byte for byte. The second repeats the mutant study without grouping passing prefixes. Omit the flags to print JSON. Use `--write` to update the report after reviewing an intentional change.

## Contract and observations

[The reference model](spec.py) accepts exactly the prefixes of three commit paths.

- Cancel
- Pay → Accept
- Pay → Reject → Refund

A successful event reserves its ID. An exact duplicate returns the current snapshot. A different type or payload under that ID raises a conflict. For an unused ID, an illegal extension leaves the ID available. Recovery preserves the commit sequence.

Each trace starts with an empty in-memory order. For each of A, B and C, the alphabet includes payments of 1,250 and 1,251 cents and four operations with empty payloads (reject, accept, refund and cancel). A nineteenth operation, `RESTORE`, exports the journal and replaces the order with the result of `from_journal`. The bound of four admits a full rejection/refund path plus one extra operation.

[The runner](study.py) executes each nonempty word of lengths 1–4 against the real `Order` from scratch. It compares the last step of every word. Every nonempty prefix is itself a test. A mismatch stops report generation. The independent unit count uses only lifecycle positions and the number of reserved IDs.

A trace row gives the expected and observed outcome, order ID, state pair, version and last event ID. For successful callbacks the observed snapshot is the returned receipt. For exceptions and restores it is the current snapshot. A successful call with unchanged version counts as a replay. The runner also checks public properties, the current snapshot, all projected history entries, the consumed-event mapping and the decoded journal. It excludes note text, exception messages and JSON formatting.

| Last outcome | Words |
|---|---:|
| Commit | 22,551 |
| Replay | 7,221 |
| Conflict | 36,105 |
| Invalid | 64,443 |
| Restore | 7,240 |
| **Total** | **137,560** |

The real implementation matched every word. Of the commits, 864 followed an identical earlier attempt. Of the conflicts, 4,086 changed only the payload. The other 32,019 changed the type, possibly along with the payload.

## Controlled faults and matched trace budgets

[Eight separate adapters](faults.py) each modify one behavior. The table compares which adapters are detected by nested suites. Each detection requires at least one differing observation on any step.

| Suite | Distinct traces | Detected | Expected under uniform sampling |
|---|---:|---:|---:|
| Every nonempty legal commit history | 45 | 1 / 8 | 4.900755 |
| Any of 46 histories including empty, then any operation | 874 | 6 / 8 | 7.065319 |
| All words through depth four | 137,560 | 8 / 8 | 8 |

The budget counts traces. The number of executed operations can differ. Uniform sampling assigns more mass to longer words because 130,321 words have length four. For a sample of *b* distinct words without replacement from *N* words, *K* of which expose a given fault, its exact detection probability is

```text
1 − choose(N − K, b) / choose(N, b).
```

Summing these probabilities gives the expected number detected even when faults share witnesses. Computation uses integer combinations and rational arithmetic, rounded to six decimals for display. A displayed 1.0 can reflect rounding.

The lost-refund adapter illustrates the difference. Within the bound it requires **pay → reject → restore → refund**, three distinct IDs and either payment payload. Just 3! × 2 = 12 words expose it. A uniform sample of 874 words has a 7.3637% chance of including at least one.

## Counting and interpretation

For each adapter the search visits passing prefixes in breadth-first order. A witness in `mutants[].trace` has minimum length, with ties broken by alphabet order. The final row lists the differing fields. Earlier rows agree.

Only the fault study groups passing prefixes by complete committed history and any additional adapter memory (failed attempts or a missing refund record). Equal keys have identical continuations for the supplied adapters. Extend the memory key when introducing a stateful adapter and cross-check with `--unmerged`. Once any prefix differs, every extension is a detection. If *F(d)* counts first differences at length *d*, stored in `first_mismatches_by_depth` starting at length one, the count of detecting words satisfies *D(0) = 0* and *D(d) = 19 D(d − 1) + F(d)*. The report sums *D(d)* over the four lengths.

These are finite counts for selected synthetic faults, a single deterministic order, three IDs and a fixed alphabet. They cannot establish real fault prevalence, arbitrary-length safety, concurrent behavior or recovery from damaged storage. Both the implementation and the reference can share a mistaken interpretation of the contract.
