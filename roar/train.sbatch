#!/bin/bash
#SBATCH --job-name=ko-train
#SBATCH --account=YOUR_ALLOCATION
#SBATCH --partition=standard
#SBATCH --gres=gpu:a100:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=06:00:00
#SBATCH --output=/scratch/%u/knockout/logs/%x-%j.out
# usage: sbatch roar/train.sbatch NAME MODEL [extra train.py args]
#   sbatch code/roar/train.sbatch q17 Qwen/Qwen3-1.7B
#   sbatch code/roar/train.sbatch q17-1k Qwen/Qwen3-1.7B --limit 1000
set -euo pipefail
NAME=$1; MODEL=$2; shift 2
source /scratch/$USER/knockout/code/roar/env.sh
export HF_HUB_OFFLINE=1
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
nvidia-smi --query-gpu=name,memory.total --format=csv
python code/roar/train.py --model "$MODEL" --data code/data/sft --out "runs/$NAME" "$@"
python code/roar/predict.py --model "$MODEL" --adapter "runs/$NAME/adapter" --data code/data/sft --prompt short --out "preds/$NAME.jsonl"
mkdir -p /storage/work/$USER/knockout && cp -r "runs/$NAME" "preds/$NAME.jsonl" /storage/work/$USER/knockout/
