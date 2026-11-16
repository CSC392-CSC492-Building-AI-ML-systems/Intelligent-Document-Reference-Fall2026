"""Handoff §7 step 7: the demo smoke command (KAN-132) runs every demo step as a CLI and exits 0.

A step that needs a model or something this machine lacks (B3 without a model server) is skipped by the
demo itself, with its reason, and never counts as a failure."""

import json

import pytest

pytestmark = pytest.mark.e2e


def test_demo_runs_every_step(e2e):
    out = e2e.root / "demo"
    done = e2e.run("evals.demo", "--out", str(out), timeout=600)
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    statuses = {s["step"]: s["status"] for s in summary["steps"]}
    assert statuses and "failed" not in statuses.values(), done.stdout
    assert sum(s == "passed" for s in statuses.values()) >= len(statuses) - 2, statuses
    assert " 0 failed" in done.stdout
