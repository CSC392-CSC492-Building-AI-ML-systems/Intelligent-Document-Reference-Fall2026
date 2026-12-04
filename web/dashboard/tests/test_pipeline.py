"""The Sessions page (KAN-23, KAN-154): stages per session, add a recording, tag. The System page: checks, services.

Recording from the page, tagging a session again and the document page are in test_one_dashboard.py."""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlencode

import pytest

from contracts import read_session, validate_session
from web.dashboard import pipeline
from web.dashboard.pipeline import Checks, PipelineError
from web.dashboard.server import make_handler

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
FIX = REPO / "data/samples/schema_v1_sessions"
CAST = REPO / "data/samples/golden/nginx-fix.cast"
HOST = "web-01.corp.internal"  # the host name in the synthetic sample recording: it must never be stored
PROVENANCE = {"source": "test", "consent": "synthetic", "license": "CC0-1.0"}
NGINX = "mock-nginx-port.events.jsonl"  # reviewed: one human correction
DOCKER = "mock-docker-build.events.jsonl"  # tagged, never reviewed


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


def _multipart(fields: dict[str, str], files: dict[str, bytes]) -> tuple[bytes, str]:
    boundary = "----testboundary7MA4YWxkTrZu0gW"
    out = b""
    for name, value in fields.items():
        out += f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
    for name, data in files.items():
        out += (f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="x.cast"\r\n'
                "Content-Type: application/octet-stream\r\n\r\n").encode() + data + b"\r\n"
    return out + f"--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"


def _csrf(html: str) -> str:
    return re.search(r'name=csrf value="([^"]+)"', html).group(1)


def _idle() -> dict:
    return Checks(launch=lambda out: None, steps=lambda: [("B1", "A captured session")]).snapshot()


@pytest.fixture
def sessions(tmp_path):
    d = tmp_path / "sessions"
    d.mkdir()
    for f in FIX.glob("*.events.jsonl"):
        shutil.copy(f, d / f.name)
    return d


@pytest.fixture
def server(sessions, tmp_path, monkeypatch):
    monkeypatch.setenv("ROUTER_URL", "http://127.0.0.1:9")
    monkeypatch.setattr(pipeline, "_probe_cache", (0.0, []))
    checks = Checks(launch=lambda out: None, steps=lambda: [("B1", "A captured session")])
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(sessions, tmp_path / "privacy.json", checks=checks))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", sessions
    srv.shutdown()


# -- stages --------------------------------------------------------------------------------------


def test_a_row_says_how_far_each_session_got(sessions):
    by_name = {r.name: r for r in pipeline.rows(sessions)}
    nginx, docker = by_name[NGINX], by_name[DOCKER]
    assert (nginx.commands, nginx.edits, nginx.corrections, nginx.incidents) == (8, 2, 1, 1)
    assert nginx.scrubbed == "synthetic" and nginx.tagged and nginx.reviewed
    assert docker.tagged and not docker.reviewed


def test_the_page_offers_the_next_step_and_nothing_further(sessions):
    html = pipeline.render_sessions(sessions, [], [], csrf="t")
    nginx = html[html.index('id="s-mock-nginx-port-events-jsonl"'):].split("</tr>")[0]
    docker = html[html.index('id="s-mock-docker-build-events-jsonl"'):].split("</tr>")[0]
    assert "kind=postmortem" in nginx and "kind=script" in nginx  # reviewed, with an incident
    assert "Review the tags" in docker and "kind=script" not in docker  # documents come after a review


def test_an_unscrubbed_session_is_blocked_and_a_broken_file_is_named(tmp_path):
    (tmp_path / "raw.events.jsonl").write_text(
        '{"type":"session","schema":"events-v1","id":"<b>raw</b>","origin":"live","provenance":{},"redaction":{}}\n')
    (tmp_path / "junk.events.jsonl").write_text("not json\n")
    html = pipeline.render_sessions(tmp_path, [], [], csrf="t")
    assert "Not scrubbed" in html and "Nothing else runs on it" in html and "Tag with rules" not in html
    assert "unreadable" in html
    assert "<b>raw</b>" not in html and "&lt;b&gt;raw&lt;/b&gt;" in html


def test_an_empty_folder_says_how_to_start(tmp_path):
    html = pipeline.render_sessions(tmp_path, pipeline.recording_folders(), [], csrf="t")
    assert "No sessions" in html and "nginx-fix.cast" in html


