"""KAN-153: the dashboard places each tagged step in the goal tree with the grouper (model0.groups)."""

from pathlib import Path

from contracts.annotation_v1 import goal_tree
from web.dashboard import pipeline

SAMPLE = pipeline.SAMPLE_RECORDINGS / "nginx-fix.cast"


def _session(*lines):
    """Command events and one tag each: every item is (command, seconds of pause before it)."""
    events, tags, t = [], [], 0.0
    for n, (command, pause) in enumerate(lines, 1):
        t += pause
        events.append({"type": "command", "id": f"c{n}", "t": t, "t_end": t + 0.2, "duration": 0.2, "command": command, "cwd": None,
                       "exit_code": 0, "output": "ok"})
        tags.append({"type": "annotation", "id": f"a{n}", "target": f"c{n}", "goal": f"goal of {command}", "tool": "sh",
                     "result": "success", "mistake": "none", "depth": -1 if n % 2 else 2})
        t += 0.2
    return events, tags


def test_the_grouper_decides_which_steps_share_a_goal():
    events, tags = _session(("cd proj", 1), ("ls", 1), ("git rm notes.txt", 1), ("sudo git rm notes.txt", 1), ("ssh otherbox", 600))
    out = pipeline.group_goals(events, tags)
    assert out is tags
    assert all(a["depth"] in (0, 1) for a in tags)  # no subgoals, and the tagger's own steps are not used
    assert tags[0]["depth"] == 0  # ls right after cd stays in the first goal
    assert tags[2]["depth"] == 0  # the retry with sudo stays with the command it retries
    assert tags[3]["depth"] == 1  # ten minutes later, somewhere else: the goal before it closes
    assert tags[-1]["depth"] == 0  # nothing follows the last step
    nodes, node_of = goal_tree(tags)
    assert all(n["parent"] is None for n in nodes)
    assert node_of["a1"] == node_of["a2"] and node_of["a3"] == node_of["a4"] != node_of["a5"]
    assert nodes[-1]["goal"] == "goal of ssh otherbox"  # a goal is named by its first step's tag


def test_the_tagger_s_own_step_is_kept_beside_the_grouper_s():
    events, tags = _session(("make", 1), ("make test", 1))
    pipeline.group_goals(events, tags, detail=0.5)
    assert tags[0]["meta"] == {"depth_from": "model0-groups-v1", "group_detail": 0.5, "tagger_depth": -1}
    assert tags[1]["meta"]["tagger_depth"] == 2
    events, tags = _session(("make", 1))
    tags[0]["meta"] = {"note": "kept"}
    pipeline.group_goals(events, tags)
    assert tags[0]["meta"]["note"] == "kept" and tags[0]["meta"]["depth_from"] == "model0-groups-v1"


def test_more_detail_never_makes_fewer_goals():
    lines = (("cd proj", 1), ("ls", 1), ("cat a.txt", 2), ("emacs a.txt", 20), ("git diff", 3), ("git add a.txt", 2), ("git commit -m a", 1),
             ("cd ..", 4))
    counts = []
    for detail in (-3.0, -1.0, 0.0, 3.0):
        events, tags = _session(*lines)
        counts.append(len(goal_tree(pipeline.group_goals(events, tags, detail))[0]))
    assert counts == sorted(counts) and counts[0] == 1 and counts[-1] == len(lines)


def test_a_step_with_no_tag_does_not_hide_the_start_after_it():
    events, tags = _session(("cd proj", 1), ("ls", 1), ("ssh otherbox", 600), ("uptime", 1))
    del tags[1]  # the tagger skipped `ls`
    pipeline.group_goals(events, tags)
    assert [a["depth"] for a in tags] == [1, 0, 0]
    assert len(goal_tree(tags)[0]) == 2


def test_tags_for_other_events_and_empty_sessions_are_left_alone():
    assert pipeline.group_goals([], []) == []
    events, tags = _session(("ls", 1))
    other = {"type": "annotation", "id": "a9", "target": "f1", "goal": "edit", "tool": "none", "result": "unknown", "mistake": "none", "depth": -1}
    pipeline.group_goals(events + [{"type": "file_edit", "id": "f1", "t": 1.0}], tags + [other])
    assert other["depth"] == -1 and "meta" not in other


def test_without_the_grouper_the_tagger_s_tree_stands(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "REPO", tmp_path)  # no runtime/ folder there
    import sys

    monkeypatch.setattr(sys, "path", [p for p in sys.path if not p.replace("\\", "/").endswith("/runtime")])
    for name in [m for m in sys.modules if m == "model0" or m.startswith("model0.")]:
        monkeypatch.delitem(sys.modules, name)
    events, tags = _session(("make", 1), ("ssh otherbox", 600))
    pipeline.group_goals(events, tags)
    assert [a["depth"] for a in tags] == [-1, 2] and "meta" not in tags[0]


def test_a_stored_sample_is_grouped_and_still_a_valid_session(tmp_path):
    done = pipeline.import_recording(SAMPLE.read_text(encoding="utf-8"), tmp_path, **pipeline.SAMPLE_PROVENANCE)
    header, events = pipeline.read_session(Path(tmp_path) / done.name)
    assert pipeline.validate_session(header, events) == []
    tags = [e for e in events if e["type"] == "annotation"]
    assert tags and all(a["meta"]["depth_from"] == "model0-groups-v1" and a["depth"] in (0, 1) for a in tags)
    commands = sum(e["type"] == "command" for e in events)
    assert 1 <= len(goal_tree(tags)[0]) < commands  # some steps share a goal
