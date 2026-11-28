"""LoRA fine-tune of a small chat model on the teacher labels. Loss only on the answer tokens.

python train/train.py --model Qwen/Qwen3-1.7B --data data/sft --out runs/qwen3-1.7b
"""

import argparse
import json
import math
import time
from pathlib import Path

import torch
from peft import LoraConfig, get_peft_model
from transformers import (AutoModelForCausalLM, AutoTokenizer, Trainer, TrainingArguments,
                          set_seed)

from common import chat_text, read_jsonl


def encode(rows, tokenizer, max_len):
    examples, dropped = [], 0
    for row in rows:
        prompt = chat_text(tokenizer, row["messages"][:-1], add_generation_prompt=True)
        answer = row["messages"][-1]["content"] + tokenizer.eos_token
        p_ids = tokenizer(prompt, add_special_tokens=False)["input_ids"]
        a_ids = tokenizer(answer, add_special_tokens=False)["input_ids"]
        if len(p_ids) + len(a_ids) > max_len:
            dropped += 1
            continue
        examples.append({"input_ids": p_ids + a_ids, "labels": [-100] * len(p_ids) + a_ids})
    return examples, dropped


class Collator:
    def __init__(self, pad_id):
        self.pad_id = pad_id

    def __call__(self, batch):
        width = max(len(x["input_ids"]) for x in batch)
        ids = [x["input_ids"] + [self.pad_id] * (width - len(x["input_ids"])) for x in batch]
        labels = [x["labels"] + [-100] * (width - len(x["labels"])) for x in batch]
        mask = [[1] * len(x["input_ids"]) + [0] * (width - len(x["input_ids"])) for x in batch]
        return {"input_ids": torch.tensor(ids), "labels": torch.tensor(labels),
                "attention_mask": torch.tensor(mask)}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model", default="Qwen/Qwen3-1.7B")
    ap.add_argument("--data", type=Path, default=Path("data/sft"))
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--epochs", type=float, default=2)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--batch", type=int, default=4)
    ap.add_argument("--accum", type=int, default=4)
    ap.add_argument("--max-len", type=int, default=4096)
    ap.add_argument("--limit", type=int, help="use only the first N training rows (learning curve)")
    ap.add_argument("--val-limit", type=int, help="use only the first N validation rows")
    ap.add_argument("--cpu", action="store_true", help="force CPU (local dry runs)")
    ap.add_argument("--seed", type=int, default=20261120)
    args = ap.parse_args()
    set_seed(args.seed)
    gpu = torch.cuda.is_available() and not args.cpu

    tokenizer = AutoTokenizer.from_pretrained(args.model)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    train_rows = read_jsonl(args.data / "train.jsonl")[: args.limit]
    train, dropped_train = encode(train_rows, tokenizer, args.max_len)
    val, dropped_val = encode(read_jsonl(args.data / "val.jsonl")[: args.val_limit], tokenizer, args.max_len)
    print(f"train {len(train)} (dropped {dropped_train} over {args.max_len} tokens), "
          f"val {len(val)} (dropped {dropped_val})", flush=True)

    model = AutoModelForCausalLM.from_pretrained(
        args.model, dtype=torch.bfloat16 if gpu else torch.float32)
    getattr(model, "activation_checkpointing_enable", model.gradient_checkpointing_enable)()
    model.enable_input_require_grads()
    model = get_peft_model(model, LoraConfig(
        r=args.rank, lora_alpha=2 * args.rank, lora_dropout=0.05, task_type="CAUSAL_LM",
        target_modules="all-linear"))
    model.print_trainable_parameters()

    steps = math.ceil(len(train) / (args.batch * args.accum)) * args.epochs
    targs = TrainingArguments(
        output_dir=str(args.out / "checkpoints"), num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch, per_device_eval_batch_size=args.batch,
        gradient_accumulation_steps=args.accum, learning_rate=args.lr,
        lr_scheduler_type="cosine", warmup_steps=max(1, int(0.03 * steps)), weight_decay=0.0,
        logging_steps=10, eval_strategy="epoch", save_strategy="epoch", save_total_limit=1,
        bf16=gpu, report_to=[], seed=args.seed, train_sampling_strategy="group_by_length",
        remove_unused_columns=False, use_cpu=args.cpu, dataloader_num_workers=2 if gpu else 0)
    trainer = Trainer(model=model, args=targs, train_dataset=train, eval_dataset=val,
                      data_collator=Collator(tokenizer.pad_token_id))
    start = time.time()
    trainer.train()
    metrics = trainer.evaluate()
    args.out.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(args.out / "adapter")
    tokenizer.save_pretrained(args.out / "adapter")
    summary = {"model": args.model, "train_rows": len(train), "val_rows": len(val),
               "dropped_train": dropped_train, "epochs": args.epochs, "lr": args.lr,
               "rank": args.rank, "effective_batch": args.batch * args.accum,
               "eval_loss": metrics.get("eval_loss"),
               "eval_ppl": math.exp(metrics["eval_loss"]) if "eval_loss" in metrics else None,
               "train_minutes": round((time.time() - start) / 60, 1),
               "log": trainer.state.log_history}
    (args.out / "train_summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps({k: v for k, v in summary.items() if k != "log"}), flush=True)


if __name__ == "__main__":
    main()