# -- add a recording -----------------------------------------------------------------------------


def test_import_stores_only_the_scrubbed_tagged_session(tmp_path):
    done = pipeline.import_recording(CAST.read_text(encoding="utf-8"), tmp_path, **PROVENANCE)
    stored = tmp_path / done.name
    assert not done.existed and [p.name for p in tmp_path.iterdir()] == [done.name]  # no raw copy, no .cast
    assert HOST in CAST.read_text(encoding="utf-8") and HOST not in stored.read_text(encoding="utf-8")
    header, events = read_session(stored)
    assert header["provenance"] == PROVENANCE and header["redaction"]["replaced"]["PASSWORD"] == 1
    assert not validate_session(header, events)
    row = pipeline.session_row(stored, done.name)
    assert row.commands == 6 and row.replaced == 3 and row.annotations == 5 and row.mistakes == 1
    assert row.taggers == [pipeline.RULE_TAGGER] and not row.reviewed


def test_the_same_recording_twice_is_not_written_again(tmp_path):
    text = CAST.read_text(encoding="utf-8")
    first = pipeline.import_recording(text, tmp_path, **PROVENANCE)
    stored = tmp_path / first.name
    with stored.open("a", encoding="utf-8") as fh:  # a correction made since
        fh.write('{"type":"correction","id":"x1","target":"sa1","field":"reviewed","old":null,"new":true,'
                 '"author":"t","t_created":"2026-11-19T00:00:00+00:00"}\n')
    before = stored.read_bytes()
    again = pipeline.import_recording(text, tmp_path, **PROVENANCE)
    assert again.existed and again.name == first.name and stored.read_bytes() == before


def test_nothing_is_imported_into_a_folder_inside_the_repository():
    before = sorted(FIX.iterdir())
    with pytest.raises(PipelineError, match="inside the code repository"):
        pipeline.import_recording(CAST.read_text(encoding="utf-8"), FIX, **PROVENANCE)
    assert sorted(FIX.iterdir()) == before
    assert pipeline.unwritable(REPO / "data" / "private" / "sessions") is None  # gitignored: allowed


@pytest.mark.parametrize("missing", ["source", "consent", "license"])
def test_a_recording_with_no_provenance_is_not_stored(tmp_path, missing):
    with pytest.raises(PipelineError, match="required"):
        pipeline.import_recording(CAST.read_text(encoding="utf-8"), tmp_path, **{**PROVENANCE, missing: "  "})
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("text", ["", "not a recording", '{"version": 2, "width": 80, "height": 24}\n'])
def test_a_file_with_no_commands_is_not_stored(tmp_path, text):
    with pytest.raises(PipelineError):
        pipeline.import_recording(text, tmp_path, **PROVENANCE)
    assert not list(tmp_path.iterdir())


def test_a_refused_file_is_never_quoted_back(tmp_path):
    secret = "hunter2-" + "do-not-echo"
    with pytest.raises(PipelineError) as e:
        pipeline.import_recording(f"password: {secret}", tmp_path, **PROVENANCE)
    assert secret not in str(e.value)


def test_a_sample_is_always_stored_as_synthetic(tmp_path):
    folders = pipeline.recording_folders()
    key = next(k for k, p in pipeline.recordings(folders) if p.name == CAST.name)
    form = {"recording": [key], "source": ["my laptop"], "consent": ["recorded-by-owner"], "license": ["CC-BY-SA-4.0"]}
    done = pipeline.import_from_form(form, {}, tmp_path, folders)
    assert read_session(tmp_path / done.name)[0]["provenance"] == pipeline.SAMPLE_PROVENANCE


def test_the_form_takes_a_listed_recording_or_an_upload_never_a_path(tmp_path):
    folders = pipeline.recording_folders()
    data = CAST.read_bytes()
    with pytest.raises(PipelineError, match="not in the list"):
        pipeline.import_from_form({"recording": [str(CAST)]}, {}, tmp_path, folders)
    with pytest.raises(PipelineError, match="not in the list"):
        pipeline.import_from_form({"recording": ["0:../schema_v1_sessions/" + NGINX]}, {}, tmp_path, folders)
    with pytest.raises(PipelineError, match="not both"):
        pipeline.import_from_form({"recording": ["0:" + CAST.name]}, {"cast": data}, tmp_path, folders)
    with pytest.raises(PipelineError, match="choose a recording"):
        pipeline.import_from_form({}, {}, tmp_path, folders)
    assert not list(tmp_path.iterdir())
    done = pipeline.import_from_form({k: [v] for k, v in PROVENANCE.items()}, {"cast": data}, tmp_path, folders)
    assert read_session(tmp_path / done.name)[0]["provenance"] == PROVENANCE


