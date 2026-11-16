"""Container healthchecks for the compose stack (KAN-51). Standard library only, so the image needs no curl.

    python healthcheck.py http URL [--expect-json KEY=VALUE]   # GET, healthy on 200 (and the JSON field, if given)
    python healthcheck.py mcp URL                             # MCP initialize, healthy when the server answers

Exit 0 when healthy, 1 when not; one line on stdout says why. Every URL must be loopback: the checks run
inside the stack's shared network namespace, and never go through a proxy or follow a redirect.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import sys
import urllib.error
import urllib.request
from urllib.parse import urlparse

TIMEOUT = 5.0
MCP_PROTOCOL = "2025-06-18"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        raise urllib.error.HTTPError(req.full_url, code, "redirect refused", headers, fp)


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def loopback(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_http(url: str, expect: dict[str, str]) -> tuple[bool, str]:
    with _OPENER.open(urllib.request.Request(url), timeout=TIMEOUT) as r:
        body = r.read()
        if r.status != 200:
            return False, f"{url} answered {r.status}"
    if expect:
        data = json.loads(body.decode("utf-8"))
        for key, want in expect.items():
            if str(data.get(key)) != want:
                return False, f"{url}: {key}={data.get(key)!r}, want {want!r}"
    return True, f"{url} ok"


def check_mcp(url: str) -> tuple[bool, str]:
    """Open an MCP session, check the server names itself, then close the session so checks don't pile up."""
    body = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": MCP_PROTOCOL, "capabilities": {},
                       "clientInfo": {"name": "autodocs-healthcheck", "version": "1"}}}
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST", headers={
        "Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
    with _OPENER.open(req, timeout=TIMEOUT) as r:
        status, session, text = r.status, r.headers.get("mcp-session-id"), r.read().decode("utf-8", "replace")
    if status != 200:
        return False, f"{url} answered {status}"
    # the answer is JSON, or one server-sent event whose data line is JSON
    payload = next((line[5:].strip() for line in text.splitlines() if line.startswith("data:")), text)
    name = json.loads(payload).get("result", {}).get("serverInfo", {}).get("name")
    if session:
        try:
            _OPENER.open(urllib.request.Request(url, method="DELETE", headers={"mcp-session-id": session}),
                         timeout=TIMEOUT).close()
        except (urllib.error.URLError, OSError):
            pass  # the server is up either way; an unclosed session expires on its own
    if not name:
        return False, f"{url} answered, but not as an MCP server"
    return True, f"{url} ok ({name})"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="healthcheck.py")
    p.add_argument("kind", choices=["http", "mcp"])
    p.add_argument("url")
    p.add_argument("--expect-json", action="append", default=[], metavar="KEY=VALUE")
    a = p.parse_args(argv)
    if not loopback(a.url):
        print(f"refusing {a.url}: healthchecks are loopback only")
        return 1
    expect = dict(e.split("=", 1) for e in a.expect_json)
    try:
        ok, why = check_mcp(a.url) if a.kind == "mcp" else check_http(a.url, expect)
    except (urllib.error.URLError, OSError, ValueError, AttributeError) as e:
        ok, why = False, f"{a.url}: {type(e).__name__}: {e}"
    print(why)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
