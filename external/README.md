# Do seven fixed callbacks transfer across idempotency libraries?

**A controlled, cross-implementation replication.** Four independently maintained packages ran in process against the same checkout histories. The three JavaScript systems and the explicitly validated Powertools configuration reproduced the seven-probe result. With the same Powertools release, changing the identity rule to the entire event required eleven probes. Using the key alone left 105 of 216 history pairs indistinguishable by handling class and result code.

[828-row side-by-side table](observations.csv) · [Raw matrices and controls](results.json) · [Original theorem](../OBSERVABILITY.md) · [Harness](study.py) · [Independent checks](test_study.py)

## Study design

**Unit and estimand.** An experimental unit is one legal history followed by one probe on a fresh instance of a library. We ask how many *fixed*, nonadaptive probes suffice to distinguish every pair of histories with the same order and payment labels under a specified observation. Each probe starts from its own copy. Each profile covers all 46 histories × 18 probes = 828 terminal observations, with 2,502 library calls including setup. Six profiles give 4,968 terminal observations from 15,012 calls, excluding the separate controls. These are exhaustive design points in a finite domain. They are neither independent production observations nor a basis for population confidence intervals.

**Selection.** This is a purposive sample. We sought independently maintained implementations with a published package, a callable in-process interface, a controllable per-request key and local storage or a documented storage extension point. We included a Python decorator, a framework-independent Node API, and two distinct Express middleware projects. The three configurations of the decorator probe sensitivity within a project. We excluded additional bindings to the same engine as separate systems, remote-only providers, real payment processing and stores requiring network credentials. We did not sample deployments, traffic or customer records.

**Experimental subjects.** Each target is the installed release; links below locate the relevant implementation. [npm lockfile](package-lock.json) entries pin package tarballs by SHA-512 integrity and [Python wheel hashes](requirements.txt) pin every installed wheel by SHA-256. Release artifacts are authoritative for execution. Repository links locate source for inspection and do not certify a reproducible package build.

