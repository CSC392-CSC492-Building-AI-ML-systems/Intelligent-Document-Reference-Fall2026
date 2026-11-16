"""Session review (KAN-112) and Artifact generator (KAN-113, KAN-79)."""

from __future__ import annotations

import json
import re
import shutil
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

import pytest

from contracts import loads_session
from web.dashboard.generator import NotGenerated, generate, render_generator
from web.dashboard.review import changes_from_form, highlights, render_review
from web.dashboard.server import make_handler

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _req(url, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        r = urllib.request.build_opener(_NoRedirect).open(req)
        return r.status, r.read().decode(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), dict(e.headers)


REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
FIX = REPO / "data/samples/schema_v1_sessions"
# An invented GitHub-shaped token, split so the source never holds a token-shaped literal (gitleaks).
FAKE_TOKEN = "ghp_" + "abcdefghijklmnopqrstuvwxyz0123456789"
NGINX = "mock-nginx-port.events.jsonl"  # has one human correction already: reviewed
DOCKER = "mock-docker-build.events.jsonl"  # tagged, never reviewed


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
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(sessions, tmp_path / "privacy.json"))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", sessions
    srv.shutdown()


def _csrf(html: str) -> str:
    return re.search(r'name=csrf value="([^"]+)"', html).group(1)


def _post(base, path, fields: dict):
    from urllib.parse import urlencode

    return _req(base + path, urlencode(fields).encode(), {"Content-Type": "application/x-www-form-urlencoded"})


# -- Session review -------------------------------------------------------------------


def test_goal_tree_and_highlights_match_postmortem():
    html = render_review(FIX / DOCKER, csrf="t")
    assert "Build the API image" in html  # a goal node
    assert 'class="mistake' in html and "fix" in html
    # the first mistake is selected by default and its real terminal output is shown
    assert "requirement.txt" in html and "id=detail" in html
    h, evs = loads_session((FIX / DOCKER).read_text())
    from artifacts.postmortem.core import build_steps

    mistakes, fixes = highlights(h, evs, build_steps(h["id"], evs))
    assert "c2" in mistakes and fixes and not (mistakes & fixes)


def test_incidents_listed_with_links():
    html = render_review(FIX / NGINX, csrf="t")
    assert "<h2>Incidents</h2>" in html and "Incident: Serve the site on port 8080" in html and "resolved" in html
    assert "kind=postmortem" in html and "?step=f5#detail" in html
    assert "<h2>Incidents</h2>" not in render_review(FIX / "mock-resize-htop.events.jsonl", csrf="t")


def test_step_selection_and_unknown_step():
    html = render_review(FIX / DOCKER, "c1", csrf="t")
    assert "Step c1" in html and "cd ~/src/api" in html
    html = render_review(FIX / DOCKER, "nope", csrf="t")
    assert "not in this session" in html and "Step " in html


def test_session_values_are_escaped(tmp_path):
    f = tmp_path / "x.events.jsonl"
    f.write_text(json.dumps({"type": "session", "schema": "events-v1", "id": "<b>x</b>", "origin": "mock",
                             "provenance": {}, "redaction": {"version": "t"}}) + "\n"
                 + json.dumps({"type": "command", "id": "c1", "t": 1, "command": "<script>alert(1)</script>",
                               "exit_code": 1, "output": "<img src=x>"}) + "\n")
    html = render_review(f, csrf="t")
    assert "<script>alert" not in html and "<img src=x>" not in html and "&lt;script&gt;" in html


def test_unreadable_and_empty_states(tmp_path):
    bad = tmp_path / "bad.events.jsonl"
    bad.write_text("not json\n")
    assert "can't be read" in render_review(bad)
    empty = tmp_path / "e.events.jsonl"
    empty.write_text(json.dumps({"type": "session", "schema": "events-v1", "id": "e", "origin": "mock",
                                 "provenance": {}, "redaction": {}}) + "\n")
    assert "no commands or file edits" in render_review(empty)


