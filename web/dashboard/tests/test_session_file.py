"""The session file on a session's page (KAN-168): download it, or delete it after a confirmation page."""

from __future__ import annotations

import re
import shutil
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlencode

import pytest

from web.dashboard.server import make_handler

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
FIX = REPO / "data/samples/schema_v1_sessions"
NGINX = "mock-nginx-port.events.jsonl"  # has one human correction
DOCKER = "mock-docker-build.events.jsonl"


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


def _csrf(html: str) -> str:
    return re.search(r'name=csrf value="([^"]+)"', html).group(1)


def _serve(sessions, tmp_path, monkeypatch):
    monkeypatch.setenv("ROUTER_URL", "http://127.0.0.1:9")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(sessions, tmp_path / "privacy.json"))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


@pytest.fixture
def store(tmp_path, monkeypatch):
    d = tmp_path / "sessions"
    d.mkdir()
    for f in FIX.glob("*.events.jsonl"):
        shutil.copy(f, d / f.name)
    (d / NGINX.replace(".events.jsonl", ".cast")).write_text('{"version": 2}\n', encoding="utf-8")
    srv, base = _serve(d, tmp_path, monkeypatch)
    yield base, d
    srv.shutdown()


def _post(base, path, fields, origin=True):
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    if origin:
        headers["Origin"] = base
    return _req(base + path, urlencode(fields).encode(), headers)


def test_the_steps_page_links_to_download_and_delete(store):
    base, _ = store
    _, html, _ = _req(f"{base}/session/{NGINX}")
    assert f'href="/session/{NGINX}/download" download>Download</a>' in html
    assert f'href="/session/{NGINX}/delete">Delete…</a>' in html


def test_download_sends_the_file_as_it_is_on_disk(store):
    base, d = store
    code, body, headers = _req(f"{base}/session/{NGINX}/download")
    assert code == 200 and body == (d / NGINX).read_text(encoding="utf-8")
    assert headers["Content-Disposition"] == f'attachment; filename="{NGINX}"'
    assert headers["Content-Type"].startswith("application/x-ndjson")
    assert headers["X-Content-Type-Options"] == "nosniff" and "sandbox" in headers["Content-Security-Policy"]
    assert _req(f"{base}/session/{quote('../README.md', safe='')}/download")[0] == 404
    assert _req(f"{base}/session/nope.events.jsonl/download")[0] == 404


def test_delete_asks_first_then_removes_the_file_and_its_cast(store):
    base, d = store
    code, html, _ = _req(f"{base}/session/{NGINX}/delete")
    assert code == 200 and "Delete mock-nginx-port?" in html and "can't be undone" in html
    assert "scrubbed recording" in html and "1 correction" in html
    assert (d / NGINX).exists()  # looking at the question deletes nothing
    code, _, headers = _post(base, f"/session/{NGINX}/delete", {"csrf": _csrf(html)})
    assert code == 303 and headers["Location"] == "/?deleted=mock-nginx-port"
    assert not (d / NGINX).exists() and not (d / NGINX.replace(".events.jsonl", ".cast")).exists()
    assert (d / DOCKER).exists()
    _, home, _ = _req(base + headers["Location"])
    assert "Deleted mock-nginx-port." in home and f"/session/{NGINX}" not in home
    assert _req(f"{base}/session/{NGINX}")[0] == 404


def test_delete_is_refused_without_the_token_from_another_site_or_outside_the_folder(store):
    base, d = store
    _, html, _ = _req(f"{base}/session/{DOCKER}/delete")
    token = _csrf(html)
    assert _post(base, f"/session/{DOCKER}/delete", {"csrf": "wrong"})[0] == 403
    assert _req(f"{base}/session/{DOCKER}/delete", urlencode({"csrf": token}).encode(),
                {"Content-Type": "application/x-www-form-urlencoded", "Origin": "http://evil.example"})[0] == 403
    assert _post(base, f"/session/{quote('../x.events.jsonl', safe='')}/delete", {"csrf": token})[0] == 404
    assert (d / DOCKER).exists()


def test_a_link_cannot_claim_a_listed_session_was_deleted(store):
    base, _ = store
    _, home, _ = _req(f"{base}/?deleted=mock-docker-build")
    assert "Deleted mock-docker-build" not in home


def test_the_sample_sessions_in_the_repository_are_never_deleted(tmp_path, monkeypatch):
    srv, base = _serve(FIX, tmp_path, monkeypatch)
    try:
        _, html, _ = _req(f"{base}/session/{DOCKER}/delete")
        assert "inside the code repository" in html
        code, _, _ = _post(base, f"/session/{DOCKER}/delete", {"csrf": _csrf(html)})
        assert code == 409 and (FIX / DOCKER).exists()
    finally:
        srv.shutdown()
    assert FIX.is_relative_to(REPO)
