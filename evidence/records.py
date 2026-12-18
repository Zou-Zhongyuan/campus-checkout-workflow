"""Audit key collisions on the two pinned public archives. No network or data export."""
from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
import hashlib
import io
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
ARCHIVES = {
    "purchases.zip": "372b5a15c30f4a21b370db25b1912cc60ad1104d4198cfd34f8aecb2f4c2425a",
    "retail.zip": "572e36277c2390fbfde10664750731e0a86f55e33470d91919085f0408e67bfb"
}


def verified(root, name):
    path = root / name
    if hashlib.sha256(path.read_bytes()).hexdigest() != ARCHIVES[name]:
        raise ValueError("Archive differs from pinned version: " + name)
    return ZipFile(path)


def purchases(root):
    with verified(root, "purchases.zip") as archive:
        with archive.open("BPI_Challenge_2019.csv") as raw:
            rows = csv.reader(io.TextIOWrapper(raw, encoding="latin1", newline=""))
            head = [s.strip() for s in next(rows)]
            assert [head[i] for i in (0, 15, 19, 20, 21)] == [
                "eventID", "case concept:name", "event concept:name",
                "event Cumulative net worth (EUR)", "event time:timestamp"]
            for r in rows:
                if len(r) != len(head):
                    raise ValueError("Malformed event")
                yield r[15], sys.intern(r[19]), r[20], r[21], r[0]


def retail(root, number):
    # Read only A (invoice), B (stock), D (quantity), E (date), F (unit price).
    with verified(root, "retail.zip") as archive:
        with ZipFile(io.BytesIO(archive.read("online_retail_II.xlsx"))) as book:
            strings = ["".join(t.text or "" for t in e.iterfind(".//{*}t"))
                       for e in ET.fromstring(book.read("xl/sharedStrings.xml"))]
            with book.open(f"xl/worksheets/sheet{number}.xml") as sheet:
                for _, element in ET.iterparse(sheet):
                    if not element.tag.endswith("}row"):
                        continue
                    fields = {}
                    for cell in element:
                        col = cell.get("r")[0]
                        if col in "ABDEF":
                            v = cell.findtext("{*}v")
                            fields[col] = strings[int(v)] if cell.get("t") == "s" else v
                    if element.get("r") == "1":
                        assert fields["A"] == "Invoice" and fields["B"] == "StockCode"
                    else:
                        yield (fields["A"], sys.intern(fields["B"]),
                               (fields["D"], fields["F"]), fields["E"], element.get("r"))
                    element.clear()


def summarize(records):
    """Count repeated keys without deciding whether any two rows are retries."""
    cases = defaultdict(list)
    for case, kind, payload, date, uid in records:
        if not all([case, kind, date, uid]) or not payload:
            raise ValueError("Missing key field")
        cases[case].append((kind, payload, date, uid))
    out = Counter()
    stats = defaultdict(Counter)
    for rows in cases.values():
        out["cases"] += 1
        out["rows"] += len(rows)
        if len(rows) > 1:
            out["multiple_row_cases"] += 1
        variants = {
            "label": [r[0] for r in rows],
            "label_value": [r[:2] for r in rows],
            "label_time": [(r[0], r[2]) for r in rows],
            "label_value_time": [r[:3] for r in rows],
            "id": [r[3] for r in rows],
        }
        for name, values in variants.items():
            counts = Counter(values)
            measures = stats[name]
            measures["distinct"] += len(counts)
            measures["excess_rows"] += len(values) - len(counts)
            measures["affected_cases"] += int(len(counts) < len(values))
            measures["tied_pairs"] += sum(c * (c - 1) // 2 for c in counts.values())
        # First appearance owns an ID under a label-only, exact-body replay rule.
        seen = {}
        for kind, value, date, uid in rows:
            if kind not in seen:
                seen[kind] = (value, date)
            elif seen[kind] == (value, date):
                out["same_as_first"] += 1
            else:
                out["different_from_first"] += 1
    if out["same_as_first"] + out["different_from_first"] != stats["label"]["excess_rows"]:
        raise ValueError("Label accounting failed")
    return {**out, "keys": dict(stats)}


def study(data):
    result = {}
    for key, stream in (("bpi2019", purchases(data)), ("retail1", retail(data, 1)),
                        ("retail2", retail(data, 2))):
        result[key] = summarize(stream)
        print(key, result[key], flush=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path, help="directory with purchases.zip and retail.zip")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    target = ROOT / "records.json"
    result = json.dumps(study(args.data), sort_keys=True, indent=2) + "\n"
    if args.check:
        if target.read_bytes() != result.encode():
            raise SystemExit("Reproduction differs from records.json")
    else:
        target.write_bytes(result.encode())
