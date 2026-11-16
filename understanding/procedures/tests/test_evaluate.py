"""Same-task evaluation against hand-labelled pairs (KAN-45)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from understanding.procedures.evaluate import clean_events, evaluate, labelled_pairs, metrics, pair_label

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
DATA = REPO / "understanding" / "procedures" / "data"
SESSIONS = REPO / "data" / "samples" / "schema_v1_sessions"
FIXTURE_LABELS = json.loads((DATA / "same_task_fixtures.json").read_text(encoding="utf-8"))


def test_pair_label():
    a = {"task": "t1", "project": "p"}
    assert pair_label(a, {"task": "t1", "project": None}) == "same"
    assert pair_label(a, {"task": "t2", "project": "p"}) == "related"
    assert pair_label(a, {"task": "t2", "project": None}) == "different"
    assert pair_label({"task": "t1", "project": None}, {"task": "t2", "project": None}) == "different"


def test_clean_events_drops_screen_text_from_imports_only():
    events = [{"type": "command", "id": "c1", "command": "ls", "cwd": "~"},
              {"type": "command", "id": "c2", "command": "via local partial mirror", "cwd": None},
              {"type": "resize", "id": "r1", "cols": 80, "rows": 24}]
    assert [e["id"] for e in clean_events({"origin": "import"}, events)] == ["c1", "r1"]
    assert clean_events({"origin": "live"}, events) == events


def test_metrics_count_related_merges_as_false():
    rows = [{"label": "same", "score": 0.7}, {"label": "related", "score": 0.5},
            {"label": "different", "score": 0.1}, {"label": "same", "score": 0.2}]
    m = metrics(rows, 0.4)
    assert (m["precision"], m["recall"], m["missed"]) == (0.5, 0.5, 1)
    assert m["false_merges"] == {"related": 1, "different": 0}


def test_fixtures_separate_at_default_threshold():
    res = evaluate(FIXTURE_LABELS, SESSIONS)
    assert res["pairs"] == {"same": 1, "related": 0, "different": 14}
    assert res["at_threshold"]["precision"] == 1.0 and res["at_threshold"]["recall"] == 1.0


def test_real_label_file_is_consistent():
    labels = json.loads((DATA / "same_task_v1.json").read_text(encoding="utf-8"))
    assert not set(labels["sessions"]) & set(labels["excluded"])
    assert all(v.get("task") for v in labels["sessions"].values())
    kinds = [lab for _, _, lab in labelled_pairs(labels)]
    assert kinds.count("same") >= 1 and kinds.count("related") >= 1


def test_cli():
    r = subprocess.run([sys.executable, "-m", "understanding.procedures.evaluate", "--labels",
                        str(DATA / "same_task_fixtures.json"), "--sessions", str(SESSIONS)],
                       capture_output=True, text=True, cwd=REPO, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    assert "same       mock-nginx-port / mock-nginx-port-rerun" in r.stdout


def test_target_needs_enough_same_pairs():
    """KAN-48: precision 1.0 on one same pair is not the target being met."""
    res = evaluate(FIXTURE_LABELS, SESSIONS)
    tc = res["target_check"]
    assert (tc["same_pairs"], tc["precision"], tc["precision_reached"]) == (1, 1.0, True)
    assert tc["enough_same_pairs"] is False and tc["met"] is False
    assert evaluate(FIXTURE_LABELS, SESSIONS, min_same=1)["target_check"]["met"] is True


def test_target_is_judged_at_the_operating_threshold_not_the_tuned_one():
    """A threshold that is too high merges nothing: no precision, so no target, whatever best_for_target says."""
    res = evaluate(FIXTURE_LABELS, SESSIONS, threshold=1.01, min_same=1)
    assert res["at_threshold"]["precision"] is None
    assert res["best_for_target"]["precision"] == 1.0
    assert res["target_check"]["met"] is False


def test_cli_out_writes_deterministic_results(tmp_path):
    outs = []
    for name in ("a.json", "b.json"):
        out = tmp_path / "sub" / name
        r = subprocess.run([sys.executable, "-m", "understanding.procedures.evaluate", "--labels",
                            str(DATA / "same_task_fixtures.json"), "--sessions", str(SESSIONS), "--out", str(out)],
                           capture_output=True, text=True, cwd=REPO, encoding="utf-8", timeout=120)
        assert r.returncode == 0, r.stderr
        assert "target_check:" in r.stdout
        outs.append(out.read_bytes())
    assert outs[0] == outs[1]
    text = outs[0].decode("utf-8")
    assert str(tmp_path) not in text and str(REPO) not in text  # no local paths in a committed file
    rec = json.loads(text)
    assert rec["labels"] == "same_task_fixtures.json" and len(rec["labels_sha256"]) == 64
    assert rec["pairs"] == {"same": 1, "related": 0, "different": 14}
    assert rec["target_check"]["met"] is False
    assert list(rec) == sorted(rec)
