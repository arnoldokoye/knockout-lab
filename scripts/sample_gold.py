"""Build the local gold pool from the approved columns of the jobs table."""

import argparse
from collections import Counter, defaultdict, deque
from contextlib import closing
from datetime import date, timedelta
from hashlib import sha256
import json
from pathlib import Path
import random
import re
import sqlite3


DEFAULT_DB = Path("~/internship-hunter/data/jobs.db").expanduser()
QUOTAS = {"dev": 160, "test": 80}
COMPANY_CAP = 3
AUDIENCE = re.compile(
    r"\b(?:interns?|internships?|co[\s\-‐‑–]?ops?|new[\s\-‐‑–]+grad(?:uate)?s?"
    r"|entry[\s\-‐‑–]+level)\b",
    re.IGNORECASE,
)
JOBS = """
    SELECT id, title, company, location, job_url, source,
           CASE WHEN length(description) >= 800 THEN description END AS description,
           date_found, date_posted
    FROM jobs
    ORDER BY id
"""


def read_candidates(db_path):
    uri = db_path.expanduser().resolve().as_uri() + "?mode=ro"
    stats = dict.fromkeys(("db_rows_read", "length_kept", "title_filter_kept",
                           "missing_or_invalid_candidate_dates"), 0)
    latest = None
    candidates = []
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        for row in db.execute(JOBS):
            stats["db_rows_read"] += 1
            try:
                found = date.fromisoformat((row["date_found"] or "")[:10])
            except (TypeError, ValueError):
                found = None
            if found and (latest is None or found > latest):
                latest = found
            if row["description"] is None:
                continue
            stats["length_kept"] += 1
            if not AUDIENCE.search(row["title"] or ""):
                continue
            stats["title_filter_kept"] += 1
            if found is None:
                stats["missing_or_invalid_candidate_dates"] += 1
                continue
            posting = {key: row[key] for key in
                       ("id", "title", "company", "location", "job_url", "source", "date_found")}
            lines = (" ".join(line.split()) for line in row["description"].splitlines())
            posting["text"] = "\n".join(filter(None, lines))
            candidates.append((found, posting))

    if latest is None:
        raise ValueError("jobs contains no valid date_found values")
    return candidates, latest, stats


def company_key(posting):
    return " ".join((posting["company"] or "").casefold().split())


def split_candidates(candidates, cut):
    # Keep the earliest observation of a duplicate across both splits.
    seen = set()
    pool = []
    for found, row in sorted(candidates, key=lambda item: item[0]):
        normalized = " ".join(row["text"].split())[:2000]
        key = company_key(row), sha256(normalized.encode()).digest()
        if key in seen:
            continue
        seen.add(key)
        pool.append({
            **row,
            "split": "test" if found >= cut else "dev",
            "blind": False,
        })
    return pool


def stratum(row):
    return row["date_found"][:7], row["source"] or "(missing)"


def capacity(availability, free_slots):
    return {
        "dev": min(free_slots, availability["dev"]),
        "test": min(free_slots, availability["test"]),
        "total": min(free_slots, sum(availability.values())),
    }


def has_capacity(totals, remaining):
    # These three bounds are sufficient for allocating capacity to two splits.
    return (remaining["dev"] <= totals["dev"]
            and remaining["test"] <= totals["test"]
            and sum(remaining.values()) <= totals["total"])


def sample_stratified(pool, quotas, rng):
    buckets = {split: defaultdict(list) for split in quotas}
    availability = defaultdict(Counter)
    for row in pool:
        buckets[row["split"]][stratum(row)].append(row)
        availability[company_key(row)][row["split"]] += 1

    weights = {split: {key: len(rows) for key, rows in strata.items()}
               for split, strata in buckets.items()}
    for split in buckets:
        for key in sorted(buckets[split]):
            rows = buckets[split][key]
            rng.shuffle(rows)
            buckets[split][key] = deque(rows)

    slots = dict.fromkeys(availability, COMPANY_CAP)
    totals = Counter()
    for company, counts in availability.items():
        totals.update(capacity(counts, slots[company]))
    remaining = quotas.copy()
    if not has_capacity(totals, remaining):
        raise ValueError(f"cannot fill split quotas {quotas} with capped capacity {dict(totals)}")

    selected = []
    for split, quota in quotas.items():
        picked_by_stratum = Counter()
        split_size = sum(weights[split].values())
        split_buckets = buckets[split]
        while remaining[split]:
            round_number = quota - remaining[split] + 1
            # Prefer the stratum furthest below its proportional share at this step.
            key = min(
                split_buckets,
                key=lambda key: (
                    picked_by_stratum[key] * split_size - round_number * weights[split][key],
                    key,
                ),
            )
            row = split_buckets[key].popleft()
            if not split_buckets[key]:
                del split_buckets[key]
            company = company_key(row)
            if not slots[company]:
                continue
            counts = availability[company]
            before = capacity(counts, slots[company])
            counts[split] -= 1
            after = capacity(counts, slots[company] - 1)
            remaining[split] -= 1
            totals.subtract(before)
            totals.update(after)
            if not has_capacity(totals, remaining):
                totals.subtract(after)
                totals.update(before)
                counts[split] += 1
                remaining[split] += 1
                continue
            slots[company] -= 1
            picked_by_stratum[key] += 1
            selected.append(row)
    return selected


def split_counts(rows):
    counts = {}
    for split in QUOTAS:
        group = [row for row in rows if row["split"] == split]
        counts[split] = {
            "total": len(group),
            "blind": sum(row["blind"] for row in group),
            "by_month": dict(Counter(stratum(row)[0] for row in group)),
            "by_source": dict(Counter(stratum(row)[1] for row in group)),
        }
    return counts


def build_pool(db_path, seed):
    candidates, latest, stats = read_candidates(db_path)
    # Include the latest date and the 41 preceding dates in the test split.
    cut = latest - timedelta(days=41)
    pool = split_candidates(candidates, cut)
    rng = random.Random(seed)
    selected = sample_stratified(pool, QUOTAS, rng)
    for row in rng.sample([row for row in selected if row["split"] == "test"], 40):
        row["blind"] = True
    manifest = {
        **stats,
        "deduplicated_candidates": len(pool),
        "latest_date_found": latest.isoformat(),
        "cut_date": cut.isoformat(),
        "seed": seed,
        "company_cap": COMPANY_CAP,
        "sampled": split_counts(selected),
    }
    return selected, manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--seed", type=int, default=20261119)
    args = parser.parse_args()
    try:
        selected, manifest = build_pool(args.db, args.seed)
    except (ValueError, sqlite3.Error) as error:
        parser.exit(1, f"sample_gold: {error}\n")
    output_dir = Path("data")
    output_dir.mkdir(exist_ok=True)
    manifest_json = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    with (output_dir / "gold_pool.jsonl").open("w", encoding="utf-8") as file:
        for row in selected:
            file.write(json.dumps(row, ensure_ascii=False) + "\n")
    (output_dir / "gold_pool_manifest.json").write_text(manifest_json, encoding="utf-8")
    print(manifest_json, end="")


if __name__ == "__main__":
    main()
