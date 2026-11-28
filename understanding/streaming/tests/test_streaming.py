"""Streaming annotation + runtime interface (docs/KAN-6-streaming-annotation.md section 3)."""

from __future__ import annotations

import json
import re

import pytest

from contracts import validate_session
from contracts.fixtures import ReplayModel, load_sessions
from understanding.modelio import Guarded, Logged, Model, UnscrubbedPrompt
from understanding.streaming import GoalTree, StreamingAnnotator, annotate_session, parse_labels

from capture.scrubbing.planted_set import build_cases

SESSIONS = load_sessions()


_VISIBLE = ("command", "output", "diff", "cwd", "path")


def _texts(ev):
    return [v for k, v in ev.items() if k in _VISIBLE and isinstance(v, str) and v]


def _prompt_events(prompt):
    """(context events, target event) parsed back out of a prompt."""
    lines = prompt.splitlines()
    assert "Event to annotate:" in lines, "prompt has no target section"
    cut = lines.index("Event to annotate:")
    context = [json.loads(ln) for ln in lines[:cut] if ln.startswith("{")]
    target = [json.loads(ln) for ln in lines[cut + 1 :] if ln.startswith("{")]
    assert len(target) == 1, "prompt must contain exactly one target event"
    return context, target[0]


def _texts_all(events):
    for e in events:
        yield from _texts(e)


class Spy:
    """Checks the model's actual input (F38): the target is the event being
    annotated, every context event is strictly earlier, and no text from a
    later event appears anywhere in the prompt (ids, cwd, paths included)."""

    def __init__(self, events):
        from artifacts.trainrec.core import compact, time_order

        self.steps = time_order(events)
        self.compact = compact
        self.calls = 0

    def complete(self, task, evidence_ids, prompt):
        self.calls += 1
        target = evidence_ids[0].split("#")[1]
        idx = next(i for i, e in enumerate(self.steps) if e["id"] == target)
        context, tgt = _prompt_events(prompt)
        assert tgt == self.compact(self.steps[idx]), "target in the prompt is not the annotated event"
        earlier = {e["id"] for e in self.steps[:idx]}
        assert {c["id"] for c in context} <= earlier, f"context for {target} includes a later event"
        if idx:
            assert context, "an event with earlier events must be annotated with context"
        seen = list(_texts_all(self.steps[: idx + 1]))
        body = prompt.split("Earlier events:", 1)[-1]  # the fixed instructions aren't session text
        for later in self.steps[idx + 1 :]:
            # a later id anywhere, in any spelling (JSON field, plain text, list), not just as "id": "c7"
            assert not re.search(rf"(?<![A-Za-z0-9_]){re.escape(later['id'])}(?![A-Za-z0-9_])", prompt),                 f"later id {later['id']} in the prompt for {target}"
            for text in _texts(later):
                if len(text) >= 4 and not any(text in s for s in seen):
                    # as JSON inside an event, or as raw (multi-line) text anywhere in the prompt
                    for spelling in {json.dumps(text, ensure_ascii=False)[1:-1], text}:
                        assert spelling not in body, f"future text leaked into prompt for {target}"
        return json.dumps({"goal": "g", "tool": "x", "result": "success", "mistake": "none", "summary": "s"})


@pytest.mark.parametrize("sid", sorted(SESSIONS))
def test_s1_no_future_access(sid):
    h, evs = SESSIONS[sid]
    spy = Spy(evs)
    annotate_session(spy, h, evs)
    assert spy.calls > 0


def _tree_by_target(anns):
    """target -> (target that opened its goal node, target that opened the parent node)."""
    from contracts.annotation_v1 import goal_tree

    nodes, node_of = goal_tree(anns)
    by = {n["id"]: n for n in nodes}
    tgt = {a["id"]: a["target"] for a in anns}
    opener = lambda nid: tgt[by[nid]["opened_by"]] if nid else None  # noqa: E731
    return {a["target"]: (opener(node_of[a["id"]]), opener(by[node_of[a["id"]]]["parent"])) for a in anns}


