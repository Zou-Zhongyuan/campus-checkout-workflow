# What a payment SDK can learn from a missing reply

A client can receive three consecutive HTTP 503 responses for one logical order while a receiver applies the order **zero, one or three times**. We observed these three cases with each of two released payment clients on an isolated HTTP server. The receiver implements the three application schedules. The SDKs decide which requests to retry and how to serialize them.

[Episode table](summary.csv) · [Delivery and call traces](results.json) · [Client and receiver code](study.py) · [Independent archive checks](audit.py) · [Tests](test_study.py)

The measurements concern synchronous Python SDK calls over real loopback TCP connections. All credentials, sources, replies and order effects are fixtures. Both remote providers were excluded. The effects count applications of a local in-memory operation. They convey no information about actual charges, settlement, provider promises or incident prevalence.

## Design

One episode starts with one business intent for 1,250 US cents, a new SDK client and an empty ledger. A call invokes a published SDK creation method. A delivery is a complete POST read by the receiver. The receiver checks the path, dummy authorization, amount, currency, optional source and key on each arrival. The native HTTP transports, parsers, exception handling, retry decisions, backoff and key generation run without mocks. No timing observations are used.

| Block | Episodes | Calls | Received POSTs | Question |
| --- | ---: | ---: | ---: | --- |
| `automatic` | 48 | 48 | 77 | Two SDKs × two retry settings × twelve schedules, caller supplies one stable key, receiver remembers it |
| `receiver` | 8 | 8 | 17 | Same post-handling failures with two retries allowed and a receiver that ignores the key |
| `resubmit` | 14 | 28 | 28 | With automatic retries disabled, what happens if the application calls the SDK again after a lost or unsuccessful reply? |
| `automatic_key` | 2 | 2 | 4 | Does a Stripe-generated key survive an internal retry? |
| **Total** | **72** | **86** | **126** | **40 additional HTTP deliveries inside 29 SDK calls** |

The main block crosses the SDK's default retry setting and an explicit limit of two retries. We vary a normal 200, first-response 400, 409 or 429, and a factorial set of eight interruptions. The latter vary HTTP 503 versus a socket closed without any HTTP response, before versus after handling, and the first delivery versus every delivery. A later unimpeded delivery receives 200 after handling. A 400, 409 or 429 precedes handling. We supply neither retry hints nor a Retry-After header. Some default and configured settings yield the same trace. These episodes are controlled comparisons and cannot be counted as independent samples of real deployments.

The receiver assigns a consecutive integer to each new effect. Under `remember`, a repeated key returns its first effect number. Under `ignore`, each handling creates a new effect even if a key was delivered. The latter represents loss of receiver-side deduplication. Neither client needed a forged keyless request. All POSTs contained a key. An interruption after handling masks the result, including a cached result on a retry. Every disconnection follows complete receipt of the POST body. We do not inject partial writes, DNS failures, TLS faults, connection refusal or timeouts.

## Observations

Each cell below gives delivered POSTs and the last response observed by the SDK. “Closed” denotes an exception after a socket close. The one-shot rows use a receiver that remembers the supplied key.

| First response or event | Stripe default | Stripe 2 retries | Square default | Square 2 retries |
| --- | --- | --- | --- | --- |
| Success | 1 / 200 | 1 / 200 | 1 / 200 | 1 / 200 |
| 400 | 1 / 400 | 1 / 400 | 1 / 400 | 1 / 400 |
| 409 | 1 / 409 | 2 / 200 | 2 / 200 | 2 / 200 |
| 429 | 1 / 429 | 1 / 429 | 2 / 200 | 2 / 200 |
| 503 before or after handling | 1 / 503 | 2 / 200 | 2 / 200 | 2 / 200 |
| Close before or after handling | 1 / closed | 2 / 200 | 1 / closed | 1 / closed |

Three paired comparisons separate client behavior from the receiver contract.

1. **Uncertain outcomes.** With two retries enabled, each SDK delivered three POSTs on a persistent 503. The key and payload were stable. A failure before handling on every delivery produced zero effects. Handling followed by 503 on every delivery produced one effect with a remembering receiver and three with an ignoring receiver. Within each SDK the final exception class and HTTP status agreed across all three histories. Even knowing the key does not establish whether the receiver used it.
2. **Automatic versus caller retries.** Omitting the caller key in Stripe led to a generated key that stayed equal across the two POSTs of one call. Two separate calls for the same intent generated different keys. Both results held after a first 503 and after a first disconnect following handling. Square's create method requires a caller-supplied key, so we omitted the generated-key treatment there.
3. **Application resubmission.** With automatic retries off, the caller made a second SDK call after the first post-handling interruption. Across both clients and both interruption types, all four stable-key and remembering-receiver episodes returned the original receipt. Each of the four caller-changed keys, four ignoring receivers and two separately generated keys produced two effects. This compares deliberate caller and receiver interventions. It does not estimate the frequency of an application changing its key.