def test_changes_from_form_only_sends_edits():
    cur = {"goal": "Build", "tool": "docker", "subtools": ["build"], "result": "failure", "mistake": "typo", "depth": 0}
    form = {"goal": ["Build"], "tool": ["docker"], "subtools": ["build"], "result": ["failure"], "mistake": ["other"],
            "summary": [""], "mistake_note": [""], "depth": ["0"]}
    assert changes_from_form(form, cur) == {"mistake": "other"}


def test_correction_is_appended_and_shown(server):
    base, sessions = server
    before = (sessions / DOCKER).read_text()
    code, html, _ = _req(f"{base}/session/{DOCKER}?step=c2")
    assert code == 200 and "Save correction" in html
    code, _, headers = _post(base, f"/session/{DOCKER}/correct", {
        "csrf": _csrf(html), "annotation": "a3", "action": "correct", "author": "jack",
        "goal": "Build the API image", "tool": "docker", "subtools": "", "result": "failure",
        "mistake": "wrong_usage", "summary": "Build fails: typo in the requirements file name.",
        "mistake_note": f"token {FAKE_TOKEN} pasted", "depth": "0"})
    assert code == 303 and "saved=1" in headers["Location"] and "step=c2" in headers["Location"]
    after = (sessions / DOCKER).read_text()
    assert after.startswith(before)  # appended, the model's tags untouched
    new = [json.loads(line) for line in after[len(before):].splitlines()]
    assert {e["field"] for e in new} == {"mistake", "mistake_note"}
    assert all(e["type"] == "correction" and e["author"] == "jack" and e["target"] == "a3" for e in new)
    assert "ghp_" not in after  # free text scrubbed before it was stored
    html = _req(base + headers["Location"].split("#")[0])[1]
    assert "Saved." in html and "wrong_usage" in html and "corrected" in html and "Correction history" in html


def test_accept_marks_reviewed_and_unlocks_generator(server):
    base, sessions = server
    assert "not reviewed" in _req(f"{base}/generate?session={DOCKER}&kind=script")[1]
    html = _req(f"{base}/session/{DOCKER}?step=c2")[1]
    code, _, _ = _post(base, f"/session/{DOCKER}/correct",
                       {"csrf": _csrf(html), "annotation": "a3", "action": "accept", "author": "jack"})
    assert code == 303
    code, html, _ = _req(f"{base}/generate?session={DOCKER}&kind=script")
    assert code == 200 and "Download" in html and "set -euo pipefail" in html


def test_bad_corrections_are_refused_and_nothing_written(server):
    base, sessions = server
    before = (sessions / DOCKER).read_text()
    html = _req(f"{base}/session/{DOCKER}?step=c2")[1]
    token = _csrf(html)
    cases = [
        {"csrf": "wrong", "annotation": "a3", "action": "accept", "author": "jack"},  # 403
        {"csrf": token, "annotation": "a3", "action": "accept", "author": "Jack Le <me@x>"},  # not a handle
        {"csrf": token, "annotation": "zz", "action": "accept", "author": "jack"},  # no such annotation
        {"csrf": token, "annotation": "a3", "action": "correct", "author": "jack", "goal": "   "},  # empty goal
        {"csrf": token, "annotation": "a3", "action": "correct", "author": "jack"},  # nothing changed
    ]
    codes = [_post(base, f"/session/{DOCKER}/correct", c)[0] for c in cases]
    assert codes == [403, 400, 400, 400, 400]
    assert (sessions / DOCKER).read_text() == before
    # cross-site and traversal
    assert _req(f"{base}/session/{DOCKER}/correct", b"x=1", {"Origin": "https://evil.example"})[0] == 403
    assert _post(base, "/session/..%2F..%2Fx.events.jsonl/correct", {"csrf": token})[0] == 404


# -- Artifact generator ---------------------------------------------------------------


@pytest.mark.parametrize("kind,needle,suffix", [("script", "set -euo pipefail", ".sh"),
                                                ("dockerfile", "FROM ubuntu:24.04", ".Dockerfile"),
                                                ("postmortem", "## Incident:", "-postmortem.md")])
def test_generate_each_kind_from_reviewed_session(kind, needle, suffix):
    art = generate(FIX / NGINX, kind)
    assert needle in art.text and art.filename == "mock-nginx-port" + suffix
    assert "mock-nginx-port#" in art.text  # every artifact cites recorded evidence


