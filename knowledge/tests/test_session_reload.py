"""Sessions finished while the servers run become searchable without a restart (KAN-136).

A real capture daemon session (Group 1's capture/live, with the rule annotator streaming tags) is
stopped into the session store while sessions.server, agent.server and the hint API are already
running on that store. Each finds it within 5 s, and loses it within 5 s once the file is deleted.
"""
import asyncio
import http.client
import sys
import threading
import time
from pathlib import Path

import pytest

from agent.knowledge import Knowledge
from agent.server import build_server as build_agent_server
from agent.server import watch_sessions
from copilot.api import HintServer, RateLimit
from copilot.hints import Hinter
from copilot.live import LiveSessions
from search.embed import HashEmbedder
from sessions.adapter import load_events
from sessions.mock import load_sessions
from sessions.server import build_server as build_sessions_server
from sessions.server import open_sessions

REPO = Path(__file__).resolve().parents[2]
MOCK_IDS = {e.session_id for e in load_sessions()}
WITHIN_S = 5.0


@pytest.fixture(scope="module")
def capture():
    """capture/ and understanding/ from the repo root; skipped where the checkout doesn't have them."""
    sys.path.insert(0, str(REPO))
    try:
        from capture.live import Session
        from capture.live.daemon import CaptureDaemon, send, serve
        from understanding.modelio import Guarded
        from understanding.modelio.rules import RuleAnnotator
        from understanding.streaming import StreamingAnnotator
    except ImportError as e:
        pytest.skip(f"capture/ or understanding/ is not importable here: {e}")
    finally:
        sys.path.remove(str(REPO))
    return Session, CaptureDaemon, send, serve, lambda h: StreamingAnnotator(Guarded(RuleAnnotator()), h, model_name="rules-v1")


def run_session(capture, capture_dir: Path, store: Path, work: Path) -> Path:
    """A deploy that fails, a config edit, the deploy again: run through the daemon's socket and stopped."""
    Session, CaptureDaemon, send, serve, annotator = capture
    s = Session.start(capture_dir, source="t", consent="synthetic", license="CC0-1.0", memory=True, store=store)
    ready = threading.Event()
    t = threading.Thread(target=serve, args=(CaptureDaemon(s, annotator),), kwargs={"ready": ready}, daemon=True)
    t.start()
    assert ready.wait(5)
    (work / "app.cfg").write_text("port = 80\n")
    for i, (cmd, code, edit) in enumerate([("make deploy", 2, None), ("vim app.cfg", 0, "port = 8080\n"),
                                           ("make deploy", 0, None)]):
        send(s.dir, {"op": "pre", "cmd": cmd, "cwd": str(work), "t": i * 2.0 + 1})
        if edit:
            (work / "app.cfg").write_text(edit)
        send(s.dir, {"op": "post", "exit": code, "t": i * 2.0 + 2})
    reply = send(s.dir, {"op": "stop"})
    t.join(5)
    assert reply["ok"], reply
    return Path(reply["events"])


def within(seconds, check):
    """How long until check() is true, polling the way a client would; fails after `seconds`."""
    started = time.monotonic()
    while not check():
        assert time.monotonic() - started < seconds, f"not seen within {seconds} s"
        time.sleep(0.2)
    return time.monotonic() - started