def test_only_cast_files_directly_in_a_folder_are_offered(tmp_path):
    (tmp_path / "a.cast").write_text("x")
    (tmp_path / "notes.txt").write_text("x")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.cast").write_text("x")
    outside = tmp_path.parent / "outside.cast"
    outside.write_text("x")
    try:
        (tmp_path / "link.cast").symlink_to(outside)
    except OSError:
        pass  # no symlinks on this machine: the rest still holds
    found = pipeline.recordings(pipeline.recording_folders([tmp_path]))
    assert [p.name for _, p in found if p.parent == tmp_path.resolve()] == ["a.cast"]


def test_a_multipart_form_gives_back_the_uploaded_bytes():
    data = b'{"version": 2}\n[0.1, "o", "caf\xc3\xa9 \\r\\n"]\n\xff\xfe raw bytes\r\nlast line'
    body, ctype = _multipart({"csrf": "tok", "source": "lap top"}, {"cast": data, "empty": b""})
    form, files = pipeline.parse_form(ctype, body)
    assert form == {"csrf": ["tok"], "source": ["lap top"]} and files == {"cast": data}
    assert pipeline.parse_form("application/x-www-form-urlencoded", b"a=1&b=")[0] == {"a": ["1"], "b": [""]}


# -- tag -----------------------------------------------------------------------------------------


def test_tagging_appends_and_changes_nothing_already_there(tmp_path):
    done = pipeline.import_recording(CAST.read_text(encoding="utf-8"), tmp_path, tag_it=False, **PROVENANCE)
    stored = tmp_path / done.name
    before = stored.read_bytes()
    assert pipeline.session_row(stored, done.name).annotations == 0
    assert pipeline.tag_session(stored) == 5
    after = stored.read_bytes()
    assert after.startswith(before) and b"\r" not in after[len(before):]
    header, events = read_session(stored)
    assert not validate_session(header, events) and sum(e["type"] == "annotation" for e in events) == 5
    with pytest.raises(PipelineError, match="already tagged by rules-v1"):  # the same tagger again would add nothing
        pipeline.tag_session(stored)
    assert stored.read_bytes() == after


def test_an_unscrubbed_session_is_not_tagged(tmp_path):
    raw = tmp_path / "raw.events.jsonl"
    raw.write_text('{"type":"session","schema":"events-v1","id":"raw","origin":"live","provenance":{},"redaction":{}}\n'
                   '{"type":"command","id":"c1","t":0,"command":"ls","output":"","exit_code":0}\n')
    before = raw.read_bytes()
    with pytest.raises(PipelineError, match="not scrubbed"):
        pipeline.tag_session(raw)
    assert raw.read_bytes() == before


class _FakeModel1:
    """Stands in for understanding.modelio.router.model1(): answers every step the same way, or not at all."""

    name = "model1"

    def __init__(self, reply: str | None):
        self.reply, self.calls = reply, 0

    def complete(self, task, evidence_ids, prompt):
        self.calls += 1
        if self.reply is None:
            raise ConnectionError("router not running")
        return self.reply


MODEL_REPLY = ('{"goal": "Check the nginx config", "tool": "nginx", "subtools": [], "result": "success", '
               '"mistake": "none", "summary": "Ran the step.", "depth": 0}')


def test_the_local_model_can_tag_instead_of_the_rules(tmp_path, monkeypatch):
    import understanding.modelio.router as router

    fake = _FakeModel1(MODEL_REPLY)
    monkeypatch.setattr(router, "model1", lambda client=None: fake)
    done = pipeline.import_recording(CAST.read_text(encoding="utf-8"), tmp_path, tagger="model1", **PROVENANCE)
    row = pipeline.session_row(tmp_path / done.name, done.name)
    assert fake.calls >= 5 and row.annotations >= 5 and row.taggers == ["model1"]
    header, events = read_session(tmp_path / done.name)
    assert not validate_session(header, events)


