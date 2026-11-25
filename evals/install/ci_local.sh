#!/usr/bin/env bash
# Run the checks that .github/workflows/ci.yml runs, on this machine, for the checkout you are in.
#
#   bash evals/install/ci_local.sh            # from the repo root, in a venv with requirements-dev.txt
#   PYTHON=.venv/bin/python bash evals/install/ci_local.sh
#   bash evals/install/ci_local.sh --fast     # skip the full test suite, run the gates only
#
# For when GitHub Actions cannot run (KAN-107). Each step below is one CI job, with the same
# commands. Linux or macOS (on Windows, run it inside WSL on a checkout with LF line endings: some
# tests compare file hashes). Output goes to a temporary folder, never into the repo. Exit status
# is 1 if any step failed. A step whose tool is missing is reported as SKIPPED, not passed.
set -u

PY="${PYTHON:-python}"
OUT="$(mktemp -d "${TMPDIR:-/tmp}/autodocs-ci.XXXXXX")"
FAST=0
[ "${1:-}" = "--fast" ] && FAST=1
export PYTHONDONTWRITEBYTECODE=1
results=()
failed=0

run_step() {  # run_step "name" command...
  local name="$1" log
  shift
  log="$OUT/$(echo "$name" | tr -c 'A-Za-z0-9' '_').log"
  printf '== %s\n' "$name"
  local started=$SECONDS
  if "$@" > "$log" 2>&1; then
    results+=("PASSED   $name ($((SECONDS - started)) s)")
  else
    results+=("FAILED   $name ($((SECONDS - started)) s)  log: $log")
    failed=1
    tail -n 30 "$log"
  fi
}

skip_step() { results+=("SKIPPED  $1: $2"); printf '== %s (skipped: %s)\n' "$1" "$2"; }

help_for_every_command() {
  local m
  for m in capture.live capture.scrubbing contracts.fixtures understanding.procedures understanding.review \
           understanding.interview artifacts.postmortem artifacts.trainrec artifacts.generate evals.bench web.dashboard \
           evals.flywheel.train_sft evals.flywheel.predict; do
    "$PY" -m "$m" --help > /dev/null || { echo "python -m $m --help failed"; return 1; }
  done
}

benchmark_gate() {
  local gold=data/samples/schema_v1_sessions f
  "$PY" -m evals.bench baseline --gold "$gold" --out "$OUT/pred-rules" --model rules || return 1
  "$PY" -m evals.bench run --gold "$gold" --pred "$OUT/pred-rules" -o "$OUT/bench-rules.json" || return 1
  mkdir -p "$OUT/pred-empty"
  for f in "$gold"/*.events.jsonl; do head -n 1 "$f" > "$OUT/pred-empty/$(basename "$f")"; done
  if "$PY" -m evals.bench run --gold "$gold" --pred "$OUT/pred-empty"; then
    echo "empty predictions passed the gate"; return 1
  fi
  "$PY" -m evals.bench baseline --gold "$gold" --out "$OUT/pred-replay" --model replay || return 1
  "$PY" -m evals.bench run --gold "$gold" --pred "$OUT/pred-replay" -o "$OUT/bench-replay.json"
}

retrieval_gate() {
  "$PY" -m evals.retrieval.score --searcher unified --embedder hash --floor --targets --by source,difficulty,kind \
    -o "$OUT/retrieval-unified-hash-64.json" || return 1
  "$PY" -m evals.retrieval.score --searcher keyword --floor --targets --by source,difficulty,kind \
    -o "$OUT/retrieval-keyword.json" || return 1
  if "$PY" -m evals.retrieval.score --searcher empty --floor --floor-of keyword; then
    echo "a searcher that returns nothing passed the gate"; return 1
  fi
}

router_bypass() { (cd runtime && "$PY" -m model_router.check_calls .. --exclude .); }

real_model_smoke() {
  PYTHONPATH=.:runtime:knowledge "$PY" -m pytest evals/real_model/tests -q -p no:cacheprovider || return 1
  "$PY" -m evals.real_model --out "$OUT/real-model-smoke.json"  # exits 0 with SKIP when no model is served
}

[ -f requirements-dev.txt ] || { echo "run this from the repo root"; exit 2; }
"$PY" -c "import pytest" 2>/dev/null || { echo "$PY has no pytest: pip install -r requirements-dev.txt"; exit 2; }

if [ "$FAST" = 1 ]; then
  skip_step "all tests" "--fast"
else
  run_step "all tests" "$PY" -m pytest -q -rs -p no:cacheprovider
fi
run_step "every published command answers --help" help_for_every_command
run_step "router bypass check" router_bypass
run_step "benchmark" benchmark_gate
run_step "retrieval eval gate" retrieval_gate
run_step "real-model smoke (KAN-128)" real_model_smoke
# Like the CI job, scan the commits this branch adds to main, not the whole history: commits from before the
# allowlist hold planted test values, and CI has never scanned those again.
base="$(git merge-base HEAD origin/main 2> /dev/null || true)"
if ! command -v gitleaks > /dev/null 2>&1 || ! git rev-parse --git-dir > /dev/null 2>&1; then
  skip_step "gitleaks" "needs the gitleaks binary and a git checkout"
elif [ -z "$base" ] || [ "$base" = "$(git rev-parse HEAD)" ]; then
  skip_step "gitleaks" "no commits here that are not on origin/main"
else
  run_step "gitleaks" gitleaks git --config .gitleaks.toml --no-banner --redact "--log-opts=$base..HEAD" .
fi

printf '\n%s\n' "Local CI for $(git rev-parse --short HEAD 2>/dev/null || echo 'this folder') with $("$PY" --version 2>&1) on $(uname -sr):"
printf '  %s\n' "${results[@]}"
[ "$failed" = 0 ] && echo "All steps that ran passed." || echo "At least one step failed."
exit "$failed"
