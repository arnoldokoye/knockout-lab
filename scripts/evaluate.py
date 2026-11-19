"""Compare JSONL predictions with saved gold labels and write aggregate scores."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import random
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from knockout.schema import (
    DEGREE_LEVELS, FIELDS, MONTH, empty_labels, quote_is_valid, validate_labels,
)

DEFAULT_PROFILE = {
    "degree_in_progress": "bachelor",
    "highest_degree_earned": None,
    "gpa": 2.7,
    "graduation": "2027-12",
    "needs_sponsorship": False,
    "us_citizen": True,
    "has_clearance": None,
    "can_obtain_clearance": None,
}
FIELD_METRICS = (
    "presence_precision", "presence_recall", "presence_f1", "value_exact_match",
    "strength_accuracy", "quote_validity_rate",
)
METRICS = (
    ("decision_accuracy",)
    + tuple(f"{field}.{metric}" for field in FIELDS for metric in FIELD_METRICS)
)


def read_jsonl(path):
    """Keep the final row for each posting ID."""
    rows = {}
    with Path(path).open(encoding="utf-8") as source:
        for line in source:
            if line.strip():
                row = json.loads(line)
                rows[row["id"]] = row
    return rows


def load_profile(path):
    profile = DEFAULT_PROFILE.copy()
    if path is not None:
        supplied = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(supplied, dict) or supplied.keys() - profile.keys():
            raise ValueError("profile must be an object containing only recognized keys")
        profile.update(supplied)
    for key in ("degree_in_progress", "highest_degree_earned"):
        if profile[key] is not None and profile[key] not in DEGREE_LEVELS:
            raise ValueError(f"profile {key} must be a degree level or null")
    gpa = profile["gpa"]
    if gpa is not None and (type(gpa) not in (float, int) or not 0 <= gpa <= 4):
        raise ValueError("profile gpa must be a number between 0 and 4 or null")
    graduation = profile["graduation"]
    if graduation is not None and (not isinstance(graduation, str) or not MONTH.fullmatch(graduation)):
        raise ValueError("profile graduation must be YYYY-MM or null")
    for key in ("needs_sponsorship", "us_citizen", "has_clearance", "can_obtain_clearance"):
        if profile[key] is not None and type(profile[key]) is not bool:
            raise ValueError(f"profile {key} must be a boolean or null")
    return profile


def degree_conflict(value, profile):
    kind = value["kind"]
    if value["min_level"] == "none":
        return False
    relevant = []
    if kind in ("enrolled_in", "either"):
        relevant.append(profile["degree_in_progress"])
    if kind in ("earned", "either"):
        relevant.append(profile["highest_degree_earned"])
    minimum = DEGREE_LEVELS.index(value["min_level"])
    return all(level is not None and DEGREE_LEVELS.index(level) < minimum for level in relevant)


def conflicts(field, value, profile):
    if field == "degree":
        return degree_conflict(value, profile)
    if field == "gpa_minimum":
        return profile["gpa"] is not None and profile["gpa"] < value
    if field == "graduation_window":
        month = profile["graduation"]
        return month is not None and (
            (value["earliest"] is not None and month < value["earliest"])
            or (value["latest"] is not None and month > value["latest"])
        )
    if field == "sponsorship":
        return value == "not_available" and profile["needs_sponsorship"] is True
    if field == "citizenship_or_clearance":
        return (
            value["us_citizen_required"] and profile["us_citizen"] is False
            or value["clearance"] == "required" and profile["has_clearance"] is False
            or value["clearance"] == "obtainable"
            and profile["has_clearance"] is False and profile["can_obtain_clearance"] is False
        )
    return False


def knockout(labels, profile):
    return any(
        label["status"] == "stated" and label["strength"] == "required"
        and conflicts(field, label["value"], profile)
        for field, label in labels.items()
    )


def row_counts(expected, predicted, posting, profile):
    """Return per-posting counts sufficient to recompute every metric."""
    counts = [int(knockout(expected, profile) == knockout(predicted, profile))]
    for field in FIELDS:
        gold = expected[field]
        pred = predicted[field]
        gold_stated = gold["status"] == "stated"
        pred_stated = pred["status"] == "stated"
        both = gold_stated and pred_stated
        quotes = pred["quotes"]
        valid_quotes = sum(
            quote_is_valid(quote, posting["text"], title=posting.get("title", ""))
            for quote in quotes
        )
        counts.extend((
            both,
            pred_stated and not gold_stated,
            gold_stated and not pred_stated,
            both and pred["value"] == gold["value"],
            both and pred["strength"] == gold["strength"],
            valid_quotes,
            len(quotes),
        ))
    return counts


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def score_counts(sums, size):
    values = [ratio(sums[0], size)]
    for offset in range(1, len(sums), 7):
        tp, fp, fn, value_hits, strength_hits, valid_quotes, total_quotes = sums[offset:offset + 7]
        values.extend((
            ratio(tp, tp + fp),
            ratio(tp, tp + fn),
            ratio(2 * tp, 2 * tp + fp + fn),
            ratio(value_hits, tp),
            ratio(strength_hits, tp),
            ratio(valid_quotes, total_quotes),
        ))
    return values


def percentile(sorted_values, fraction):
    index = fraction * (len(sorted_values) - 1)
    lower = int(index)
    upper = min(lower + 1, len(sorted_values) - 1)
    return sorted_values[lower] + (sorted_values[upper] - sorted_values[lower]) * (index - lower)


def score_group(rows, *, resamples, seed):
    size = len(rows)
    width = 1 + len(FIELDS) * 7
    observed = score_counts(list(map(sum, zip(*rows))) if rows else [0] * width, size)
    draws = [[] for _ in METRICS]
    if rows:
        rng = random.Random(seed)
        for _ in range(resamples):
            sample = rng.choices(rows, k=size)
            scores = score_counts(list(map(sum, zip(*sample))), size)
            for bucket, score in zip(draws, scores):
                if score is not None:
                    bucket.append(score)

    metrics = {}
    for name, estimate, bucket in zip(METRICS, observed, draws):
        bucket.sort()
        metrics[name] = {
            "estimate": estimate,
            "ci95": [percentile(bucket, 0.025), percentile(bucket, 0.975)] if bucket else None,
            "defined_resamples": len(bucket),
        }
    return {
        "n": size,
        "decision_accuracy": metrics["decision_accuracy"],
        "fields": {
            field: {metric: metrics[f"{field}.{metric}"] for metric in FIELD_METRICS}
            for field in FIELDS
        },
    }


def evaluate(predictions, gold, pool, *, split, profile, resamples=1000, seed=20261119):
    groups = defaultdict(list)
    coverage = defaultdict(set)
    unusable = missing = 0
    for posting_id, row in gold.items():
        if posting_id not in pool:
            raise ValueError("gold posting ID is missing from the pool")
        posting = pool[posting_id]
        if split != "all" and posting["split"] != split:
            continue
        if row.get("unusable", False):
            unusable += 1
            continue
        mode = row["mode"]
        if mode not in ("blind", "prefilled"):
            raise ValueError("gold mode must be blind or prefilled")
        expected = row["labels"]
        validate_labels(expected, posting["text"], title=posting.get("title", ""))
        prediction = predictions.get(posting_id)
        if prediction is None:
            predicted = empty_labels()
            missing += 1
        else:
            predicted = prediction["labels"]
            validate_labels(
                predicted, posting["text"], title=posting.get("title", ""),
                check_quote_substrings=False,
            )
            for field, covered in prediction.get("coverage", {}).items():
                if field not in FIELDS or type(covered) is not bool:
                    raise ValueError("coverage must map schema field names to booleans")
                coverage[field].add(covered)
        counts = row_counts(expected, predicted, posting, profile)
        groups["all"].append(counts)
        groups[mode].append(counts)

    return {
        "split": split,
        "seed": seed,
        "bootstrap_resamples": resamples,
        "profile": profile,
        "excluded_unusable": unusable,
        "missing_predictions": missing,
        "coverage": {
            field: next(iter(coverage[field])) if len(coverage[field]) == 1 else None
            for field in FIELDS
        },
        "groups": {
            mode: score_group(groups[mode], resamples=resamples, seed=seed)
            for mode in ("all", "blind", "prefilled")
        },
    }


def display_score(metric):
    estimate, ci = metric["estimate"], metric["ci95"]
    if estimate is None:
        return "—"
    return f"{estimate:.1%} [{ci[0]:.1%}, {ci[1]:.1%}]" if ci else f"{estimate:.1%}"


def markdown(report):
    lines = [
        f"# Knockout evaluation ({report['split']})", "",
        f"95% percentile intervals from {report['bootstrap_resamples']:,} seeded posting resamples.",
        "Undefined metrics appear as —. Intervals use resamples with defined denominators.", "",
        f"Unusable gold rows excluded **{report['excluded_unusable']}**. "
        f"Missing predictions treated as empty **{report['missing_predictions']}**.", "",
    ]
    unsupported = [field for field, covered in report["coverage"].items() if covered is False]
    if unsupported:
        lines.extend(("Fields with no declared baseline coverage", "", ", ".join(unsupported), ""))
    for mode, group in report["groups"].items():
        lines.extend((
            f"## {mode.capitalize()} ({group['n']} postings)", "",
            f"Knockout decision accuracy **{display_score(group['decision_accuracy'])}**", "",
            "| Field | Presence precision | Presence recall | Presence F1 | Value exact match "
            "| Strength accuracy | Quote validity |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ))
        for field, metrics in group["fields"].items():
            cells = " | ".join(display_score(metrics[metric]) for metric in FIELD_METRICS)
            lines.append(f"| {field} | {cells} |")
        lines.append("")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pred", required=True, type=Path)
    parser.add_argument("--gold", type=Path, default=Path("data/labels.jsonl"))
    parser.add_argument("--pool", type=Path, default=Path("data/gold_pool.jsonl"))
    parser.add_argument("--split", choices=("test", "dev", "all"), default="test")
    parser.add_argument("--profile", type=Path, help="JSON file overriding the built-in sample profile")
    parser.add_argument("--seed", type=int, default=20261119)
    parser.add_argument("--out-dir", type=Path, default=Path("out"))
    args = parser.parse_args(argv)

    report = evaluate(
        read_jsonl(args.pred), read_jsonl(args.gold), read_jsonl(args.pool),
        split=args.split, profile=load_profile(args.profile), seed=args.seed,
    )
    args.out_dir.mkdir(parents=True, exist_ok=True)
    prefix = args.out_dir / f"evaluation_{args.split}"
    prefix.with_suffix(".md").write_text(markdown(report), encoding="utf-8")
    prefix.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Scored {report['groups']['all']['n']} postings. Reports: {prefix}.md and {prefix}.json")


if __name__ == "__main__":
    main()
