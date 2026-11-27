"""Score one or more pre-label files against a reference label set.

Usage: python scripts/score_vs_reference.py REF_GLOB ARM.jsonl [ARM.jsonl ...] [--ids POOL.jsonl]
REF_GLOB matches JSONL files with {"id", "labels"} rows (for example the Claude
label batches). Only ids present in the reference and in every arm are scored,
so arms are compared on the same postings.
"""

import argparse
import glob
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from knockout.schema import FIELDS


def load(path):
    rows = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            rows[row["id"]] = row
    return rows


def loose(value):
    """Decision content only: free-text `other` becomes present/absent, majors a lowercase set."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = float(value)  # GPA 3 and 3.0 are the same answer
    if isinstance(value, dict):
        value = dict(value)
        if "other" in value:
            value["other"] = value["other"] is not None
        if "fields" in value:
            value["fields"] = sorted({major.lower().strip() for major in value["fields"]})
    return json.dumps(value, sort_keys=True)


def same(a, b, lenient=False):
    if lenient:
        # Strength counts only as preferred vs not: required and null both bind.
        va, vb = loose(a["value"]), loose(b["value"])
        sa, sb = (x.get("strength") == "preferred" for x in (a, b))
    else:
        va, vb = (json.dumps(x["value"], sort_keys=True) for x in (a, b))
        sa, sb = a.get("strength"), b.get("strength")
    return a["status"] == b["status"] and va == vb and sa == sb


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("ref_glob")
    parser.add_argument("arms", nargs="+")
    parser.add_argument("--ids", type=Path, help="limit to ids in this pool file")
    parser.add_argument("--lenient", action="store_true",
                        help="ignore free-text wording in `other` and major-name case")
    args = parser.parse_args()
    ref = {}
    for path in glob.glob(args.ref_glob):
        ref.update(load(path))
    arms = {path: load(path) for path in args.arms}
    ids = set(ref)
    for rows in arms.values():
        ids &= set(rows)
    if args.ids:
        ids &= set(load(args.ids))
    ids = sorted(ids)
    print(f"postings scored: {len(ids)}")
    header = f"{'arm':38} {'status':>9} {'full':>9} " + " ".join(f"{f[:10]:>10}" for f in FIELDS)
    print(header + "   sec(med)  tokens(med)")
    for path, rows in arms.items():
        status = full = 0
        per_field = []
        for field in FIELDS:
            hits = sum(same(rows[i]["labels"][field], ref[i]["labels"][field], args.lenient)
                       for i in ids)
            per_field.append(hits)
            full += hits
            status += sum(rows[i]["labels"][field]["status"] == ref[i]["labels"][field]["status"]
                          for i in ids)
        total = len(ids) * len(FIELDS)
        secs = [rows[i]["seconds"] for i in ids if "seconds" in rows[i]]
        toks = [rows[i].get("usage", {}).get("tokens_used") for i in ids]
        toks = [t for t in toks if t]
        print(f"{Path(path).name:38} {status / total:>8.1%} {full / total:>8.1%} "
              + " ".join(f"{h:>7}/{len(ids):<2}" for h in per_field)
              + f"   {statistics.median(secs) if secs else float('nan'):>7.1f}"
              + f"  {statistics.median(toks) if toks else float('nan'):>10.0f}")


if __name__ == "__main__":
    main()
