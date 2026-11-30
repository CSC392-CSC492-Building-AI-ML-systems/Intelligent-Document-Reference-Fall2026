#!/usr/bin/env bash
# Golden: nginx port fix
# Generated from recorded terminal sessions (python -m artifacts.generate script). Review before running.
# Every step cites the events it came from. Run with DRY_RUN=1 to print the steps without running them.
# 4 of 4 steps were recorded without an exit status, so whether they worked was read from their output (2 had no output to read). Check those steps.
set -euo pipefail

# sh_run CMD: CMD is the step as recorded, still unexpanded. The log shows it
# that way (scrubbed values stay ${NAME}); eval expands each value once, as data.
# eval, not a subshell: `source`, `export` and `cd` in a step must affect the steps after it.
sh_run() { printf '+ %s\n' "$1" >&2; if [ "${DRY_RUN:-0}" != 1 ]; then eval "$1"; fi; }
# gnu_patch: the path of a GNU patch. Only GNU patch reports a hunk that lands on another
# line ("offset"); BSD patch (macOS) applies it there silently, so it is never used.
gnu_patch() {
  local p
  for p in gpatch patch; do
    p=$(command -v "$p" 2>/dev/null) || continue
    if "$p" --version 2>/dev/null | grep -q 'GNU patch'; then printf '%s\n' "$p"; return 0; fi
  done
  return 1
}
# apply_patch DIR LEVEL NAME SUDO [base64] < diff: refuse unless every hunk applies exactly as recorded.
apply_patch() {
  local diff out patch
  diff=$(cat)
  if [ "${5:-}" = base64 ]; then diff=$(printf '%s\n' "$diff" | base64 -d); fi
  printf '+ patch %s\n' "$3" >&2
  if [ "${DRY_RUN:-0}" = 1 ]; then return 0; fi
  if ! patch=$(gnu_patch); then
    echo "patch for $3 needs GNU patch to check it lands where recorded (macOS: brew install gpatch): refusing" >&2; return 1
  fi
  if ! out=$(printf '%s\n' "$diff" | "$patch" --dry-run --forward --fuzz=0 -p"$2" -d "$1" 2>&1); then
    printf '%s\n' "$out" >&2; echo "patch for $3 does not apply: the file differs from the recording" >&2; return 1
  fi
  if printf '%s\n' "$out" | grep -qiE 'offset|fuzz'; then
    printf '%s\n' "$out" >&2; echo "patch for $3 would land somewhere else than recorded: refusing" >&2; return 1
  fi
  if [ "$4" = 1 ]; then printf '%s\n' "$diff" | sudo "$patch" --forward --fuzz=0 -p"$2" -d "$1"
  else printf '%s\n' "$diff" | "$patch" --forward --fuzz=0 -p"$2" -d "$1"; fi
}

# Step 1: Ran `sudo sed -i 's/listen 8080 default_server$/listen 8080 default_server;/' default`.  [imp-61f28cd04a26#c3]  (result unknown: no exit status or output)
sh_run 'cd '\''/etc/nginx/sites-available'\'''
sh_run 'sudo sed -i '\''s/listen 8080 default_server$/listen 8080 default_server;/'\'' default'

# Step 2: Ran `sudo nginx -t`.  [imp-61f28cd04a26#c4]  (result read from its output)
sh_run 'sudo nginx -t'

# Step 3: Ran `sudo systemctl reload nginx`.  [imp-61f28cd04a26#c5]  (result unknown: no exit status or output)
sh_run 'sudo systemctl reload nginx'

# Step 4: Ran `curl -sI http://localhost:8080 | head -1`.  [imp-61f28cd04a26#c6]  (result read from its output)
sh_run 'curl -sI http://localhost:8080 | head -1'

echo "done" >&2
