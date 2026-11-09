"""The model router's cloud policy, read and changed through its own API (KAN-115).

The router (runtime/model_router, KAN-9) is the only authority on what may
leave the machine: ``GET /routing`` reports its policy and ``PUT /routing``
changes it, and every model call goes through the router. The dashboard
never stores a cloud setting of its own; it shows what the router says and
reads the router's answer back after every change.

The router address is ``$ROUTER_URL`` (default http://127.0.0.1:8000). Only a
loopback address is accepted: the dashboard never sends anything off the machine.
"""

from __future__ import annotations

import ipaddress
import json
import os
import urllib.error
import urllib.request
from urllib.parse import urlparse

DEFAULT_URL = "http://127.0.0.1:8000"
TIMEOUT = 2.0


class RouterUnavailable(RuntimeError):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect could send the request off the machine: refuse it instead of following."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        raise urllib.error.HTTPError(req.full_url, code, "router redirected (refused: loopback only)", headers, fp)


# no redirects, and no proxy from the environment (HTTP_PROXY would also take the call off the machine)
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def router_url() -> str:
    url = (os.environ.get("ROUTER_URL") or DEFAULT_URL).rstrip("/")
    u = urlparse(url)
    host = (u.hostname or "").lower()
    loopback = host == "localhost"
    try:
        loopback = loopback or ipaddress.ip_address(host).is_loopback
    except ValueError:
        pass
    if u.scheme != "http" or not loopback:
        raise RouterUnavailable(f"ROUTER_URL must be an http://localhost or 127.0.0.1 address, got {url!r}")
    return url


def _call(method: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(router_url() + "/routing", data=data, method=method,
                                 headers={"Content-Type": "application/json"} if data else {})
    try:
        with _OPENER.open(req, timeout=TIMEOUT) as r:  # noqa: S310 (loopback only, checked above, no redirects)
            out = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = (e.read() if e.fp else b"").decode("utf-8", "replace")[:300] or str(e.msg)
        raise RouterUnavailable(f"router refused the change ({e.code}): {detail}") from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise RouterUnavailable(f"model router not reachable at {router_url()} ({type(e).__name__})") from None
    if not isinstance(out, dict):
        raise RouterUnavailable("router answered with something other than a policy")
    return out


def get_policy() -> dict:
    """The router's current policy: routing_enabled, cloud_allowed, cloud_tasks, cloud_configured, models."""
    return _call("GET")


def set_policy(cloud_allowed: bool, cloud_tasks: str) -> dict:
    """Change the cloud policy and return what the router now reports (the read-back)."""
    tasks = ",".join(t.strip() for t in cloud_tasks.split(",") if t.strip()) or "*"
    after = _call("PUT", {"cloud_allowed": bool(cloud_allowed), "cloud_tasks": tasks})
    if after.get("cloud_allowed") != bool(cloud_allowed) or after.get("cloud_tasks") != tasks:
        raise RouterUnavailable("router did not apply the change")
    return after
