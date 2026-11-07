"""Flywheel dataset packaging (KAN-83)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from contracts.fixtures import load_sessions
from understanding.streaming import StreamingAnnotator
from understanding.streaming.annotator import build_prompt
from artifacts.trainrec.core import export_sft
from artifacts.trainrec.dataset import _user_prompt, build, split_of, task_groups

FIX = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir()) / "data/samples/schema_v1_sessions"
S = load_sessions()


def _read(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def test_split_is_stable_and_roughly_proportional():
    assert split_of("abc", 0.1, 0.1, "v1") == split_of("abc", 0.1, 0.1, "v1")
    splits = [split_of(f"s{i}", 0.1, 0.1, "v1") for i in range(2000)]
    assert 0.07 < splits.count("test") / 2000 < 0.13 and 0.07 < splits.count("dev") / 2000 < 0.13


def test_same_task_sessions_share_a_group():
    g = task_groups(list(S.values()))
    assert g["mock-nginx-port"] == g["mock-nginx-port-rerun"]
    assert len({g[k] for k in S}) == len(S) - 1


def test_build_outputs_and_no_leakage(tmp_path):
    m = build(FIX.glob("*.events.jsonl"), tmp_path, dev=0.3, test=0.3)
    where = {}
    for split, info in m["splits"].items():
        for sid in info["sessions"]:
            assert sid not in where, f"{sid} in two splits"
            where[sid] = split
    assert where["mock-nginx-port"] == where["mock-nginx-port-rerun"]
    total_sft = sum(len(_read(tmp_path / f"sft.{s}.jsonl")) for s in ("train", "dev", "test"))
    assert total_sft == sum(info["sft"] for info in m["splits"].values()) > 20
    for s in ("train", "dev", "test"):
        for row in _read(tmp_path / f"sft.{s}.jsonl"):
            assert [x["role"] for x in row["messages"]] == ["system", "user", "assistant"]
            json.loads(row["messages"][2]["content"])  # assistant answer is the JSON the annotator parses
            assert where[row["meta"]["session"]] == s
        for row in _read(tmp_path / f"dpo.{s}.jsonl"):
            assert row["chosen"] != row["rejected"] and row["prompt"][-1]["role"] == "user"


def test_adding_sessions_never_moves_old_ones(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    few = tmp_path / "few"
    few.mkdir()
    for name in ("mock-docker-build", "mock-git-conflict"):
        shutil.copy(FIX / f"{name}.events.jsonl", few)
    m1 = build(few.glob("*.events.jsonl"), a, 0.3, 0.3)
    m2 = build(FIX.glob("*.events.jsonl"), b, 0.3, 0.3)
    loc = lambda m: {s: k for k, v in m["splits"].items() for s in v["sessions"]}  # noqa: E731
    assert all(loc(m2)[s] == split for s, split in loc(m1).items())


def test_duplicates_dropped(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    shutil.copy(FIX / "mock-docker-build.events.jsonl", src / "a.events.jsonl")
    shutil.copy(FIX / "mock-docker-build.events.jsonl", src / "b.events.jsonl")
    m = build(src.glob("*.events.jsonl"), tmp_path / "out")
    assert m["duplicates_dropped"] > 0


def test_train_serve_prompt_parity():
    """The training prompt for an event is exactly what the streaming annotator sends live."""
    h, evs = S["mock-docker-build"]
    base = [e for e in evs if e["type"] not in ("annotation", "correction")]
    sent = {}

    class Capture:
        def complete(self, task, ids, prompt):
            sent[ids[0].split("#")[1]] = prompt
            target = ids[0].split("#")[1]
            ann = next(e for e in evs if e.get("target") == target) if any(e.get("target") == target for e in evs) else None
            if ann is None:
                raise KeyError(target)
            return json.dumps({k: ann.get(k) for k in ("goal", "tool", "result", "mistake", "summary")})

    sa = StreamingAnnotator(Capture(), h)
    for e in base:
        sa.feed(e)
    sa.flush()
    records = {r["input"]["target"]["id"]: r for r in export_sft(h, evs)}
    checked = 0
    for target, prompt in sent.items():
        if target in records:
            assert _user_prompt(records[target]) == prompt, target
            checked += 1
    assert checked >= 4
    assert build_prompt  # imported for readers: this is the serving-side builder



# -- audit regressions (F11, F28, F29) -----------------------------------------------

from contracts import dumps_session  # noqa: E402


def _session(sid: str, cmds: list[str], task: str | None = None) -> tuple[dict, list[dict]]:
    h = {"type": "session", "schema": "events-v1", "id": sid, "origin": "mock",
         "provenance": {"source": "t", "consent": "synthetic", "license": "CC0-1.0"},
         "redaction": {"version": "scrub-0.3.0", "replaced": {}}}
    if task:
        h["task"] = task
    evs = []
    for k, c in enumerate(cmds, 1):
        evs.append({"type": "command", "id": f"c{k}", "t": float(k), "t_end": k + 0.5, "duration": 0.5, "command": c,
                    "cwd": "/w", "exit_code": 0, "output": "ok"})
        evs.append({"type": "annotation", "id": f"a{k}", "target": f"c{k}", "goal": "Run the tests", "tool": c.split()[0],
                    "result": "success", "mistake": "none", "summary": f"Ran {c}."})
    return h, evs


def _write(d: Path, sessions) -> list[Path]:
    d.mkdir(parents=True, exist_ok=True)
    out = []
    for h, evs in sessions:
        p = d / f"{h['id']}.events.jsonl"
        p.write_text(dumps_session(h, evs), encoding="utf-8")
        out.append(p)
    return out


def _where(m: dict) -> dict:
    return {sid: split for split, info in m["splits"].items() for sid in info["sessions"]}


def test_diagnostic_steps_do_not_split_a_task(tmp_path):
    """F11: the same task with ls/pwd added stays in one split."""
    plain = _session("a00", ["python -m pytest"])
    noisy = _session("a03", ["ls", "pwd", "python -m pytest"])
    assert task_groups([plain, noisy])["a00"] == task_groups([plain, noisy])["a03"]
    for salt in ("v1", "v2", "v3", "v4"):
        m = build(_write(tmp_path / f"in-{salt}", [plain, noisy]), tmp_path / f"out-{salt}", dev=0.3, test=0.3, salt=salt)
        w = _where(m)
        assert w["a00"] == w["a03"], salt


def test_curated_task_ids_decide_and_unmatched_heuristics_are_proposals(tmp_path):
    one = _session("s1", ["make deploy"], task="deploy")
    two = _session("s2", ["kubectl apply -f k8s/", "make smoke"], task="deploy")  # nothing alike, same curated task
    m = build(_write(tmp_path / "in", [one, two]), tmp_path / "out", dev=0.3, test=0.3)
    w = _where(m)
    assert w["s1"] == w["s2"] and m["tasks"]["s1"] == "task:deploy"


def test_adding_a_run_never_moves_earlier_sessions(tmp_path):
    """F28: s005 keeps its split when an identical, earlier-named run arrives."""
    out = tmp_path / "out"
    first = [_session("s005", ["python -m pytest"])] + [_session(f"u{i}", [f"make target{i}"]) for i in range(6)]
    m1 = build(_write(tmp_path / "v1", first), out, dev=0.3, test=0.3)
    before = _where(m1)
    m2 = build(_write(tmp_path / "v2", first + [_session("s000", ["python -m pytest"])]), out, dev=0.3, test=0.3)
    after = _where(m2)
    assert all(after[sid] == split for sid, split in before.items())
    assert after["s000"] == after["s005"]  # the new run joins its task's split
    assert json.loads((out / "splits.lock.json").read_text())["sessions"]["s005"] == before["s005"]


def test_a_session_joining_two_splits_is_held_out(tmp_path):
    out = tmp_path / "out"
    a, b = _session("a", ["make one"], task="t1"), _session("b", ["make two"], task="t2")
    build(_write(tmp_path / "v1", [a, b]), out, dev=0.0, test=0.5)
    lock = json.loads((out / "splits.lock.json").read_text())
    lock["sessions"] = {"a": "train", "b": "test"}
    (out / "splits.lock.json").write_text(json.dumps(lock))
    c = _session("c", ["make one"])
    m = build(_write(tmp_path / "v2", [a, b, c]), out, dev=0.0, test=0.5, tasks={"c": "t1"})
    assert _where(m)["c"] == "train"  # joins t1
    bridge = _session("d", ["make one"])
    m = build(_write(tmp_path / "v3", [a, b, bridge]), out, dev=0.0, test=0.5,
              tasks={"a": "t1", "b": "t1", "d": "t1"})  # someone merged the two tasks: d can't go anywhere safely
    assert "d" not in _where(m) and m["conflicts"][0]["session"] == "d"


def test_curated_and_uncurated_runs_of_one_task_share_a_split(tmp_path):
    """N2: a labelled run and an identical unlabelled one are one task, never train and dev at once."""
    for salt in ("v1", "v2", "v3", "v4", "v5"):
        a = _session("a", ["python -m pytest"], task="curated-task")
        b = _session("b", ["python -m pytest"])
        m = build(_write(tmp_path / f"in-{salt}", [a, b]), tmp_path / f"out-{salt}", dev=0.3, test=0.3, salt=salt)
        w = _where(m)
        assert w["a"] == w["b"] and m["tasks"]["b"] == "task:curated-task" and m["conflicts"] == [], salt


def test_unlabelled_run_between_two_curated_tasks_is_held_out(tmp_path):
    a = _session("a", ["python -m pytest"], task="t1")
    b = _session("b", ["python -m pytest"], task="t2")
    c = _session("c", ["python -m pytest"])
    m = build(_write(tmp_path / "in", [a, b, c]), tmp_path / "out", dev=0.3, test=0.3)
    assert "c" not in _where(m) and m["conflicts"][0]["session"] == "c"


def test_training_answer_has_every_field_the_server_reads():
    """F29: the assistant answer parses back to exactly the training labels (incl. depth)."""
    from understanding.streaming import parse_labels
    from artifacts.trainrec.core import ANN_FIELDS
    from artifacts.trainrec.dataset import to_sft_chat

    for sid, (h, evs) in S.items():
        for r in export_sft(h, evs):
            chat = to_sft_chat(r)
            answer = json.loads(chat["messages"][2]["content"])
            assert set(answer) == set(ANN_FIELDS), sid
            assert parse_labels(chat["messages"][2]["content"]) == answer == r["output"]
