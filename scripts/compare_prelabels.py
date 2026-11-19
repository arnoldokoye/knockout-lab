"""Compare two pre-label files field by field (agreement, quote failures, time).

Usage: python scripts/compare_prelabels.py A.jsonl B.jsonl [--show N]
"""

import argparse
import json
import statistics
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from knockout.schema import FIELDS


def load(path):
    rows = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            rows[row["id"]] = row
    return rows


def norm(value):
    return json.dumps(value, sort_keys=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("a")
    parser.add_argument("b")
    parser.add_argument("--show", type=int, default=12)
    args = parser.parse_args()
    a, b = load(args.a), load(args.b)
    ids = sorted(set(a) & set(b))
    print(f"postings compared: {len(ids)} (only in A: {len(set(a) - set(b))}, only in B: {len(set(b) - set(a))})")
    total = same_status = same_full = 0
    disagreements = []
    print(f"\n{'field':26} status-agree  full-agree  A stated  B stated  A unclear  B unclear")
    for field in FIELDS:
        s = f_ = sa = sb = ua = ub = 0
        for pid in ids:
            la, lb = a[pid]["labels"][field], b[pid]["labels"][field]
            sa += la["status"] == "stated"
            sb += lb["status"] == "stated"
            ua += la["status"] == "unclear"
            ub += lb["status"] == "unclear"
            if la["status"] == lb["status"]:
                s += 1
                if norm(la["value"]) == norm(lb["value"]) and la.get("strength") == lb.get("strength"):
                    f_ += 1
                    continue
            disagreements.append((pid, field, la, lb))
        total += len(ids)
        same_status += s
        same_full += f_
        print(f"{field:26} {s:>5}/{len(ids):<6} {f_:>5}/{len(ids):<5} {sa:>8} {sb:>9} {ua:>9} {ub:>10}")
    print(f"\nALL FIELDS: status agreement {same_status}/{total} = {same_status / total:.1%}; "
          f"full agreement (status+value+strength) {same_full}/{total} = {same_full / total:.1%}")
    for name, rows in (("A", a), ("B", b)):
        secs = [rows[pid]["seconds"] for pid in ids]
        print(f"{name}: median {statistics.median(secs):.1f}s, max {max(secs):.1f}s per posting")
    print(f"\nFirst {args.show} disagreements:")
    for pid, field, la, lb in disagreements[: args.show]:
        print(f"- {pid} {field}\n    A: {la['status']} {norm(la['value'])} {la.get('strength')} {la['quotes'][:1]}"
              f"\n    B: {lb['status']} {norm(lb['value'])} {lb.get('strength')} {lb['quotes'][:1]}")


if __name__ == "__main__":
    main()
