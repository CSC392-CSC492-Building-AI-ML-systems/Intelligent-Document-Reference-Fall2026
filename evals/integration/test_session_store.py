"""One session store (KAN-124): a live daemon session, stopped, is one annotated file that
every reader finds at the shared default path, and each reader sees each event exactly once.

The readers run with no path at all, so they use the default (``$AUTODOCS_SESSIONS``,
pointed at a temporary folder here): the dashboard server, the training export and
post-mortem CLIs, and knowledge's session loader. A second session in the older
per-folder layout (``--dir`` with no store: ``session.events.jsonl`` next to
``live.events.jsonl``) sits in the same store and must also count once.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import re
import threading
import urllib.request
from pathlib import Path

import pytest

from capture.live import Session
from capture.live.daemon import CaptureDaemon, send, serve
from contracts import loads_session, validate_session
from contracts import store as session_store
from understanding.modelio import Guarded
from understanding.modelio.rules import RuleAnnotator
from understanding.review import make_corrections, rows
from understanding.streaming import StreamingAnnotator

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
STEPS = [("make deploy", 2, None), ("cat app.cfg", 0, None), ("vim app.cfg", 0, "port = 8080\n"), ("make deploy", 0, None)]


@pytest.fixture
def store(tmp_path, monkeypatch):
    s = tmp_path / "store"
    monkeypatch.setenv(session_store.ENV, str(s))
    return s


def _live_session(capture_dir: Path, work: Path, store: Path | None, review: bool) -> Path:
    """A real capture daemon over a socket, with the rule annotator streaming tags; optionally a reviewer
    correction and an interviewer's explanation written to the live file while it runs. Returns the final file."""
    s = Session.start(capture_dir, source="t", consent="synthetic", license="CC0-1.0", now=0.0, memory=True, store=store)
    d = CaptureDaemon(s, lambda h: StreamingAnnotator(Guarded(RuleAnnotator()), h, model_name="rules-v1"))
    ready = threading.Event()
    t = threading.Thread(target=serve, args=(d,), kwargs={"ready": ready}, daemon=True)
    t.start()
    assert ready.wait(5)
    (work / "app.cfg").write_text("port = 80\n")
    for i, (cmd, code, edit) in enumerate(STEPS):
        send(s.dir, {"op": "pre", "cmd": cmd, "cwd": str(work), "t": i * 2.0 + 1})
        if edit:
            (work / "app.cfg").write_text(edit)
        send(s.dir, {"op": "post", "exit": code, "t": i * 2.0 + 2})
        if review and i == 0:
            live = s.dir / session_store.LIVE_FILE
            ann = rows(loads_session(live.read_text(encoding="utf-8"))[1], mistakes=True)[0]
            make_corrections(live, ann["id"], {"summary": "Deploy failed: the port was still 80."}, "rev-1")
            with live.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"type": "explanation", "id": "q1", "target": ann["target"], "question": "Why?",
                                     "answer": "Checking the port first.", "source": "typed", "author": "me"}) + "\n")
    reply = send(s.dir, {"op": "stop"})
    t.join(5)
    assert reply["ok"], reply
    return Path(reply["events"])


def _expected(files: list[Path]) -> tuple[list[str], list[str]]:
    """Evidence ids of every command and edit, and of every annotated event, in the finished files."""
    events, annotated = [], []
    for f in files:
        h, evs = loads_session(f.read_text(encoding="utf-8"))
        assert validate_session(h, evs) == []
        events += [f"{h['id']}#{e['id']}" for e in evs if e["type"] in ("command", "file_edit")]
        annotated += [f"{h['id']}#{e['target']}" for e in evs if e["type"] == "annotation"]
    return events, annotated


def _env(store: Path) -> dict:
    return {**os.environ, "PYTHONPATH": str(REPO), session_store.ENV: str(store)}


