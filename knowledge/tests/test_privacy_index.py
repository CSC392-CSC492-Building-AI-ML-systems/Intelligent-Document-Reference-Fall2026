"""Privacy test through search, MCP, hints, Q&A and the dashboard (KAN-126, extends KAN-36).

Each planted-secret recording (capture/scrubbing/planted_set.py) goes in both ways capture
takes it, into a session store (KAN-124):

* import: ``python -m capture.live import`` with no ``-o``, then tagged by the rule annotator;
* live: a real capture daemon session over its socket, with the recording as its raw cast, the
  rule annotator streaming tags, commands that type every planted value (one failing, then
  fixed) and a file edit that writes every planted value into a ``.env``.

That store is indexed into a knowledge SQLite file and read by every reader. No planted value,
and no 8-character piece of a planted secret, may appear in:

* the stored session files, including the live stream (``live.events.jsonl``) read before ``stop``
  deletes it;
* the SQLite file's bytes (and its -wal / -shm files);
* any MCP tool result on agent.server (which carries the session tools too), including searches
  for the planted values themselves;
* the prompts ``ask`` and ``generate_runbook`` send to the model;
* hint lines, from the finished sessions and from the live stream while the capture still runs;
* the dashboard's HTML;
* logs: capture's CLI output and everything logged while indexing and answering.

One store per recording, as in capture's own KAN-36 test (capture/live/tests/test_privacy_pipeline.py),
because a value planted in one recording can be an ordinary word in another ("deploy" is a planted
user name in one and part of a window title in another).
"""
import asyncio
import json
import logging
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
FRAGMENT = 8
SINKS = ["stored session files", "sqlite bytes", "MCP tool results", "model prompts", "hint lines", "dashboard HTML", "logs"]

sys.path.insert(0, str(REPO))
try:
    from capture.live import Session
    from capture.live.daemon import CaptureDaemon, send, serve
    from capture.scrubbing.detect import SECRET_KINDS
    from capture.scrubbing.planted_set import build_cases
    from contracts import dumps_session, loads_session
    from contracts import store as session_store
    from understanding.modelio import Guarded
    from understanding.modelio.rules import RuleAnnotator
    from understanding.streaming import StreamingAnnotator, annotate_session
    from web.dashboard.pages import render_home, render_session
    CASES = build_cases()
except ImportError as e:
    # Skip only in a checkout without the other groups' folders: they are standard library only, so in this
    # repo (and in CI's knowledge job) a failed import is a real error, not a reason to skip.
    if all((REPO / folder).is_dir() for folder in ("capture", "contracts", "understanding", "web")):
        raise
    MISSING, CASES = str(e), []
else:
    MISSING = None
finally:
    sys.path.remove(str(REPO))

pytestmark = pytest.mark.skipif(MISSING is not None, reason=f"capture/, understanding/ or web/ is not in this checkout: {MISSING}")


