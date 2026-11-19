"""Merge saved human decisions with confirmed fields and report review results."""

import argparse
import json
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from knockout.schema import FIELDS
from scripts.score_vs_reference import load, same


OPTION_INDEX = {"option1": 0, "option2": 1}


def merge_gold(pool, plan, saved):
    postings = plan["postings"]
    merged = []
    incomplete = {}
    audit = {field: {"matches": 0, "answered": 0} for field in FIELDS}
    picks = {option: {"a": 0, "b": 0} for option in OPTION_INDEX}

    for posting_id, posting in pool.items():
        human = saved.get(posting_id, {})
        human_labels = human.get("labels", {})
        choices = human.get("field_choice", {})
        unusable = human.get("unusable", False)
        blind = posting["blind"]
        planned_fields = {} if blind else postings.get(str(posting_id), {})
        labels = {}
        missing = []

        for field in FIELDS:
            entry = planned_fields.get(field, {})
            mode = entry.get("mode")
            human_label = human_labels.get(field)
            if human_label is not None:
                labels[field] = human_label
                if unusable:
                    continue
                if mode == "audit":
                    audit[field]["answered"] += 1
                    audit[field]["matches"] += same(human_label, entry["agreed"], lenient=True)
                choice = choices.get(field)
                if mode == "review" and choice in OPTION_INDEX:
                    source = entry["sources"][OPTION_INDEX[choice]]
                    picks[choice][source] += 1
            elif mode == "confirmed" and entry["agreed"] is not None:
                labels[field] = entry["agreed"]
            else:
                missing.append(field)

        if missing:
            incomplete[posting_id] = missing
            continue
        merged.append({
            **human,
            "id": posting_id,
            "labels": labels,
            "mode": "blind" if blind else "prefilled",
            "unusable": unusable,
        })

    audit["overall"] = {
        metric: sum(counts[metric] for counts in audit.values())
        for metric in ("matches", "answered")
    }
    return merged, incomplete, audit, picks


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pool", required=True, type=Path)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--labels", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)

    pool = load(args.pool)
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    try:
        saved = load(args.labels)
    except FileNotFoundError:
        saved = {}
    merged, incomplete, audit, picks = merge_gold(pool, plan, saved)
    args.out.write_text(
        "".join(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n" for row in merged),
        encoding="utf-8",
    )

    print(f"Wrote {len(merged)} postings. Incomplete postings: {len(incomplete)}")
    for posting_id, fields in incomplete.items():
        print(f"  {posting_id}: {', '.join(fields)}")
    print("Audit agreement (matches/answered):")
    for field, counts in audit.items():
        matches, answered = counts["matches"], counts["answered"]
        rate = f"{matches / answered:.1%}" if answered else "n/a"
        print(f"  {field}: {matches}/{answered} ({rate})")
    print("Review option picks by source:")
    for option, sources in picks.items():
        print(f"  {option}: a={sources['a']} b={sources['b']}")
    print(f"  total: a={sum(row['a'] for row in picks.values())} "
          f"b={sum(row['b'] for row in picks.values())}")


if __name__ == "__main__":
    main()
