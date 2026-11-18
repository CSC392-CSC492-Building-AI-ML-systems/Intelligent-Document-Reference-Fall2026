#!/usr/bin/env bash
# Model 0, the boundary classifier, quantized on CPU (KAN-50).
#
#   runtime/serve/model0.sh convert <llama.cpp checkout> [python]   # once: the LoRA adapter to GGUF
#   runtime/serve/model0.sh                                         # serve it on 127.0.0.1:8082
#   (cd runtime && python -m model0)                                # then the /boundary service on :8081
#
# Model 0 is Jaiccc/model_0_streaming_timestamp: a LoRA adapter (r=16) trained on Unsloth's Llama-layout
# Phi-4. llama.cpp loads it on top of a quantized base at run time, so nothing is merged or re-uploaded:
#   base:    unsloth/phi-4-GGUF, $MODEL0_BASE_GGUF (default phi-4-Q4_K_M.gguf; Q5_K_M, Q6_K and Q8_0 exist)
#   adapter: converted once with llama.cpp's convert_lora_to_gguf.py into $MODEL0_LORA_GGUF (f16, 131 MB)
# Both live in $AUTODOCS_MODELS_DIR (default ~/.autodocs/models), never in git. The base is the same file
# model1.sh serves by default, so it is downloaded once.
#
# convert needs a llama.cpp source checkout (for the script and its gguf-py) and a Python with
# torch, safetensors, numpy, sentencepiece, transformers and that gguf-py installed.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
dir="${AUTODOCS_MODELS_DIR:-$HOME/.autodocs/models}"
base="${MODEL0_BASE_GGUF:-phi-4-Q4_K_M.gguf}"
lora="${MODEL0_LORA_GGUF:-model0-lora-f16.gguf}"
adapter_repo="Jaiccc/model_0_streaming_timestamp"
adapter_rev="2a89f09aad20db356a4e0e01f299ca3383f81ae2" # the commit the KAN-50 numbers were measured on

if [ "${1:-}" = "convert" ]; then
  llama_src="${2:?usage: model0.sh convert <llama.cpp checkout> [python]}"
  py="${3:-python3}"
  work="$dir/model0-adapter"
  mkdir -p "$work"
  for f in adapter_config.json adapter_model.safetensors; do
    if [ ! -s "$work/$f" ]; then
      curl -fL --retry 3 -o "$work/$f.part" "https://huggingface.co/$adapter_repo/resolve/$adapter_rev/$f"
      mv "$work/$f.part" "$work/$f"
    fi
  done
  # The adapter's base is unsloth/phi-4-unsloth-bnb-4bit; its config (not its weights) is all the
  # converter needs, and unsloth/phi-4 has the same Llama-layout config.
  "$py" "$llama_src/convert_lora_to_gguf.py" --base-model-id unsloth/phi-4 --outtype f16 \
    --outfile "$dir/$lora" "$work"
  exit 0
fi

"$here/fetch.sh" unsloth/phi-4-GGUF "$base"
if [ ! -s "$dir/$lora" ]; then
  echo "no $dir/$lora: run '$0 convert <llama.cpp checkout>' first" >&2
  exit 1
fi
# --device none: CPU only. One slot, greedy decisions; the service sends a grammar that only allows
# "<timestamp>, new event" or "<timestamp>, old event". A 15-chunk window is at most a few thousand tokens.
exec llama-server -m "$dir/$base" --lora "$dir/$lora" --alias model0 \
  --device none -ngl 0 -c 8192 -np 1 --host 127.0.0.1 --port 8082 --no-webui "$@"
