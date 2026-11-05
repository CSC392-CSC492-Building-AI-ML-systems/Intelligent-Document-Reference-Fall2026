"""Lets pytest import the pipeline packages from the repo root, and keeps tests away from real settings."""

import sys
from pathlib import Path

import pytest

_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "contracts" / "events.py").exists())
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


@pytest.fixture(autouse=True)
def _isolated_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTODOCS_SETTINGS", str(tmp_path / "privacy-settings.json"))
