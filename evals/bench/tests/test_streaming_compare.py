"""KAN-44: streaming vs batch on ReplayModel fixtures."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from evals.bench.streaming_compare import DEFAULT_GOLD, compare_sessions

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())


def test_replay_streaming_matches_batch_on_fixtures():
    report = compare_sessions(DEFAULT_GOLD)
    assert report["tag_scores_match"] is True
    assert report["delta_batch_minus_streaming"] == pytest.approx(0.0)
    assert report["batch"]["mean_macro_f1"] == report["streaming"]["mean_macro_f1"]


def test_cli_module():
    r = subprocess.run(
        [sys.executable, "-m", "evals.bench.streaming_compare", "--gold", str(DEFAULT_GOLD)],
        cwd=REPO,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert r.returncode == 0, r.stderr
    body = json.loads(r.stdout)
    assert body["n_sessions"] >= 1