@pytest.mark.parametrize("sid", sorted(SESSIONS))
def test_s2_matches_fixture_labels_and_tree(sid):
    h, evs = SESSIONS[sid]
    out, sa = annotate_session(ReplayModel(), h, evs)
    fixture = [e for e in evs if e["type"] == "annotation"]
    assert {a["target"]: a["goal"] for a in out} == {a["target"]: a["goal"] for a in fixture}
    for f in ("tool", "result", "mistake", "summary", "depth"):
        assert {a["target"]: a.get(f) for a in out} == {a["target"]: a.get(f) for a in fixture}, f
    assert _tree_by_target(out) == _tree_by_target(fixture)
    assert len(sa.tree.roots) == 1


def test_s3_edits_annotated_instead_of_editor_command():
    h, evs = SESSIONS["mock-docker-build"]
    sa = StreamingAnnotator(ReplayModel(), h)
    cmd = next(e for e in evs if e["type"] == "command" and e["command"].startswith("vim"))
    edit = next(e for e in evs if e["type"] == "file_edit")
    assert sa.feed(cmd) == []  # held
    (ann,) = sa.feed(edit)
    assert ann["target"] == edit["id"]
    ls = next(e for e in evs if e["type"] == "command" and e["command"] == "ls")
    assert sa.feed(ls) == [] and [a["target"] for a in sa.flush()] == [ls["id"]]


def test_s4_goal_tree_rules():
    """AnnotationStandard depth: -1 opens a subgoal, 0 continues, N finishes N levels."""
    t = GoalTree()
    g1 = t.add("a1", "deploy", 0)
    g2 = t.add("a2", "fix the build", -1)
    assert t.nodes[g1].children[0].id == g2
    assert t.add("a3", "rebuild", 1) == g2  # finishes the subgoal: still part of it
    assert t.add("a4", "ship", 1) == g1  # back in deploy, which it finishes
    g3 = t.add("a5", "fix dns", 0)  # the previous task closed: a new top-level goal
    assert g3 not in (g1, g2)
    assert [r["id"] for r in t.to_dict()] == [g1, g3]
    assert t.add("a6", "x", 7) == g3 and t.current is None  # closing past the root is safe


def test_s5_bad_replies_and_misses():
    assert parse_labels("not json at all")["result"] == "unknown"
    got = parse_labels('Sure! {"goal": "g", "result": "great", "mistake": "yes", "summary": 3} hope that helps')
    assert got == {"goal": "g", "tool": "none", "subtools": [], "result": "unknown", "mistake": "none",
                   "mistake_note": "", "secrets": [], "summary": "g", "depth": 0}
    # F24: valid JSON with the wrong types never raises (containers, numbers, null, bool)
    for bad in ("[]", "{}", "null", "true", "3", '"x"'):
        for key in ("goal", "tool", "subtools", "result", "mistake", "mistake_note", "secrets", "summary", "depth"):
            labels = parse_labels(json.dumps({key: json.loads(bad)}))
            assert labels["result"] in ("success", "failure", "partial", "unknown") and labels["goal"]
    assert parse_labels(None)["result"] == "unknown" and parse_labels("{" * 5000)["result"] == "unknown"
    h, evs = SESSIONS["mock-python-venv"]

    class Flaky:
        n = 0

        def complete(self, task, ids, prompt):
            self.n += 1
            if self.n % 2:
                raise KeyError("miss")
            return "garbage"

    out, sa = annotate_session(Flaky(), h, evs)
    assert sa.failures > 0 and out and all(a["result"] == "unknown" for a in out)


