"""clean_install.sh keeps the clone token out of .git/config and argv, even when the fetch fails (KAN-142).

Review R6-reconcile-7: the token used to go into the remote URL, so a failed fetch exited before the URL
was reset and left it in $WORK/.git/config, and `git remote add` carried it in argv.
"""

from __future__ import annotations

import base64
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "clean_install.sh"
BASH = shutil.which("bash")
TOKEN = "fakeSensitiveMarker123"

# A git shim first on PATH: it logs every git call's argv and GIT_CONFIG_* environment, then runs real git.
DRIVER = r"""
set -u
real=$(command -v git)
mkdir -p shim
cat > shim/git <<EOF
#!/usr/bin/env bash
printf 'ARGV %s\n' "\$*" >> "$PWD/git-calls.log"
env | grep '^GIT_CONFIG_' | sed 's/^/ENV /' >> "$PWD/git-calls.log"
exec "$real" "\$@"
EOF
chmod +x shim/git
PATH="$PWD/shim:$PATH" WORK="$PWD/work" bash "$1"
"""


@pytest.mark.skipif(BASH is None or shutil.which("git") is None, reason="needs bash and git")
def test_a_failed_fetch_leaves_the_token_nowhere_but_still_sends_it(tmp_path):
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path),
        "GH_TOKEN": TOKEN,
        # Nothing listens on port 9, so the fetch fails fast without the network.
        "REPO_URL": "https://127.0.0.1:9/pyturtle/nonexistent.git",
        "REF": "main",
        "GIT_TERMINAL_PROMPT": "0",
    }
    script = SCRIPT.as_posix()
    r = subprocess.run([BASH, "-c", DRIVER, "driver", script], cwd=tmp_path, env=env,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode != 0 and "could not fetch main" in r.stderr, r.stdout + r.stderr
    assert TOKEN not in r.stdout + r.stderr

    config = (tmp_path / "work" / ".git" / "config").read_text(encoding="utf-8")
    assert TOKEN not in config and "x-access-token" not in config
    assert "url = https://127.0.0.1:9/pyturtle/nonexistent.git" in config

    log = (tmp_path / "git-calls.log").read_text(encoding="utf-8")
    argv = [line for line in log.splitlines() if line.startswith("ARGV ")]
    assert argv and not any(TOKEN in a or "x-access-token" in a for a in argv), log
    # The token still reaches the fetch, as a header in git's environment.
    basic = base64.b64encode(f"x-access-token:{TOKEN}".encode()).decode()
    assert f"ENV GIT_CONFIG_VALUE_0=Authorization: basic {basic}" in log, log
    assert "ENV GIT_CONFIG_KEY_0=http.extraHeader" in log
