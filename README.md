# knockout-lab

Build a hand-labeled, time-split set of entry-level job postings and measure
how well an existing regex extractor identifies explicit eligibility
requirements. Labels use six typed fields and cite verbatim evidence.
See [the schema](SCHEMA.md) and [the labeling guide](LABELING_GUIDE.md).

The project plan is gold set → regex baseline → teacher baselines → LoRA
supervised fine-tuning on 0.6B–4B models → a quantized local model → an
optional Jobhunt backend.

## Local workflow

Project code uses the Python 3.14 standard library. Run commands from the
repository root. The test suite uses pytest.

1. Sample the gold pool and check its manifest.

   ```sh
   python3.14 -m scripts.sample_gold --seed 20261119
   ```

   The sampler defaults to `~/internship-hunter/data/jobs.db`. To use a
   different local jobs database, pass `--db PATH`. It writes
   `data/gold_pool.jsonl` and `data/gold_pool_manifest.json`.

2. To exercise pre-labeling locally, use a synthetic pool and a separate
   output file. The fake backend returns empty labels deterministically.

   ```sh
   python3.14 -m scripts.prelabel --backend fake --pool data/synthetic_pool.jsonl --output data/fake_prelabels.jsonl --limit 10
   ```

   The optional `claude` and `codex` backends require explicit approval to
   send posting text to their respective model services. The script skips
   blind rows, caches successful calls, and defaults to writing
   `data/prelabels.jsonl`. Rerun the same command to resume.

3. Start the labeler and open `http://127.0.0.1:8765`.

   ```sh
   python3.14 -m labeler --port 8765
   ```

   Click a field to focus it, select an excerpt, and press **Q** to attach
   it. Press **N** or **P** to jump between highlights. Use **Ctrl/⌘+Enter**
   to save and advance, **S** to skip, or **U** for an unusable posting.
   The server appends decisions to `data/labels.jsonl`. Evaluation uses
   the latest decision for each ID.

4. Generate regex predictions, then evaluate against saved labels.

   ```sh
   python3.14 -m knockout.baselines.regex_vetoes
   python3.14 -m scripts.evaluate --pred out/regex_predictions.jsonl --gold data/labels.jsonl --split test
   ```

   The adapter defaults to `~/jobhunt-build/out`. Use `--jobhunt-path PATH`
   for another checkout. The evaluator reads `data/gold_pool.jsonl` for
   split and evidence text. It reports per-field metrics and decision
   accuracy for the sample profile, with bootstrap intervals for the
   overall, blind, and prefilled cohorts. A different profile can be
   supplied with `--profile PATH`.

5. Run the tests and history scan.

   ```sh
   .venv/bin/python -m pytest -q
   gitleaks detect --no-banner --source .
   ```

## Gold review workflow

1. Label the blind postings from scratch.

   ```sh
   .venv/bin/python -m labeler --queue blind
   ```

2. Stop the blind server. Build the review plan from the two pre-label sets,
   then start the review queue at the same URL. Keep the same plan through
   review and merge so saved option numbers map back to the original sources.

   ```sh
   .venv/bin/python -m scripts.build_review --pool data/gold_pool.jsonl --a data/prelabels_v3.jsonl --b-glob 'data/claude_label/out/batch*.jsonl' --out data/review_plan.json --audit-rate 0.15 --seed 20261119
   .venv/bin/python -m labeler --queue review
   ```

   The queue shows the number of fields still to review. Confirmed fields
   have an **Edit** button. Fill blank cards from the posting. For cards
   with options, choose and edit either option or enter a label manually.
   Both queues append to `data/labels.jsonl`.

3. Merge into the final gold set.

   ```sh
   .venv/bin/python -m scripts.merge_gold --pool data/gold_pool.jsonl --plan data/review_plan.json --labels data/labels.jsonl --out data/gold.jsonl
   ```

   The merge prefers saved labels and fills untouched confirmed fields from
   the plan. It lists incomplete postings it leaves out and reports audit
   agreement and option picks by source.

## Privacy

The sampler opens SQLite in read-only mode. It reads only the
`jobs` columns `id`, `title`, `company`, `location`, `job_url`, `source`,
`description`, `date_found`, and `date_posted`. It leaves the source
database and upstream projects untouched. Inputs, posting text,
labels, and predictions stay in ignored `data/` and `out/` directories.
Use synthetic postings in tests and documentation. Keep personal
information, credentials, and environment files out of the repository.
The labeler binds to loopback, and sampling, labeling, and regex scoring
run locally. The fake backend is the only pre-label backend exercised
during tests.