def test_a_stopped_live_session_is_one_file_every_reader_sees_once(tmp_path, store):
    work = tmp_path / "w"
    work.mkdir()
    capture_dir = session_store.new_capture_dir()  # what `capture.live start` with no --dir uses
    assert capture_dir.parent == store / session_store.LIVE_DIR
    final = _live_session(capture_dir, work, store, review=True)

    # capture: one file, named by session id, at the default path; the capture folder and live stream are gone
    h, evs = loads_session(final.read_text(encoding="utf-8"))
    assert final == session_store.session_path(store, h["id"]) and final.parent == store
    assert not capture_dir.exists() and session_store.live_files(store) == []
    assert sorted(p.name for p in store.iterdir()) == sorted([final.name, session_store.LIVE_DIR])
    # the live file's annotations, the reviewer's correction and the explanation were merged into it
    types = [e["type"] for e in evs]
    assert types.count("annotation") == len(STEPS) and "correction" in types and "explanation" in types
    assert validate_session(h, evs) == []

    # an older per-folder capture in the same store: session.events.jsonl next to its live.events.jsonl
    legacy = _live_session(store / "older", work, None, review=False)
    assert legacy == store / "older" / "session.events.jsonl" and (store / "older" / session_store.LIVE_FILE).exists()

    files = session_store.finished_files(store)
    assert files == sorted([final, legacy])
    expected, annotated = _expected(files)
    assert len(expected) == len(set(expected)) == 2 * (len(STEPS) + 1)  # 4 commands and 1 edit each

    # knowledge: the session loader with no folder reads the store
    pytest.importorskip("pydantic")
    sys.path.insert(0, str(REPO / "knowledge"))
    try:
        from sessions.adapter import load_events
    finally:
        sys.path.remove(str(REPO / "knowledge"))
    loaded = load_events()
    ids = [e.id for e in loaded]
    assert sorted(ids) == sorted(expected)
    corrected = next(e for e in loaded if e.id == f"{h['id']}#c1")
    assert corrected.notes["summary"] == "Deploy failed: the port was still 80." and "Checking the port" in corrected.notes["why"]

    # dashboard: the server's default folder lists each session once, each page shows each event once
    from web.dashboard.server import build

    srv = build(["--port", "0"])
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        home = urllib.request.urlopen(base + "/", timeout=10).read().decode()
        # a row links to its session from its name and from its next step (KAN-154): each session is one row
        assert home.count('<tr id="s-') == 2
        links = list(dict.fromkeys(part.split('"', 1)[0] for part in home.split('href="/session/')[1:]))
        assert len(links) == 2
        shown = 0
        for link in links:
            page = urllib.request.urlopen(f"{base}/session/{link}", timeout=10).read().decode()
            # Session review (KAN-112): every step is one <li id=<event id>> in the goal tree or under "Not annotated"
            shown += len(re.findall(r'<li id="[^"]*"><a class="[^"]*" href="/session/[^"]*\?step=', page))
        # a command that edited a file is shown as its edit step (as in the post-mortems), so it isn't listed twice
        folded = 0
        for f in files:
            evs_f = loads_session(f.read_text(encoding="utf-8"))[1]
            folded += len({e.get("command_id") for e in evs_f if e.get("type") == "file_edit"} - {None})
        assert folded == 2 and shown == len(expected) - folded
    finally:
        srv.shutdown()
        srv.server_close()

    # training export: one record per annotated event, none twice
    out = tmp_path / "records.jsonl"
    r = subprocess.run([sys.executable, "-m", "artifacts.trainrec", "export", "-o", str(out), "--kind", "sft"],
                       capture_output=True, text=True, cwd=REPO, env=_env(store))
    assert r.returncode == 0, r.stderr
    targets = [json.loads(line)["provenance"]["evidence"][-1] for line in out.read_text(encoding="utf-8").splitlines()]
    assert sorted(targets) == sorted(annotated) and len(targets) == len(set(targets)) == 2 * len(STEPS)

    # post-mortem: by session id from the store, and with no argument the newest finished session
    for args in ([h["id"]], []):
        r = subprocess.run([sys.executable, "-m", "artifacts.postmortem", *args, "--json"],
                           capture_output=True, text=True, cwd=REPO, env=_env(store), encoding="utf-8")
        assert r.returncode == 0, r.stderr
        (report,) = json.loads(r.stdout)
        assert report["status"] == "resolved"
