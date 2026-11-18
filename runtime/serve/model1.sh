#!/usr/bin/env bash
# Serve Model 1 on CPU for the router (KAN-50): llama.cpp's OpenAI-compatible server on 127.0.0.1:8080,
# which is the router's default LOCAL_BASE_URL. Callers never talk to it directly; they go through the
# router (RouterClient, or model_router.integrations.model1.router_complete for tagging).
#
#   runtime/serve/model1.sh                     # download the GGUF once, then serve it
#   runtime/serve/model1.sh --threads 8         # extra flags go to llama-server
#
# Needs llama-server on PATH (brew install llama.cpp, or a release from github.com/ggml-org/llama.cpp).
# The default is Phi-4 (14B, under the mentors' 16B limit) in Q4_K_M, named phi-4-q4_k_m, which is the
# router's default LOCAL_MODEL. --alias makes the server report that name. --device none keeps it on
# the CPU even where a GPU exists, so the numbers are CPU numbers. Pick another model with
# MODEL1_HF_REPO / MODEL1_GGUF and set LOCAL_MODEL to match.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
dir="${AUTODOCS_MODELS_DIR:-$HOME/.autodocs/models}"
repo="${MODEL1_HF_REPO:-unsloth/phi-4-GGUF}"
file="${MODEL1_GGUF:-phi-4-Q4_K_M.gguf}"
name="${LOCAL_MODEL:-phi-4-q4_k_m}"

"$here/fetch.sh" "$repo" "$file"
# --jinja: use the model's chat template, and accept response_format json_schema (constrained decoding).
exec llama-server -m "$dir/$(basename "$file")" --alias "$name" --jinja \
  --device none -ngl 0 -c 8192 -np 1 --host 127.0.0.1 --port 8080 --no-webui "$@"
