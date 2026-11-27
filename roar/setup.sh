#!/bin/bash
# One-time setup on the ROAR login node: Python env + caches on /scratch (home is too small).
set -euo pipefail
ROOT=/scratch/$USER/knockout
mkdir -p "$ROOT"/{hf,pip,runs,preds,logs}
module load python/3.12.12
python -m venv "$ROOT/venv"
source "$ROOT/venv/bin/activate"
export PIP_CACHE_DIR="$ROOT/pip"
pip install --upgrade pip
# Versions match the local dry run (2026-11-20).
pip install torch==2.15.0 transformers==5.23.0 peft==0.22.0 accelerate==1.16.0
export HF_HOME="$ROOT/hf"
# Download weights here: GPU nodes may lack internet.
for m in Qwen/Qwen3-1.7B Qwen/Qwen3-4B; do
  python -c "import sys; from huggingface_hub import snapshot_download; print(snapshot_download(sys.argv[1]))" "$m"
done
python -c "import torch, transformers, peft; print('torch', torch.__version__, 'transformers', transformers.__version__, 'peft', peft.__version__)"
echo "setup done: $ROOT"
