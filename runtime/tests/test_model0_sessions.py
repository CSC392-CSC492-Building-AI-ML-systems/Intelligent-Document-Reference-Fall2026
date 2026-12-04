"""KAN-153: Model 0 from end to end on the scripted sessions in SYNTHETIC_sessions_v1 (model0.sessions)."""

import hashlib
import json
from pathlib import Path

from model0 import groups, sessions

RUNTIME = Path(__file__).resolve().parents[1]
SET = RUNTIME.parent / "data" / "samples" / "SYNTHETIC_sessions_v1" / "held_out"
RESULTS = RUNTIME / "eval" / "results"


def test_the_committed_reports_equal_a_fresh_score():
    for part, name in (("held_out", "held_out_v10_20261203"), ("held_out_2", "held_out_2_v10_20261203"),
                       ("held_out_3", "held_out_3_v10_20261203"), ("held_out_4", "held_out_4_v10_20261203"),
                       ("held_out_5", "held_out_5_v10_20261203"), ("held_out_6", "held_out_6_first_score_v10_20261203")):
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


def test_the_fourth_part_s_first_scores_were_made_on_the_committed_recordings():
    """held_out_4, the blind check for task starts: scored once with v7 (main, 78a03da) and once with v8 (50ca2f5, frozen
    before), and kept as they came out."""
    casts = sorted((SET.parent / "held_out_4").glob("*.cast"))
    digest = hashlib.sha256()
    for cast in casts:
        digest.update(hashlib.sha256(cast.read_bytes()).digest())
    tasks = {}
    for model in ("v7", "v8"):
        first = json.loads((RESULTS / f"model0_sessions_SYNTHETIC_held_out_4_first_score_{model}_20261202.json").read_text(encoding="utf-8"))
        assert first["part"] == "held_out_4" and first["synthetic"] is True and first["counts_as_result"] is False
        assert first["recordings"] == len(casts) == 24 and first["inputs_sha256"] == digest.hexdigest()
        assert first["steps"] == 279 and first["against_tasks"]["marks"] == 66 and first["against_step_groups"]["marks"] == 213
        assert first["steps_found"]["exact"] == {"right": 279, "wrong": 0, "missed": 0}
        tasks[model] = {k: first["against_tasks"]["grouper_weights"]["task"]["within_1"][k] for k in ("right", "wrong", "missed")}
    assert tasks == {"v7": {"right": 27, "wrong": 9, "missed": 39}, "v8": {"right": 39, "wrong": 6, "missed": 27}}


def test_the_fifth_part_s_first_scores_were_made_on_the_committed_recordings():
    """held_out_5, the blind check for v9: scored once with v8 (main, 09df33f) and once with v9 (073ed19, frozen
    before), and kept as they came out. v9's second stage was fitted on the four parts before it, never on this one."""
    casts = sorted((SET.parent / "held_out_5").glob("*.cast"))
    digest = hashlib.sha256()
    for cast in casts:
        digest.update(hashlib.sha256(cast.read_bytes()).digest())
    tasks = {}
    for model in ("v8", "v9"):
        first = json.loads((RESULTS / f"model0_sessions_SYNTHETIC_held_out_5_first_score_{model}_20261203.json").read_text(encoding="utf-8"))
        assert first["part"] == "held_out_5" and first["synthetic"] is True and first["counts_as_result"] is False
        assert first["recordings"] == len(casts) == 24 and first["inputs_sha256"] == digest.hexdigest()
        assert first["steps"] == 258 and first["against_tasks"]["marks"] == 69 and first["against_step_groups"]["marks"] == 201
        assert first["steps_found"]["exact"] == {"right": 258, "wrong": 0, "missed": 0}
        tasks[model] = {k: first["against_tasks"]["grouper_weights"]["task"]["within_1"][k] for k in ("right", "wrong", "missed")}
    assert tasks == {"v8": {"right": 47, "wrong": 6, "missed": 22}, "v9": {"right": 53, "wrong": 6, "missed": 16}}
    fitted_on = json.loads(groups.weights_for("task").read_text(encoding="utf-8"))["second_stage"]["parts"]
    assert "held_out_5" not in fitted_on


