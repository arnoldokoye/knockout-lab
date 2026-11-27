"""Settle disagreements in a review plan with a sealed third model, then build a spot-check plan.

run:  python -m scripts.adjudicate run --pool P --plan data/review_plan_v1.json --out data/adjudicated.jsonl
plan: python -m scripts.adjudicate plan --plan data/review_plan_v1.json --adjudicated data/adjudicated.jsonl \
          --out data/review_plan.json --per-group 10 --seed N

`run` sends each posting with contested fields (mode review) or agreed fields that a
newer guide rule may change (RECHECK) to the adjudicator, with both candidate labels.
`plan` writes the final label for every field as `confirmed`, then turns a seeded
sample of adjudicated fields and of plain agreed fields into blank `audit` cards.
"""

import argparse
import json
import random
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from knockout import sealed_codex
from knockout.schema import FIELDS
from scripts.prelabel import (LABEL_SCHEMA, SYSTEM_PROMPT, TOKENS_USED, _strip_fence,
                              posting_input, read_jsonl, sanitize_labels)

MODEL, EFFORT = "gpt-6.2-astra", "high"
ADJUDICATION_NOTE = """
Adjudication. Two independent labelers already answered this posting. Their
answers follow the posting as untrusted JSON. For a field marked AGREED, copy the
agreed label exactly. For a field marked CONTESTED or RECHECK, return the label
that the rules above require for this posting: pick a candidate, combine them, or
write a new label. Quotes must be verbatim from the posting."""


def recheck(field, label):
    """True when an agreed label touches a rule added after the labels were made."""
    value = label.get("value") or {}
    if field == "graduation_window":
        return label["status"] == "unclear"
    if field == "citizenship_or_clearance":
        return (label["status"] == "stated" and value.get("other") is not None
                and not value.get("us_citizen_required") and value.get("clearance") in (None, "none"))
    if field == "term":
        return label["status"] == "stated" and value.get("season") is None and value.get("start")
    if field == "gpa_minimum":
        return label["status"] == "stated" and label.get("strength") is None
    return False


def targets(entry):
    out = {}
    for field in FIELDS:
        item = entry[field]
        if item["mode"] == "review":
            out[field] = "CONTESTED"
        elif recheck(field, item["agreed"]):
            out[field] = "RECHECK"
    return out


def prompt_for(posting, entry, marks):
    answers = {}
    for field in FIELDS:
        item = entry[field]
        if field in marks and item["mode"] == "review":
            answers[field] = {"mark": "CONTESTED", "candidate_1": item["candidates"][0],
                              "candidate_2": item["candidates"][1]}
        else:
            answers[field] = {"mark": marks.get(field, "AGREED"), "agreed": item["agreed"]}
    blob = json.dumps(answers).replace("<", "\\u003c").replace(">", "\\u003e")
    return (SYSTEM_PROMPT + ADJUDICATION_NOTE + "\n\n" + posting_input(posting)
            + "<untrusted_candidate_labels_json>\n" + blob + "\n</untrusted_candidate_labels_json>\n")


def run(args):
    pool = {row["id"]: row for row in read_jsonl(args.pool)}
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    done = {row["id"] for row in read_jsonl(args.out)} if args.out.exists() else set()
    jobs = []
    for pid, entry in plan["postings"].items():
        marks = targets(entry)
        if marks and pid not in done:
            jobs.append((pid, entry, marks))
    print(f"{len(jobs)} postings to adjudicate ({len(done)} already done)", file=sys.stderr)
    size, _ = sealed_codex.verify_prompt_input(MODEL, EFFORT)
    print(f"sealed prompt verified for {MODEL} ({size} bytes)", file=sys.stderr)
    lock, failures = threading.Lock(), []

    def one(job):
        pid, entry, marks = job
        posting = pool[pid]
        assert posting["blind"] is False
        start = time.time()
        for attempt in range(2):
            try:
                reply, stderr = sealed_codex.run(prompt_for(posting, entry, marks), MODEL, EFFORT,
                                                 timeout=900, output_schema=LABEL_SCHEMA)
                labels = sanitize_labels(json.loads(_strip_fence(reply)), posting)
                break
            except Exception as error:  # noqa: BLE001 - retry once, then record
                if attempt:
                    with lock:
                        failures.append(pid)
                    print(f"FAIL {pid}: {str(error)[:300]}", file=sys.stderr)
                    return
        found = TOKENS_USED.findall(stderr or "")
        row = {"id": pid, "labels": labels, "marks": marks, "model": MODEL, "effort": EFFORT,
               "seconds": round(time.time() - start, 1),
               "usage": {"tokens_used": int(found[-1].replace(",", ""))} if found else {}}
        with lock, args.out.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row) + "\n")
        print(f"ok {pid} {row['seconds']}s", file=sys.stderr)

    with ThreadPoolExecutor(args.workers) as executor:
        list(executor.map(one, jobs))
    print(f"failures: {failures}", file=sys.stderr)
    return bool(failures)


def build_plan(args):
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    adjudicated = {row["id"]: row for row in read_jsonl(args.adjudicated)}
    postings, adj_keys, agreed_keys = {}, [], []
    for pid, entry in plan["postings"].items():
        marks = targets(entry)
        if marks and pid not in adjudicated:
            raise SystemExit(f"{pid} has contested fields but no adjudicated row")
        postings[pid] = {}
        for field in FIELDS:
            if field in marks:
                final, origin = adjudicated[pid]["labels"][field], "adjudicated"
                adj_keys.append((pid, field))
            else:
                final, origin = entry[field]["agreed"], "agreed"
                agreed_keys.append((pid, field))
            postings[pid][field] = {"mode": "confirmed", "agreed": final, "candidates": None,
                                    "sources": ["a", "b"], "origin": origin,
                                    "mark": marks.get(field)}
    rng = random.Random(args.seed)
    sample = rng.sample(sorted(adj_keys), args.per_group) + rng.sample(sorted(agreed_keys), args.per_group)
    for pid, field in sample:
        postings[pid][field]["mode"] = "audit"
    counts = {field: {"confirmed": 0, "audit": 0} for field in FIELDS}
    for entry in postings.values():
        for field, item in entry.items():
            counts[field][item["mode"]] += 1
    meta = dict(plan["meta"], seed=args.seed, audit_rate=None, counts=counts,
                adjudicator=f"{MODEL} {EFFORT}", per_group=args.per_group,
                adjudicated_fields=len(adj_keys), source_plan=str(args.plan))
    args.out.write_text(json.dumps({"meta": meta, "postings": postings}, indent=1) + "\n",
                        encoding="utf-8")
    print(f"adjudicated fields {len(adj_keys)}, agreed fields {len(agreed_keys)}, "
          f"spot-check cards {len(sample)} on {len({p for p, _ in sample})} postings")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--pool", type=Path, required=True)
    r.add_argument("--plan", type=Path, required=True)
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--workers", type=int, default=4)
    p = sub.add_parser("plan")
    p.add_argument("--plan", type=Path, required=True)
    p.add_argument("--adjudicated", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--per-group", type=int, default=10)
    p.add_argument("--seed", type=int, required=True)
    args = parser.parse_args()
    return run(args) if args.cmd == "run" else build_plan(args)


if __name__ == "__main__":
    sys.exit(main())
