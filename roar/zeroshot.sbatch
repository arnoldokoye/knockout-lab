#!/bin/bash
#SBATCH --job-name=ko-zeroshot
#SBATCH --account=YOUR_ALLOCATION
#SBATCH --partition=standard
#SBATCH --gres=gpu:a100:1
#SBATCH --cpus-per-task=4
#SBATCH --mem=48G
#SBATCH --time=02:00:00
#SBATCH --output=/scratch/%u/knockout/logs/%x-%j.out
# usage: sbatch code/roar/zeroshot.sbatch NAME MODEL   (base model, full labeling prompt, no training)
set -euo pipefail
NAME=$1; MODEL=$2
source /scratch/$USER/knockout/code/roar/env.sh
export HF_HUB_OFFLINE=1
python code/roar/predict.py --model "$MODEL" --data code/data/sft --prompt full --out "preds/$NAME.jsonl"
mkdir -p /storage/work/$USER/knockout && cp "preds/$NAME.jsonl" /storage/work/$USER/knockout/
