# Campus Checkout

**Can two orders with identical lifecycle labels respond differently to the same callback?** Yes. One can replay a previously committed rejection while the other reports a reused ID. This small, executable case study measures exactly how much information the labels hide.

[交互实验 · Try the probes](https://zou-zhongyuan.github.io/labs/checkout/)　·　[Minimum-set proof](OBSERVABILITY.md)　·　[Trace study](verification/)　·　[SQLite experiments](durable/)　·　[Data](results/)

[![Payment, rejection and restoration agree at version two. A seeded fault blocks the final refund.](results/refund.svg)](https://zou-zhongyuan.github.io/labs/checkout/#fault-title)

*Figure 1.* The shortest trace exposing the injected [lost-refund fault](verification/faults.py). Only 12 of 137,560 sequences in this experiment expose it. The unmodified implementation follows the upper branch.

## Three 503 responses, three possible outcomes

Two released payment clients issued **126 HTTP POSTs in 72 controlled episodes**. A persistent 503 may hide zero, one or three effects in the local ledger even with an identical request key and body. The measurement uses real clients and a loopback server with dummy data. Neither provider received a request. Separate payment-level statistics from GoCardless and the CFPB cannot resolve those individual deliveries.

[SDK traces and controls](payments/) · [Effect-count ambiguity and public payment data](retry/) · [Interactive comparison](https://zou-zhongyuan.github.io/labs/checkout/#retries)

## Do seven probes transfer across implementations?

We executed **four published libraries under six configurations** on fresh copies of the same 46 histories. A callback can reveal a cached response, a conflict or an invocation. The table counts a pair if any probe distinguishes its two histories using that handling class and the result code.

| Identity rule | Tested integrations | Pairs separated with all 18 probes | Fewest probes for all 216 |
| --- | --- | ---: | ---: |
| Key plus body validation | Node core, Montréal, Express v3, validated Powertools | 216 | 7 |
| Whole event | Default Powertools | 216 | 11 |
| Key alone | Key-only Powertools | 111 | Impossible |

These are **4,968 terminal observations** in a controlled in-process harness. Only the first row recovers the original optimum. A second proof derives the whole-event bound. For each of 48 replays after a later commit, every library returned the original version. The local model returns the current version.

[Cross-system study and proof](external/) · [Matched observations](external/observations.csv) · [Exact, greedy and uniform budgets](evidence/) · [Related work and scope](RELATED_WORK.md)

A separate [event-key audit](evidence/#field-audit-of-candidate-event-keys) scans 1,595,923 procurement events and two retail sheets. Within purchase items, grouping by activity, value and time leaves 132,906 rows beyond the first in their group. The supplied event ID leaves zero. Repetitions have no transport-level retry labels. The audit measures information loss under grouping and cannot establish duplicate charges.

## Three questions about the reference implementation

| Question | Method | Result in this study |
| --- | --- | --- |
| How many callback probes distinguish the histories? | Exhaustive search over subsets of 18 callbacks, each applied to a fresh copy | Seven probes distinguish all 216 same-label pairs. Six distinguish at most 214. |
| Which faults escape an extra callback? | Compare an independent specification with the implementation and eight separate fault adapters | A legal prefix plus any one operation exposes 6/8 faults. All words of length 1–4 expose 8/8. |
| Can a serial order explain both replies and the journal? | Race two SQLite writers and force a stale read in a split-write control | Atomic transactions match in 32/32 runs, split writes in 8/32. All ten process-exit retries match one delivery. |

The first result generalizes within the stated model. For **n ≥ 3 IDs and q ≥ 2 payment amounts**, the smallest fixed set contains **n(q + 1) − 2** probes. [The proof](OBSERVABILITY.md) combines a construction with a finite lower-bound certificate. The other two rows describe executed experiments. [Using the visible group and earlier responses](retry/#shared-label-specific-and-adaptive-plans) reduces the worst-case number of probes from seven to four under validation and from eleven to five for whole-event identity, with a fresh replica for every probe.

## Reproduce

The core checks below require Python 3.10+ with the standard library and SQLite 3.24+. The [library replication](external/#reproduce) adds pinned Node and Python dependencies. The [record audit](evidence/#field-audit-of-candidate-event-keys) requires two public archives. No payment account or network calls are involved.

```sh
python3 order_flow.py
python3 -m unittest discover -v
python3 observability.py --check
python3 -m evidence.probes --check
python3 -m payments.audit
python3 -m retry.ambiguity --check
python3 -m retry.plans --check
python3 -m verification --check
python3 -m durable.experiment --check
```

For a slower independent count of the seeded faults, run `python3 -m verification --unmerged --check`. The commands check the committed [history graph](results/histories.json), [trace report](results/verification.json) and [transaction results](results/durable.json). CI repeats these checks on Python 3.10 and 3.14.

## A counterexample with two orders

Both orders end up rejected and refunded. In the first order B rejected the order. In the second, B confirmed the refund.

```python
from order_flow import EventConflictError, Order

left, right = Order("left"), Order("right")
for order, rejection, refund in [(left, "B", "C"), (right, "C", "B")]:
    order.record_payment_success("A", 1250)
    order.vendor_reject(rejection)
    order.record_refund_success(refund)
assert left.vendor_reject("B").version == 3
try:
    right.vendor_reject("B")
except EventConflictError:
    print("B already confirmed the refund")
```

A callback reserves its ID within the order on successful commit. Reuse with the same type and payload returns the current snapshot. Reuse with changed content raises `EventConflictError`. An invalid transition preserves state and leaves a new ID available to retry. The caller must actually retry it.

## 中文导读

这是从校园外卖 UML 课程设计中抽出的 Python 结账模拟器。顾客付款后，商家仍可拒单。此时订单已经结束，资金还在等待退款。把这两条状态分开记录，能表示下面六种组合。

| 事件 | 订单 | 付款 |
| --- | --- | --- |
| 创建订单 | PENDING_PAYMENT | UNPAID |
| 付款前取消 | CANCELLED | CANCELLED |
| 付款成功 | AWAITING_VENDOR | PAID |
| 商家接单 | ACCEPTED | PAID |
| 商家拒单 | REJECTED | REFUND_PENDING |
| 确认退款 | REJECTED | REFUNDED |

[打开实验](https://zou-zhongyuan.github.io/labs/checkout/) 后，先给 B 加上“拒单”回调，观察最后两对历史如何被区分。再切换故障类型，查看规约与故障实现第一次在哪一步给出了不同结果。

**复现实验的一个反直觉结果**是，遍历 874 条“合法历史加一步”序列只能检出 6 类故障。按相同条数从完整序列集合中均匀无放回抽取，期望能检出 7.07 类。两种方法的操作总数不同。完整结果和概率计算见[验证方法](verification/)。

### 保存、恢复和并发

```python
from order_flow import Order

order = Order("campus-42")
order.record_payment_success("pay", 1250)
order.vendor_reject("reject", "已售罄")
restored = Order.from_journal(order.export_journal())
restored.record_refund_success("refund")
assert restored.record_payment_success("pay", 1250).version == 3
```

`Order` 由调用方按序使用。版本 1 的 JSON 日志只包含提交成功的事件及原始载荷。恢复时逐条校验转换，无法鉴别日志来源或发现所有删改。需要本地持久化与并发控制时，可使用 [SQLiteStore](durable/)。对已提交 ID，重放或冲突检查优先于版本前置条件。

## Scope and provenance

The 137,560 nonempty sequences use three IDs, two payment amounts, four other event types and one restore operation. The implementation matched the specified observations through depth four. Shared specification mistakes remain possible. Synthetic fault detection does not estimate field failure rates. The local SQLite tests cover two callers and exits immediately before or after commit. Production payment effects, power loss, distributed recovery and arbitrary-length safety are outside these results.

The original campus UML example used Antigravity assistance. The research extensions, tests and documentation used Codex assistance. The repo contains a computational case study with executable checks.

**Background.** The separation between model, test generation and execution follows the vocabulary of [Utting, Pretschner and Legeard](https://doi.org/10.1002/stvr.456). For request identity and changed intent, see [Making retries safe with idempotent APIs](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/). The storage experiment uses [SQLite transaction semantics](https://sqlite.org/lang_transaction.html).
