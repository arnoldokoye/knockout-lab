"""Build the teacher-labeling pool: every deduplicated pre-cut posting not in the gold pool.

Uses the frozen cut date from data/gold_pool_manifest.json (not today's latest date),
the same title filter, length floor and duplicate rule as scripts/sample_gold.py,
and reads jobs.db read-only. Test postings are post-cut, so none can enter.
"""

import argparse
import json
from datetime import date
from pathlib import Path

from scripts.sample_gold import DEFAULT_DB, read_candidates, split_candidates


def build(db, manifest, gold_pool):
    cut = date.fromisoformat(json.loads(manifest.read_text())["cut_date"])
    candidates, _, _ = read_candidates(db)
    pool = split_candidates(candidates, cut)
    gold = {json.loads(line)["id"] for line in gold_pool.read_text().splitlines() if line.strip()}
    train = [dict(row, split="train") for row in pool if row["split"] == "dev" and row["id"] not in gold]
    assert all(date.fromisoformat(row["date_found"][:10]) < cut for row in train)
    return train, cut, len(gold)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--manifest", type=Path, default=Path("data/gold_pool_manifest.json"))
    parser.add_argument("--gold-pool", type=Path, default=Path("data/gold_pool.jsonl"))
    parser.add_argument("--out", type=Path, default=Path("data/train_pool.jsonl"))
    args = parser.parse_args()
    train, cut, gold = build(args.db, args.manifest, args.gold_pool)
    args.out.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in train))
    print(f"cut {cut}; excluded {gold} gold ids; wrote {len(train)} training postings to {args.out}")


if __name__ == "__main__":
    main()
