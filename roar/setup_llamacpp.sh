#!/bin/bash
# One-time setup on the ROAR login node (compute nodes may lack internet):
# clone llama.cpp at a pinned ref and install convert_hf_to_gguf.py deps into the existing venv.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/env.sh"

# Default: latest upstream master; the exact commit is recorded in llama.cpp.COMMIT.
# Override with LLAMA_CPP_REF=<tag-or-sha> to pin.
LLAMA_CPP_REF="${LLAMA_CPP_REF:-origin/master}"
LLAMA_DIR="$ROOT/llama.cpp"

if [[ -d "$LLAMA_DIR/.git" ]]; then
  git -C "$LLAMA_DIR" fetch --tags --force origin
else
  git clone https://github.com/ggml-org/llama.cpp.git "$LLAMA_DIR"
fi

git -C "$LLAMA_DIR" checkout --force "$LLAMA_CPP_REF"
git -C "$LLAMA_DIR" rev-parse HEAD > "$ROOT/llama.cpp.COMMIT"

# Install llama.cpp's bundled gguf package so it matches convert_hf_to_gguf.py,
# plus tokenizer deps not pulled in by transformers. Avoid requirements-convert_hf_to_gguf.txt
# because it pins torch/transformers versions that would clobber the training venv.
pip install "$LLAMA_DIR/gguf-py" sentencepiece protobuf

test -f "$LLAMA_DIR/convert_hf_to_gguf.py"
python -c "import gguf, sentencepiece, google.protobuf, importlib.metadata as m; print('gguf', m.version('gguf'))"
echo "llama.cpp ready: $LLAMA_DIR ($(cat "$ROOT/llama.cpp.COMMIT"))"
