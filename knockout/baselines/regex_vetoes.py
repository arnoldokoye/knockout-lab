"""Map the jobhunt regex veto extractor into the labeling schema."""

import argparse
import importlib.machinery
import importlib.util
import json
from pathlib import Path
import sys

from knockout.schema import DEGREE_LEVELS, FIELDS, empty_labels, quote_is_valid, validate_labels

DEFAULT_JOBHUNT_PATH = Path.home() / "jobhunt-build" / "out"
COVERAGE = {
    field: field in {"degree", "gpa_minimum", "graduation_window"}
    for field in FIELDS
}
DEGREE_KINDS = {"program": "enrolled_in", "earned": "earned", "degree": "either"}


def load_extractor(jobhunt_path):
    """Load only vetoes.py, avoiding package side effects and external bytecode writes."""
    root = Path(jobhunt_path).expanduser().resolve()
    candidates = (root / "rank", root / "jobhunt" / "rank")
    for directory in candidates:
        if (directory / "vetoes.py").is_file():
            break
    else:
        raise FileNotFoundError(f"Cannot find rank/vetoes.py under {root}")

    previous_bytecode = sys.dont_write_bytecode
    sys.path.insert(0, str(directory))
    sys.dont_write_bytecode = True
    try:
        spec = importlib.machinery.PathFinder.find_spec("vetoes", sys.path[:1])
        if spec is None or spec.loader is None or spec.origin != str(directory / "vetoes.py"):
            raise ImportError(f"Cannot import vetoes.py from {directory}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.dont_write_bytecode = previous_bytecode
        sys.path.pop(0)


def evidence_label(value, quotes, text, title):
    evidence = list(dict.fromkeys(
        quote for quote in quotes if quote_is_valid(quote, text, title=title)
    ))
    if value is None or not evidence:
        return {"status": "unclear", "value": None, "strength": None, "quotes": evidence}
    return {"status": "stated", "value": value, "strength": "required", "quotes": evidence}


def format_month(month):
    if month is None:
        return None
    year, number = month
    return f"{year:04d}-{number:02d}"


def predict(posting, extractor):
    text = posting["text"]
    title = posting.get("title", "")
    clauses = list(extractor.required_clauses(text))
    labels = empty_labels()

    degrees = list(extractor.degree_requirements(title, clauses))
    if degrees:
        requirements = {(kind, min(levels)) for kind, levels, _ in degrees}
        value = None
        if len(requirements) == 1:
            kind, level = next(iter(requirements))
            if kind in DEGREE_KINDS:
                value = {
                    "min_level": DEGREE_LEVELS[level],
                    "kind": DEGREE_KINDS[kind],
                    "fields": [],
                }
        labels["degree"] = evidence_label(value, (quote for _, _, quote in degrees), text, title)

    floors = list(extractor.gpa_floor(clauses))
    if floors:
        floor = max(value for value, _ in floors)
        quotes = (quote for value, quote in floors if value == floor)
        labels["gpa_minimum"] = evidence_label(floor, quotes, text, title)

    windows = list(extractor.graduation_window(clauses))
    if windows:
        earliest = max((low for low, _, _ in windows if low is not None), default=None)
        latest = min((high for _, high, _ in windows if high is not None), default=None)
        value = None
        if earliest is None or latest is None or earliest <= latest:
            value = {"earliest": format_month(earliest), "latest": format_month(latest)}
        labels["graduation_window"] = evidence_label(
            value, (quote for _, _, quote in windows), text, title
        )

    validate_labels(labels, text, title=title)
    return {"id": posting["id"], "labels": labels, "coverage": COVERAGE.copy()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pool", type=Path, default=Path("data/gold_pool.jsonl"))
    parser.add_argument("--output", type=Path, default=Path("out/regex_predictions.jsonl"))
    parser.add_argument("--jobhunt-path", type=Path, default=DEFAULT_JOBHUNT_PATH)
    args = parser.parse_args(argv)

    extractor = load_extractor(args.jobhunt_path)
    with args.pool.open(encoding="utf-8") as source:
        rows = [predict(json.loads(line), extractor) for line in source if line.strip()]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as target:
        for row in rows:
            target.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"Wrote {len(rows)} predictions to {args.output}")


if __name__ == "__main__":
    main()
