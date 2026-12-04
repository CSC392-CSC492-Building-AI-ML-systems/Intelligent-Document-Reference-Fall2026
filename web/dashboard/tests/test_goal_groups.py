"""KAN-153: the dashboard places each tagged step in the goal tree with the grouper's two levels (model0.groups)."""

import sys
from pathlib import Path

from contracts.annotation_v1 import goal_tree, root_of
from web.dashboard import pipeline

SAMPLE = pipeline.SAMPLE_RECORDINGS / "nginx-fix.cast"
FROM = "model0-groups-v10/task+step"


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


class _Says:
    """Stands in for a fitted model: answers with the starts it was given."""

    def __init__(self, starts):
        self._starts = starts
        self.ended = None

    def starts(self, commands, detail=0.0, ended=False):
        self.ended = ended
        return [bool(x) for x in self._starts[:len(commands)]]


def _with_levels(monkeypatch, tasks, steps):
    pipeline.group_goals([], [])  # puts runtime/ on the path
    from model0 import groups

    answers = {groups.weights_for("task"): _Says(tasks), groups.weights_for("step"): _Says(steps)}
    monkeypatch.setattr(groups, "load", lambda path=None: answers[path])
    return answers.values()


def test_tasks_are_goals_and_later_step_groups_are_sub_goals(monkeypatch):
    models = _with_levels(monkeypatch, tasks=[1, 0, 0, 0, 0, 1, 0], steps=[1, 0, 1, 0, 1, 1, 0])
    events, tags = _session(*[(f"cmd{n}", 1) for n in range(7)])
    pipeline.group_goals(events, tags)
    assert [m.ended for m in models] == [True, True]  # a stored session has ended, so its final exit continues (rule 5)
    # the task's first step group sits in the task; the next group of two is a sub-goal; a group of one sits in the task
    assert [a["depth"] for a in tags] == [0, 0, -1, 1, 1, 0, 0]
    nodes, node_of = goal_tree(tags)
    assert [(n["parent"], n["events"]) for n in nodes] == [(None, ["a1", "a2", "a5"]), ("g1", ["a3", "a4"]), (None, ["a6", "a7"])]
    assert nodes[1]["goal"] == "goal of cmd2"  # named by the tag of its first step
    assert node_of["a5"] == "g1" and node_of["a6"] == "g3"


def test_a_sub_goal_that_ends_its_task_closes_both(monkeypatch):
    _with_levels(monkeypatch, tasks=[1, 0, 0, 1], steps=[1, 1, 0, 1])
    events, tags = _session(*[(f"cmd{n}", 1) for n in range(4)])
    pipeline.group_goals(events, tags)
    assert [a["depth"] for a in tags] == [0, -1, 2, 0]
    nodes, _ = goal_tree(tags)
    assert [(n["parent"], n["events"]) for n in nodes] == [(None, ["a1"]), ("g1", ["a2", "a3"]), (None, ["a4"])]


def test_a_step_with_no_tag_does_not_hide_the_start_after_it(monkeypatch):
    _with_levels(monkeypatch, tasks=[1, 0, 1, 0], steps=[1, 0, 1, 0])
    events, tags = _session(*[(f"cmd{n}", 1) for n in range(4)])
    del tags[1]  # the tagger skipped the second command
    pipeline.group_goals(events, tags)
    assert [a["depth"] for a in tags] == [1, 0, 0]
    assert [n["events"] for n in goal_tree(tags)[0]] == [["a1"], ["a3", "a4"]]


def test_the_shipped_models_keep_a_retry_with_its_command_and_split_on_a_long_break():
    events, tags = _session(("cd proj", 1), ("ls", 1), ("git rm notes.txt", 1), ("sudo git rm notes.txt", 1), ("ssh otherbox", 600))
    assert pipeline.group_goals(events, tags) is tags
    nodes, node_of = goal_tree(tags)
    assert node_of["a1"] == node_of["a2"]  # ls right after cd
    assert node_of["a3"] == node_of["a4"]  # the same line again with sudo
    assert root_of(nodes, node_of["a5"]) != root_of(nodes, node_of["a1"])  # ten minutes later, somewhere else
    assert all(a["depth"] in (-1, 0, 1, 2) for a in tags)


def test_the_tagger_s_own_step_is_kept_beside_the_grouper_s():
    events, tags = _session(("make", 1), ("make test", 1))
    pipeline.group_goals(events, tags, detail=0.5)
    assert tags[0]["meta"] == {"depth_from": FROM, "group_detail": 0.5, "tagger_depth": -1}
    assert tags[1]["meta"]["tagger_depth"] == 2
    events, tags = _session(("make", 1))
    tags[0]["meta"] = {"note": "kept"}
    pipeline.group_goals(events, tags)
    assert tags[0]["meta"]["note"] == "kept" and tags[0]["meta"]["depth_from"] == FROM


def test_more_detail_never_makes_fewer_top_level_goals():
    lines = (("cd proj", 1), ("ls", 1), ("cat a.txt", 2), ("emacs a.txt", 20), ("git diff", 3), ("git add a.txt", 2), ("git commit -m a", 1),
             ("cd ..", 4))
    counts = []
    for detail in (-4.0, -1.0, 0.0, 1.0, 4.0):
        events, tags = _session(*lines)
        counts.append(sum(n["parent"] is None for n in goal_tree(pipeline.group_goals(events, tags, detail))[0]))
    assert counts == sorted(counts) and counts[0] == 1 and counts[-1] > counts[2] >= 1


def test_tags_for_other_events_and_empty_sessions_are_left_alone():
    assert pipeline.group_goals([], []) == []
    events, tags = _session(("ls", 1))
    other = {"type": "annotation", "id": "a9", "target": "f1", "goal": "edit", "tool": "none", "result": "unknown", "mistake": "none", "depth": -1}
    pipeline.group_goals(events + [{"type": "file_edit", "id": "f1", "t": 1.0}], tags + [other])
    assert other["depth"] == -1 and "meta" not in other


def test_without_the_grouper_the_tagger_s_tree_stands(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "REPO", tmp_path)  # no runtime/ folder there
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
    assert tags and all(a["meta"]["depth_from"] == FROM and a["depth"] in (-1, 0, 1, 2) for a in tags)
    nodes, node_of = goal_tree(tags)
    assert set(node_of) == {a["id"] for a in tags}
    assert 1 <= sum(n["parent"] is None for n in nodes) < sum(e["type"] == "command" for e in events)
