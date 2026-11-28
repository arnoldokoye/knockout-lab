"""Evaluate a quantized GGUF model via a local llama-server and write predictions for score_preds.py.

Full local flow (macOS with Homebrew llama.cpp):
  brew install llama.cpp
  llama-quantize out/q17-export/model-f16.gguf out/q17-export/model-q4_k_m.gguf Q4_K_M
  llama-server -m out/q17-export/model-q4_k_m.gguf -c 4096 -t <threads>
  python -m scripts.eval_gguf --prompts out/q17-export/prompts_test80.jsonl --out data/roar/preds/q17-q4.jsonl
  python -m scripts.score_preds data/gold.jsonl data/roar/preds/q17-q4.jsonl
"""

import argparse
import json
import time
import urllib.request
from pathlib import Path


# Copied verbatim from roar/predict.py: roar/predict.py imports torch at module level,
# so importing it here would break this stdlib-only local evaluator.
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


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def complete(url: str, prompt: str, *, n_predict: int = 1200, timeout: float = 300.0) -> str:
    endpoint = url.rstrip("/") + "/completion"
    payload = json.dumps({
        "prompt": prompt,
        "temperature": 0,
        "n_predict": n_predict,
        "cache_prompt": False,
    }).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    if not isinstance(body, dict) or not isinstance(body.get("content"), str):
        raise ValueError(f"unexpected llama-server response: {body!r}")
    return body["content"]


def evaluate(
    prompts_path: Path,
    out_path: Path,
    url: str = "http://127.0.0.1:8080",
    *,
    n_predict: int = 1200,
    limit: int | None = None,
    timeout: float = 300.0,
) -> list[dict]:
    rows = read_jsonl(prompts_path)[:limit]
    done: dict[str, dict] = {}
    if out_path.exists():
        for rec in read_jsonl(out_path):
            done[rec["id"]] = rec

    out_path.parent.mkdir(parents=True, exist_ok=True)
    total = len(rows)

    # Append each completed row immediately so an interrupted run can resume cleanly.
    with out_path.open("a", encoding="utf-8") as stream:
        for idx, row in enumerate(rows, 1):
            pid = row["id"]
            if pid in done:
                print(f"{idx}/{total} id={pid} skipped (cached)", flush=True)
                continue
            started = time.monotonic()
            raw = complete(url, row["prompt"], n_predict=n_predict, timeout=timeout)
            secs = round(time.monotonic() - started, 3)
            rec = {"id": pid, "raw": raw, "labels": parse(raw), "seconds": secs}
            done[pid] = rec
            stream.write(json.dumps(rec, ensure_ascii=False) + "\n")
            stream.flush()
            status = "ok" if rec["labels"] is not None else "unparsed"
            print(f"{idx}/{total} id={pid} {status} {secs:.3f}s", flush=True)

    # Rewrite in exact input order (handles resumed runs whose existing rows were partial/reordered).
    ordered = [done[row["id"]] for row in rows]
    tmp_path = out_path.with_suffix(out_path.suffix + ".tmp")
    with tmp_path.open("w", encoding="utf-8") as stream:
        for rec in ordered:
            stream.write(json.dumps(rec, ensure_ascii=False) + "\n")
    tmp_path.replace(out_path)

    ok = sum(rec["labels"] is not None for rec in ordered)
    mean_sec = (sum(rec["seconds"] for rec in ordered) / total) if total else 0.0
    print(f"parsed {ok}/{total}, mean {mean_sec:.3f}s/posting -> {out_path}", flush=True)
    return ordered


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--prompts", type=Path, required=True, help="prompts_test80.jsonl path")
    ap.add_argument("--out", type=Path, required=True, help="output predictions jsonl path")
    ap.add_argument("--url", default="http://127.0.0.1:8080", help="llama-server base URL")
    ap.add_argument("--n-predict", type=int, default=1200)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--timeout", type=float, default=300.0)
    args = ap.parse_args(argv)
    evaluate(
        args.prompts,
        args.out,
        url=args.url,
        n_predict=args.n_predict,
        limit=args.limit,
        timeout=args.timeout,
    )


if __name__ == "__main__":
    main()
