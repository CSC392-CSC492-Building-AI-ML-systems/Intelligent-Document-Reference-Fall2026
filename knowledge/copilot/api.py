"""The local HTTP API the shell hook calls (KAN-98, KAN-99).

    POST /hint   command, exit_code, cwd, columns (form-encoded)   ->  200 and one line, or 204 for no hint
    GET  /health                                                   ->  200

It listens on 127.0.0.1 only and refuses anything a browser could send, because
a web page could otherwise reach it. Commands can contain secrets, so requests are
never logged or stored. The rate limit keeps a loop of failures from filling the
terminal with hints.
"""
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable
from urllib.parse import parse_qs

from .hints import Hinter

DEFAULT_PORT = 8768
MAX_BODY = 64 * 1024
LOCAL_HOSTS = {"127.0.0.1", "localhost"}
MIN_GAP_S = 10.0  # between any two hints
SAME_HINT_GAP_S = 300.0  # before the same fix is suggested again


class RateLimit:
    def __init__(self, min_gap_s: float = MIN_GAP_S, same_hint_gap_s: float = SAME_HINT_GAP_S,
                 clock: Callable[[], float] = time.monotonic):
        self.min_gap_s, self.same_hint_gap_s, self.clock = min_gap_s, same_hint_gap_s, clock
        self.last = float("-inf")
        self.shown: dict[str, float] = {}

    def allows(self, key: str) -> bool:
        """Whether a hint may be shown now, and if so note that it was."""
        now = self.clock()
        if now - self.last < self.min_gap_s or now - self.shown.get(key, float("-inf")) < self.same_hint_gap_s:
            return False
        self.last, self.shown[key] = now, now
        return True


class HintServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, hinter: Hinter, port: int = DEFAULT_PORT, rate: RateLimit = None):
        self.hinter = hinter
        self.rate = rate or RateLimit()
        self.lock = threading.Lock()  # one SQLite connection, so one search at a time
        super().__init__(("127.0.0.1", port), _Handler)


class _Handler(BaseHTTPRequestHandler):
    server_version = "autodocs-copilot"
    sys_version = ""

    def log_message(self, format, *args):  # noqa: A002
        pass

    def _reply(self, status: int, body: str = "") -> None:
        data = body.encode("utf-8")
        self.send_response(status)
        if data:
            self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _is_local_client(self) -> bool:
        """Browsers send Origin on POST and can't forge Host, which also stops DNS rebinding."""
        host = self.headers.get("Host", "").rsplit(":", 1)[0]
        return "Origin" not in self.headers and host in LOCAL_HOSTS

    def do_GET(self):  # noqa: N802
        if not self._is_local_client():
            self._reply(403)
        elif self.path == "/health":
            self._reply(200, "ok\n")
        else:
            self._reply(404)

    def do_POST(self):  # noqa: N802
        if not self._is_local_client():
            return self._reply(403)
        if self.path != "/hint":
            return self._reply(404)
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self._reply(400)
        if length < 0 or length > MAX_BODY:
            self.close_connection = True
            return self._reply(413)
        form = parse_qs(self.rfile.read(length).decode("utf-8", "replace"))
        command = form.get("command", [""])[0]
        cwd = form.get("cwd", [None])[0]
        try:
            exit_code = int(form.get("exit_code", [""])[0])
            columns = int(form.get("columns", ["100"])[0])
        except ValueError:
            return self._reply(400)
        with self.server.lock:
            hint = self.server.hinter.hint(command, exit_code, cwd=cwd, columns=columns)
            if hint and not self.server.rate.allows(hint.fix.mistake.record_id):
                hint = None
        if hint:
            self._reply(200, hint.text + "\n")
        else:
            self._reply(204)
