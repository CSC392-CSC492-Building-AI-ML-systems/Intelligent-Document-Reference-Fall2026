"""Lets pytest import capture.* from the repo root, and keeps the audit log out of the developer's home."""

import sys
from pathlib import Path

import pytest

_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


@pytest.fixture(autouse=True)
def _audit_in_tmp(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTODOCS_MCP_AUDIT", str(tmp_path / "audit.log"))
