"""Adding a recording runs in the background, and a long one shows how far it has got (KAN-160)."""

from __future__ import annotations

import re
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode

import pytest

from contracts import read_session
from web.dashboard import pipeline
from web.dashboard.pipeline import Checks, Imported, ImportRequest, Imports, PipelineError
from web.dashboard.server import make_handler

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
CAST = REPO / "data/samples/golden/nginx-fix.cast"
PROVENANCE = {"source": "test", "consent": "synthetic", "license": "CC0-1.0"}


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


def _post(base, fields):
    return _req(base + "/sessions/import", urlencode(fields).encode(),
                {"Content-Type": "application/x-www-form-urlencoded"})


def _csrf(html: str) -> str:
    return re.search(r'name=csrf value="([^"]+)"', html).group(1)


class _Held:
    """An import that waits at each stage until the test lets it go on."""

    def __init__(self, fail: str | None = None) -> None:
        self.go = threading.Event()
        self.at = threading.Event()
        self.fail = fail
        self.text = None

    def __call__(self, text, sessions_dir, *, progress, lock, **kw) -> Imported:
        self.text = text
        progress("read")
        progress("scrub", 0.25)
        self.at.set()
        self.go.wait(10)
        if self.fail:
            raise PipelineError(self.fail)
        progress("segment")
        progress("tag")
        return pipeline.import_recording(text, sessions_dir, lock=lock, **kw)


@pytest.fixture
def make_server(tmp_path, monkeypatch):
    monkeypatch.setenv("ROUTER_URL", "http://127.0.0.1:9")
    monkeypatch.setattr(pipeline, "_probe_cache", (0.0, []))
    servers = []

    def make(imports: Imports, wait: float = 0.0):
        sessions = tmp_path / "sessions"
        sessions.mkdir(exist_ok=True)
        checks = Checks(launch=lambda out: None, steps=lambda: [])
        srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(sessions, tmp_path / "privacy.json", checks=checks,
                                                                 imports=imports, import_wait=wait))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)
        return f"http://127.0.0.1:{srv.server_address[1]}", sessions

    yield make
    for srv in servers:
        srv.shutdown()


def _sample_key(html: str) -> str:
    return re.search(r'<option value="([^"]+)"[^>]*>nginx-fix\.cast', html).group(1)


def test_a_long_import_lands_on_a_page_that_shows_its_stage_then_opens_the_session(make_server):
    held = _Held()
    base, sessions = make_server(Imports(run=held))
    html = _req(base + "/")[1]
    status, _, headers = _post(base, {"csrf": _csrf(html), "recording": _sample_key(html)})
    assert status == 303 and headers["Location"].startswith("/sessions/import/")
    progress_page = headers["Location"]
    assert held.at.wait(10)
    status, page, _ = _req(base + progress_page)
    assert status == 200 and "Adding a recording" in page and "nginx-fix.cast" in page
    # it reloads itself (the CSP allows no script), at its own address with no #fragment (KAN-176)
    assert f'<meta http-equiv=refresh content="1; url={progress_page}">' in page
    assert "Full-screen programs such as vim, less and top: 25% checked" in page
    assert page.count("chip ok") == 1 and page.count("chip tool") == 1  # read done, scrubbing running
    assert "web-01.corp.internal" not in page  # nothing from the recording itself, only counts and names
    # the Sessions page says a recording is being added and links to its page
    home = _req(base + "/")[1]
    assert "Adding nginx-fix.cast: scrubbing" in home and progress_page in home
    held.go.set()
    for _ in range(200):
        status, _, headers = _req(base + progress_page)
        if status == 303:
            break
        threading.Event().wait(0.05)
    assert status == 303 and headers["Location"].startswith("/session/imp-") and headers["Location"].endswith("?added=stored")
    name = headers["Location"].split("/session/")[1].split("?")[0]
    assert read_session(sessions / name)[0]["provenance"] == pipeline.SAMPLE_PROVENANCE
    assert "Adding " not in _req(base + "/")[1]


def test_a_quick_import_still_goes_straight_to_its_session(make_server):
    base, _ = make_server(Imports(), wait=30.0)
    html = _req(base + "/")[1]
    status, _, headers = _post(base, {"csrf": _csrf(html), "recording": _sample_key(html)})
    assert status == 303 and headers["Location"].startswith("/session/imp-")


def test_a_failed_import_says_why_on_its_page_and_keeps_the_form(make_server):
    held = _Held(fail="no commands were found in this recording, so there is nothing to store")
    base, sessions = make_server(Imports(run=held))
    html = _req(base + "/")[1]
    _, _, headers = _post(base, {"csrf": _csrf(html), "recording": _sample_key(html), "source": "my laptop"})
    held.go.set()
    for _ in range(200):
        status, page, _ = _req(base + headers["Location"])
        if "Not stored" in page:
            break
        threading.Event().wait(0.05)
    assert status == 200 and "Not stored: no commands were found" in page
    assert not list(sessions.iterdir())


def test_a_second_recording_waits_for_the_first(make_server):
    held = _Held()
    base, _ = make_server(Imports(run=held))
    html = _req(base + "/")[1]
    fields = {"csrf": _csrf(html), "recording": _sample_key(html)}
    assert _post(base, fields)[0] == 303
    assert held.at.wait(10)
    status, page, _ = _post(base, fields)
    assert status == 409 and "is still being added" in page
    held.go.set()


