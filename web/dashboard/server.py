"""python -m web.dashboard [--sessions DIR] [--port 8398]

Local web dashboard: Sessions home (KAN-111), Ask (KAN-114) and Privacy
settings (KAN-115). Binds to 127.0.0.1 only. Standard library, no build step.

    python -m web.dashboard --sessions runs/ --docs ~/notes     # Ask also searches the notes folder
    python -m web.dashboard --sessions runs/ --answers          # Ask answers through the model router

Ask needs knowledge/requirements.txt. Without it the screen says so and the rest works.
"""

from __future__ import annotations

import argparse
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from contracts import store as session_store

from . import router_policy
from . import settings as settings_mod
from .ask import EMBEDDERS, Asker, AskUnavailable
from .pages import cloud_from_form, page, render_ask, render_home, render_privacy, render_session, settings_from_form

MAX_FORM = 64 * 1024


def make_handler(sessions_dir: Path, settings_path: Path, asker: Asker | None = None):
    csrf = secrets.token_urlsafe(24)  # per server instance; a page from this server is the only way to get it
    asker = asker or Asker(sessions_dir)

    class Handler(BaseHTTPRequestHandler):
        def _allowed_hosts(self) -> set[str]:
            port = self.server.server_address[1]
            return {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}

        def _host_ok(self) -> bool:
            """Only requests addressed to this loopback server: a rebound DNS name (evil.example
            resolving to 127.0.0.1) carries its own Host and is refused."""
            return self.headers.get("Host", "").lower() in self._allowed_hosts()

        def _same_origin(self) -> bool:
            origin = self.headers.get("Origin")
            if origin is not None:
                return origin.lower() in {"http://" + h for h in self._allowed_hosts()}
            # no Origin (older browsers, curl): refuse anything the browser marks as cross-site
            return self.headers.get("Sec-Fetch-Site", "same-origin") in ("same-origin", "none")

        def _privacy(self, saved: bool, problem: str | None = None) -> str:
            policy = None
            try:
                policy = router_policy.get_policy()
            except router_policy.RouterUnavailable as e:
                problem = problem or str(e)
            return render_privacy(settings_mod.load(settings_path), settings_path, saved, csrf=csrf, policy=policy,
                                  problem=problem)

        def _send(self, code: int, html: str, headers: dict | None = None) -> None:
            data = html.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802
            if not self._host_ok():
                return self._send(421, page("Wrong host", "home", "<h1>Wrong host</h1>"))
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if u.path == "/":
                return self._send(200, render_home(sessions_dir, (q.get("sort") or ["date"])[0]))
            if u.path == "/privacy":
                return self._send(200, self._privacy("saved" in q, (q.get("router") or [None])[0]))
            if u.path == "/ask":  # read-only, so a plain GET: the question stays in the address bar, never in a log
                try:
                    reply = asker.ask((q.get("q") or [""])[0])
                except AskUnavailable as e:
                    return self._send(200, render_ask(problem=str(e), has_docs=bool(asker.docs)))
                return self._send(200, render_ask(reply, has_docs=bool(asker.docs)))
            if u.path.startswith("/session/"):
                name = unquote(u.path[len("/session/") :])
                f = (sessions_dir / name).resolve()
                if f not in {p.resolve() for p in session_store.finished_files(sessions_dir)}:
                    return self._send(404, page("Not found", "home", "<h1>Not found</h1>"))
                return self._send(200, render_session(f))
            self._send(404, page("Not found", "home", "<h1>Not found</h1>"))

        def do_POST(self) -> None:  # noqa: N802
            if urlparse(self.path).path != "/privacy":
                return self._send(404, page("Not found", "home", "<h1>Not found</h1>"))
            if not self._host_ok() or not self._same_origin():  # another site posting to localhost
                return self._send(403, page("Forbidden", "privacy", "<h1>Forbidden</h1>"))
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = MAX_FORM + 1
            if n > MAX_FORM or n < 0:
                return self._send(413, page("Too large", "privacy", "<h1>Form too large</h1>"))
            form = parse_qs(self.rfile.read(n).decode("utf-8", "replace"), keep_blank_values=True)
            if not secrets.compare_digest((form.get("csrf") or [""])[0], csrf):
                return self._send(403, page("Forbidden", "privacy", "<h1>Forbidden</h1><p>Reload the page and try again.</p>"))
            settings_mod.save(settings_from_form(form), settings_path)
            where = "/privacy?saved=1"
            cloud = cloud_from_form(form)
            if cloud is not None:
                try:
                    router_policy.set_policy(*cloud)
                except router_policy.RouterUnavailable as e:
                    from urllib.parse import quote

                    where += "&router=" + quote(str(e)[:200])
            self._send(303, "", {"Location": where})

        def log_message(self, fmt: str, *args) -> None:  # keep request paths out of logs
            pass

    return Handler


def build(argv: list[str] | None = None) -> ThreadingHTTPServer:
    """The server ``main`` runs, with its defaults applied (``--port 0`` picks a free port)."""
    p = argparse.ArgumentParser(prog="python -m web.dashboard")
    p.add_argument("--sessions", type=Path, default=None,
                   help="session folder (default: the session store, $AUTODOCS_SESSIONS or ~/.autodocs/sessions)")
    p.add_argument("--settings", type=Path, default=None)
    p.add_argument("--port", type=int, default=8398)
    p.add_argument("--docs", type=Path, action="append", default=[], help="a folder of documents Ask also searches (repeatable)")
    p.add_argument("--embedder", choices=EMBEDDERS, default="none",
                   help="none (default) is keyword search; bge-small adds search by meaning and downloads a model once")
    p.add_argument("--answers", action="store_true", help="Ask answers through the model router at ROUTER_URL, with sources")
    a = p.parse_args(argv)
    if a.sessions is None:
        a.sessions = session_store.default_dir()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(a.sessions, a.settings or settings_mod.path(), Asker(a.sessions, a.docs, a.embedder, a.answers)))
    srv.sessions_dir = a.sessions  # type: ignore[attr-defined]
    return srv


def main(argv: list[str] | None = None) -> int:
    srv = build(argv)
    print(f"http://127.0.0.1:{srv.server_address[1]}/  (sessions: {srv.sessions_dir})")  # type: ignore[attr-defined]
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0