class Recorder(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines: list[str] = []

    def emit(self, record):
        self.lines.append(self.format(record))


def rule_annotator():
    return Guarded(RuleAnnotator())


def import_case(case, store: Path, work: Path, logs: list[str]) -> None:
    src = work / "raw.cast"  # the raw input, outside the store: the only unscrubbed file
    src.write_text(case.cast, encoding="utf-8")
    terms = [x for t in case.extra_terms for x in ("--term", t)]
    env = {**os.environ, "PYTHONPATH": str(REPO), session_store.ENV: str(store)}
    r = subprocess.run([sys.executable, "-m", "capture.live", "import", str(src), "--source", "test",
                        "--consent", "synthetic", "--license", "CC0-1.0", *terms],
                       capture_output=True, text=True, env=env, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    logs += [r.stdout, r.stderr]
    src.unlink()
    (out,) = session_store.finished_files(store)  # tag it the way the pipeline does, in place
    header, events = loads_session(out.read_text(encoding="utf-8"))
    annotations, _ = annotate_session(rule_annotator(), header, events)
    out.write_text(dumps_session(header, events + annotations), encoding="utf-8")


def read_live(store: Path) -> tuple[str, list[str]]:
    """While the capture runs: the live stream as stored, and the hints the hint API gives from it."""
    from copilot.hints import Hinter
    from copilot.live import LiveSessions

    (live_file,) = session_store.live_files(store)
    text = live_file.read_text(encoding="utf-8")
    live = LiveSessions(store)
    hinter = Hinter(live.tools, live=live)
    hints = []
    for e in (e for e in live.tools.events if e.kind == "command" and e.exit_code not in (0, None)):
        for error in ("", e.output_tail):
            hint = hinter.hint(e.command, e.exit_code, cwd=e.cwd, error=error)
            hints += [hint.text] if hint else []
    return text, hints


def live_case(case, store: Path, work: Path) -> tuple[str, list[str]]:
    s = Session.start(session_store.new_capture_dir(store), source="test", consent="synthetic", license="CC0-1.0",
                      extra_terms=case.extra_terms, cols=120, rows=32, memory=True, store=store)
    s.raw_cast_path.write_text(case.cast, encoding="utf-8")
    daemon = CaptureDaemon(s, lambda h: StreamingAnnotator(rule_annotator(), h, model_name="rules-v1"))
    ready = threading.Event()
    t = threading.Thread(target=serve, args=(daemon,), kwargs={"ready": ready}, daemon=True)
    t.start()
    assert ready.wait(5)
    steps = [(f"echo {v.value}", 0, False) for v in case.planted]
    if case.planted:  # a failure with a planted value in it, fixed by editing .env: something to hint about
        v = case.planted[0].value
        steps = [(f"./release --key {v}", 1, False), ("vim .env", 0, True), (f"./release --key {v}", 0, False)] + steps
    (work / ".env").write_text("A=1\n", encoding="utf-8")
    for n, (cmd, code, edit) in enumerate(steps):
        send(s.dir, {"op": "pre", "cmd": cmd, "cwd": str(work), "t": 100.0 + n})
        if edit:
            (work / ".env").write_text("".join(f"VALUE_{i}={x.value}\n" for i, x in enumerate(case.planted)), encoding="utf-8")
        send(s.dir, {"op": "post", "exit": code, "t": 100.5 + n})
    live = read_live(store)  # stop deletes the live stream: check what readers saw while it ran (R6-store-10)
    reply = send(s.dir, {"op": "stop"})
    t.join(5)
    assert reply["ok"], reply
    return live


def query_everything(server, events, planted: list[str]) -> list[str]:
    """Every MCP tool on agent.server, with queries from the sessions and the planted values themselves."""
    from mcp import Client

    commands = sorted({e.command for e in events if e.command})
    goals = sorted({g for e in events for g in e.goal_path})
    paths = sorted({e.path for e in events if e.path}) + [".env"]
    failures = [e for e in events if e.kind == "command" and e.exit_code not in (0, None)]

    async def run():
        results = []
        async with Client(server) as client:
            async def call(tool, args):
                r = await client.call_tool(tool, args)
                results.append(json.dumps(r.structured_content) + json.dumps([c.model_dump() for c in r.content]))
            for query in commands + planted + ["password", "token secret key", "ssh mysql"]:
                await call("search", {"query": query, "k": 50})
                await call("search_events", {"query": query, "k": 50})
                await call("how_did_i_fix", {"error": query})
            for e in failures:
                await call("how_did_i_fix", {"error": e.output_tail or e.command, "command": e.command})
            for path in paths:
                await call("get_file_history", {"path": path})
            for goal in goals:
                await call("generate_runbook", {"goal": goal})
            for question in commands + ["What did I release, and with which key?"]:  # ask echoes the question
                await call("ask", {"question": question})
            await call("list_recent_changes", {})
        return results

    return asyncio.run(run())


@pytest.fixture(scope="module", params=CASES, ids=[c.name for c in CASES])
def sinks(request, tmp_path_factory):
    """One recording through import and live capture into the index and every reader; what each sink got."""
    import agent.server
    import sessions.server
    from agent.knowledge import Knowledge
    from copilot.hints import Hinter
    from search.embed import HashEmbedder
    from sessions.adapter import load_events

    case = request.param
    root = tmp_path_factory.mktemp(case.name)
    store, work = root / "store", root / "work"
    store.mkdir()
    work.mkdir()
    logs: list[str] = []
    recorder = Recorder()
    prompts: list[str] = []
    tasks: set[str] = set()

    def fake_router(task, **kw):
        def complete(prompt):
            prompts.append(prompt)
            tasks.add(task)
            return "Do what the sources say [1]." if task == "qa" else "1. Run the recorded steps."
        return complete

    logging.getLogger().addHandler(recorder)
    old_level = logging.getLogger().level
    logging.getLogger().setLevel(logging.DEBUG)
    try:
        import_case(case, store, work, logs)
        live_text, live_hints = live_case(case, store, work)
        assert len(session_store.finished_files(store)) == 2 and session_store.live_files(store) == []

        db = root / "knowledge.db"
        with pytest.MonkeyPatch.context() as mp:
            mp.setenv(session_store.ENV, str(store))  # every reader on its default path
            mp.setattr(agent.server, "router_complete", fake_router)
            mp.setattr(sessions.server, "router_complete", fake_router)
            knowledge = Knowledge(str(db), HashEmbedder(), load_events(None))
            events = knowledge.sessions.events
            assert events and any(e.path and e.path.endswith(".env") for e in events) == bool(case.planted)
            tool_results = query_everything(agent.server.build_server(knowledge), events,
                                            [v.value for v in case.planted])
            hinter = Hinter(knowledge.sessions)
            hints = []
            for e in (e for e in events if e.kind == "command" and e.exit_code not in (0, None)):
                for error in ("", e.output_tail):
                    hint = hinter.hint(e.command, e.exit_code, cwd=e.cwd, error=error)
                    hints += [hint.text] if hint else []
        files = session_store.finished_files(store)
        html = [render_home(store)] + [render_session(f) for f in files]
        db_bytes = b"".join(Path(str(db) + s).read_bytes() for s in ("", "-wal", "-shm") if Path(str(db) + s).exists())
    finally:
        logging.getLogger().removeHandler(recorder)
        logging.getLogger().setLevel(old_level)

    if case.planted:  # every sink was really exercised
        assert hints, "no hint at all: the hint sink wasn't exercised"
        assert live_hints, "no hint from the live stream: that path wasn't exercised"
        assert "release" in live_text, "the live stream doesn't hold the commands"
        assert tasks == {"qa", "generate_artifact"}, f"model prompts sent only for {tasks}"
        assert b"release" in db_bytes, "the index doesn't hold the live session"
    return case, {
        "stored session files": "".join(f.read_text(encoding="utf-8") for f in store.rglob("*") if f.is_file()) + live_text,
        "sqlite bytes": db_bytes.decode("latin-1"),
        "MCP tool results": "\n".join(tool_results),
        "model prompts": "\n".join(prompts),
        "hint lines": "\n".join(hints + live_hints),
        "dashboard HTML": "\n".join(html),
        "logs": "\n".join(logs + recorder.lines),
    }


def leaks(case, text: str) -> list[str]:
    """The planted values in text, and pieces of planted secrets (the same check as capture's KAN-36 test)."""
    found = []
    for v in case.planted:
        if v.value in text:
            found.append(f"planted {v.kind}")
        elif v.kind in SECRET_KINDS and len(v.value) >= FRAGMENT:
            if any(v.value[i:i + FRAGMENT] in text for i in range(len(v.value) - FRAGMENT + 1)):
                found.append(f"a piece of planted {v.kind}")
    return found


@pytest.mark.parametrize("sink", SINKS)
def test_no_planted_value_reaches(sinks, sink):
    case, got = sinks
    assert leaks(case, got[sink]) == [], f"{case.name}: found in {sink}"


def test_the_check_finds_a_planted_value():
    """The leak check itself works: a planted value, or a piece of a secret, in a sink is reported."""
    case = next(c for c in CASES if any(v.kind == "TOKEN" for v in c.planted))
    token = next(v for v in case.planted if v.kind == "TOKEN").value
    assert leaks(case, f"... {token[3:3 + FRAGMENT]} ...") and leaks(case, token) and leaks(case, "nothing here") == []