def test_a_local_model_that_does_not_answer_stores_nothing(tmp_path, monkeypatch):
    import understanding.modelio.router as router

    monkeypatch.setattr(router, "model1", lambda client=None: _FakeModel1(None))
    with pytest.raises(PipelineError, match="local model"):
        pipeline.import_recording(CAST.read_text(encoding="utf-8"), tmp_path, tagger="model1", **PROVENANCE)
    assert not list(tmp_path.iterdir())
    untagged = pipeline.import_recording(CAST.read_text(encoding="utf-8"), tmp_path, tag_it=False, **PROVENANCE)
    before = (tmp_path / untagged.name).read_bytes()
    with pytest.raises(PipelineError, match="local model"):
        pipeline.tag_session(tmp_path / untagged.name, "model1")
    assert (tmp_path / untagged.name).read_bytes() == before


def test_the_model_choice_appears_only_when_the_router_answers(tmp_path):
    done = pipeline.import_recording(CAST.read_text(encoding="utf-8"), tmp_path, tag_it=False, **PROVENANCE)
    assert done.name
    down = [{"name": "Model router", "env": "ROUTER_URL", "url": "http://127.0.0.1:9", "does": "", "start": "", "state": "down"}]
    up = [{**down[0], "state": "up", "model": "phi-4-mini-q4_k_m", "detail": "local model phi-4-mini-q4_k_m"}]
    without = pipeline.render_sessions(tmp_path, pipeline.recording_folders(), down, csrf="t")
    assert "Tag with rules" in without and "local model" not in without.lower()
    with_model = pipeline.render_sessions(tmp_path, pipeline.recording_folders(), up, csrf="t")
    assert "Tag with the local model" in with_model and "Local model phi-4-mini-q4_k_m" in with_model
    assert pipeline.local_model(up) == "phi-4-mini-q4_k_m" and pipeline.local_model(down) == ""


# -- checks --------------------------------------------------------------------------------------

STEPS = [("B1", "A captured session"), ("B2", "Privacy first"), ("E1", "Import and tag")]


def test_checks_show_each_step_as_it_finishes():
    first_done, release = threading.Event(), threading.Event()

    def launch(out: Path) -> None:
        (out / "B1.txt").write_text("B1 · A captured session\npassed: 6 mock sessions listed\n", encoding="utf-8")
        first_done.set()
        release.wait(10)
        (out / "summary.json").write_text(json.dumps({"steps": [
            {"step": "B1", "title": "A captured session", "status": "passed", "detail": "6 mock sessions listed",
             "commands": ["python -m sessions.mock"], "seconds": 0.4},
            {"step": "B2", "title": "Privacy first", "status": "skipped", "detail": "needs <x>", "commands": [], "seconds": 0.0},
            {"step": "E1", "title": "Import and tag", "status": "failed", "detail": "exit 1", "commands": [], "seconds": 1.0},
        ]}), encoding="utf-8")

    checks = Checks(launch=launch, steps=lambda: STEPS)
    assert checks.snapshot()["state"] == "never"
    assert checks.start() and first_done.wait(10)
    assert not checks.start()  # one run at a time
    running = checks.snapshot()
    assert running["state"] == "running"
    assert [s["status"] for s in running["steps"]] == ["passed", "running", "not run"]
    html = pipeline.render_system(running, [], csrf="t")
    assert "http-equiv=refresh" in html and "1 passed so far" in html and "Run the checks" not in html
    # reached at /system#checks; Chromium takes a refresh to an address with a #fragment for a jump (KAN-176)
    assert '<meta http-equiv=refresh content="2; url=/system">' in html
    release.set()
    for _ in range(200):
        if checks.snapshot()["state"] == "finished":
            break
        threading.Event().wait(0.05)
    done = checks.snapshot()
    assert [s["status"] for s in done["steps"]] == ["passed", "skipped", "failed"] and done["problem"] is None
    html = pipeline.render_system(done, [], csrf="t")
    assert "http-equiv=refresh" not in html and "<b>1 passed</b>, 1 skipped, 1 failed" in html
    assert "python -m sessions.mock" in html and "needs &lt;x&gt;" in html and "Run them again" in html


