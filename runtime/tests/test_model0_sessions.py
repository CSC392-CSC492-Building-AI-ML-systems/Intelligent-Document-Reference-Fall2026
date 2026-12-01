"""KAN-153: Model 0 from end to end on the scripted sessions in SYNTHETIC_sessions_v1 (model0.sessions)."""

import hashlib
import json
from pathlib import Path

from model0 import sessions

RUNTIME = Path(__file__).resolve().parents[1]
SET = RUNTIME.parent / "data" / "samples" / "SYNTHETIC_sessions_v1" / "held_out"
RESULTS = RUNTIME / "eval" / "results"


def test_the_committed_report_equals_a_fresh_score():
    report = json.loads((RESULTS / "model0_sessions_SYNTHETIC_held_out_20261130.json").read_text(encoding="utf-8"))
    fresh = sessions.score(SET)
    assert {k: report[k] for k in fresh} == json.loads(json.dumps(fresh))
    assert report["synthetic"] is True and report["counts_as_result"] is False


def test_the_first_score_is_kept_and_was_made_on_the_same_recordings():
    first = json.loads((RESULTS / "model0_sessions_SYNTHETIC_held_out_first_score_20261130.json").read_text(encoding="utf-8"))
    now = json.loads((RESULTS / "model0_sessions_SYNTHETIC_held_out_20261130.json").read_text(encoding="utf-8"))
    assert first["inputs_sha256"] == now["inputs_sha256"] and first["steps"] == now["steps"] == 309
    assert first["steps_found"]["exact"]["missed"] == 9 and now["steps_found"]["exact"] == {"right": 309, "wrong": 0, "missed": 0}


def test_the_second_part_s_first_scores_were_made_on_the_committed_recordings():
    """held_out_2 was scored once with the grouper on main (v3) and once with v4 (PR #166), before any change."""
    casts = sorted((SET.parent / "held_out_2").glob("*.cast"))
    digest = hashlib.sha256()
    for cast in casts:
        digest.update(hashlib.sha256(cast.read_bytes()).digest())
    for model in ("v3", "v4"):
        first = json.loads((RESULTS / f"model0_sessions_SYNTHETIC_held_out_2_first_score_{model}_20261201.json").read_text(encoding="utf-8"))
        assert first["part"] == "held_out_2" and first["synthetic"] is True and first["counts_as_result"] is False
        assert first["recordings"] == len(casts) == 24 and first["inputs_sha256"] == digest.hexdigest()


def test_a_step_is_a_hooked_line_a_line_on_another_host_or_leaving_that_host():
    rows = [{"chunk": 1, "where": "shell", "ran": True}, {"chunk": 2, "where": "shell", "ran": False},
            {"chunk": 3, "where": "nested shell", "ended_with": "enter"}, {"chunk": 4, "where": "nested shell", "ended_with": "ctrl-d"},
            {"chunk": 5, "where": "program", "ended_with": "enter"}, {"chunk": 6, "where": "terminal reply"}]
    assert sessions.truth_steps(rows) == [1, 3, 4]
