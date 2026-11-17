#!/usr/bin/env bash
# Download one file from a Hugging Face model repo into the models folder, once (KAN-50).
#
#   runtime/serve/fetch.sh <repo> <file> [revision]
#
# The folder is $AUTODOCS_MODELS_DIR (default ~/.autodocs/models), the same one docker-compose.yml mounts
# read-only at /models. Weights never go into git. HF_TOKEN is sent only if it is set (gated repos).
set -euo pipefail

repo="${1:?usage: fetch.sh <repo> <file> [revision]}"
file="${2:?usage: fetch.sh <repo> <file> [revision]}"
rev="${3:-main}"
dir="${AUTODOCS_MODELS_DIR:-$HOME/.autodocs/models}"
mkdir -p "$dir"
dest="$dir/$(basename "$file")"
if [ -s "$dest" ]; then
  echo "have $dest"
  exit 0
fi
auth=()
if [ -n "${HF_TOKEN:-}" ]; then
  auth=(-H "Authorization: Bearer ${HF_TOKEN}")
fi
echo "downloading $repo/$file ($rev) to $dest"
curl -fL --retry 3 ${auth[@]+"${auth[@]}"} -o "$dest.part" "https://huggingface.co/$repo/resolve/$rev/$file"
mv "$dest.part" "$dest"