def test_checks_that_die_say_so():
    def launch(out: Path) -> None:
        raise OSError("no python")

    checks = Checks(launch=launch, steps=lambda: STEPS)
    checks.start()
    for _ in range(200):
        if checks.snapshot()["state"] == "finished":
            break
        threading.Event().wait(0.05)
    snap = checks.snapshot()
    assert "could not run the checks (OSError)" in snap["problem"]
    assert [s["status"] for s in snap["steps"]] == ["not run"] * 3


def test_the_real_step_list_comes_from_the_demo_smoke_test():
    names = [name for name, _ in pipeline.demo_steps()]
    assert names[:2] == ["B1", "B2"] and "E8" in names


# -- services ------------------------------------------------------------------------------------


def test_a_probe_only_ever_connects_to_this_machine(monkeypatch):
    with socket.socket() as listening:
        listening.bind(("127.0.0.1", 0))
        listening.listen(1)
        port = listening.getsockname()[1]
        assert pipeline.probe(f"http://127.0.0.1:{port}/v1") == "up"
    assert pipeline.probe(f"http://127.0.0.1:{port}") == "down"

    def refuse(*a, **k):
        raise AssertionError("a non-loopback address was contacted")

    monkeypatch.setattr(socket, "create_connection", refuse)
    assert pipeline.probe("https://api.example.com/v1") == "remote"
    assert pipeline.probe("http://192.168.1.10:8000") == "remote"


