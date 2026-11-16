"""Handoff §7 step 1, the README's install path (KAN-142): import a recording into the store, search it, turn it
into a script that bash accepts, and run that script in dry-run mode."""

import subprocess

import pytest

pytestmark = pytest.mark.e2e


def test_import_search_script(e2e):
    session = e2e.import_cast()  # no -o: into the store ($AUTODOCS_SESSIONS), which import must create
    assert session.parent == e2e.store and session.name.endswith(".events.jsonl")

    found = e2e.search("nginx -t")  # run from knowledge/, no --sessions: it must read the store by default
    assert f"session {session.name.removesuffix('.events.jsonl')}" in found, found
    assert "sudo nginx -t" in found
    assert "mock-" not in found  # not the mock sessions it falls back to when there is no store

    script = e2e.root / "fix.sh"
    e2e.run("artifacts.generate", "script", *map(str, e2e.sessions()), "-o", str(script))
    text = script.read_text(encoding="utf-8")
    assert text.startswith("#!/usr/bin/env bash") and "nginx -t" in text and "systemctl reload nginx" in text

    syntax = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True, timeout=60)
    assert syntax.returncode == 0, syntax.stderr
    # DRY_RUN=1 prints each step instead of running it: the whole script runs end to end under bash
    dry = subprocess.run(["bash", str(script)], capture_output=True, text=True, timeout=60, cwd=e2e.work,
                         env={**e2e.env, "DRY_RUN": "1"})
    assert dry.returncode == 0, dry.stderr
    assert "+ sudo nginx -t" in dry.stderr and "+ sudo systemctl reload nginx" in dry.stderr
