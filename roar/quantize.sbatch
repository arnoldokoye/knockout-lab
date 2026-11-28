#!/bin/bash
#SBATCH --job-name=ko-quant
#SBATCH --account=YOUR_ALLOCATION
#SBATCH --partition=standard
#SBATCH --cpus-per-task=8
#SBATCH --mem=16G
#SBATCH --time=00:45:00
#SBATCH --output=/scratch/%u/knockout/logs/%x-%j.out
# usage: sbatch code/roar/quantize.sbatch NAME [TYPE]
#   sbatch code/roar/quantize.sbatch q17 Q4_K_M
# Builds llama-quantize from the llama.cpp checkout made by setup_llamacpp.sh,
# then writes /storage/work/$USER/knockout/NAME-export/model-<type>.gguf.
set -euo pipefail
NAME=${1:-q17}
TYPE=${2:-Q4_K_M}
ROOT=/scratch/$USER/knockout
L="$ROOT/llama.cpp"
module load cmake 2>/dev/null || true
module load gcc 2>/dev/null || true
BIN="$L/build/bin/llama-quantize"
if [[ ! -x "$BIN" ]]; then
  cmake -S "$L" -B "$L/build" -DCMAKE_BUILD_TYPE=Release -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF
  cmake --build "$L/build" --target llama-quantize -j "${SLURM_CPUS_PER_TASK:-8}"
fi
DEST="/storage/work/$USER/knockout/${NAME}-export"
OUT="$DEST/model-$(echo "$TYPE" | tr '[:upper:]' '[:lower:]').gguf"
"$BIN" "$DEST/model-f16.gguf" "$OUT.tmp" "$TYPE" "${SLURM_CPUS_PER_TASK:-8}"
mv "$OUT.tmp" "$OUT"
sha256sum "$OUT" | tee "$OUT.sha256"
ls -lh "$DEST"
