"""Handoff §7 step 6 / KAN-136: the sessions MCP server picks up a new session without a restart.

`python -m sessions.server --http --port 0` runs as a real process over the store (no --sessions: the default
store), on a port the OS picks and the server logs. A real MCP client calls search_events over streamable HTTP;
a second recording is then imported with the capture CLI, and the same server process, not restarted, must
find it on the next call."""

import asyncio
import json
import os
import re
import subprocess
import sys

import pytest

pytestmark = pytest.mark.e2e

mcp = pytest.importorskip("mcp", reason="the knowledge requirements (mcp) are not installed")


def second_cast(path):
    """A small recording made at run time, with commands the golden nginx one doesn't have."""
    prompt = "dev@box:~$ "
    texts = [prompt]
    for cmd, out in [("redis-cli ping", "PONG"), ("systemctl restart quokkad", "Job for quokkad.service failed."),
                     ("journalctl -u quokkad -n 5", "quokkad: listening on 6380")]:
        texts += [cmd + "\r\n", out + "\r\n", prompt]
    events = [[round(0.1 + 0.2 * i, 3), "o", text] for i, text in enumerate(texts)]
    header = {"version": 2, "width": 80, "height": 24, "timestamp": 1760000500}
    path.write_text("\n".join(json.dumps(x) for x in [header, *events]) + "\n", encoding="utf-8")
    return path


def search(url, query):
    async def call():
        async with mcp.Client(url) as client:
            result = await client.call_tool("search_events", {"query": query, "k": 10})
            assert not result.is_error, result
            return result.structured_content["result"]

    return asyncio.run(asyncio.wait_for(call(), timeout=60))


def test_server_sees_a_session_imported_while_it_runs(e2e, monkeypatch):
    for name in [k for k in os.environ if "proxy" in k.lower()]:
        monkeypatch.delenv(name)  # the in-process MCP client (httpx) must not send 127.0.0.1 through a proxy
    first = e2e.import_cast()
    first_id = first.name.removesuffix(".events.jsonl")

    log = e2e.root / "server.log"
    with log.open("w", encoding="utf-8") as sink:
        server = subprocess.Popen([sys.executable, "-m", "sessions.server", "--http", "--port", "0"],
                                  cwd=e2e.repo / "knowledge", env=e2e.env, stdout=sink, stderr=subprocess.STDOUT)
    try:
        def port():
            assert server.poll() is None, "the server exited:\n" + log.read_text(encoding="utf-8")
            m = re.search(r"running on http://127\.0\.0\.1:(\d+)", log.read_text(encoding="utf-8"))
            return m and int(m.group(1))

        url = f"http://127.0.0.1:{e2e.wait_for(port, 60, 'the server to log its port')}/mcp"

        hits = search(url, "nginx -t")
        assert hits and {h["session_id"] for h in hits} == {first_id}, hits
        assert not any("quokkad" in json.dumps(h) for h in search(url, "quokkad restart"))

        second = e2e.import_cast(second_cast(e2e.root / "second.cast"))
        second_id = second.name.removesuffix(".events.jsonl")

        # the server lists the store at most once a second (copilot.live.LiveSessions.min_interval), so ask
        # until it answers, with a deadline far above that interval
        hits = e2e.wait_for(lambda: [h for h in search(url, "quokkad restart") if h["session_id"] == second_id],
                            30, "the running server to find the session imported after it started")
        assert any("quokkad" in h["excerpt"] for h in hits), hits
        assert server.poll() is None  # the same process answered: no restart
        assert first_id in {h["session_id"] for h in search(url, "nginx -t")}
    finally:
        server.terminate()
        try:
            server.wait(timeout=15)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=15)