def test_services_read_their_addresses_from_the_environment(monkeypatch):
    monkeypatch.setattr(pipeline, "_probe_cache", (0.0, []))
    monkeypatch.setenv("ROUTER_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("JEV_BASE_URL", "https://api.example.com")
    monkeypatch.setenv("LOCAL_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("AUTODOCS_HINTS_URL", "http://127.0.0.1:9")
    found = {s["env"]: s for s in pipeline.services(now=100.0)}
    assert found["JEV_BASE_URL"]["state"] == "remote" and found["ROUTER_URL"]["state"] == "down"
    html = pipeline.render_system(_idle(), list(found.values()), csrf="t")
    assert "not checked" in html and "uvicorn --factory model_router.app:create_app" in html


# -- through the server --------------------------------------------------------------------------


def test_the_server_adds_a_sample_recording_and_shows_what_happened(server):
    base, sessions = server
    status, html, _ = _req(base + "/")
    assert status == 200 and "Add a recording" in html and 'href="/" class="on"' in html
    key = re.search(r'<option value="([^"]+)"[^>]*>nginx-fix\.cast', html).group(1)
    status, _, headers = _post(base, "/sessions/import", {"csrf": _csrf(html), "recording": key})
    # straight to the session: its page says what was done to the recording, with the trail's own figures
    assert status == 303 and headers["Location"].startswith("/session/imp-") and headers["Location"].endswith("?added=stored")
    status, html, _ = _req(base + headers["Location"])
    assert status == 200 and "Stored." in html and "3 <small>values replaced</small>" in html and "1 mistake" in html
    assert HOST not in "".join(p.read_text(encoding="utf-8") for p in sessions.iterdir())
    status, _, headers = _post(base, "/sessions/import", {"csrf": _csrf(html), "recording": key})
    assert status == 303 and headers["Location"].endswith("?added=existed")
    assert "added before" in _req(base + headers["Location"])[1]


def test_the_server_takes_an_upload(server):
    base, sessions = server
    token = _csrf(_req(base + "/")[1])
    body, ctype = _multipart({"csrf": token, "recording": "", **PROVENANCE}, {"cast": CAST.read_bytes()})
    status, _, headers = _req(base + "/sessions/import", body, {"Content-Type": ctype})
    assert status == 303
    name = headers["Location"].split("/session/")[1].split("?")[0]
    assert read_session(sessions / name)[0]["provenance"] == PROVENANCE


def test_the_server_tags_an_untagged_session(server):
    base, sessions = server
    done = pipeline.import_recording(CAST.read_text(encoding="utf-8"), sessions, tag_it=False, **PROVENANCE)
    html = _req(base + "/")[1]
    assert "Tag with rules" in html
    status, _, headers = _post(base, "/sessions/tag", {"csrf": _csrf(html), "session": done.name})
    assert status == 303 and headers["Location"] == f"/?tagged={quote(done.name)}"
    html = _req(base + headers["Location"])[1]
    assert "Tagged" in html and "5 steps, 1 mistake found" in html and "Tag with rules" not in html
    assert _post(base, "/sessions/tag", {"csrf": _csrf(html), "session": done.name})[0] == 400  # already tagged by rules


def test_the_server_refuses_what_it_should(server):
    base, sessions = server
    html = _req(base + "/")[1]
    token = _csrf(html)
    before = sorted(p.name for p in sessions.iterdir())
    assert _post(base, "/sessions/import", {"csrf": "wrong", "recording": "0:nginx-fix.cast"})[0] == 403
    assert _post(base, "/system/checks", {"csrf": "wrong"})[0] == 403
    assert _post(base, "/sessions/record", {"csrf": "wrong"})[0] == 403
    assert _post(base, "/sessions/stop", {"csrf": "wrong"})[0] == 403
    assert _post(base, "/sessions/tag", {"csrf": token, "session": "../../x.events.jsonl"})[0] == 404
    status, page, _ = _post(base, "/sessions/import", {"csrf": token, "source": "s"})
    assert status == 400 and "Not stored" in page and "choose a recording" in page
    cross = _req(base + "/sessions/import", urlencode({"csrf": token, "recording": "0:nginx-fix.cast"}).encode(),
                 {"Content-Type": "application/x-www-form-urlencoded", "Origin": "http://evil.example"})
    assert cross[0] == 403
    assert _post(base, "/sessions/nothing", {"csrf": token})[0] == 404
    assert _post(base, "/pipeline/import", {"csrf": token, "recording": "0:nginx-fix.cast"})[0] == 404  # the old address
    assert sorted(p.name for p in sessions.iterdir()) == before


def test_starting_the_checks_goes_back_to_the_page(server):
    base, _ = server
    token = _csrf(_req(base + "/")[1])
    status, _, headers = _post(base, "/system/checks", {"csrf": token})
    assert status == 303 and headers["Location"] == "/system#checks"
    status, html, _ = _req(base + "/system")
    assert status == 200 and "Checks" in html and "Services" in html and 'href="/system" class="on"' in html


def test_every_page_links_to_sessions_and_settings(server):
    base, _ = server
    for path in ("/", "/ask", "/ask?q=nginx", "/generate", "/privacy", "/system"):
        bar = _req(base + path)[1].split("<main")[0]
        assert 'href="/"' in bar and 'href="/privacy"' in bar and ">Settings</a>" in bar  # System is a Settings tab


def test_the_old_pipeline_address_lands_on_sessions(server):
    base, _ = server
    status, _, headers = _req(base + "/pipeline")
    assert status == 303 and headers["Location"] == "/"


def test_recordings_flag_is_in_the_help():
    from web.dashboard.server import build

    with pytest.raises(SystemExit):
        build(["--recordings"])  # needs a folder
    srv = build(["--port", "0", "--sessions", os.devnull, "--recordings", str(CAST.parent)])
    srv.server_close()


def test_a_page_without_refresh_has_no_refresh_tag_and_refresh_to_is_escaped():
    from web.dashboard.pages import page
    assert "http-equiv=refresh" not in page("System", "system", "<p>x</p>")
    assert "http-equiv=refresh" not in page("System", "system", "<p>x</p>", refresh_to="/system")  # no refresh asked
    assert "<meta http-equiv=refresh content=3>" in page("t", "home", "", refresh=3)  # no address: as before
    tag = page("t", "home", "", refresh=3, refresh_to='/a"b<c')
    assert '<meta http-equiv=refresh content="3; url=/a&quot;b&lt;c">' in tag


def test_a_recording_whose_times_run_backwards_is_not_stored_and_says_why(tmp_path):
    """KAN-180: the importer's reason is fixed text, so it is shown; other errors still show only their type."""
    head = {"version": 2, "width": 80, "height": 24}
    events = [[5.0 - 0.1 * i, "o", f"$ echo {i}\r\n"] for i in range(40)]
    text = "\n".join(json.dumps(x) for x in [head, *events]) + "\n"
    with pytest.raises(PipelineError, match="can't be read as a terminal recording: event times run backwards"):
        pipeline.import_recording(text, tmp_path, source="t", consent="synthetic", license="CC0-1.0")
    with pytest.raises(PipelineError, match=r"\(ValueError\)$"):
        pipeline.import_recording('{"hello": "secret-ish"}\n', tmp_path, source="t", consent="synthetic", license="CC0-1.0")
    assert not list(tmp_path.glob("*.events.jsonl"))
