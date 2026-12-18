"""Reproduce the checkout verification report."""

import argparse
import json
from pathlib import Path

from .study import study

REPORT = Path(__file__).resolve().parents[1] / "results" / "verification.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="regenerate results/verification.json")
    mode.add_argument("--check", action="store_true", help="check the tracked report byte for byte")
    parser.add_argument("--unmerged", action="store_true",
                        help="check every passing prefix separately in the mutant study")
    args = parser.parse_args()
    result = study(merge=not args.unmerged)
    rendered = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    if args.write:
        REPORT.parent.mkdir(exist_ok=True)
        REPORT.write_bytes(rendered.encode("utf-8"))
    elif args.check:
        if not REPORT.is_file() or REPORT.read_bytes() != rendered.encode("utf-8"):
            parser.exit(1, "Report differs. Inspect changes before running python -m verification --write.\n")
    else:
        print(rendered, end="")
        return
    print(json.dumps(result["summary"], indent=2))


if __name__ == "__main__":
    main()
