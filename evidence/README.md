# What changes when the observer sees less?

The [implementation comparison](../external/) varies real keying policies. This directory isolates two complementary questions. How many probes are needed under a weaker response alphabet? How often do proposed substitutes for explicit event identity repeat in historical data?

## Probe budget

```sh
python3 -m evidence.probes --check
```

[Script](probes.py) · [All budgets](probes.json) · [Full-information proof](../OBSERVABILITY.md) · [Prior work](../RELATED_WORK.md)

The same 46 committed histories and 216 pairs are used in every column. For each of four projections the script enumerates all 262,144 subsets of 18 callbacks. A pair counts once if any callback has different projected responses on its two independently reconstructed histories. The uniform mean weights each subset of the given size equally. Greedy adds the callback with the largest marginal gain. We keep all distinct unions that can result from ties. An already selected callback adds no gain, so forgetting selection order cannot affect this comparison.

| Information retained | Best at 7 | Uniform mean at 7 | Minimum for 216 |
| --- | ---: | ---: | ---: |
| Commit / replay / conflict / invalid | 216 | 201.881 | 7 |
| Commit / replay / any error | 207 | 188.110 | 11 |
| Exact replay vs everything else | 207 | 177.077 | 11 |
| Success vs error | 207 | 188.110 | 11 |

At budget three in the first row, every greedy tie path attains 190, against an exact maximum of 192. At seven every greedy path reaches the exact optimum. These are combinatorial populations, so no sampling interval is appropriate. The two binary observers partition probe responses differently. The agreement of their minima does not imply identical observations.

## Field audit of candidate event keys

The public archives are external to the repository. Run the following from the repository root, in a shell with curl. Python 3.10+ needs only its standard library. Use a local machine with room for the two archives and the in-memory grouping. This separate audit may take a minute.

```sh
mkdir -p ../checkout-inputs
curl -fL --retry 3 https://icpmconference.org/wp-content/uploads/BPIChallenge2019CSV.zip -o ../checkout-inputs/purchases.zip
curl -fL --retry 3 https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip -o ../checkout-inputs/retail.zip
python3 -m evidence.records ../checkout-inputs --check
```

[Reader with pinned SHA-256 digests](records.py) · [Aggregates](records.json). Omit `--check` to regenerate a report. The primary analysis is an exact scan of the published files, with no randomization, timestamp filtering, or case exclusion.

**Provenance.** B. van Dongen, [BPI Challenge 2019](https://doi.org/10.4121/uuid:d06aff4b-79f0-45e6-8ec8-e19730c248f1), 4TU, CC BY 4.0. We use the conference CSV distribution, including its eventID column, rather than assuming the XES and CSV encodings are interchangeable. The original CSV contains non-UTF-8 bytes. Latin-1 is a reversible byte-to-character mapping for parsing its ASCII-delimited fields. D. Chen, [Online Retail II](https://doi.org/10.24432/C5CG6D), UCI, CC BY 4.0. Tables below are derived counts. [License](https://creativecommons.org/licenses/by/4.0/).

Group BPI events by purchase document and item, then vary the key within that case. The label is the activity name, value is cumulative net worth and time is the recorded timestamp. Group retail rows by invoice within each sheet. The label is stock code, value is (quantity, unit price), and time is invoice date. Preserve source field representations, resolving shared strings in the workbook. No customer, user, vendor, or address identifiers enter the output. A BPI ID is supplied by the source. A retail row number is a **constructed distinct-row control**, with no implication about business identity. Do not concatenate the two overlapping annual sheets.

For key group sizes m, excess rows sum m-1 within each group. Affected cases count cases containing at least one group with m greater than one. Tied pairs sum m(m-1)/2. The additional first-row audit binds each label to the first value/time tuple in file order, records later matches and differences, and never replaces the binding. This last measure is order dependent. It is separate from counting all distinct full tuples.

| Input | Cases | Rows | Label excess | + value | + time | + both | ID excess |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| BPI 2019 | 251,734 | 1,595,923 | 290,532 | 253,399 | 180,913 | 132,906 | 0 |
| Retail sheet 1 | 28,816 | 525,461 | 13,335 | 6,866 | 13,332 | 6,865 | 0 |
| Retail sheet 2 | 25,900 | 541,910 | 10,684 | 5,271 | 10,677 | 5,270 | 0 |

Each enrichment starts from the label column. In procurement, adding time alone reduces excess rows by 109,619. In retail sheet 2, adding time alone removes seven. A time attribute can be common to every line of an invoice. A key that works well in one schema can discard distinctions in another. Repeated projected values could be legitimate repetitions or duplicated data. **No row has a transport-level retry label.** These counts cannot establish double charges, actual duplicate requests, service defects or the correctness of an idempotency implementation.