def test_s6_guard_and_log():
    secret = next(p.value for c in build_cases() for p in c.planted if p.kind == "TOKEN")
    log = []
    m = Logged(Guarded(ReplayModel()), log)
    with pytest.raises(UnscrubbedPrompt) as e:
        m.complete("annotate", ["x#c1"], f"export GITHUB_TOKEN={secret}")
    assert secret not in str(e.value) and "TOKEN" in str(e.value)
    h, evs = SESSIONS["mock-docker-build"]
    out, _ = annotate_session(m, h, evs)
    assert out
    blob = json.dumps(log)
    assert "docker build" not in blob and "Build fails" not in blob  # no prompt or reply text
    assert {"task", "evidence", "prompt_chars", "reply_chars", "ok", "ms"} == set(log[-1])
    assert isinstance(ReplayModel(), Model)


def test_s7_output_is_schema_valid():
    h, evs = SESSIONS["mock-nginx-port"]
    base = [e for e in evs if e["type"] not in ("annotation", "correction")]
    out, _ = annotate_session(ReplayModel(), h, base)
    assert validate_session(h, base + out) == []


def test_refuses_unscrubbed():
    h, _ = SESSIONS["mock-nginx-port"]
    with pytest.raises(ValueError):
        StreamingAnnotator(ReplayModel(), {**h, "redaction": {}})


def test_guard_reads_json_escapes():
    """Escaped newlines aren't secrets; secrets inside escaped JSON still are."""
    secret = next(p.value for c in build_cases() for p in c.planted if p.kind == "TOKEN")
    m = Guarded(ReplayModel())
    false_positive = json.dumps({"output": "Enter password: \nWelcome to the MySQL monitor."})
    with pytest.raises(KeyError):  # passes the guard, then misses the replay (no recorded reply): fine
        m.complete("annotate", ["x#c1"], false_positive)
    hidden = json.dumps({"output": json.dumps({"access_token": secret})})  # double-escaped
    with pytest.raises(UnscrubbedPrompt):
        m.complete("annotate", ["x#c1"], hidden)


def test_stream_continues_after_wrongly_typed_replies():
    h, evs = SESSIONS["mock-python-venv"]

    class Typed:
        replies = ['{"result": []}', '{"result": {}}', '{"mistake": [1]}', '{"depth": "deep"}', '{"tool": {}}']
        n = 0

        def complete(self, task, ids, prompt):
            self.n += 1
            return self.replies[(self.n - 1) % len(self.replies)]

    out, sa = annotate_session(Typed(), h, evs)
    assert len(out) == len([e for e in evs if e["type"] == "command"])
    base = [e for e in evs if e["type"] not in ("annotation", "correction")]
    assert validate_session(h, base + out) == []


def test_output_matches_group2_standard():
    from contracts.annotation_v1 import to_standard

    h, evs = SESSIONS["mock-docker-build"]
    base = [e for e in evs if e["type"] not in ("annotation", "correction")]
    out, _ = annotate_session(ReplayModel(), h, base)
    cmds = {e["id"] for e in base if e["type"] == "command"}
    for a in out:
        if a["target"] in cmds:
            rec = to_standard(h["id"], a, base)
            assert {"idx", "goal", "tool", "result", "mistake"} <= set(rec)


def test_live_tree_huge_depth_closes_only_what_is_open():
    """N6: the live GoalTree treats depth 10**12 like closing everything open, at once."""
    import time

    from understanding.streaming.annotator import GoalTree

    t0 = time.perf_counter()
    tree = GoalTree()
    for i, d in enumerate([-1, 10 ** 12, 0]):
        tree.add(f"a{i}", "g", d)
    assert time.perf_counter() - t0 < 1.0 and len(tree.roots) == 2


# -- a model that stops answering (KAN-139) ---------------------------------------


class _Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def test_bounded_gives_up_on_a_hung_model_and_then_fails_fast_until_retry():
    import threading
    import time

    from understanding.modelio import Bounded, ModelUnavailable

    release, calls = threading.Event(), []

    class Hung:
        def complete(self, task, ids, prompt):
            calls.append(prompt)
            release.wait(10)
            return "{}"

    clock = _Clock()
    model = Bounded(Hung(), timeout_s=0.2, retry_after_s=30, clock=clock)
    started = time.monotonic()
    with pytest.raises(ModelUnavailable):
        model.complete("annotate", [], "p1")
    assert time.monotonic() - started < 2
    with pytest.raises(ModelUnavailable):  # within retry_after_s: not even tried
        model.complete("annotate", [], "p2")
    assert calls == ["p1"]
    release.set()
    for w in model.waiting:
        w.join(5)  # the late reply to p1 arrives (and is dropped)
    clock.now = 31
    assert model.complete("annotate", [], "p3") == "{}" and calls == ["p1", "p3"]


