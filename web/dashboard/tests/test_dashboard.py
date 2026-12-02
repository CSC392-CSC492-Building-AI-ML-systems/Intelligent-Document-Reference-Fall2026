"""Sessions home (KAN-111) and Privacy settings (KAN-115)."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from web.dashboard import settings
from web.dashboard.pages import render_home, render_privacy, session_summary, settings_from_form
from web.dashboard.server import make_handler

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
FIX = REPO / "data/samples/schema_v1_sessions"


def test_settings_defaults(tmp_path):
    assert settings.load(tmp_path / "missing.json") == {"extra_terms": []}


def test_settings_normalize_garbage(tmp_path):
    p = tmp_path / "s.json"
    p.write_text('{"extra_terms": ["Acme", "", 3, "Acme", " Initech "], "cloud": {"allowed": true}, "x": 1}')
    assert settings.load(p) == {"extra_terms": ["Acme", "Initech"]}  # unknown keys dropped
    p.write_text("not json")
    assert settings.load(p) == {"extra_terms": []}


def test_home_lists_fixtures_with_status():
    html = render_home(FIX)
    for sid in ("mock-nginx-port", "mock-docker-build", "mock-resize-htop"):
        assert sid in html
    # one row per session, saying how far it has come: the reviewed one has its correction, the others their tagger
    assert "1 correction" in html and "kind=postmortem" in html and "mock-model-1</span>" in html
    assert html.count('<tr id="s-') == 6 and "Review the tags" in html
    assert "Add a recording" not in html and "<input type=text" not in html  # the list alone: no form on this one


def test_home_flags_unscrubbed_and_broken(tmp_path):
    (tmp_path / "raw.events.jsonl").write_text(
        '{"type":"session","schema":"events-v1","id":"<b>raw</b>","origin":"live","provenance":{},"redaction":{}}\n')
    (tmp_path / "junk.events.jsonl").write_text("not json\n")
    html = render_home(tmp_path)
    assert "Not scrubbed" in html and "unreadable" in html
    assert "<b>raw</b>" not in html and "&lt;b&gt;raw&lt;/b&gt;" in html  # escaped


def test_home_empty_state(tmp_path):
    assert "No sessions" in render_home(tmp_path)


def test_session_summary_counts():
    s = session_summary(FIX / "mock-nginx-port.events.jsonl")
    assert (s["commands"], s["edits"], s["corrections"], s["incidents"], s["unresolved"]) == (8, 2, 1, 1, 0)


def test_privacy_form_round_trip():
    s = settings.normalize(settings_from_form({"extra_terms": ["Acme Corp\nInitech\n\n"]}))
    assert s == {"extra_terms": ["Acme Corp", "Initech"]}
    html = render_privacy(s, Path("x.json"), problem="not running")
    assert "Acme Corp" in html and "model router isn’t running" in html  # cloud policy lives in the router


class FakeRouter:
    """Stands in for runtime/model_router's GET/PUT /routing (same fields)."""

    def __init__(self):
        from http.server import BaseHTTPRequestHandler

        self.state = {"routing_enabled": True, "cloud_allowed": False, "cloud_tasks": "*", "cloud_configured": True,
                      "local_model": "qwen-local", "cloud_model": "big-cloud"}
        outer = self

        class H(BaseHTTPRequestHandler):
            def _json(self, code, obj):
                data = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):  # noqa: N802
                self._json(200, outer.state)

            def do_PUT(self):  # noqa: N802
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.state.update({k: v for k, v in body.items() if v is not None})
                self._json(200, outer.state)

            def log_message(self, *a):
                pass

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"


@pytest.fixture
def router(monkeypatch):
    r = FakeRouter()
    monkeypatch.setenv("ROUTER_URL", r.url)
    yield r
    r.srv.shutdown()


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setenv("ROUTER_URL", "http://127.0.0.1:9")  # nothing listens there unless a test brings a router
    spath = tmp_path / "privacy.json"
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(FIX, spath))
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", spath
    srv.shutdown()