def test_servers_pick_up_a_stopped_session_and_drop_a_deleted_one(tmp_path, capture, monkeypatch):
    from mcp import Client

    store = tmp_path / "store"
    store.mkdir()
    monkeypatch.setenv("AUTODOCS_SESSIONS", str(store))  # the servers' default folder, as when run with no --sessions
    work = tmp_path / "w"
    work.mkdir()

    session_tools, session_live = open_sessions(None)
    # KAN-124: a store with no session file in it yet gives the mock sessions, as a missing one does
    assert session_live is not None and {e.session_id for e in session_tools.events} == MOCK_IDS
    sessions_server = build_sessions_server(session_tools, session_live)
    knowledge = Knowledge(str(tmp_path / "k.db"), HashEmbedder(), load_events(None))
    agent_server = build_agent_server(knowledge, watch_sessions(knowledge, None))
    hint_live = LiveSessions(store)
    hints = HintServer(Hinter(hint_live.tools, live=hint_live), port=0, rate=RateLimit(0, 0))
    # the error= path (copilot check --error) skips the recorded-error lookup, so only Hinter's fresh() updates it
    error_live = LiveSessions(store)
    error_hinter = Hinter(error_live.tools, live=error_live)
    threading.Thread(target=hints.serve_forever, daemon=True).start()

    def session_ids(server, tool):
        async def call():
            async with Client(server) as client:
                result = await client.call_tool(tool, {"query": "make deploy", "k": 20})
                return {h["record_id"].split("#")[0] for h in result.structured_content["result"]}
        return asyncio.run(call())

    def hint_status():
        connection = http.client.HTTPConnection("127.0.0.1", hints.server_address[1], timeout=5)
        connection.request("POST", "/hint", body="command=make+deploy&exit_code=2",
                           headers={"Content-Type": "application/x-www-form-urlencoded"})
        return connection.getresponse().status

    try:
        assert session_ids(sessions_server, "search_events") and session_ids(agent_server, "search")  # the mocks
        assert hint_status() == 204 and error_hinter.hint("make deploy", 2, error="") is None

        # capture outside the store, so the store only ever holds the finished file
        final = run_session(capture, tmp_path / "capturing", store, work)
        sid = final.name.split(".")[0]
        assert final.parent == store
        took = [within(WITHIN_S, lambda: session_ids(sessions_server, "search_events") == {sid}),  # and no mock
                within(WITHIN_S, lambda: session_ids(agent_server, "search") == {sid}),
                within(WITHIN_S, lambda: hint_status() == 200),
                within(WITHIN_S, lambda: error_hinter.hint("make deploy", 2, error="") is not None)]

        final.unlink()
        took += [within(WITHIN_S, lambda: sid not in session_ids(sessions_server, "search_events")),
                 within(WITHIN_S, lambda: sid not in session_ids(agent_server, "search")),
                 within(WITHIN_S, lambda: hint_status() == 204),
                 within(WITHIN_S, lambda: error_hinter.hint("make deploy", 2, error="") is None)]
        assert max(took) < WITHIN_S
    finally:
        hints.shutdown()
        hints.server_close()


def test_fresh_lists_the_folder_at_most_once_per_interval(tmp_path):
    live = LiveSessions(tmp_path, min_interval=60)
    listed = []
    live.refresh = lambda: listed.append(1) or live.tools
    live.fresh()
    assert listed == []  # listed when created, less than 60 s ago
    live.checked -= 61
    live.fresh()
    assert listed == [1]


DEPLOY = Path(__file__).resolve().parent / "data" / "sessions" / "deploy.events.jsonl"


def test_servers_started_before_the_store_exists_see_its_first_session(tmp_path, monkeypatch):
    """R6-store-7: on a fresh machine the store appears with the first stop; the mock sessions answer until then."""
    import json

    from mcp import Client

    store = tmp_path / "home" / "sessions"  # does not exist yet
    monkeypatch.setenv("AUTODOCS_SESSIONS", str(store))
    session_tools, session_live = open_sessions(None)
    sessions_server = build_sessions_server(session_tools, session_live)
    knowledge = Knowledge(str(tmp_path / "k.db"), HashEmbedder(), load_events(None))
    agent_server = build_agent_server(knowledge, watch_sessions(knowledge, None))

    def session_ids(server, tool):
        async def call():
            async with Client(server) as client:
                result = await client.call_tool(tool, {"query": "nginx", "k": 50})
                return {h["record_id"].split("#")[0] for h in result.structured_content["result"]}
        return asyncio.run(call())

    before = session_ids(sessions_server, "search_events")
    assert before and session_ids(agent_server, "search")  # the mock sessions, for now
    store.mkdir(parents=True)  # what the first capture.live stop does
    (store / "live-0123456789ab.events.jsonl").write_bytes(DEPLOY.read_bytes())
    sid = json.loads(DEPLOY.read_text(encoding="utf-8").splitlines()[0])["id"]
    for server, tool in ((sessions_server, "search_events"), (agent_server, "search")):
        within(WITHIN_S, lambda: session_ids(server, tool) == {sid})  # the store's session, and no mock any more


