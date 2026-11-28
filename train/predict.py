"""Label the 80 answer-key postings with a base model (zero-shot) or base + LoRA adapter.

python train/predict.py --model Qwen/Qwen3-1.7B --adapter runs/x/adapter --prompt short --out preds/x.jsonl
python train/predict.py --model Qwen/Qwen3-1.7B --prompt full --out preds/zeroshot.jsonl
Writes {"id", "raw", "labels" (parsed JSON or null), "seconds"} per posting.
"""

import argparse
import json
import time
from pathlib import Path

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

from common import chat_text, read_jsonl


def parse(raw):
    text = raw.strip()
    if "</think>" in text:
        text = text.split("</think>", 1)[1]
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        value = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model", default="Qwen/Qwen3-1.7B")
    ap.add_argument("--adapter", type=Path)
    ap.add_argument("--data", type=Path, default=Path("data/sft"))
    ap.add_argument("--prompt", choices=("short", "full"), default="short")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--max-new", type=int, default=1200)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--cpu", action="store_true", help="force CPU (local dry runs)")
    args = ap.parse_args()
    gpu = torch.cuda.is_available() and not args.cpu
    system = json.loads((args.data / "prompts.json").read_text())[args.prompt]

    tokenizer = AutoTokenizer.from_pretrained(args.model, padding_side="left")
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    model = AutoModelForCausalLM.from_pretrained(
        args.model, dtype=torch.bfloat16 if gpu else torch.float32)
    if args.adapter:
        from peft import PeftModel
        model = PeftModel.from_pretrained(model, str(args.adapter)).merge_and_unload()
    model.to("cuda" if gpu else "cpu").eval()

    rows = read_jsonl(args.data / "test80.jsonl")[: args.limit]
    prompts = [chat_text(tokenizer, [{"role": "system", "content": system},
                                     {"role": "user", "content": row["user"]}], True) for row in rows]
    order = sorted(range(len(rows)), key=lambda i: len(prompts[i]))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    results = {}
    for b in range(0, len(order), args.batch):
        idx = order[b:b + args.batch]
        enc = tokenizer([prompts[i] for i in idx], return_tensors="pt", padding=True,
                        add_special_tokens=False).to(model.device)
        start = time.time()
        with torch.no_grad():
            out = model.generate(**enc, max_new_tokens=args.max_new, do_sample=False,
                                 pad_token_id=tokenizer.pad_token_id)
        secs = (time.time() - start) / len(idx)
        for k, i in enumerate(idx):
            raw = tokenizer.decode(out[k][enc["input_ids"].shape[1]:], skip_special_tokens=True)
            results[rows[i]["id"]] = {"id": rows[i]["id"], "raw": raw, "labels": parse(raw),
                                      "seconds": round(secs, 3)}
        print(f"{min(b + args.batch, len(order))}/{len(order)} done", flush=True)
    with args.out.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(results[row["id"]], ensure_ascii=False) + "\n")
    ok = sum(r["labels"] is not None for r in results.values())
    print(f"parsed {ok}/{len(rows)} -> {args.out}", flush=True)


if __name__ == "__main__":
    main()
