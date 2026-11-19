"""Build a seeded field review plan for the non-blind gold pool."""

import argparse
import glob
import json
import random
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from knockout.schema import FIELDS, validate_labels
from scripts.score_vs_reference import load, same


MODES = ("confirmed", "review", "audit")


def build_plan(pool_path, a_path, b_glob, *, audit_rate, seed, release_blind=False):
    if not 0 <= audit_rate <= 1:
        raise ValueError("audit rate must be between 0 and 1")

    pool = load(pool_path)
    source_a = load(a_path)
    source_b = {}
    for path in sorted(glob.glob(b_glob)):
        source_b.update(load(path))

    rng = random.Random(seed)
    postings = {}
    confirmed = []
    for posting_id, posting in pool.items():
        if posting["blind"]:
            continue
        posting_key = str(posting_id)
        if posting_key in postings:
            raise ValueError(f"duplicate plan key for posting {posting_id!r}")
        label_sets = {}
        for source, rows in (("a", source_a), ("b", source_b)):
            if posting_id not in rows:
                raise ValueError(f"posting {posting_id!r} lacks labels from source {source}")
            labels = rows[posting_id].get("labels")
            try:
                validate_labels(labels, "", check_quote_substrings=False)
            except ValueError as error:
                raise ValueError(f"posting {posting_id!r}, source {source}: {error}") from error
            label_sets[source] = labels

        fields = {}
        for field in FIELDS:
            a = label_sets["a"][field]
            b = label_sets["b"][field]
            if same(a, b, lenient=True):
                entry = {"mode": "confirmed", "agreed": a, "candidates": None,
                         "sources": ["a", "b"]}
                confirmed.append(entry)
            else:
                sources = ["a", "b"]
                rng.shuffle(sources)
                entry = {"mode": "review", "agreed": None, "sources": sources,
                         "candidates": [label_sets[source][field] for source in sources]}
            fields[field] = entry
        postings[posting_key] = fields

    for entry in rng.sample(confirmed, round(audit_rate * len(confirmed))):
        entry["mode"] = "audit"

    counts = {field: dict.fromkeys(MODES, 0) for field in FIELDS}
    for fields in postings.values():
        for field, entry in fields.items():
            counts[field][entry["mode"]] += 1
    return {
        "meta": {"seed": seed, "audit_rate": audit_rate, "a_path": str(a_path),
                 "b_glob": b_glob, "counts": counts, "blind_released": release_blind},
        "postings": postings,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pool", type=Path, required=True)
    parser.add_argument("--a", type=Path, required=True)
    parser.add_argument("--b-glob", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--audit-rate", type=float, default=0.15)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--release-blind", action="store_true",
                        help="mark the plan as covering former blind postings (two-model adjudication)")
    args = parser.parse_args()
    try:
        plan = build_plan(args.pool, args.a, args.b_glob, audit_rate=args.audit_rate,
                          seed=args.seed, release_blind=args.release_blind)
        args.out.write_text(json.dumps(plan, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
                            encoding="utf-8")
    except (ValueError, OSError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")

    for field, counts in plan["meta"]["counts"].items():
        print(field, *(f"{mode}={count}" for mode, count in counts.items()))


if __name__ == "__main__":
    main()