def test_a_file_removed_between_listing_and_reading_is_skipped(tmp_path, monkeypatch):
    """R6-store-8: deleting a session file is what KAN-136 supports, so it must never fail a request."""
    import copilot.live as live_module

    (tmp_path / "a.events.jsonl").write_bytes(DEPLOY.read_bytes())
    live = LiveSessions(tmp_path, min_interval=0)
    assert live.tools.events
    (tmp_path / "a.events.jsonl").write_bytes(DEPLOY.read_bytes() + b"\n")  # changed: read again on the next call
    real = live_module.read_session

    def gone(path):
        raise FileNotFoundError(path)

    for error in (gone, lambda path: (_ for _ in ()).throw(PermissionError(path))):
        monkeypatch.setattr(live_module, "read_session", error)
        assert live.fresh().events == []  # skipped for now, not an error
    monkeypatch.setattr(live_module, "read_session", real)
    assert live.fresh().events  # and back once it can be read


@pytest.mark.parametrize("first", ["finished", "live"])
def test_servers_started_on_an_empty_store_switch_to_its_first_session(tmp_path, monkeypatch, first):
    """KAN-124: a store that exists with only an empty live/ in it gives the mock sessions, so a server started on it
    must move to the store once the first session file appears there, finished or still being captured. Covers
    sessions.server, agent.server and the hint API's LiveSessions as copilot builds it with no --sessions."""
    import json

    from mcp import Client

    from sessions.adapter import default_session_dir

    store = tmp_path / "home" / "sessions"
    (store / "live").mkdir(parents=True)  # what the first capture.live start leaves before anything stops
    monkeypatch.setenv("AUTODOCS_SESSIONS", str(store))
    session_tools, session_live = open_sessions(None)
    sessions_server = build_sessions_server(session_tools, session_live)
    knowledge = Knowledge(str(tmp_path / "k.db"), HashEmbedder(), load_events(None))
    agent_server = build_agent_server(knowledge, watch_sessions(knowledge, None))
    copilot_live = LiveSessions(default_session_dir(), fallback=load_sessions())  # copilot/__main__.py, no --sessions

    def session_ids(server, tool):
        async def call():
            async with Client(server) as client:
                result = await client.call_tool(tool, {"query": "nginx", "k": 50})
                return {h["record_id"].split("#")[0] for h in result.structured_content["result"]}
        return asyncio.run(call())

    def copilot_ids():
        return {e.session_id for e in copilot_live.fresh().events}

    assert {e.session_id for e in session_tools.events} == MOCK_IDS == copilot_ids()
    assert {e.session_id for e in knowledge.sessions.events} == MOCK_IDS
    assert session_ids(sessions_server, "search_events") and session_ids(agent_server, "search")  # the mocks
    if first == "finished":
        (store / "live-0123456789ab.events.jsonl").write_bytes(DEPLOY.read_bytes())
    else:
        (store / "live" / "cap1").mkdir()
        (store / "live" / "cap1" / "live.events.jsonl").write_bytes(DEPLOY.read_bytes())
    sid = json.loads(DEPLOY.read_text(encoding="utf-8").splitlines()[0])["id"]
    for server, tool in ((sessions_server, "search_events"), (agent_server, "search")):
        within(WITHIN_S, lambda: session_ids(server, tool) == {sid})  # the store's session, and no mock any more
    within(WITHIN_S, lambda: copilot_ids() == {sid})