def test_generator_refuses_unreviewed_unscrubbed_and_no_incident(tmp_path):
    with pytest.raises(NotGenerated, match="reviewed"):
        generate(FIX / DOCKER, "script")
    raw = tmp_path / "raw.events.jsonl"
    raw.write_text((FIX / NGINX).read_text().replace('"redaction": {"version": "synthetic", "replaced": {}}', '"redaction": {}'))
    with pytest.raises(NotGenerated, match="scrubbed"):
        generate(raw, "script")
    with pytest.raises(NotGenerated, match="unknown"):
        generate(FIX / NGINX, "ansible")


def test_generator_screen_states(sessions, tmp_path):
    assert "No readable sessions" in render_generator(tmp_path / "none", None, None)
    html = render_generator(sessions, None, None)
    assert "Pick a session" in html and "(not reviewed)" in html
    assert "not in this folder" in render_generator(sessions, "../x.events.jsonl", "script")
    html = render_generator(sessions, NGINX, "postmortem")
    assert "Download" in html and "Incident" in html


def test_download_headers(server):
    base, _ = server
    code, body, headers = _req(f"{base}/generate/download?session={NGINX}&kind=dockerfile")
    assert code == 200 and "FROM ubuntu:24.04" in body
    assert headers["Content-Disposition"] == 'attachment; filename="mock-nginx-port.Dockerfile"'
    assert headers["X-Content-Type-Options"] == "nosniff" and "sandbox" in headers["Content-Security-Policy"]
    assert _req(f"{base}/generate/download?session={DOCKER}&kind=script")[0] == 409  # not reviewed
    assert _req(f"{base}/generate/download?session={quote('../README.md')}&kind=script")[0] == 404
    assert _req(f"{base}/generate/download?session={NGINX}&kind=exe")[0] == 404


def test_per_capture_folders_of_the_session_store_are_served(server):
    """KAN-124's session store keeps one folder per capture, each with a ``session.events.jsonl``. The screens
    list sessions through ``contracts.store.finished_files``, so names become ``<folder>/<file>``."""
    base, d = server
    (d / "cap1").mkdir()
    shutil.move(d / NGINX, d / "cap1" / "session.events.jsonl")
    assert 'href="/session/cap1/session.events.jsonl"' in _req(f"{base}/")[1]  # Sessions home links to it

    code, html, _ = _req(f"{base}/session/cap1/session.events.jsonl")
    assert code == 200 and "/session/cap1/session.events.jsonl?step=" in html
    assert 'action="/session/cap1/session.events.jsonl/correct"' in html
    code, html, _ = _req(f"{base}/generate?session=cap1/session.events.jsonl&kind=script")
    assert code == 200 and 'value="cap1/session.events.jsonl" selected' in html
    code, _, headers = _req(f"{base}/generate/download?session=cap1/session.events.jsonl&kind=script")
    assert code == 200 and headers["Content-Disposition"] == 'attachment; filename="cap1-session.sh"'
    # the moved flat file is gone, and traversal is still refused
    assert _req(f"{base}/session/{NGINX}")[0] == 404
    assert _req(f"{base}/session/cap1/{quote('../../privacy.json')}")[0] == 404


def test_a_link_to_a_command_that_edited_a_file_opens_its_edit_step(sessions):
    """Session review shows ``vim Dockerfile`` (c6) as the edit it made (f7), as the post-mortems do, so a link
    to c6 (an Ask result, for one) opens f7 instead of falling back to the first step."""
    html = render_review(sessions / DOCKER, "c6")
    assert "<section id=detail><h2>Step f7 " in html and "is not in this session" not in html


def test_an_ask_link_opens_its_step_in_session_review(server):
    """Ask (KAN-114) links to /session/<file>?step=<id>#detail; the query string reaches the server, the fragment
    doesn't, so that link must open the step in the detail pane."""
    base, _ = server
    code, html, _ = _req(f"{base}/session/{NGINX}?step=c2#detail")
    assert code == 200 and "<section id=detail><h2>Step c2 " in html
    assert re.search(r'<li id="c2"><a class="[^"]*\bsel\b', html)  # and marks it selected in the tree
