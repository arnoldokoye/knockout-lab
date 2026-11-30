# knockout-lab

This project fine-tunes a 1.7B open model (`Qwen/Qwen3-1.7B`, LoRA) to extract six job-posting eligibility ("knockout") fields as JSON with verbatim quotes. On an 80-posting time-split test set (480 fields), the fine-tuned model reaches 88.8% field accuracy, up from 56.9% for a regex baseline and 50.0% for the same model untrained. The teacher model (GPT-6.1 Terra) scores 94.8%.

The 4-bit GGUF build (3.3 GB to 1.0 GB, 86.9% accuracy) runs on AWS Lambda (arm64) at about 19x lower cost per posting than an Opus-class API call. See [What it extracts](#what-it-extracts) for sample output, [Deployment](#deployment) for the Lambda setup, and [Reproduce](#reproduce) to run the tests locally.

## Results

Evaluated on 80 held-out postings (480 fields) with `scripts/score_preds.py`. `full` is field-level exact accuracy under lenient rules; `status` is `stated` / `not_stated` / `unclear` accuracy.

| model | valid JSON | full | status |
| --- | --- | --- | --- |
| regex baseline (knockout.baselines.regex_vetoes) | 80/80 | 56.9% | 61.9% |
| always "not_stated" floor | - | 53.1% | - |
| Qwen3-1.7B zero-shot (zs17) | 4/80 | 50.0% | 50.0% |
| Qwen3-1.7B LoRA, 1,000 rows (q17-1k) | 80/80 | 80.6% | 89.0% |
| Qwen3-1.7B LoRA, 4,286 rows (q17) | 80/80 | 88.8% | 93.5% |
| q17 quantized to 4-bit GGUF (q17-q4, CPU-ready) | 80/80 | 86.9% | 93.1% |
| Qwen3-4B LoRA, 4,286 rows (q4b) | 80/80 | 91.0% | 95.2% |
| Teacher GPT-6.1 Terra | 80/80 | 94.8% | 96.9% |
| GPT-6.2 Sol (*helped build the answer key, so inflated) | 80/80 | 96.2% | 97.1% |

Scaling training data from 1,000 rows (`q17-1k`) to 4,286 rows (`q17`) raised `full` accuracy from 80.6% to 88.8%. Moving from the 1.7B to the 4B base model on the same data raised it to 91.0%, which is 3.8 points below the teacher. The 4B run used batch 2 with 8 accumulation steps (same effective batch 16) to fit in 40 GB.

Per-field correct out of 80:

| model | degree | gpa_minimum | graduation_window | sponsorship | citizenship_or_clearance | term |
| --- | --- | --- | --- | --- | --- | --- |
| regex | 11 | 70 | 46 | 54 | 66 | 26 |
| zs17 | 2 | 64 | 36 | 51 | 63 | 24 |
| q17-1k | 40 | 79 | 60 | 76 | 71 | 61 |
| q17 | 64 | 79 | 65 | 78 | 74 | 66 |
| q17-q4 | 60 | 79 | 64 | 78 | 72 | 64 |
| q4b | 67 | 80 | 67 | 77 | 75 | 71 |
| Terra | 69 | 80 | 75 | 79 | 76 | 76 |
| Sol | 76 | 80 | 75 | 80 | 75 | 76 |

## What it extracts

Each prediction is one JSON object with six keys. Every key has four fields: `status` (`stated`, `not_stated`, or `unclear`), `value`, `strength` (`required`, `preferred`, or `null`), and `quotes` (case-sensitive verbatim substrings from the posting title or body). See [SCHEMA.md](SCHEMA.md) and [LABELING_GUIDE.md](LABELING_GUIDE.md) for the full specification.

- `degree`: minimum level (`none`, `associate`, `bachelor`, `master`, `phd`), `kind` (`enrolled_in`, `earned`, `either`), and explicitly named majors (`fields`).
- `gpa_minimum`: numeric floor from 0 to 4 on a 4.0 scale. In the downstream tool, GPA is recorded as information and is never used as an automatic disqualifier.
- `graduation_window`: inclusive `YYYY-MM` bounds (`earliest`, `latest`), either nullable.
- `sponsorship`: `"not_available"` or `"available"` when stated.
- `citizenship_or_clearance`: `us_citizen_required` (boolean), `clearance` (`none`, `required`, `obtainable`, or `null`), and `other` for residency or legal-status limits.
- `term`: `season` (`spring`, `summer`, `fall`, `winter`, `year_round`), `year`, `start` (`YYYY-MM`), and `duration_weeks`.

Example output shape (invented values):

```json
{
  "degree": {
    "status": "stated",
    "value": {"min_level": "bachelor", "kind": "enrolled_in", "fields": ["Computer Science"]},
    "strength": "required",
    "quotes": ["Currently pursuing a BS in Computer Science."]
  },
  "gpa_minimum": {"status": "not_stated", "value": null, "strength": null, "quotes": []},
  "graduation_window": {
    "status": "stated",
    "value": {"earliest": "2027-05", "latest": "2027-12"},
    "strength": "required",
    "quotes": ["Graduating between May 2027 and December 2027."]
  },
  "sponsorship": {
    "status": "stated",
    "value": "not_available",
    "strength": "required",
    "quotes": ["Must be authorized to work without sponsorship."]
  },
  "citizenship_or_clearance": {"status": "not_stated", "value": null, "strength": null, "quotes": []},
  "term": {
    "status": "stated",
    "value": {"season": "summer", "year": 2027, "start": "2027-06", "duration_weeks": 10},
    "strength": null,
    "quotes": ["10-week Summer 2027 internship starting June 2027."]
  }
}
```

## Method

**Data and time split.** Public job postings came from my own job-search tracker. Posting text is not redistributed (`data/` and `out/` are gitignored). The training pool contains postings before 2026-10-09. The test set contains 80 postings from 2026-10-09 to 2026-11-19, 65 of which are Workday postings. Training postings came mostly from job aggregators, while the test set came from company ATS career sites.

**Answer key.** `data/gold.jsonl` (80 postings x 6 fields = 480 fields) is model-built and human-audited on a small sample. Two independent model label sets (Claude Opus and GPT-6.2 Sol) were compared. The 72 disagreeing fields plus 15 re-check fields were settled by GPT-6.2 Astra (high reasoning) in a sealed setup. I made 4 labeling-rule rulings (added to [LABELING_GUIDE.md](LABELING_GUIDE.md)) and ran a blind 20-field spot check. My first pass matched the key on 10 of 20 fields. After I checked each difference against the posting and the guide, I found the key was right on about 17 of 20. I corrected 15 fields in `gold_overrides.json`.

**Teacher labels.** GPT-6.1 Terra (low reasoning) labeled 4,514 of 4,539 training-pool postings with 0 invalid outputs. Model calls ran sealed with a fresh temporary config, tools disabled, and a prompt-input leak check that fails closed. See [knockout/sealed_codex.py](knockout/sealed_codex.py).

**SFT dataset.** `scripts/make_sft.py` splits the 4,514 teacher-labeled postings into 4,288 train and 226 validation rows (5% held out). Dropping 2 training rows over 4,096 tokens leaves 4,286 rows. Median length is about 952 tokens per example. Fine-tuned models use a one-line system prompt (`short`); the zero-shot baseline uses the full labeling instructions (`full`). Both receive the same keyword-filtered posting excerpts.

**Training.** `q17` fine-tunes `Qwen/Qwen3-1.7B` with LoRA (`r=16`, `alpha=32`, dropout `0.05`, all linear layers), cosine LR `2e-4`, 3% warmup, 2 epochs, effective batch size 16, `bf16`, gradient checkpointing, and group-by-length sampling. Training loss is computed only on assistant output tokens. On one NVIDIA A100 40GB on Penn State's ROAR cluster, `q17` ran in 26.7 minutes to a final validation loss of 0.0152. Inference takes 1.86 s per posting at batch size 8. The smoke test plus 3 jobs used about 0.15 cluster compute credits.

**Scoring.** `scripts/score_preds.py` scores each prediction file against `data/gold.jsonl`:
- Any prediction that fails JSON parsing or breaks the schema counts as all six fields `not_stated`. That matches what a downstream filter sees.
- Quotes that do not appear verbatim in the posting title or text are removed, and any affected stated field is downgraded to `unclear` via `scripts.prelabel.sanitize_labels`.
- `status` checks whether the predicted `status` matches the answer key.
- `full` checks `status`, `value`, and `strength` under lenient rules (`scripts.score_vs_reference.same(..., lenient=True)`): `strength` checks only `preferred` vs non-preferred (`required` and `null` both bind), numeric GPAs compare as floats, `degree.fields` compares as a lowercase set, and `citizenship_or_clearance.other` checks presence vs absence.

## Error analysis

Across the 480 test fields, `q17` got 54 fields wrong:
- 37 where the student was wrong and the teacher was right.
- 10 where the student copied a teacher mistake.
- 7 where student and teacher were wrong in different ways.

The student beat the teacher on 8 fields. The net gap to GPT-6.1 Terra is 29 fields.

The weakest fields for `q17` are `degree` (64/80), `graduation_window` (65/80), and `term` (66/80). Degree misses cluster around three issues: `earned` vs `enrolled_in` kind, which majors belong in `fields`, and `unclear` vs `stated`.

## Limitations

- **Distribution shift.** Training postings came mostly from job aggregators before 2026-10-09; the test set came from company ATS career sites (65/80 Workday) after 2026-10-09.
- **Model-built answer key.** `data/gold.jsonl` is 80 postings built by models and audited by a human on a 20-field blind sample. GPT-6.2 Sol helped build the key, so its 96.2% score is inflated.
- **Zero-shot format failure.** Untrained `Qwen3-1.7B` produced valid schema JSON on only 4 of 80 postings. Its 50.0% score reflects format failure; a fairer zero-shot baseline with constrained JSON decoding is future work.
- **Data and weights.** Job posting text (`data/`, `out/`) is not redistributed, and fine-tuned weights are not published yet.

## Reproduce

`data/` and `out/` are gitignored and absent from the repository. Bring your own SQLite jobs database or synthetic pool to run the pipeline. Core code uses Python 3.14. Training uses Python 3.12 with PyTorch, Transformers, PEFT, and Accelerate on one CUDA GPU.

Local tests, synthetic pre-labeling, labeler UI, and regex baseline:

```sh
.venv/bin/python -m pytest -q
python3.14 -m scripts.prelabel --backend fake --pool data/synthetic_pool.jsonl --output data/fake_prelabels.jsonl --limit 10
python3.14 -m labeler --port 8765
python3.14 -m knockout.baselines.regex_vetoes
python3.14 -m scripts.evaluate --pred out/regex_predictions.jsonl --gold data/labels.jsonl --split test
```

Build the chat-format SFT files locally (no GPU):

```sh
python3.14 -m scripts.make_sft
```

Train, predict, and run the zero-shot baseline on a CUDA GPU (one A100 40GB was used here). Copy `train/` and `data/sft/` to the GPU machine:

```sh
python3.12 -m venv .venv-train && . .venv-train/bin/activate
pip install -r train/requirements.txt
python train/train.py --model Qwen/Qwen3-1.7B --data data/sft --out runs/q17
python train/predict.py --model Qwen/Qwen3-1.7B --adapter runs/q17/adapter --data data/sft --prompt short --out preds/q17.jsonl
python train/train.py --model Qwen/Qwen3-1.7B --data data/sft --out runs/q17-1k --limit 1000
python train/train.py --model Qwen/Qwen3-4B --data data/sft --out runs/q4b --batch 2 --accum 8
python train/predict.py --model Qwen/Qwen3-1.7B --data data/sft --prompt full --out preds/zs17.jsonl
```

Add `--limit 64 --epochs 1` to `train.py` for a quick smoke test. On a 40 GB GPU, the 4B model needs `--batch 2 --accum 8` (same effective batch of 16).

Score prediction files against the answer key:

```sh
python -m scripts.score_preds data/gold.jsonl preds/*.jsonl
```

Rebuild the answer key from two pre-label sets (review queue, then merge):

```sh
.venv/bin/python -m scripts.build_review --pool data/gold_pool.jsonl --a data/prelabels_v3.jsonl --b-glob 'data/claude_label/out/batch*.jsonl' --out data/review_plan.json --audit-rate 0.15 --seed 20261119
.venv/bin/python -m labeler --queue review
.venv/bin/python -m scripts.merge_gold --pool data/gold_pool.jsonl --plan data/review_plan.json --labels data/labels.jsonl --out data/gold.jsonl
```

### Quantized CPU model

Merge the adapter, render the 80 test prompts, and convert to f16 GGUF with llama.cpp's converter. This runs on CPU:

```sh
git clone https://github.com/ggml-org/llama.cpp
pip install ./llama.cpp/gguf-py sentencepiece protobuf
LLAMA_CPP_DIR=llama.cpp python train/export.py --model Qwen/Qwen3-1.7B --adapter runs/q17/adapter --data data/sft --out runs/q17/export
```

Quantize to 4-bit with `llama-quantize` (Homebrew `llama.cpp`, or build that target from the clone). It needs about 4 GB of free disk:

```sh
llama-quantize runs/q17/export/model-f16.gguf model/model.gguf Q4_K_M
```

Serve, evaluate, and score locally on macOS (Homebrew `llama.cpp`):

```sh
llama-server -m model/model.gguf -c 4096 -np 1
python -m scripts.eval_gguf --prompts runs/q17/export/prompts_test80.jsonl --out preds/q17-q4.jsonl
python -m scripts.score_preds data/gold.jsonl preds/q17-q4.jsonl
```

Q4_K_M shrinks the model from 3.3 GB to 1.0 GB and costs 1.9 points of `full` accuracy (88.8% to 86.9%); 429 of 480 fields are identical to the full-precision run. On an 8 GB M2 MacBook Pro under memory pressure it averaged 15.5 s per posting (median 14.8 s).

## Privacy

The sampler opens the source SQLite database read-only and reads only posting
columns (id, title, company, location, URL, source, description, dates).
Posting text, labels and predictions stay in the ignored `data/` and `out/`
folders. Tests and docs use synthetic postings. The labeler binds to loopback.
Pre-labeling with a hosted model sends posting text to that provider, so it
runs only with explicit approval; tests use the offline `fake` backend.

## Deployment

The 4-bit model runs on AWS Lambda (us-east-2) as an arm64 container image built from [deploy/](deploy/). A Function URL accepts a posting's title and text and returns the six fields as JSON. POST requests need a demo key, and concurrency is capped at 2.

| Measure | Value |
| --- | --- |
| Image | 1.49 GB compressed (llama-cpp-python 0.3.38 built for Graviton2 with dotprod and fp16) |
| Memory | 3,008 MB configured, 2,741 MB peak |
| Cold start | 91 s for the first request |
| Warm request | 21.5 s model time, 23 s end to end, on the synthetic sample posting |
| Cost | about 69 GB-seconds per warm request, so Lambda's monthly free tier covers roughly 5,800 requests |

The deployed function returned the same labels as the local Lambda emulator on the sample posting. Building llama.cpp for baseline armv8 instead of Graviton2 made the same request about 9 times slower in local testing.

## What I learned

The main thing I learned was how to measure a model before and after training. I froze an 80-posting test set from a later time window first, built the answer key, and scored every model with the same script, so each change came with a number. Untrained, `Qwen3-1.7B` scored 50.0% and produced valid JSON on only 4 of 80 postings. After fine-tuning on 4,286 teacher-labeled postings it scored 88.8%, about 32 points above the regex baseline and 6 points below the teacher model that labeled its data. The 4B model closed that gap to under 4 points.

I also learned where the tradeoffs sit. Going from 1,000 to 4,286 training rows was worth about 8 points. Quantizing to 4-bit cut the model to a third of its size for about 2 points, and that is what made it small enough to run on AWS Lambda.

## Status and next steps

Model weights are not published yet. Work in progress and planned next steps:

- **More Lambda memory.** New AWS accounts are capped at 3,008 MB. At 10,240 MB Lambda allocates 6 vCPUs, which should cut warm latency.
- **Active learning.** Label and train on about 1,400 unused ATS postings from companies absent from the test set.
- **Integration.** Use the model to check eligibility in [jobhunt](https://github.com/arnoldokoye/jobhunt), my job-application tool.