| Profile | Project and implementation | Configuration used |
| --- | --- | --- |
| `node_core` | [@node-idempotency/core 1.1.0](https://github.com/mahendraHegde/node-idempotency/blob/ae06ead8a10a904b35c877e37ab1696be1a11581/packages/core/src/idempotency.ts) | `onRequest` and `onResponse` with [memory adapter 1.0.5](https://github.com/mahendraHegde/node-idempotency/blob/622b33f3edb63ee2e864187bf564539c8dedea9d/packages/storage-adapter-memory/src/adapter-memory.ts), default options |
| `montreal` | Ville de Montréal [express-idempotency 2.1.0](https://github.com/VilledeMontreal/express-idempotency/blob/d7ee89409d0e02d69df37e2c4d5d1477b16859d8/src/services/idempotencyService.ts) | Fresh `IdempotencyService` with default memory, intent and response policies. Honor `isHit` before dispatch |
| `express_v3` | [express-idempotency-middleware 3.0.0](https://github.com/YevhenMykhailenko/idempotency-express/blob/0c7a4305f321c43af358cc86bcd2fc996b24886f/src/middleware.ts) | Published `MemoryStore`, namespace `campus` and scope `single-order`. Other settings left at defaults |
| `aws_default` | [AWS Lambda Powertools for Python 3.42.1](https://github.com/aws-powertools/powertools-lambda-python/blob/0f72cf8cc6a9224e54859331652b589377bb07fa/aws_lambda_powertools/utilities/idempotency/base.py) | Default key derivation over the entire event |
| `aws_key` | [Same release, key extraction](https://github.com/aws-powertools/powertools-lambda-python/blob/0f72cf8cc6a9224e54859331652b589377bb07fa/aws_lambda_powertools/utilities/idempotency/persistence/base.py) | `event_key_jmespath="key"`, no payload validation |
| `aws_validated` | [Same release, payload validation](https://docs.aws.amazon.com/powertools/python/latest/utilities/idempotency/#payload-validation) | `event_key_jmespath="key"`, `payload_validation_jmespath="body"` |

**Boundary between library and fixture.** [Python](powertools.py) calls the real `idempotent_function` with a dictionary-backed subclass of `BasePersistenceLayer` and a stub Lambda context reporting 30 seconds left. The subclass implements record operations and conditional replacement on expiration. Powertools handles key derivation, validation, status, serialization and cached replies. No DynamoDB client is created. [JavaScript](node.mjs) invokes the real Node core or middleware. Express 5.3.0 supplies request and response prototypes. The fixture provides a parsed request and captures final bytes in place of a network connection. It waits one event-loop turn for the in-memory response hook. Express routing, wire transport and cloud storage behavior are outside the experiment.

**Request and response.** Each request uses the same POST path. The header key (Python field `key`) is A, B or C. The body has `event` and `payload` with two payment amounts or an empty payload for other event types. A *separate* local [Order](../order_flow.py) generates the response a fresh invocation would produce, applying the event with a previously unused ID so that only the target library decides duplicate identity. The fixture replays each legal prefix, checks that it invoked the handler and returned successive versions, and offers the prepared result to the final handler only if dispatched. A valid domain transition returns 200 and the new version. An invalid one returns 422 and the unchanged version. All grid responses are normal returns. Invoking the handler and committing an order are therefore distinct observations. The application controls these two result codes. The AWS and Node core APIs return values containing them rather than emitting HTTP responses themselves.

## Results

| Profile | Changed body, same ID (465 probes) | Class and result code | Result code only | Result code and version | Execution bit only |
| --- | --- | ---: | ---: | ---: | ---: |
| Node core | 465 conflicts | 216 / 7 | 216 / 7 | 216 / 7 | 111 / 2 |
| Montréal | 465 conflicts | 216 / 7 | 216 / 7 | 216 / 7 | 111 / 2 |
| Express v3 | 465 conflicts | 216 / 7 | 216 / 7 | 216 / 7 | 111 / 2 |
| Powertools, whole event | 465 executions | 216 / 11 | 216 / 11 | 216 / 11 | 216 / 11 |
| Powertools, key alone | 465 cached | 111 / 2 | 111 / 2 | 195 / 2 | 111 / 2 |
| Powertools, validated | 465 conflicts | 216 / 7 | 216 / 7 | 216 / 7 | 111 / 2 |

Each entry is **number of pairs separable out of 216 / minimum probes reaching that ceiling**. For instance, 111 / 2 means that two probes reach 111 pairs and even all eighteen fail on the other 105. There is no complete design in that cell.

- **Class** records invocation, cache hit or conflict together with the result code. **Result code** means an application code or the library's conflict code or exception name. It does not use a replay header. **Version** adds the returned receipt version. The **execution bit** records only whether the domain handler ran.
- Every profile dispatched all 270 probes on unused IDs and served all 93 exact repeats from cache. Of those repeats, 48 reissued an event after a later commit. All 48 returned the *original* version in every profile. Campus returns the *current* version instead. Both contracts can avoid a duplicate execution.
- Within each profile, a probe's bit mask marks pairs that yield distinct observations. For budgets in increasing order, [the solver](study.py) evaluates every subset until the union reaches the union of all probes. This gives exact minima and counts of optimal designs, including ties.

### Why result codes alone sometimes suffice

Fix a lifecycle group and one callback. If that role appears in the group's committed role sequence, a fresh delivery of that role cannot legally extend it. A fresh execution then gives 422 and an exact replay gives 200. Under validation, a changed meaning for a used key has a third, distinct conflict outcome. If the role has never appeared, no exact replay can occur, and the same fresh outcome applies throughout the group apart from conflicts. Consequently the class and result-code projections distinguish exactly the same pairs per probe in the validating and whole-event models. The equivalence depends on the fixture's distinct codes and acyclic domain rules. A service returning one success code for every attempt need not share it.

### Whole-event identity changes the optimum

Assume **n ≥ 3** distinct IDs and **q ≥ 2** payment amounts. The following result concerns an idealized collision-free cache keyed by the entire event, with all prefix responses retained and an independent copy for each probe. A cache hit is membership of that exact callback in the history. A miss runs the domain handler. Within a known lifecycle group, the fresh result for a given callback is fixed. The preceding argument also makes a hit distinguishable by result code alone.

The minimum fixed set has size **nq − 1 + 3(n − 1)** when n = 3, or **nq − 1 + 4(n − 1)** when n ≥ 4.

1. Among paid histories, each of the nq payments can be the sole commit. Testing fewer than nq − 1 leaves two untested choices with identical responses. Cancelled histories similarly require n − 1 cancellation probes.
2. If two IDs lack an acceptance probe, choose a third ID to pay and compare acceptances on the two omitted IDs. No other role distinguishes them. Thus acceptance needs n − 1 probes. The same argument with pending refunds requires n − 1 rejection probes.
3. For n ≥ 4, two IDs omitted from the refund probes can be compared after a common payment and rejection with two other IDs. This requires n − 1 refund probes. For n = 3, refund is determined by the remaining ID once payment and rejection are known.
4. The lower bounds use disjoint roles. To attain them, test all but one possible callback for each required role. The lifecycle labels determine which roles occurred. A role with no hit must have used its one omitted choice.

At n = 3, q = 2 the bound is eleven, with **6 × 3³ = 162** optimal subsets, matching the exhaustive search. The construction is also checked independently at n = 3…7 and q = 2…5. These additional sizes are mathematical checks, not additional library measurements.

### Why key-only observation loses information

A key-only cache with class observation reveals only which IDs are used. Two payment probes with different IDs determine this set at n = 3 because the known lifecycle fixes its cardinality. Payment is invalid on all nonempty histories and a used key replays 200, so the same two probes also work for result codes. One probe fails even among the three cancelled histories. In the paid group, the two amounts collapse within each of three ID choices. In each of the accepted and rejection-pending groups there are three ID sets with four histories per set. All twelve refunded histories share one set. This leaves **3 + 2 × 3 × C(4,2) + C(12,2) = 105** pairs unresolved.

Returning the original version additionally locates a used ID in the commit order. The same two probes suffice because the third position can be inferred. The remaining ambiguity is the payment amount, with **3 + 6 + 6 + 6 = 21** unresolved pairs. The execution bit alone for a fully validating cache has the key-only limitation because both conflicts and replays skip execution.

## Separate diagnostic controls

Each scenario begins with a clean store. It has no weight in the probe-set calculation. The [raw controls](results.json) include each step and the native conflict or in-progress identifier.

| Scenario | Observed behavior |
| --- | --- |
| Reject B before payment, return 422, pay A, retry B | Montréal runs B again at version 2. The other five profiles serve cached 422 at version 0. |
| Return 503 as a response value, then retry | Montréal invokes the handler. The other five profiles serve cached 503. |
| Raise an application exception, then retry | All three Powertools profiles run the retry. This control targets Python exception semantics only. |
| Repeat the same key and body while the first handler is held | All six report an outstanding operation. |
| Change the amount during that hold | Node core and key-only Powertools report an outstanding operation. Montréal, Express v3 and validated Powertools report conflicting intent. Whole-event Powertools invokes the second handler. |
| Reverse the insertion order of the two JSON body fields | Node core reports a fingerprint mismatch. The other five serve the cached result. |
| Replace the in-memory store with an empty one | All six execute again. This is a reset control, not a durable-restart test. |
| Set completed-record TTL to one second and wait 2.1 seconds | Both TTL-capable Node targets and all three Powertools profiles run the retry. Montréal's processing timeout concerns unfinished work, so this completed-record comparison is omitted. |

The overlap control fixes the interleaving at handler entry. JavaScript leaves the first handler pending and Python issues a nested call before returning. There are no racing processes in this control. Node core is explicitly handed each normal result via `onResponse`, including 422 and 503. Powertools wraps a function that returns these values normally. Montréal applies its successful-response policy. Consequently the rows characterize the tested integrations and cannot rank fault tolerance or identify software defects. For actual process exits at SQLite commit boundaries, see the separate [local durability experiment](../durable/).

## Reproduce

From the repository root, the offline structural checks require only Python 3.10+ and the checked-in files.

```sh
python3 -m unittest external.test_study -v
```

The full measurement used Python 3.14.3, Node 24.22.2 and npm 11.19.1 on macOS arm64. The locked Python dependencies require at least Python 3.11. Install into an isolated environment. Network access is needed only to obtain the published dependencies.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --require-hashes --only-binary=:all: -r external/requirements.txt
npm ci --prefix external --ignore-scripts --no-audit --no-fund
.venv/bin/python observability.py --check
.venv/bin/python -m external.study --check
```

The last command executes the targets and compares both artifacts byte for byte. Omit `--check` only to regenerate. The grid excludes journal restore. Column indices in [observations.csv](observations.csv) refer to zero-based states and actions in [histories.json](../results/histories.json). Each profile's flattened matrix in [results.json](results.json) uses index `18 × history + probe`. A normal row contains origin, result code and version. A blocked row contains disposition and a library-specific code. The scenario `held` marks a suspended first call. The experiment uses no production data, network listeners, cloud credentials, external payment calls or distributed-store timing.
