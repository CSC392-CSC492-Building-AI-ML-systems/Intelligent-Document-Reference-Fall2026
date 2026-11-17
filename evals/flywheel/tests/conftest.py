"""Makes the repo root importable when pytest starts inside evals/, and keeps tests away from real settings."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


@pytest.fixture(autouse=True)
def _isolated_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTODOCS_SETTINGS", str(tmp_path / "privacy-settings.json"))
