"""KAN-153: Model 0 from end to end on the scripted sessions in SYNTHETIC_sessions_v1 (model0.sessions)."""

import hashlib
import json
from pathlib import Path

from model0 import groups, sessions

RUNTIME = Path(__file__).resolve().parents[1]
SET = RUNTIME.parent / "data" / "samples" / "SYNTHETIC_sessions_v1" / "held_out"
RESULTS = RUNTIME / "eval" / "results"


def test_the_committed_reports_equal_a_fresh_score():
    for part, name in (("held_out", "held_out_v5_20261201"), ("held_out_2", "held_out_2_v5_20261201"),
                       ("held_out_3", "held_out_3_v5_20261202")):
        report = json.loads((RESULTS / f"model0_sessions_SYNTHETIC_{name}.json").read_text(encoding="utf-8"))
        fresh = sessions.score(SET.parent / part)
        assert {k: report[k] for k in fresh} == json.loads(json.dumps(fresh))
        assert report["synthetic"] is True and report["counts_as_result"] is False


def test_the_first_score_is_kept_and_was_made_on_the_same_recordings():
    first = json.loads((RESULTS / "model0_sessions_SYNTHETIC_held_out_first_score_20261130.json").read_text(encoding="utf-8"))
    now = json.loads((RESULTS / "model0_sessions_SYNTHETIC_held_out_v5_20261201.json").read_text(encoding="utf-8"))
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


def test_the_third_part_s_first_scores_were_made_on_the_committed_recordings():
    """held_out_3 was scored once with v5 (main) and once with v6 (f17f885, frozen before; reverted after, as it did
    no better here)."""
    casts = sorted((SET.parent / "held_out_3").glob("*.cast"))
    digest = hashlib.sha256()
    for cast in casts:
        digest.update(hashlib.sha256(cast.read_bytes()).digest())
    for model in ("v5", "v6"):
        first = json.loads((RESULTS / f"model0_sessions_SYNTHETIC_held_out_3_first_score_{model}_20261202.json").read_text(encoding="utf-8"))
        assert first["part"] == "held_out_3" and first["synthetic"] is True and first["counts_as_result"] is False
        assert first["recordings"] == len(casts) == 24 and first["inputs_sha256"] == digest.hexdigest()
        assert first["steps"] == 279 and first["against_tasks"]["marks"] == 63 and first["against_step_groups"]["marks"] == 201
        assert first["steps_found"]["exact"] == {"right": 253, "wrong": 0, "missed": 26}  # bash 5.0, PS1='λ \W '
    now = json.loads((RESULTS / "model0_sessions_SYNTHETIC_held_out_3_v5_20261202.json").read_text(encoding="utf-8"))
    assert now["inputs_sha256"] == digest.hexdigest() and now["steps_found"]["exact"] == {"right": 279, "wrong": 0, "missed": 0}


def test_the_scripted_marks_follow_the_label_rules():
    """runtime/model0/GROUP_LABEL_RULES.md, checked on every committed part so that fitting and scoring use one
    convention: an ssh starts a task and the first step on that host a step group; leaving that host is a step group;
    the exit that ends a recording continues; a fix after a failed step or a job's step, and that step run again,
    continue the failed step's group (rule 8)."""
    checked = {"ssh": 0, "leaving": 0, "fix or retry": 0}
    for part in ("held_out", "held_out_2", "held_out_3"):
        for path in sorted((SET.parent / part).glob("*.truth.json")):
            rows = [r for r in json.loads(path.read_text(encoding="utf-8"))["lines"]
                    if (r["where"] == "shell" and r.get("ran")) or r["where"] == "nested shell"]
            texts = [r.get("command") or "" for r in rows]
            failed = [r.get("exit_code") not in (0, None) for r in rows]
            marks = [r.get("mark", ".") for r in rows]
            for k, r in enumerate(rows):
                if groups.program(texts[k])[0] in groups.GOES_TO:
                    assert (marks[k], marks[k + 1]) == ("T", "s"), (path.name, k)
                    checked["ssh"] += 1
                if r["where"] == "nested shell" and rows[k + 1]["where"] == "shell":
                    assert marks[k] == "s", (path.name, k)
                    checked["leaving"] += 1
                if groups.fixes_a_job(texts, k, failed) or groups.retries_the_fixed_step(texts, k, failed):
                    assert marks[k] == ".", (path.name, k)
                    checked["fix or retry"] += 1
            assert texts[-1] == "exit" and marks[-1] == ".", path.name
    assert checked == {"ssh": 27, "leaving": 33, "fix or retry": 30}


def test_a_step_is_a_hooked_line_a_line_on_another_host_or_leaving_that_host():
    rows = [{"chunk": 1, "where": "shell", "ran": True}, {"chunk": 2, "where": "shell", "ran": False},
            {"chunk": 3, "where": "nested shell", "ended_with": "enter"}, {"chunk": 4, "where": "nested shell", "ended_with": "ctrl-d"},
            {"chunk": 5, "where": "program", "ended_with": "enter"}, {"chunk": 6, "where": "terminal reply"}]
    assert sessions.truth_steps(rows) == [1, 3, 4]
