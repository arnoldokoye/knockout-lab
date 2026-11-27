#!/bin/bash
#SBATCH --job-name=ko-smoke
#SBATCH --account=YOUR_ALLOCATION
#SBATCH --partition=standard
#SBATCH --gres=gpu:a100:1
#SBATCH --cpus-per-task=4
#SBATCH --mem=32G
#SBATCH --time=00:30:00
#SBATCH --output=/scratch/%u/knockout/logs/%x-%j.out
# Tiny end-to-end check: 64 training rows, 4 predictions. Also measures credit cost.
source /scratch/$USER/knockout/code/roar/env.sh
export HF_HUB_OFFLINE=1
nvidia-smi --query-gpu=name,memory.total --format=csv
python -c "import torch; assert torch.cuda.is_available(), \"no CUDA\"; print(\"cuda ok\", torch.version.cuda)"
python code/roar/train.py --model Qwen/Qwen3-1.7B --data code/data/sft --out runs/smoke --limit 64 --epochs 1
python code/roar/predict.py --model Qwen/Qwen3-1.7B --adapter runs/smoke/adapter --data code/data/sft --out preds/smoke.jsonl --limit 4
