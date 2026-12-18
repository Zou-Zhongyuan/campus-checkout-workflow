# What is identifiable after a retry?

The [72 SDK episodes](../payments/) reveal the number of received HTTP requests. A local ledger supplies the otherwise hidden effect count. The [middleware experiment](../external/) instead tries to identify the committed history of a known order model. The [published payment statistics](#public-payment-statistics) measure business outcomes. They cannot label the individual HTTP attempts.

## When responses cannot certify the effect count

Use the 16 matched episodes per SDK that have a caller-supplied stable key, one SDK call and a budget of two retries. Twelve use a remembering receiver. Four additional post-handling controls ignore the key. Compare episodes **within** each SDK. Count a pair only when the receiver recorded different numbers of effects. Call it unresolved if its observations are identical.

- Terminal records the final HTTP code or disconnect.
- Deliveries adds the ordered received body hashes, key equality labels and response codes or disconnects. We deliberately omit response bodies, times and hidden effects. The fixture's numbered receipts could encode the count.
- With policy also reveals whether the receiver remembers the key. This is privileged information.

| SDK | Different-effect pairs | Unresolved, terminal | Unresolved, deliveries | Unresolved, with policy | Fewest wrong rows across the three views |
| --- | ---: | ---: | ---: | ---: | --- |
| Stripe | 84 | 18 | 10 | 2 | 6, 6, 2 of 16 |
| Square | 69 | 16 | 13 | 5 | 5, 5, 3 of 16 |

**Proof of the finite error bound.** Within an observation cell, every deterministic classifier must issue the same effect-count prediction. At most the multiplicity of the most frequent effect count can be correct. Choosing that mode independently in each cell attains the bound. Subtracting these maxima from the design size gives the final column. This is an in-sample lower bound under uniform weight per schedule. It is not an estimate of a future error rate.

**Counterexample.** Under both SDKs a persistent 503 before handling, a persistent 503 after remembered handling and the same post-handling error without deduplication each produce three equal-key, equal-body deliveries and three 503s. The effect counts are 0, 1 and 3. Even with the policy known, the first two cannot be separated by this transcript. The local receiver creates these schedules. This result demonstrates ambiguity under the stated observations without attributing any behavior to a remote payment service.

Some schedules produce indistinguishable duplicates. Retain one row per (deliveries, policy, effect count) cell. Stripe then has 14 rows, 68 different-effect pairs and 14, 8 and 2 unresolved in the respective views. Square has 12 rows, 42 pairs and 9, 6 and 2 unresolved. The two-policy counterexample survives. [Code](ambiguity.py) · [All counts](ambiguity.json)

## Shared, label-specific and adaptive plans

Using the handling class plus code projection of each library matrix, we first quotient each visible group by equality of all 18 observations. Enumerating subsets gives the minimum fixed set within a group. Adaptive plans also see the previous outcomes and use a new replica for each probe. For each candidate set S of remaining signatures, set D(S) to zero for at most one signature. Otherwise minimize one plus the largest D of any nonempty response branch over probes that split S. All children are proper subsets, so the recurrence is exact by induction. This is a change of information budget. No adaptive HTTP calls were placed.

| Group | With validation, fixed / adaptive | Whole event, fixed / adaptive |
| --- | ---: | ---: |
| Empty | 0 / 0 | 0 / 0 |
| Cancelled | 2 / 2 | 2 / 2 |
| Paid | 3 / 3 | 5 / 5 |
| Accepted | 5 / 3 | 7 / 5 |
| Rejection pending | 5 / 3 | 7 / 5 |
| Refunded | 7 / 4 | 7 / 4 |

The worst-case budgets for shared fixed, label-specific fixed and adaptive plans are 7, 7 and 4 with validation, and 11, 7 and 5 with whole-event identity. Key-only caching still cannot distinguish all histories. A tree identifies only the observable class. Full signature equality cannot be broken by branching on those same observations.

[Planner](plans.py) · [Witness trees](plans.json) · [Independent depth and subset checks](test_retry.py)

## Public payment statistics

Two purposively selected sources expose different aggregate denominators. We extracted numerical cells from the original PDFs. Neither report supplies a per-payment sequence of HTTP deliveries or settlement labels for the laboratory episodes. They are descriptive external evidence about retry measurement.

- GoCardless, [Payment Success Index 2020](https://assets.ctfassets.net/40w0m41bmydz/7mfnLyge2EzjiJ3SBeNQse/6033929366703fd54d7fb8cb9ab9d8f5/payment-success-index-2020.pdf#page=20), PDF pages 4 and 20. More than 52 million payments across two quarters describe the entire report. Group-specific sizes are unavailable. Use only the first pair of retry columns because both pairs have the same printed quarter label. In that first pair, businesses with zero versus at most one retry have global payment failure rates of 3.54% and 2.36%. The enterprise rows go in the opposite direction, 1.45% versus 2.37%. A payment eventually collected counts as a success. Differences of −1.18 and +0.92 percentage points are descriptive. The merchant groups were not randomly assigned and the segment rows overlap across classifications.
- US Consumer Financial Protection Bureau, [Online Payday Loan Payments](https://files.consumerfinance.gov/f/201604_cfpb_online-payday-loan-payments.pdf#page=14), April 2016, printed pages 5–9 and Tables 1–2. The report identifies 19,685 accounts with requests from the selected lenders. It weights the underlying checking-account samples. Success by observed request rank is 94%, 30%, 27%, 17% and 15%. A subsequent request after a failure is recorded for 75%, 66%, 50% and 29% at ranks one through four. Rates are conditional on reaching that rank. The definition links by lender and account with same-day rules. Scheduled payments may be included. Unknown follow-up near observation end is omitted. Do not force the rows to sum to 100 or infer sample counts from rounded percentages.

The [extraction](reports.py) checks source SHA-256 values and record layouts. [Numerical outputs](reports.json) preserve separate units. Do not use these summaries or the [retail and procurement audit](../evidence/) as a transport retry dataset. No production payment log was accessed or distributed.

## Reproduce from the repository root

The first four commands work offline. The separate PDF extraction uses the pinned package, curl and the original PDF downloads. Subsequent extraction runs can omit the download flag.

```sh
python3 -m payments.audit
python3 -m retry.ambiguity --check
python3 -m retry.plans --check
python3 -m unittest retry.test_retry -v
python3.14 -m venv ../report-env
../report-env/bin/python -m pip install --require-hashes -r retry/requirements.txt
../report-env/bin/python -m retry.reports ../report-cache --download --check
```

Full SDK execution has its own [environment and replication commands](../payments/README.md). The tests exercise local fixtures only. They cannot establish what a processor did after a real connection failure.
