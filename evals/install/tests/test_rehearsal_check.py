from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())


def test_rehearsal_check_ok():
    r = subprocess.run(
        [sys.executable, str(REPO / "evals" / "install" / "rehearsal_check.py")],
        cwd=REPO,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert r.returncode == 0, r.stderr
    assert "OK:" in r.stdout