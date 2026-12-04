"""KAN-154: record from the Sessions page, tag a session again, exit status of imported steps, the document page.

The capture commands and the terminal window are stand-ins here (``Recorder(run=..., terminal=...)``), except in
``test_the_real_capture_starts_and_stops``, which runs ``python -m capture.live`` itself with no terminal window.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
from html.parser import HTMLParser
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlencode

import pytest

from contracts import read_session, validate_session
from contracts import store as session_store
from understanding.review import accept
from web.dashboard import live, pipeline
from web.dashboard.ask import Asker
from web.dashboard.explore import prose, render_document
from web.dashboard.pages import current_annotations
from web.dashboard.pipeline import Checks, PipelineError
from web.dashboard.review import render_review
from web.dashboard.server import make_handler

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
FIX = REPO / "data/samples/schema_v1_sessions"
DOCS = REPO / "data/samples/docs"
CAST = REPO / "data/samples/golden/nginx-fix.cast"
PROVENANCE = {"source": "test", "consent": "synthetic", "license": "CC0-1.0"}
NGINX = "mock-nginx-port.events.jsonl"  # tagged by mock-model-1; one step has a human correction
DOCKER = "mock-docker-build.events.jsonl"  # tagged by mock-model-1, never reviewed

MODEL_REPLY = ('{"goal": "Check the nginx config", "tool": "nginx", "subtools": [], "result": "success", '
               '"mistake": "none", "summary": "Ran the step.", "depth": 0}')


class _FakeModel1:
    name = "model1"

    def complete(self, task, evidence_ids, prompt):
        return MODEL_REPLY


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _req(url, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        r = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect).open(req)
        return r.status, r.read().decode(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), dict(e.headers)


def _post(base, path, fields):
    return _req(base + path, urlencode(fields).encode(), {"Content-Type": "application/x-www-form-urlencoded"})


def _csrf(html: str) -> str:
    return re.search(r'name=csrf value="([^"]+)"', html).group(1)


@pytest.fixture
def sessions(tmp_path):
    d = tmp_path / "sessions"
    d.mkdir()
    for f in FIX.glob("*.events.jsonl"):
        shutil.copy(f, d / f.name)
    return d


class FakeCapture:
    """Stands in for ``python -m capture.live``: ``start`` leaves a capture folder with a spool, ``stop`` writes a
    session into the store and removes the folder, as the real commands do."""

    def __init__(self, store: Path, fail_start: str = ""):
        self.store, self.calls, self.fail_start = store, [], fail_start

    def run(self, args: list[str], timeout: float) -> subprocess.CompletedProcess:
        self.calls.append(args)
        if args[0] == "start":
            if self.fail_start:
                return subprocess.CompletedProcess(args, 2, "", self.fail_start)
            folder = self.store / session_store.LIVE_DIR / "20261126T171100-abc123"
            (folder / session_store.SPOOL).mkdir(parents=True)
            (folder / session_store.SPOOL / "daemon.json").write_text("{}")
            stream = [{"type": "session", "id": "live-1"}, {"type": "command", "id": "c1"}, {"type": "annotation", "id": "sa1"},
                      {"type": "command", "id": "c2"}]
            (folder / session_store.LIVE_FILE).write_text("\n".join(json.dumps(x) for x in stream) + "\nnot json\n")
            return subprocess.CompletedProcess(args, 0, f"export CAPTURE_DIR='{folder}'\nexport CAPTURE_PY=python\n",
                                               "# capture (daemon) started")
        folder = Path(args[args.index("--dir") + 1])
        out = self.store / "live-1.events.jsonl"
        header, *rest = (FIX / DOCKER).read_text(encoding="utf-8").splitlines()
        out.write_text("\n".join([json.dumps({**json.loads(header), "id": "live-1"}), *rest]) + "\n", encoding="utf-8")
        shutil.rmtree(folder)
        return subprocess.CompletedProcess(args, 0, json.dumps({"events": str(out), "count": 6, "replaced": {}}) + "\n", "")


class _Window:
    """A terminal window that stays open until it is closed."""

    def __init__(self):
        self.closed = threading.Event()

    def wait(self):
        self.closed.wait()

    def poll(self):
        return 0 if self.closed.is_set() else None


def _server(sessions, tmp_path, monkeypatch, recorder, docs=()):
    monkeypatch.setenv("ROUTER_URL", "http://127.0.0.1:9")
    monkeypatch.setattr(pipeline, "_probe_cache", (0.0, []))
    checks = Checks(launch=lambda out: None, steps=lambda: [("B1", "A captured session")])
    handler = make_handler(sessions, tmp_path / "privacy.json", Asker(sessions, list(docs)), checks=checks, recorder=recorder)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


# -- 1. a capture is started and stopped from the page ---------------------------------------------


def test_recording_is_started_and_stopped_from_the_page(sessions, tmp_path, monkeypatch):
    capture, window = FakeCapture(sessions), _Window()
    monkeypatch.setattr(live, "_close", lambda proc: proc.closed.set())
    srv, base = _server(sessions, tmp_path, monkeypatch, live.Recorder(capture.run, lambda folder, shell: (window, True)))
    try:
        html = _req(base + "/")[1]
        assert "Start recording" in html and "so far" not in html and "http-equiv=refresh" not in html
        assert ">Capture</a>" not in html.split("<main")[0]  # recording is part of Sessions, not its own screen
        status, _, headers = _post(base, "/sessions/record", {"csrf": _csrf(html), **PROVENANCE})
        assert status == 303 and headers["Location"] == "/#add"
        started = capture.calls[0]
        assert started[0] == "start" and started[started.index("--store") + 1] == str(sessions)
        assert [started[started.index(f) + 1] for f in ("--source", "--consent", "--license", "--annotate")] == [
            "test", "synthetic", "CC0-1.0", "rules"]
        html = _req(base + "/")[1]
        assert "Recording since" in html and "2 <small>commands so far</small>" in html and "Stop and save" in html
        # the count stays current: reached at /#add, it reloads / itself, as Chromium will not reload a #fragment (KAN-176)
        assert "Start recording" not in html and '<meta http-equiv=refresh content="5; url=/">' in html
        assert _post(base, "/sessions/record", {"csrf": _csrf(html), **PROVENANCE})[0] == 400  # one recording at a time
        assert _post(base, "/sessions/stop", {"csrf": _csrf(html), "capture": "../../elsewhere"})[0] == 400
        status, _, headers = _post(base, "/sessions/stop", {"csrf": _csrf(html), "capture": "20261126T171100-abc123"})
        assert status == 303 and headers["Location"] == "/session/live-1.events.jsonl?added=recorded"
        assert window.closed.is_set()  # the recorded terminal is closed once the session is saved
        html = _req(base + headers["Location"])[1]
        assert "Saved." in html and "<ol class=trail" in html  # the session itself, with what was done to it
        assert "Start recording" in _req(base + "/")[1] and "so far" not in _req(base + "/")[1]
        assert _req(base + "/capture")[2]["Location"] == "/#add"  # an old Capture link lands on Sessions
        assert capture.calls[-1][0] == "stop" and len([c for c in capture.calls if c[0] == "stop"]) == 1
    finally:
        srv.shutdown()


def test_closing_the_recorded_terminal_saves_the_session(sessions):
    capture, window = FakeCapture(sessions), _Window()
    recorder = live.Recorder(capture.run, lambda folder, shell: (window, True))
    recorder.start(sessions, **PROVENANCE)
    assert live.discover(sessions)
    window.closed.set()
    for _ in range(200):
        if (sessions / "live-1.events.jsonl").exists():
            break
        threading.Event().wait(0.02)
    assert (sessions / "live-1.events.jsonl").exists() and not live.discover(sessions)



def test_closing_the_terminal_takes_the_sessions_page_to_the_session(sessions, tmp_path, monkeypatch):
    """Sessions reloads while it records; once the closed terminal's session is saved, its next reload
    opens that session, as Stop and save does. Only once: Sessions after that is the list again."""
    capture, window = FakeCapture(sessions), _Window()
    recorder = live.Recorder(capture.run, lambda folder, shell: (window, True))
    srv, base = _server(sessions, tmp_path, monkeypatch, recorder)
    try:
        html = _req(base + "/")[1]
        assert _post(base, "/sessions/record", {"csrf": _csrf(html), **PROVENANCE})[0] == 303
        assert "Stop and save" in _req(base + "/")[1]
        window.closed.set()
        for _ in range(200):
            if not live.discover(sessions) and (sessions / "live-1.events.jsonl").exists():
                break
            threading.Event().wait(0.02)
        status, _, headers = (0, "", {})
        for _ in range(100):  # the saved name is recorded just after the capture folder goes away
            status, _, headers = _req(base + "/")
            if status == 303:
                break
            threading.Event().wait(0.02)
        assert status == 303 and headers["Location"] == "/session/live-1.events.jsonl?added=recorded"
        assert _req(base + "/")[0] == 200
    finally:
        srv.shutdown()

def test_with_no_terminal_window_the_page_gives_the_lines_to_paste(sessions, tmp_path, monkeypatch):
    capture = FakeCapture(sessions)
    srv, base = _server(sessions, tmp_path, monkeypatch, live.Recorder(capture.run, lambda folder, shell: (None, False)))
    try:
        html = _req(base + "/")[1]
        status, _, headers = _post(base, "/sessions/record", {"csrf": _csrf(html), **PROVENANCE})
        assert status == 303 and headers["Location"] == "/?noterm=1#add"
        html = _req(base + "/?noterm=1")[1]
        # the lines are on the page, and it does not reload under the reader while they copy them
        assert "No terminal window could be opened" in html and "http-equiv=refresh" not in html
        assert "export CAPTURE_DIR=" in html and ("capture.bash" in html or "capture.zsh" in html)
    finally:
        srv.shutdown()


def test_a_capture_that_does_not_start_says_why_and_leaves_nothing(sessions, tmp_path, monkeypatch):
    capture = FakeCapture(sessions, fail_start="start: --annotate model1: the router client is not installed")
    recorder = live.Recorder(capture.run, lambda folder, shell: pytest.fail("no terminal for a capture that did not start"))
    with pytest.raises(PipelineError, match="router client is not installed"):
        recorder.start(sessions, tagger="model1", **PROVENANCE)
    with pytest.raises(PipelineError, match="Consent is required"):
        recorder.start(sessions, source="laptop", consent=" ", license="CC0-1.0")
    with pytest.raises(PipelineError, match="inside the code repository"):
        recorder.start(FIX, **PROVENANCE)
    with pytest.raises(PipelineError, match="not running"):
        recorder.stop(sessions, "20261126T171100-abc123")
    assert not live.discover(sessions) and [c[0] for c in capture.calls] == ["start"]


def test_only_capture_folders_inside_the_store_are_listed(sessions, tmp_path):
    outside = tmp_path / "outside" / ".spool"
    outside.mkdir(parents=True)
    (outside / "daemon.json").write_text("{}")
    root = sessions / session_store.LIVE_DIR
    (root / "20261126T100000-aaaaaa" / ".spool").mkdir(parents=True)
    (root / "20261126T100000-aaaaaa" / ".spool" / "state.json").write_text("{}")
    (root / "finished-long-ago").mkdir()  # no spool: capture's stop removed it
    try:
        (root / "linked").symlink_to(outside.parent, target_is_directory=True)
    except OSError:
        pass  # no symlink rights on this machine: the listing below is the same without it
    found = live.discover(sessions)
    assert [c.key for c in found] == ["20261126T100000-aaaaaa"]
    assert found[0].commands is None and found[0].started is not None  # no live stream yet, a start time from the name
    assert live.discover(tmp_path / "missing") == []


def test_the_real_capture_starts_and_stops(tmp_path):
    """The stand-ins above follow these two commands: here they run for real, with no terminal window."""
    store = tmp_path / "store"
    recorder = live.Recorder(terminal=lambda folder, shell: (None, False))
    started = recorder.start(store, **PROVENANCE)
    try:
        assert not started.opened and [c.key for c in live.discover(store)] == [started.key]
        assert "CAPTURE_DIR" in live.discover(store)[0].attach
    finally:
        name = recorder.stop(store, started.key)
    header, events = read_session(store / name)
    assert header["provenance"] == PROVENANCE and header["redaction"]["version"] and not validate_session(header, events)
    assert not live.discover(store)
    html = render_review(store / name, name=name, added="recorded")
    assert "it holds no commands" in html
    assert "Start recording" in pipeline.render_sessions(store, csrf="t")  # nothing is recording any more


# -- 2. a session is tagged again, keeping the earlier tags and the corrections -------------------


def test_tagging_again_appends_and_keeps_what_a_person_reviewed(sessions):
    path = sessions / NGINX
    before = path.read_bytes()
    _, events = read_session(path)
    was = {a["target"]: a for a in current_annotations(events)}
    reviewed = {t for t, a in was.items() if a.get("reviewed")}
    assert len(reviewed) == 1 and {a["model"] for a in was.values()} == {"mock-model-1"}
    written = pipeline.tag_session(path, "rules")
    after = path.read_bytes()
    assert after.startswith(before) and written > 0  # appended: every earlier tag and correction is still there
    header, events = read_session(path)
    assert not validate_session(header, events)
    now = {a["target"]: a for a in current_annotations(events)}
    for target in reviewed:  # the step a person corrected keeps its tags, correction applied
        assert now[target]["model"] == "mock-model-1" and now[target]["reviewed"]
        assert now[target]["summary"] == was[target]["summary"]
    assert all(a["model"] == "rules-v1" for t, a in now.items() if t not in reviewed)
    row = pipeline.session_row(path, NGINX)
    assert row.annotations == len(now) and row.taggers == ["mock-model-1", "rules-v1"] and row.corrections == 1
    with pytest.raises(PipelineError, match="already tagged by rules-v1"):
        pipeline.tag_session(path, "rules")
    assert path.read_bytes() == after


def test_tagging_back_and_forth_never_reuses_an_id(tmp_path, monkeypatch):
    import understanding.modelio.router as router

    monkeypatch.setattr(router, "model1", lambda client=None: _FakeModel1())
    done = pipeline.import_recording(CAST.read_text(encoding="utf-8"), tmp_path, **PROVENANCE)  # tagged by the rules
    path = tmp_path / done.name
    by_rules = {a["target"] for a in current_annotations(read_session(path)[1])}
    assert pipeline.tag_session(path, "model1") >= 5
    by_model = {a["target"] for a in current_annotations(read_session(path)[1])}
    assert pipeline.tag_session(path, "rules") == len(by_rules)
    header, events = read_session(path)
    ids = [e["id"] for e in events]
    assert len(ids) == len(set(ids)) and not validate_session(header, events)
    now = {a["target"]: a["model"] for a in current_annotations(events)}
    # each step carries its latest tag: the rules' where they tagged it again, the model's where only the model did
    assert set(now) == by_model and all(now[t] == ("rules-v1" if t in by_rules else "model1") for t in now)
    assert sum(e["type"] == "annotation" for e in events) == 2 * len(by_rules) + len(by_model)  # nothing was removed


def test_a_fully_reviewed_session_is_not_tagged_again(tmp_path):
    done = pipeline.import_recording(CAST.read_text(encoding="utf-8"), tmp_path, **PROVENANCE)
    path = tmp_path / done.name
    for a in current_annotations(read_session(path)[1]):
        accept(path, a["id"], "nathan")
    before = path.read_bytes()
    with pytest.raises(PipelineError, match="reviewed every step"):
        pipeline.tag_session(path, "model1")
    assert path.read_bytes() == before


def test_session_review_offers_the_other_tagger_and_shows_the_earlier_tags(sessions, tmp_path, monkeypatch):
    srv, base = _server(sessions, tmp_path, monkeypatch, live.Recorder(lambda a, t: pytest.fail("no capture here")))
    try:
        html = _req(base + f"/session/{DOCKER}")[1]
        assert "Tagged by <span class='m tool'>mock-model-1</span>" in html and "Tag again with rules" in html
        assert "Tag again with the local model" not in html  # the router is not answering
        status, _, headers = _post(base, "/sessions/tag", {"csrf": _csrf(html), "session": DOCKER, "tagger": "rules", "back": "review"})
        assert status == 303 and headers["Location"] == f"/session/{quote(DOCKER)}?tagged=1"
        html = _req(base + headers["Location"])[1]
        assert "Tagged. Each step shows its new tags" in html and "Tagged by <span class='m tool'>rules-v1</span>" in html
        assert "Earlier tags by mock-model-1" in html and "Tag again with rules" not in html
        status, html, _ = _post(base, "/sessions/tag", {"csrf": _csrf(html), "session": DOCKER, "tagger": "rules", "back": "review"})
        assert status == 400 and "Not tagged" in html and "already tagged by rules-v1" in html
        home = _req(base + "/")[1]
        row = home[home.index('id="s-mock-docker-build-events-jsonl"'):].split("</tr>")[0]
        assert "by <span class='m tool'>rules-v1</span>, after mock-model-1" in row
    finally:
        srv.shutdown()


def test_search_reads_the_tags_in_force(sessions):
    asker = Asker(sessions)
    before = {r.title: r.summary for r in asker.browse(session="mock-docker-build", kind="terminal_event").rows}
    pipeline.tag_session(sessions / DOCKER, "rules")
    after = {r.title: r.summary for r in Asker(sessions).browse(session="mock-docker-build", kind="terminal_event").rows}
    assert set(after) == set(before) and after != before
    assert all(s.startswith(("Ran `", "`")) for s in after.values() if s)  # the rule tagger's own wording


# -- 3. imported steps have no exit status, and the screen says so ---------------------------------


def test_an_imported_step_does_not_show_exit_none(tmp_path):
    done = pipeline.import_recording(CAST.read_text(encoding="utf-8"), tmp_path, **PROVENANCE)
    _, events = read_session(tmp_path / done.name)
    assert all(e.get("exit_code") is None for e in events if e["type"] == "command")  # a .cast holds no exit status
    html = render_review(tmp_path / done.name, name=done.name)
    assert "exit None" not in html and "exit status not recorded" in html
    live_html = render_review(FIX / NGINX, "c12")
    assert "exit status not recorded" not in live_html and re.search(r"exit <span class='m \w+'>\d+</span>", live_html)


# -- 4. a document result opens the document ------------------------------------------------------


class _Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.handlers = set(), []

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        self.handlers += [k for k, _ in attrs if k.startswith("on")]


def test_a_document_result_opens_its_document_with_the_section_marked(sessions, tmp_path, monkeypatch):
    srv, base = _server(sessions, tmp_path, monkeypatch, live.Recorder(lambda a, t: pytest.fail("no capture here")), [DOCS])
    try:
        asked = _req(base + "/ask?q=" + quote("rotate TLS certificate"))[1]
        href = re.search(r'<a href="(/document\?id=[^"]+)">', asked).group(1)
        record, anchor = href.split("#")
        status, html, _ = _req(base + record)
        assert status == 200 and f'id="{anchor}"' in html and "<h1>tls-certificate-rotation.md</h1>" in html
        assert str(DOCS.resolve()) not in html and DOCS.resolve().as_posix() not in html  # never the machine's path
        assert html.count("<div class=part ") >= 3  # the whole document, section by section
        listed = _req(base + "/ask?kind=document")[1]
        assert 'href="/document?id=' in listed
        one = _req(base + "/explore?id=" + quote(record.split("id=")[1]))[1]
        assert "Open the whole document" in one
        assert _req(base + "/document?id=nope")[0] == 404 and _req(base + "/document")[0] == 404
        assert _req(base + "/document?id=" + quote("mock-nginx-port#c4"))[0] == 404  # a session step is not a document
    finally:
        srv.shutdown()


def test_document_text_is_shown_as_text(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "notes.md").write_text(
        "# Title <script>alert(1)</script>\n\nA **bold** claim with `code` and [a link](javascript:alert(1)).\n\n"
        "- first <img src=x onerror=alert(2)>\n- second\n\n```\nrm -rf <b>/</b>\n```\n\n| a | b |\n|---|---|\n", encoding="utf-8")
    (docs / "hosts.csv").write_text("name,role\n<i>web</i>,front\n", encoding="utf-8")
    asker = Asker(tmp_path / "none", [docs])
    for row in asker.browse(kind="document").rows:
        html = render_document(asker.document(row.record_id))
        parsed = _Tags()
        parsed.feed(html)
        assert not {"script", "img", "i"} & parsed.tags and not parsed.handlers
        assert "javascript:" not in "".join(re.findall(r'href="([^"]*)"', html))
    markdown = render_document(asker.document(next(r.record_id for r in asker.browse(kind="document").rows if r.where == "notes.md")))
    assert "<b>bold</b>" in markdown and "<code>code</code>" in markdown and "<li>second</li>" in markdown
    assert "&lt;script&gt;" in markdown and "rm -rf &lt;b&gt;/&lt;/b&gt;" in markdown
    assert prose("```\nnever closed") == "<pre>never closed</pre>"
    assert "No such document" in render_document(None)


# -- what a session file holds is on its page -----------------------------------------------------


def test_the_session_page_shows_how_it_was_recorded_what_was_scrubbed_and_what_the_person_said(tmp_path):
    done = pipeline.import_recording(CAST.read_text(encoding="utf-8"), tmp_path, **PROVENANCE)
    path = tmp_path / done.name
    header, events = read_session(path)
    replaced = header["redaction"]["replaced"]
    assert sum(replaced.values()) >= 2  # the sample recording plants more than one kind of value
    html = render_review(path, name=done.name)
    # how it was recorded and where it came from, as the header stores them
    assert "Imported from a .cast file: source test, consent synthetic, license CC0-1.0." in html
    # what the scrubber replaced, by kind, never the values themselves
    if replaced.get("HOST"):
        assert re.search(r"\d+ host names?", html)
    assert "<HOST_1>" not in html.replace("&lt;HOST_1&gt;", "")  # escaped wherever it shows
    # a person's answer to the "why?" interviewer shows on the step it is about, escaped
    step = next(e for e in events if e["type"] == "command")
    said = {"type": "explanation", "id": "e1", "target": step["id"], "question": "What did you expect `nginx -t` to say?",
            "answer": "That the config was fine. <b>It wasn't.</b>", "source": "typed", "author": "jack",
            "t_created": "2026-11-26T17:00:00+00:00"}
    with path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(said) + "\n")
    assert not validate_session(*read_session(path))
    html = render_review(path, step["id"], name=done.name)
    assert "In the person&#8217;s words" in html and "<code>nginx -t</code>" in html
    assert "&lt;b&gt;It wasn&#x27;t.&lt;/b&gt;" in html and "<b>It wasn't.</b>" not in html
    other = next(e for e in events if e["type"] == "command" and e["id"] != step["id"])
    assert "In the person&#8217;s words" not in render_review(path, other["id"], name=done.name)


def test_a_live_step_says_how_long_it_took():
    html = render_review(FIX / NGINX, "c7")
    assert re.search(r"took <span class=m>\d+\.\ds</span>", html)
    assert "a configuration file" in render_review(FIX / NGINX, "f5")  # the edited file is nginx's config
    assert "Synthetic sample: source fixtures, consent synthetic, license CC0-1.0." in html
