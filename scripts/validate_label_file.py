"""Validate a labels JSONL file against its input batch.

Usage: python scripts/validate_label_file.py INPUT_BATCH.jsonl LABELS.jsonl
Each LABELS line: {"id": ..., "labels": {six fields}, "notes": "..."}.
Prints one line per problem and a summary; exit code 1 if any problem.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from knockout.schema import validate_labels


def main():
    batch = {json.loads(l)["id"]: json.loads(l) for l in Path(sys.argv[1]).read_text().splitlines() if l.strip()}
    seen, problems = set(), 0
    for n, line in enumerate(Path(sys.argv[2]).read_text().splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            posting = batch[row["id"]]
            validate_labels(row["labels"], posting["text"], title=posting["title"])
            seen.add(row["id"])
        except Exception as exc:  # report every problem, keep going
            problems += 1
            print(f"line {n}: {type(exc).__name__}: {str(exc)[:300]}")
    missing = set(batch) - seen
    for pid in sorted(missing):
        print(f"missing or invalid: {pid}")
    print(f"valid {len(seen)}/{len(batch)}, problems {problems}, missing {len(missing)}")
    return 1 if problems or missing else 0


if __name__ == "__main__":
    sys.exit(main())