A shared creation method name does not imply identical business operations. Stripe creates a PaymentIntent here without confirmation. Square receives a CreatePayment body with a dummy source. The common outcome is a fixture operation indexed by a key. Endpoint-specific lifecycle, provider error bodies, capture and downstream persistence are outside the comparison. The evidence bears on the observability of a repeated intent across a retry boundary. It does not test the checkout model's seven-probe theorem on a provider.

## Provenance and trace format

We selected two independently distributed payment SDKs with synchronous creation APIs, documented key input or generation, configurable endpoints and native retry controls. This is a purposive sample. We excluded hosted sandboxes, provider credentials, remote telemetry, card data, hand-written HTTP clients and async variants. The [lock file](requirements.txt) pins the two wheels and their dependencies by SHA-256. The following source files were compared byte-for-byte with the corresponding installed release files.

| Released package | Creation API and key location | Relevant implementation |
| --- | --- | --- |
| [stripe 17.2.0](https://pypi.org/project/stripe/17.2.0/) | [StripeClient.v1.payment_intents.create](https://github.com/stripe/stripe-python/blob/ea1bcfd8461def65b22dd02f5d4144e03048d650/stripe/_payment_intent_service.py), POST /v1/payment_intents, [Idempotency-Key header](https://github.com/stripe/stripe-python/blob/ea1bcfd8461def65b22dd02f5d4144e03048d650/stripe/_api_requestor.py#L715-L721) | [Retry policy and Requests transport](https://github.com/stripe/stripe-python/blob/ea1bcfd8461def65b22dd02f5d4144e03048d650/stripe/_http_client.py#L120-L165) |
| [squareup 47.0.0.20261216](https://pypi.org/project/squareup/47.0.0.20261216/) | [Square.payments.create](https://github.com/square/square-python-sdk/blob/c840be68c2f8cb405a81a4cce3b6d3fe7e30f071/src/square/payments/raw_client.py#L440-L452), POST /v2/payments, idempotency_key in JSON | [Retry policy and HTTPX transport](https://github.com/square/square-python-sdk/blob/c840be68c2f8cb405a81a4cce3b6d3fe7e30f071/src/square/core/http_client.py#L338-L352) |

The [design generator](design.py) stores six fields per episode in order of block, SDK, retry budget, interruption schedule, caller policy and receiver policy. Each element of `posts` gives the 1-based SDK call, normalized key, SHA-256 of the exact body bytes, injected response, effect number or null if handling was skipped, and cumulative count of effects. Keys are replaced inside each episode by K1, K2 in first-seen order. Equality is preserved. Raw key values, authentication headers, port, wall clocks and backoff durations are omitted. A changed Square key also changes the body digest. Each element of `calls` records the terminal status or disconnect and the receipt ID or actual exception class. The CSV joins successive keys or outcomes with spaces.

## Reproduce

The offline checks use Python 3.10+ and its standard library. Run all commands from the repository root.

```sh
python3 -m payments.audit
python3 -m unittest payments.test_study -v
```

The checks recompute expected payload digests, check observed retry counts against frozen release-specific expectations, reconstruct the ledger independently, and compare the CSV to the trace archive. The test suite also changes seven pieces of evidence in separate copies, including a silently changed key and a lost delivery. Each corruption must be rejected.

For live loopback execution, use a regular CPython 3.14 build on macOS or glibc Linux, arm64 or x86-64. The original run used CPython 3.14.3 on macOS arm64. Downloading dependencies requires access to a package index. Execution needs only IPv4 loopback and takes roughly a minute with the clients' normal backoff.

```sh
python3.14 -m venv ../checkout-payment-env
../checkout-payment-env/bin/python -m pip install --only-binary=:all: --require-hashes -r payments/requirements.txt
../checkout-payment-env/bin/python -m payments.study --check
```

The measurement command uses a dedicated process. It binds 127.0.0.1 on an ephemeral port, ignores proxy settings, removes environment settings for both providers and installs a Python socket audit hook rejecting other client destinations. There are no command-line endpoint or credential options. Run without `--check` to regenerate the JSON and CSV after the independent checks pass. The checked-in archive contains one measurement per design point. Re-running the full experiment verifies byte equality after normalization.
