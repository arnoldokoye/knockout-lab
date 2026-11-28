"""Merge a LoRA adapter into the base model on CPU, render test80 prompts, and convert to f16 GGUF.

LLAMA_CPP_DIR=/scratch/$USER/knockout/llama.cpp \
  python code/roar/export.py --model Qwen/Qwen3-1.7B --adapter runs/q17/adapter --out runs/q17/export
"""

import argparse
import gc
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer

from common import chat_text, read_jsonl


def _fmt_bytes(num_bytes: int) -> str:
    if num_bytes >= 1024**3:
        return f"{num_bytes / 1024**3:.2f} GiB"
    return f"{num_bytes / 1024**2:.1f} MiB"


def _dir_size(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model", default="Qwen/Qwen3-1.7B")
    ap.add_argument("--adapter", type=Path, required=True)
    ap.add_argument("--data", type=Path, default=Path("code/data/sft"))
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    llama_cpp_dir = os.environ.get("LLAMA_CPP_DIR")
    if not llama_cpp_dir:
        raise SystemExit("error: LLAMA_CPP_DIR environment variable is not set")
    converter = Path(llama_cpp_dir) / "convert_hf_to_gguf.py"
    if not converter.is_file():
        raise SystemExit(f"error: converter not found: {converter}")
    if not args.adapter.exists():
        raise SystemExit(f"error: adapter path not found: {args.adapter}")

    prompts_json = args.data / "prompts.json"
    test80_path = args.data / "test80.jsonl"
    for required in (prompts_json, test80_path):
        if not required.is_file():
            raise SystemExit(f"error: data file not found: {required}")

    t_total = time.monotonic()
    args.out.mkdir(parents=True, exist_ok=True)
    merged_dir = args.out / "merged"

    # 1. Load base model in bfloat16 on CPU, merge LoRA, save safetensors + tokenizer.
    t0 = time.monotonic()
    tokenizer = AutoTokenizer.from_pretrained(args.model)
    model = AutoModelForCausalLM.from_pretrained(args.model, dtype=torch.bfloat16)
    model = PeftModel.from_pretrained(model, str(args.adapter)).merge_and_unload()
    merged_dir.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(merged_dir, safe_serialization=True)
    tokenizer.save_pretrained(merged_dir)
    print(
        f"merged -> {merged_dir} ({_fmt_bytes(_dir_size(merged_dir))}, "
        f"{time.monotonic() - t0:.1f}s)",
        flush=True,
    )

    # Free model weights before invoking the GGUF converter to stay within 32G CPU RAM.
    del model
    gc.collect()

    # 2. Render the 80 test prompts exactly as roar/predict.py does with --prompt short.
    t0 = time.monotonic()
    system = json.loads(prompts_json.read_text(encoding="utf-8"))["short"]
    rows = read_jsonl(test80_path)
    prompts_out = args.out / "prompts_test80.jsonl"
    with prompts_out.open("w", encoding="utf-8") as stream:
        for row in rows:
            prompt = chat_text(
                tokenizer,
                [{"role": "system", "content": system}, {"role": "user", "content": row["user"]}],
                True,
            )
            stream.write(json.dumps({"id": row["id"], "prompt": prompt}, ensure_ascii=False) + "\n")
    print(
        f"prompts -> {prompts_out} ({len(rows)} rows, {_fmt_bytes(prompts_out.stat().st_size)}, "
        f"{time.monotonic() - t0:.1f}s)",
        flush=True,
    )

    # 3. Convert merged HuggingFace directory to f16 GGUF.
    t0 = time.monotonic()
    gguf_out = args.out / "model-f16.gguf"
    cmd = [
        sys.executable,
        str(converter),
        str(merged_dir),
        "--outtype",
        "f16",
        "--outfile",
        str(gguf_out),
    ]
    subprocess.run(cmd, check=True)
    if not gguf_out.is_file() or gguf_out.stat().st_size == 0:
        raise SystemExit(f"error: converter did not produce a non-empty GGUF at {gguf_out}")
    print(
        f"gguf -> {gguf_out} ({_fmt_bytes(gguf_out.stat().st_size)}, "
        f"{time.monotonic() - t0:.1f}s)",
        flush=True,
    )
    print(f"export complete in {time.monotonic() - t_total:.1f}s", flush=True)


if __name__ == "__main__":
    main()