def _req(url, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        r = opener.open(req)
        return r.status, r.read().decode(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), dict(e.headers)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _csrf(base):
    import re

    return re.search(r'name=csrf value="([^"]+)"', _req(base + "/privacy")[1]).group(1)


def test_server_pages_and_save(server):
    base, spath = server
    code, html, headers = _req(base + "/")
    assert code == 200 and "mock-nginx-port" in html and "default-src 'none'" in headers["Content-Security-Policy"]
    assert _req(base + "/session/mock-nginx-port.events.jsonl")[0] == 200
    code, _, headers = _req(base + "/privacy", f"extra_terms=Acme&csrf={_csrf(base)}".encode(),
                            {"Content-Type": "application/x-www-form-urlencoded"})
    assert code == 303 and headers["Location"] == "/privacy?saved=1"
    assert json.loads(spath.read_text()) == {"extra_terms": ["Acme"]}
    assert "Saved." in _req(base + "/privacy?saved=1")[1]


def test_server_rejects_cross_site_post_and_traversal(server):
    base, spath = server
    code, _, _ = _req(base + "/privacy", b"extra_terms=x", {"Origin": "https://evil.example"})
    assert code == 403 and not spath.exists()
    for bad in ("/session/..%2F..%2Fpyproject.toml", "/session/../README.md", "/session/nope.events.jsonl", "/nope"):
        assert _req(base + bad)[0] == 404


def test_capture_uses_settings_terms(tmp_path, monkeypatch):
    import subprocess
    import sys

    sfile = tmp_path / "settings.json"
    settings.save({"extra_terms": ["Initech"]}, sfile)
    cast = tmp_path / "in.cast"
    cast.write_text('{"version": 2, "width": 80, "height": 24}\n[0.1, "o", "$ "]\n[0.2, "o", "ls /srv/initech\\r\\n"]\n'
                    '[0.3, "o", "x\\r\\n"]\n[0.4, "o", "$ "]\n')
    env = {**__import__("os").environ, "PYTHONPATH": str(REPO), "AUTODOCS_SETTINGS": str(sfile)}
    out = tmp_path / "o.events.jsonl"
    r = subprocess.run([sys.executable, "-m", "capture.live", "import", str(cast), "-o", str(out), "--source", "t",
                        "--consent", "synthetic", "--license", "none"], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    text = out.read_text()
    assert "initech" not in text.lower() and "<NAME_1>" in text



# -- audit regressions (F18, F19, F36) -------------------------------------------------


def test_session_date_markup_is_never_rendered(tmp_path):
    """F18: a header date that is really HTML shows as 'invalid date', on both pages."""
    from web.dashboard.pages import render_session

    evil = '<form action="/privacy" method="post"><button>Injected</button></form>'
    f = tmp_path / "x.events.jsonl"
    f.write_text(json.dumps({"type": "session", "schema": "events-v1", "id": "x", "origin": "mock", "started": evil,
                             "provenance": {}, "redaction": {"version": "v"}}) + "\n")
    for html in (render_home(tmp_path), render_session(f)):
        assert "<form action" not in html and "Injected" not in html and "invalid date" in html


def test_host_and_origin_must_be_this_loopback_server(server):
    """F19: a rebound name (evil.example -> 127.0.0.1) is refused, with or without a matching Origin."""
    base, spath = server
    token = _csrf(base)
    form = f"extra_terms=x&csrf={token}".encode()
    assert _req(base + "/", headers={"Host": "evil.example"})[0] == 421
    assert _req(base + "/privacy", form, {"Host": "evil.example", "Origin": "http://evil.example"})[0] == 403
    assert _req(base + "/privacy", form, {"Sec-Fetch-Site": "cross-site"})[0] == 403
    assert _req(base + "/privacy", b"extra_terms=x", {})[0] == 403  # no token
    assert _req(base + "/privacy", b"extra_terms=x&csrf=guess", {})[0] == 403
    assert not spath.exists()
    port = base.rsplit(":", 1)[1]
    assert _req(base + "/privacy", form, {"Origin": f"http://localhost:{port}", "Host": f"localhost:{port}"})[0] == 303


def test_cloud_policy_is_changed_through_the_router(server, router):
    """F36: the Privacy page shows the router's policy and changes it via PUT /routing, with read-back."""
    base, _ = server
    html = _req(base + "/privacy")[1]
    assert "not allowed" in html and "qwen-local" in html
    form = f"extra_terms=&csrf={_csrf(base)}&cloud_form=1&cloud_allowed=1&cloud_tasks=summarize,%20answer".encode()
    code, _, headers = _req(base + "/privacy", form)
    assert code == 303 and "router=" not in headers["Location"]
    assert router.state["cloud_allowed"] is True and router.state["cloud_tasks"] == "summarize,answer"
    html = _req(base + headers["Location"])[1]
    assert "<b>allowed</b>" in html and "summarize,answer" in html
    form = f"extra_terms=&csrf={_csrf(base)}&cloud_form=1&cloud_tasks=*".encode()  # unticked: back to local only
    _req(base + "/privacy", form)
    assert router.state["cloud_allowed"] is False


def test_router_down_is_shown_and_nothing_is_sent(server):
    base, _ = server
    html = _req(base + "/privacy")[1]
    assert "isn’t running" in html and "name=cloud_allowed" not in html
    form = f"extra_terms=&csrf={_csrf(base)}&cloud_form=1&cloud_allowed=1&cloud_tasks=*".encode()
    code, _, headers = _req(base + "/privacy", form)
    assert code == 303 and "router=" in headers["Location"]


def test_router_url_must_be_loopback(monkeypatch):
    from web.dashboard import router_policy

    monkeypatch.setenv("ROUTER_URL", "http://router.example.com:8000")
    with pytest.raises(router_policy.RouterUnavailable):
        router_policy.get_policy()


def test_router_redirects_are_refused_not_followed(monkeypatch):
    """N5: only the checked loopback URL is ever called; a redirect (which could point off the machine) is refused."""
    from http.server import BaseHTTPRequestHandler

    from web.dashboard import router_policy

    hits = []

    class Target(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            hits.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *a):
            pass

    target = ThreadingHTTPServer(("127.0.0.1", 0), Target)
    threading.Thread(target=target.serve_forever, daemon=True).start()

    class Redirect(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{target.server_address[1]}/routing")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *a):
            pass

    redir = ThreadingHTTPServer(("127.0.0.1", 0), Redirect)
    threading.Thread(target=redir.serve_forever, daemon=True).start()
    monkeypatch.setenv("ROUTER_URL", f"http://127.0.0.1:{redir.server_address[1]}")
    monkeypatch.setenv("HTTP_PROXY", "http://192.0.2.1:9")  # a proxy from the environment is ignored too
    try:
        with pytest.raises(router_policy.RouterUnavailable, match="redirect"):
            router_policy.get_policy()
        assert hits == []
    finally:
        redir.shutdown()
        target.shutdown()


def test_session_summary_survives_mixed_time_types(tmp_path):
    """F33 (second review): one string t_end next to a numeric one doesn't crash the page; the file shows as invalid."""
    from web.dashboard.pages import session_summary

    lines = [{"type": "session", "schema": "events-v1", "id": "s", "origin": "mock", "provenance": {},
              "redaction": {"version": "scrub-0.3.1", "replaced": {}}},
             {"type": "command", "id": "c1", "t": 0, "t_end": "soon", "command": "ls", "cwd": "/", "exit_code": 0},
             {"type": "command", "id": "c2", "t": 1, "t_end": 10 ** 1000, "command": "ls", "cwd": "/", "exit_code": 0},
             {"type": "command", "id": "c3", "t": 2, "t_end": 3.5, "command": "ls", "cwd": "/", "exit_code": 0}]
    p = tmp_path / "s.events.jsonl"
    p.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    s = session_summary(p)
    assert s["valid"] is False and s["duration"] == 3.5


def test_bind_host_is_loopback_unless_in_a_container(monkeypatch, tmp_path):
    """KAN-51: --host 0.0.0.0 is for the compose stack only; on a bare machine it would put the dashboard
    on the network, so it is refused there."""
    from web.dashboard import server as srv

    monkeypatch.setattr(srv, "CONTAINER_MARKERS", (tmp_path / "no-dockerenv",))
    for host in ("127.0.0.1", "127.0.0.2", "::1", "localhost"):
        assert srv.bind_host_ok(host), host
    for host in ("0.0.0.0", "192.168.1.5", "::", "example.com"):
        assert not srv.bind_host_ok(host), host
    assert srv.main(["--host", "0.0.0.0", "--sessions", str(tmp_path)]) == 2  # refused before binding
    (tmp_path / "no-dockerenv").touch()
    assert srv.bind_host_ok("0.0.0.0")
    assert not srv.bind_host_ok("example.com")  # a name is never a bind address here


def test_wildcard_bind_keeps_the_host_and_origin_checks(tmp_path, monkeypatch):
    """Bound to 0.0.0.0 (as in the container), requests must still name a loopback host and this port."""
    monkeypatch.setenv("ROUTER_URL", "http://127.0.0.1:9")
    srv = ThreadingHTTPServer(("0.0.0.0", 0), make_handler(FIX, tmp_path / "privacy.json"))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        port = srv.server_address[1]
        base = f"http://127.0.0.1:{port}"
        assert _req(base + "/")[0] == 200
        assert _req(base + "/", headers={"Host": f"evil.example:{port}"})[0] == 421
        assert _req(base + "/", headers={"Host": f"0.0.0.0:{port}"})[0] == 421
        assert _req(base + "/", headers={"Host": f"127.0.0.1:{port + 1}"})[0] == 421
        form = f"extra_terms=x&csrf={_csrf(base)}".encode()
        assert _req(base + "/privacy", form, {"Origin": "http://evil.example"})[0] == 403
        assert not (tmp_path / "privacy.json").exists()
    finally:
        srv.shutdown()


def test_theme_switch_remembers_the_choice_and_goes_back(server):
    from web.dashboard.pages import apply_theme, page, render_appearance

    html = render_appearance()
    assert "data-theme" not in apply_theme(html, None).split("<head>")[0]
    assert "data-t=system aria-current=true" in apply_theme(html, None)
    assert "<html lang=en data-theme=light>" in apply_theme(html, "light")
    assert "data-t=light aria-current=true" in apply_theme(html, "light")
    assert "data-theme" not in apply_theme(html, "<script>").split("<head>")[0]  # anything else: the system's
    bar = page("T", "home", "<p>x</p>")
    assert "data-t=" not in bar  # System / Light / Dark lives in Settings; the top bar has the sun/moon flip
    assert 'href="/theme?set=dark" aria-label="Switch to the dark theme"' in bar and 'href="/theme?set=light"' in bar

    base, _ = server
    here = base.split("//")[1]
    code, _, h = _req(base + "/theme?set=light", headers={"Referer": base + "/appearance"})
    assert code == 303 and h["Location"] == "/appearance" and h["Set-Cookie"].startswith("theme=light;")
    assert "<html lang=en data-theme=light>" in _req(base + "/", headers={"Cookie": "theme=light"})[1]
    assert "data-t=dark aria-current=true" in _req(base + "/appearance", headers={"Cookie": "a=1; theme=dark"})[1]
    assert "data-theme" not in _req(base + "/", headers={"Cookie": "theme=bogus"})[1].split("<head>")[0]
    # another site's page is never followed back to, and System clears the cookie
    code, _, h = _req(base + "/theme?set=system", headers={"Referer": "http://evil.example/x", "Host": here})
    assert code == 303 and h["Location"] == "/" and "Max-Age=0" in h["Set-Cookie"]


def test_settings_is_one_link_with_three_tabs(server):
    base, _ = server
    home = _req(base + "/")[1]
    assert ">Settings</a>" in home and 'href="/system"' not in home.split("<main")[0]
    for path, title in (("/privacy", "Privacy"), ("/appearance", "Appearance"), ("/system", "System")):
        html = _req(base + path)[1]
        assert "<h1>Settings</h1>" in html and f"{title} - AutoDocs" in html
        assert 'href="/settings' not in html and ">Settings</a>" in html.split("<main")[0]
        assert all(f'href="{p}"' in html for p in ("/privacy", "/appearance", "/system"))
