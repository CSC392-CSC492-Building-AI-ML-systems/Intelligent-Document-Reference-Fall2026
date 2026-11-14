#!/usr/bin/env bash
# Clean-machine install test (KAN-142): clone the repo into an empty container, follow the root README's
# "## Install" steps literally, then check a sample session went through capture, search and one artifact.
#
# Run it in a fresh python:3.12 container, never on a dev machine (it installs into a venv in $WORK):
#
#   docker run --rm -e REPO_URL=https://github.com/pyturtle/autodocs.git -e REF=main -e GH_TOKEN="$(gh auth token)" \
#     -v "$PWD/evals/install/clean_install.sh:/clean_install.sh:ro" python:3.12 bash /clean_install.sh
#
# Env: REPO_URL (default the GitHub repo), REF (branch, tag or sha; default main), GH_TOKEN (needed while
# the repo is private; it is used for the clone only and never printed), WORK (default /tmp/autodocs-install).
# The weekly workflow is .github/workflows/clean-install.yml. When compose exists (KAN-51), this should
# start the stack with it instead of the per-folder steps.
set -euo pipefail

REPO_URL=${REPO_URL:-https://github.com/pyturtle/autodocs.git}
REF=${REF:-main}
WORK=${WORK:-/tmp/autodocs-install}

step() { printf '\n==> %s\n' "$*"; }
fail() { printf '\nFAIL: %s\n' "$*" >&2; exit 1; }

step "clone $REPO_URL at $REF"
rm -rf "$WORK"
url=$REPO_URL
if [ -n "${GH_TOKEN:-}" ]; then url=${REPO_URL/https:\/\//https:\/\/x-access-token:${GH_TOKEN}@}; fi
git init -q "$WORK"
git -C "$WORK" remote add origin "$url"
git -C "$WORK" fetch -q --depth 1 origin "$REF" || fail "could not fetch $REF"
git -C "$WORK" checkout -q FETCH_HEAD
git -C "$WORK" remote set-url origin "$REPO_URL"  # the token doesn't stay in the clone
unset GH_TOKEN url
cd "$WORK"
echo "at $(git rev-parse --short HEAD)"

step "README install steps, exactly as written"
python3 evals/install/readme_steps.py README.md > /tmp/readme-steps.sh || fail "README has no install steps"
cat /tmp/readme-steps.sh
# shellcheck disable=SC1091
( set -euxo pipefail; source /tmp/readme-steps.sh ) || fail "a README install step failed (above)"

step "check the sample session reached each stage"
session=runs/nginx-fix.events.jsonl
[ -s "$session" ] || fail "capture wrote no $session"
.venv/bin/python - "$session" <<'PY' || fail "the imported session is not a valid schema-v1 session"
import sys
from contracts import loads_session, validate_session
header, events = loads_session(open(sys.argv[1], encoding="utf-8").read())
errs = validate_session(header, events)
commands = sum(e["type"] == "command" for e in events)
print(f"{header['id']}: {commands} commands, redaction {header['redaction']['version']}")
sys.exit(1 if errs or commands == 0 else 0)
PY

hits=$(cd knowledge && ../.venv/bin/python -m sessions.tools --sessions ../runs search "nginx -t")
echo "$hits"
grep -q "nginx -t" <<<"$hits" || fail "search did not find the imported session's 'nginx -t'"

[ -s runs/nginx-fix.sh ] || fail "no generated script at runs/nginx-fix.sh"
bash -n runs/nginx-fix.sh || fail "the generated script is not valid bash"
grep -q "nginx -t" runs/nginx-fix.sh || fail "the generated script lost the recorded 'nginx -t' step"
DRY_RUN=1 bash runs/nginx-fix.sh >/dev/null 2>runs/dry-run.log || { cat runs/dry-run.log; fail "the script's dry run failed"; }

# The golden recording plants a user name, an internal host and a password (evals/golden/test_golden.py).
for planted in dana web-01.corp.internal 'Zq8v!R2mLx7Tn'; do
  if grep -rqF -- "$planted" runs/ || grep -qF -- "$planted" <<<"$hits"; then
    fail "planted value '$planted' survived into the outputs"
  fi
done

step "clean install OK: capture -> search -> generated script"
