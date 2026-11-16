"""The demo never reads the developer's own session store and never goes through a proxy (KAN-132 review fixes)."""

import importlib.util
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from evals.demo.smoke import ROOT

HAS_PYDANTIC = importlib.util.find_spec("pydantic") is not None
TIMEOUT_S = 300


def _snapshot(folder: Path) -> list[str]:
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*"))


def _outer_env(tmp_path: Path, **extra: str) -> dict[str, str]:
    """The environment `python -m evals.demo` is started in: a stand-in HOME and an empty session store."""
    home, store = tmp_path / "home", tmp_path / "home" / ".autodocs" / "sessions"
    store.mkdir(parents=True)
    env = {k: v for k, v in os.environ.items() if k.lower() not in {"http_proxy", "https_proxy", "all_proxy", "no_proxy"}}
    return {**env, "HOME": str(home), "USERPROFILE": str(home), "AUTODOCS_SESSIONS": str(store),
            "PYTHONDONTWRITEBYTECODE": "1", **extra}


def _demo(tmp_path: Path, env: dict[str, str], *steps: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "evals.demo", "--only", *steps, "--out", str(tmp_path / "out")],
                          cwd=ROOT, env=env, capture_output=True, text=True, timeout=TIMEOUT_S)


@pytest.mark.skipif(not HAS_PYDANTIC, reason="B4 needs pydantic")
def test_b4_ignores_the_developers_session_store(tmp_path):
    """An empty ~/.autodocs/sessions used to win over the mock sessions, so B4 found no fix and failed."""
    env = _outer_env(tmp_path)
    before = _snapshot(tmp_path / "home")
    done = _demo(tmp_path, env, "B4")
    b4 = (tmp_path / "out" / "B4.txt").read_text(encoding="utf-8")
    assert done.returncode == 0, b4 + done.stdout + done.stderr
    assert b4.splitlines()[1].startswith("passed: ") and "pg_hba.conf" in b4
    assert _snapshot(tmp_path / "home") == before  # nothing was written to (or created in) the outer home


def test_every_demo_command_gets_a_home_and_store_under_out(tmp_path, monkeypatch):
    from evals.demo.smoke import hermetic_env

    monkeypatch.setenv("HOME", "/should/not/be/used")
    monkeypatch.setenv("AUTODOCS_SESSIONS", "/should/not/be/used/either")
    env = hermetic_env(tmp_path)
    assert Path(env["HOME"]).is_dir() and Path(env["HOME"]).is_relative_to(tmp_path)
    assert Path(env["AUTODOCS_SESSIONS"]).is_relative_to(tmp_path) and not Path(env["AUTODOCS_SESSIONS"]).exists()


@pytest.mark.skipif(not HAS_PYDANTIC, reason="E1 needs pydantic")
def test_e8_dashboard_checks_do_not_go_through_a_proxy(tmp_path):
    with socket.socket() as probe:  # a port nothing listens on, standing in for a proxy that is down
        probe.bind(("127.0.0.1", 0))
        dead = f"http://127.0.0.1:{probe.getsockname()[1]}"
    done = _demo(tmp_path, _outer_env(tmp_path, http_proxy=dead, HTTP_PROXY=dead), "E8")
    e8 = (tmp_path / "out" / "E8.txt").read_text(encoding="utf-8")
    assert done.returncode == 0 and e8.splitlines()[1].startswith("passed: "), e8 + done.stdout
