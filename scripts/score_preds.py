"""Score ROAR prediction files against the answer key.

python -m scripts.score_preds data/gold.jsonl out/preds/*.jsonl
A prediction that fails to parse, or breaks the schema, counts as all fields not_stated
(that is what a downstream filter would see). Quotes not found in the posting are
downgraded the same way the teacher's were (scripts.prelabel.sanitize_labels).
"""

import copy
import json
import sys
from pathlib import Path

from knockout.schema import FIELDS, empty_labels
from scripts.prelabel import read_jsonl, sanitize_labels
from scripts.score_vs_reference import same


def clean(row, posting):
    labels = row.get("labels")
    if not isinstance(labels, dict):
        return empty_labels(), "unparsed"
    try:
        return sanitize_labels(copy.deepcopy(labels), posting), "ok"
    except Exception:  # noqa: BLE001 - any schema break counts as no answer
        return empty_labels(), "invalid"


def main():
    gold = {row["id"]: row for row in read_jsonl(Path(sys.argv[1]))}
    pool = {row["id"]: row for row in read_jsonl(Path("data/test80_pool.jsonl"))}
    print(f"{'file':28} {'parsed':>7} {'full':>7} {'status':>7} "
          + " ".join(f"{f[:10]:>10}" for f in FIELDS))
    for path in sys.argv[2:]:
        rows = {row["id"]: row for row in read_jsonl(Path(path))}
        states, full, status, per = [], 0, 0, {f: 0 for f in FIELDS}
        for pid, ref in gold.items():
            labels, state = clean(rows.get(pid, {}), pool[pid])
            states.append(state)
            for f in FIELDS:
                hit = same(labels[f], ref["labels"][f], lenient=True)
                full += hit
                per[f] += hit
                status += labels[f]["status"] == ref["labels"][f]["status"]
        n = len(gold) * len(FIELDS)
        print(f"{Path(path).stem[:28]:28} {states.count('ok'):>4}/{len(gold):<2} {full / n:>7.1%} "
              f"{status / n:>7.1%} " + " ".join(f"{per[f]:>7}/{len(gold):<2}" for f in FIELDS))


if __name__ == "__main__":
    main()