def test_bounded_caps_the_calls_left_waiting_on_a_hung_model():
    # review R6-robust-10: with no retry wait, each call used to start (and leak) another thread
    import threading

    from understanding.modelio import Bounded, ModelUnavailable

    release, calls = threading.Event(), []

    class Hung:
        def complete(self, task, ids, prompt):
            calls.append(prompt)
            release.wait(10)
            return "{}"

    model = Bounded(Hung(), timeout_s=0.05, retry_after_s=0, max_waiting=2)
    before = threading.active_count()
    for n in range(20):
        with pytest.raises(ModelUnavailable):
            model.complete("annotate", [], f"p{n}")
    assert calls == ["p0", "p1"] and threading.active_count() - before <= 2
    release.set()
    for w in model.waiting:
        w.join(5)
    assert model.complete("annotate", [], "again") == "{}"  # once the model answers, calls go through again


def test_bounded_turns_errors_into_model_unavailable_but_keeps_refusals():
    from understanding.modelio import Bounded, ModelUnavailable

    class Down:
        def complete(self, task, ids, prompt):
            raise ConnectionRefusedError("router not running")

    class Refuses:
        def complete(self, task, ids, prompt):
            raise UnscrubbedPrompt("still contains: ['TOKEN']")

    with pytest.raises(ModelUnavailable, match="ConnectionRefusedError"):
        Bounded(Down()).complete("annotate", [], "p")
    with pytest.raises(UnscrubbedPrompt):
        Bounded(Refuses()).complete("annotate", [], "p")


def test_an_unavailable_model_leaves_the_event_unannotated_and_the_stream_going():
    from understanding.modelio import ModelUnavailable

    class Flaky:
        def __init__(self):
            self.n = 0

        def complete(self, task, ids, prompt):
            self.n += 1
            if self.n == 1:
                raise ModelUnavailable("ConnectError")
            return json.dumps({"goal": "Build", "tool": "make", "result": "success", "mistake": "none", "depth": 0})

    header = {"id": "s", "redaction": {"version": "test"}}
    sa = StreamingAnnotator(Flaky(), header)
    cmd = lambda i, t: {"type": "command", "id": i, "t": t, "t_end": t + 1, "command": "make", "cwd": "/",  # noqa: E731
                        "exit_code": 0, "output": ""}
    out = sa.feed(cmd("c1", 1)) + sa.flush() + sa.feed(cmd("c2", 3)) + sa.flush()
    assert [a["target"] for a in out] == ["c2"]
    assert sa.unannotated == ["c1"] and sa.failures == 1


def test_a_command_that_is_only_a_scrubbed_value_is_not_tagged():
    """A password typed at the shell becomes the command "<PASSWORD_1>" (KAN-157): no model sees it,
    and no goal is named after it."""
    from understanding.modelio.rules import RuleAnnotator

    header = {"type": "session", "id": "t-hidden", "redaction": {"version": "scrub-0.6.0", "replaced": {"PASSWORD": 1}}}
    events = [
        {"type": "command", "id": "c1", "t": 1.0, "command": "<PASSWORD_1>", "cwd": "~", "exit_code": 127,
         "output": "bash: <PASSWORD_1>: command not found"},
        {"type": "command", "id": "c2", "t": 2.0, "command": "ls", "cwd": "~", "exit_code": 0, "output": "a.txt"},
    ]
    anns, _ = annotate_session(Guarded(RuleAnnotator()), header, events, model_name="rules")
    assert [a["target"] for a in anns] == ["c2"]
