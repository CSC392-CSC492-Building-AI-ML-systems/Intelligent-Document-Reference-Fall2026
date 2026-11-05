"""Repeated-run alignment and canonical procedures (KAN-46)."""

from __future__ import annotations

import subprocess
import sys
from itertools import combinations
from pathlib import Path

from contracts.fixtures import load_sessions
from understanding.procedures import HashEmbedder, align, canonical_procedure, make_run, normalize_command, same_task_score
from understanding.procedures.__main__ import SAME_TASK_THRESHOLD

S = load_sessions()
RUNS = {k: make_run(*v) for k, v in S.items()}
REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())


def test_normalize_command():
    assert normalize_command("sudo ssh <USER_2>@<HOST_7> -p 2222") == "ssh <USER>@<HOST> -p N"


def test_embedder_basics():
    e = HashEmbedder()
    a, b, c = e.embed(["sudo nginx -t", "nginx -t", "docker build -t api ."])
    dot = lambda x, y: sum(p * q for p, q in zip(x, y))  # noqa: E731
    assert abs(dot(a, a) - 1) < 1e-9 and dot(a, b) > dot(a, c)


def test_same_task_separates_fixtures():
    same = {("mock-nginx-port", "mock-nginx-port-rerun")}
    for x, y in combinations(sorted(RUNS), 2):
        score = same_task_score(RUNS[x], RUNS[y])
        assert (score >= SAME_TASK_THRESHOLD) == ((x, y) in same), (x, y, score)


def test_self_alignment_is_identity():
    r = RUNS["mock-docker-build"]
    assert [(i, j) for i, j, _ in align(r, r)] == [(k, k) for k in range(len(r.steps))]
    assert same_task_score(r, r) == 1.0


def test_canonical_procedure_drops_mistakes_and_cites_both_runs():
    proc = canonical_procedure([RUNS["mock-nginx-port"], RUNS["mock-nginx-port-rerun"]])
    assert [p.get("command") or "edit" for p in proc] == [
        "edit", "sudo nginx -t", "sudo systemctl reload nginx", "curl -sI http://localhost:8080 | head -1"]
    edit = proc[0]
    assert "+\tlisten 8080 default_server;" in edit["diff"]  # the clean edit, with the semicolon
    assert edit["support"] == 1.0
    assert {e.split("#")[0] for e in edit["evidence"]} == {"mock-nginx-port", "mock-nginx-port-rerun"}
    assert all(p["support"] == 1.0 for p in proc)


def test_reference_is_cleanest_run_regardless_of_order():
    a, b = RUNS["mock-nginx-port"], RUNS["mock-nginx-port-rerun"]
    assert canonical_procedure([a, b]) == canonical_procedure([b, a])


def test_single_run_procedure_excludes_failures_and_diagnostics():
    proc = canonical_procedure([RUNS["mock-docker-build"]])
    cmds = [p.get("command") for p in proc]
    assert "ls" not in cmds
    assert cmds.count("docker build -t api:dev .") == 1  # only the successful build
    assert canonical_procedure([]) == []


def test_cli():
    files = [str(REPO / f"data/samples/schema_v1_sessions/{k}.events.jsonl") for k in ("mock-nginx-port", "mock-nginx-port-rerun")]
    r = subprocess.run([sys.executable, "-m", "understanding.procedures", "merge", *files], capture_output=True, text=True,
                       cwd=REPO, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    assert "1. Modified `/etc/nginx/sites-available/default`" in r.stdout and "[mock-nginx-port#f10]" in r.stdout



def _run_of(sid, cmds):
    """A synthetic successful run: one command event per string, all annotated as successes."""
    header = {"type": "session", "id": sid}
    events = []
    for k, c in enumerate(cmds, 1):
        events.append({"type": "command", "id": f"c{k}", "t": float(k), "t_end": k + 0.5, "command": c, "cwd": "/w",
                       "exit_code": 0, "output": ""})
        events.append({"type": "annotation", "id": f"a{k}", "target": f"c{k}", "goal": "Build and test",
                       "tool": c.split()[0], "result": "success", "mistake": "none", "summary": f"Ran {c}."})
    return make_run(header, events)


def test_majority_step_missing_from_the_reference_is_kept():
    """F25: 2 of 3 runs install requirements between mkdir and pytest; the shortest run doesn't."""
    runs = [_run_of("r1", ["mkdir -p build", "python -m pytest"]),
            _run_of("r2", ["mkdir -p build", "pip install -r requirements.txt", "python -m pytest"]),
            _run_of("r3", ["mkdir -p build", "pip install -r requirements.txt", "python -m pytest"])]
    proc = canonical_procedure(runs)
    assert [p["command"] for p in proc] == ["mkdir -p build", "pip install -r requirements.txt", "python -m pytest"]
    assert next(p for p in proc if p["command"].startswith("pip"))["support"] == round(2 / 3, 2)
    assert canonical_procedure(list(reversed(runs))) == proc  # order of the input doesn't matter


def test_minority_step_is_dropped():
    runs = [_run_of("r1", ["mkdir -p build", "python -m pytest"]),
            _run_of("r2", ["mkdir -p build", "python -m pytest"]),
            _run_of("r3", ["mkdir -p build", "make lint", "python -m pytest"])]
    assert [p["command"] for p in canonical_procedure(runs)] == ["mkdir -p build", "python -m pytest"]
