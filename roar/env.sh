# Sourced by the job scripts.
ROOT=/scratch/$USER/knockout
module load python/3.12.12
source "$ROOT/venv/bin/activate"
export HF_HOME="$ROOT/hf" PIP_CACHE_DIR="$ROOT/pip" TOKENIZERS_PARALLELISM=false
cd "$ROOT"
