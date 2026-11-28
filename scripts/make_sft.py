"""Build chat-format fine-tuning files from teacher labels (runs locally, no GPU).

Writes to data/sft/:
  train.jsonl  {"id", "messages": [system, user, assistant]}  teacher labels as the answer
  val.jsonl    a seeded 5% of the teacher rows, held out for validation loss
  test80.jsonl {"id", "messages": [system, user]}  the answer-key postings, no answers
Two prompts exist: "short" (one line; what the fine-tuned model is trained with) and
"full" (the whole labeling prompt; used for the zero-shot baseline). Both see the same
relevant-section input as the teacher.
"""

import argparse
import json
import random
from pathlib import Path

from train.common import SHORT_PROMPT
from scripts.prelabel import RELEVANT_NOTE, SYSTEM_PROMPT, posting_input, read_jsonl, relevant_text

PROMPTS = {"short": SHORT_PROMPT, "full": SYSTEM_PROMPT + RELEVANT_NOTE}


def user_message(posting):
    text, _ = relevant_text(posting["text"])
    return posting_input(posting, text)


def build(pools, labels_files, test_pool, out_dir, val_share=0.05, seed=20261120):
    postings = {row["id"]: row for path in pools for row in read_jsonl(path)}
    rows = [row for path in labels_files for row in read_jsonl(path)]
    rng = random.Random(seed)
    rng.shuffle(rows)
    n_val = round(len(rows) * val_share)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, part in (("val", rows[:n_val]), ("train", rows[n_val:])):
        with (out_dir / f"{name}.jsonl").open("w", encoding="utf-8") as stream:
            for row in part:
                posting = postings[row["id"]]
                assert posting["blind"] is False
                messages = [{"role": "system", "content": SHORT_PROMPT},
                            {"role": "user", "content": user_message(posting)},
                            {"role": "assistant", "content": json.dumps(row["labels"], ensure_ascii=False)}]
                stream.write(json.dumps({"id": row["id"], "messages": messages}, ensure_ascii=False) + "\n")
    with (out_dir / "test80.jsonl").open("w", encoding="utf-8") as stream:
        for posting in read_jsonl(test_pool):
            stream.write(json.dumps({"id": posting["id"], "title": posting["title"],
                                     "text": posting["text"], "user": user_message(posting)},
                                    ensure_ascii=False) + "\n")
    (out_dir / "prompts.json").write_text(json.dumps(PROMPTS, indent=1), encoding="utf-8")
    print(f"train {len(rows) - n_val}, val {n_val}, test80 written to {out_dir}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pools", type=Path, nargs="+",
                        default=[Path("data/train_pool_r0.jsonl"), Path("data/train_pool_r1.jsonl")])
    parser.add_argument("--labels", type=Path, nargs="+",
                        default=[Path("data/train_terra_r0.jsonl"), Path("data/train_terra_r1.jsonl")])
    parser.add_argument("--test-pool", type=Path, default=Path("data/test80_pool.jsonl"))
    parser.add_argument("--out", type=Path, default=Path("data/sft"))
    args = parser.parse_args()
    build(args.pools, args.labels, args.test_pool, args.out)


if __name__ == "__main__":
    main()
