"""The local HTTP API the shell hook calls (KAN-98).

    POST /hint   command, exit_code, cwd, columns (form-encoded)   ->  200 and one line, or 204 for no hint
    GET  /health                                                   ->  200

It listens on 127.0.0.1 only and refuses anything a browser could send, because
a web page could otherwise reach it. Commands can contain secrets, so requests are
never logged or stored.
"""
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from .hints import Hinter

DEFAULT_PORT = 8766
MAX_BODY = 64 * 1024
LOCAL_HOSTS = {"127.0.0.1", "localhost"}


class HintServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, hinter: Hinter, port: int = DEFAULT_PORT):
        self.hinter = hinter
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
        if hint:
            self._reply(200, hint.text + "\n")
        else:
            self._reply(204)