def test_the_sixth_part_s_first_scores_were_made_on_the_committed_recordings():
    """held_out_6, paced like a person and the blind check for v10: scored once with v9 (main, 64230fb) and once with
    v10 (76338f8, frozen before the part was recorded), and kept as they came out."""
    casts = sorted((SET.parent / "held_out_6").glob("*.cast"))
    digest = hashlib.sha256()
    for cast in casts:
        digest.update(hashlib.sha256(cast.read_bytes()).digest())
    scores = {}
    for model in ("v9", "v10"):
        first = json.loads((RESULTS / f"model0_sessions_SYNTHETIC_held_out_6_first_score_{model}_20261203.json").read_text(encoding="utf-8"))
        assert first["part"] == "held_out_6" and first["synthetic"] is True and first["counts_as_result"] is False
        assert first["recordings"] == len(casts) == 24 and first["inputs_sha256"] == digest.hexdigest()
        assert first["steps"] == 249 and first["against_tasks"]["marks"] == 60 and first["against_step_groups"]["marks"] == 195
        assert first["steps_found"]["exact"] == {"right": 249, "wrong": 0, "missed": 0}
        scores[model] = tuple(tuple(first[a]["grouper_weights"][lab]["within_1"][k] for k in ("right", "wrong", "missed"))
                              for a, lab in (("against_tasks", "task"), ("against_step_groups", "step")))
    assert scores == {"v9": ((45, 8, 15), (172, 3, 23)), "v10": ((45, 5, 15), (178, 3, 17))}
    assert "held_out_6" not in json.loads(groups.weights_for("task").read_text(encoding="utf-8"))["second_stage"]["parts"]


def test_the_sixth_part_is_paced_from_a_table_of_real_pauses_and_can_be_made_again():
    """Its pauses are drawn per mark from nine deciles of the pauses in the mentors' test part (summary numbers only),
    and depend only on the session and the shell family."""
    import sys

    sys.path.insert(0, str(RUNTIME / "eval" / "step_set"))
    import session_scenarios as S

    assert set(S.PAUSE_DECILES) == {"T", "s", ""} and all(len(d) == 9 and list(d) == sorted(d) for d in S.PAUSE_DECILES.values())
    assert S._pause("T", 0.95) == S.PAUSE_CAP and S._pause("", 0.0) == 0.2 and S._pause("s", 0.5) == 2.2
    a, b = S.script("held_out_6", "three_files", "bash"), S.script("held_out_6", "three_files", "bash")
    assert a == b and S.script("held_out_6", "three_files", "zsh") != a
    paced = [x.think for x in a if isinstance(x, S.Shell) and not x.last]
    assert all(t is not None and 0 < t <= S.PAUSE_CAP for t in paced) and max(paced) > 30
    earlier = [x.think for x in S.script("held_out_5", "rename_fix_backup", "bash") if isinstance(x, S.Shell)]
    assert earlier == [None] * len(earlier)  # the parts before it keep the recorder's short pauses


def test_the_scripted_marks_follow_the_label_rules():
    """runtime/model0/GROUP_LABEL_RULES.md, checked on every committed part so that fitting and scoring use one
    convention: an ssh starts a task and the first step on that host a step group; leaving that host is a step group;
    the exit that ends a recording continues; a fix after a failed step or a job's step, and that step run again,
    continue the failed step's group (rule 8)."""
    checked = {"ssh": 0, "leaving": 0, "fix or retry": 0}
    for part in ("held_out", "held_out_2", "held_out_3", "held_out_4", "held_out_5", "held_out_6"):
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
    assert checked == {"ssh": 57, "leaving": 63, "fix or retry": 69}


def test_a_step_is_a_hooked_line_a_line_on_another_host_or_leaving_that_host():
    rows = [{"chunk": 1, "where": "shell", "ran": True}, {"chunk": 2, "where": "shell", "ran": False},
            {"chunk": 3, "where": "nested shell", "ended_with": "enter"}, {"chunk": 4, "where": "nested shell", "ended_with": "ctrl-d"},
            {"chunk": 5, "where": "program", "ended_with": "enter"}, {"chunk": 6, "where": "terminal reply"}]
    assert sessions.truth_steps(rows) == [1, 3, 4]
