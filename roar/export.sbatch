#!/bin/bash
#SBATCH --job-name=ko-export
#SBATCH --account=YOUR_ALLOCATION
#SBATCH --partition=standard
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=01:00:00
#SBATCH --output=/scratch/%u/knockout/logs/%x-%j.out
# usage: sbatch code/roar/export.sbatch NAME [MODEL]
#   sbatch code/roar/export.sbatch q17
#   sbatch code/roar/export.sbatch q4b Qwen/Qwen3-4B
#
# Pull and quantize on your Mac (Homebrew llama.cpp: brew install llama.cpp):
#   scp -r <user>@submit.hpc.psu.edu:/storage/work/<user>/knockout/q17-export ./out/q17-export
#   cd out/q17-export
#   llama-quantize model-f16.gguf model-q4_k_m.gguf Q4_K_M
set -euo pipefail
NAME=$1
MODEL=${2:-Qwen/Qwen3-1.7B}
source /scratch/$USER/knockout/code/roar/env.sh
export HF_HUB_OFFLINE=1
export LLAMA_CPP_DIR="$ROOT/llama.cpp"
python code/roar/export.py \
  --model "$MODEL" \
  --adapter "runs/$NAME/adapter" \
  --data code/data/sft \
  --out "runs/$NAME/export"
DEST="/storage/work/$USER/knockout/${NAME}-export"
mkdir -p "$DEST"
cp "runs/$NAME/export/prompts_test80.jsonl" "runs/$NAME/export/model-f16.gguf" "$DEST/"
ls -lh "$DEST"