def test_an_unknown_import_is_not_found(make_server):
    base, _ = make_server(Imports())
    assert _req(base + "/sessions/import/notarealjobid123")[0] == 404
    assert _req(base + "/sessions/import/../../etc")[0] == 404


def test_a_job_keeps_no_copy_of_the_recording():
    held = _Held()
    imports = Imports(run=held)
    text = CAST.read_text(encoding="utf-8")
    req = ImportRequest(text, len(text), "the uploaded file", PROVENANCE, "rules", {})
    job = imports.start(req, Path("."))
    assert req.text is None  # handed to the thread
    assert held.at.wait(10)
    snap = imports.get(job)
    assert text not in repr(snap) and snap["label"] == "the uploaded file" and snap["size"] == len(text)
    held.fail = "stopped by the test"
    held.go.set()
    assert imports.wait(job, 10)["problem"] == "stopped by the test"


def test_the_import_reports_each_stage_in_order(tmp_path):
    heard = []
    pipeline.import_recording(CAST.read_text(encoding="utf-8"), tmp_path,
                              progress=lambda stage, fraction=None: heard.append(stage), **PROVENANCE)
    stages = [s for k, s in enumerate(heard) if k == 0 or heard[k - 1] != s]
    assert stages == ["read", "scrub", "segment", "tag", "check", "save"]


def test_the_progress_page_names_every_stage_and_the_time():
    snap = {"id": "x" * 16, "label": "a.cast", "size": 3 * 1024 * 1024, "started": 0.0, "elapsed": 42.4,
            "stage": "tag", "fraction": None, "took": {"read": 0.2, "scrub": 30.0, "segment": 12.0},
            "finished": None, "name": None, "existed": False, "problem": None, "kept": {}}
    page = pipeline.render_import(snap)
    for _, label in pipeline.IMPORT_STAGES:
        assert label in page
    assert "42 <small>seconds so far</small>" in page and "3.0&nbsp;MB" in page and "30&nbsp;s" in page
    assert page.count("chip ok") == 3 and page.count("chip tool") == 1 and page.count(">waiting<") == 2


def test_the_page_says_when_the_full_screen_finds_are_being_put_together():
    from web.dashboard.pipeline import IMPORT_STAGES, MERGING, render_import

    snap = {"stage": "scrub", "fraction": MERGING, "took": {"read": 0.1}, "elapsed": 12, "label": "x.cast",
            "size": 1000, "started": 0.0}
    page = render_import(snap)
    assert "putting together what was found" in page and "% checked" not in page
    assert [k for k, _ in IMPORT_STAGES][1] == "scrub"


def test_a_job_whose_thread_dies_hard_still_ends_and_frees_the_next_upload(tmp_path):
    """Not only an Exception: anything that stops the thread ends the job (KAN-160 review)."""
    from web.dashboard.pipeline import ImportRequest, Imports

    def explode(*a, **k):
        raise KeyboardInterrupt  # a BaseException, as a worker thread could see

    imports = Imports(run=explode)
    req = ImportRequest(text="{}", size=2, label="x.cast", provenance={}, tagger="rules", kept={})
    job = imports.start(req, tmp_path)
    snap = imports.wait(job, 5)
    assert snap["finished"] is not None and snap["problem"]
    assert imports.running() is None


def test_the_sample_folder_still_offers_add_and_stores_into_the_session_store(tmp_path, monkeypatch):
    """Showing the sample sessions inside the repository, Add is still there, and the recording goes to the
    session store: never into the repository, where it could be committed."""
    monkeypatch.setenv("ROUTER_URL", "http://127.0.0.1:9")
    monkeypatch.setattr(pipeline, "_probe_cache", (0.0, []))
    store = tmp_path / "store"
    monkeypatch.setenv("AUTODOCS_SESSIONS", str(store))
    samples = REPO / "data/samples/schema_v1_sessions"
    before = sorted(samples.iterdir())
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(samples, tmp_path / "privacy.json", imports=Imports(),
                                                             import_wait=30.0))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        html = _req(base + "/")[1]
        assert "Add a recording" in html and "stored in the session store" in html
        assert "/sessions/record" not in html  # Record stays off for a repository folder
        status, _, headers = _post(base, {"csrf": _csrf(html), "recording": _sample_key(html)})
        assert status == 303 and headers["Location"].startswith("/?stored=imp-"), headers.get("Location")
        name = headers["Location"].split("stored=")[1].split("#")[0]
        assert (store / name).is_file() and sorted(samples.iterdir()) == before
        home = _req(base + headers["Location"])[1]
        assert f"Stored {name} in the session store" in home
        assert "Stored nothing.jsonl" not in _req(base + "/?stored=nothing.jsonl")[1]  # a link can't claim one
        assert "Stored " not in _req(base + "/?stored=..%2F..%2Fetc")[1]
    finally:
        srv.shutdown()


def test_add_stays_off_when_the_session_store_is_inside_the_repository_too(monkeypatch):
    samples = REPO / "data/samples/schema_v1_sessions"
    monkeypatch.setenv("AUTODOCS_SESSIONS", str(samples))
    assert pipeline.add_target(samples) is None
    html = pipeline.render_sessions(samples, csrf="x")
    assert "Add a recording" not in html and "Not available here" in html
    with pytest.raises(PipelineError, match="inside the code repository"):
        pipeline.import_request({"recording": ["x"]}, {}, samples, [])
