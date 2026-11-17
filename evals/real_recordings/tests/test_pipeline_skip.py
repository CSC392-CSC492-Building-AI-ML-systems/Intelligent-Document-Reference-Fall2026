"""KAN-129: pipeline skips without AUTODOCS_REAL_RECORDINGS_DIR."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())


def test_skips_when_env_unset(monkeypatch):
    monkeypatch.delenv("AUTODOCS_REAL_RECORDINGS_DIR", raising=False)
    r = subprocess.run(
        [sys.executable, "-m", "evals.real_recordings.pipeline_run"],
        cwd=REPO,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert r.returncode == 0
    assert "skipping" in (r.stderr + r.stdout).lower()