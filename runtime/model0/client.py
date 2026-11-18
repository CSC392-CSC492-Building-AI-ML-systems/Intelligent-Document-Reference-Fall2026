"""Call the Model 0 service from capture or streaming code.

    from model0.client import Model0Client
    decision = Model0Client().boundary(chunks)        # chunks: the last <= 15 Parser 0 chunks
    if decision["new_event"]: ...

The service URL is MODEL0_URL (default http://127.0.0.1:8081).
"""

from __future__ import annotations

import os
from typing import Any, Iterable

import httpx

from model0.prompt import Chunk

DEFAULT_URL = "http://127.0.0.1:8081"


class Model0Client:
    def __init__(self, url: str | None = None, timeout_s: float = 180.0,
                 transport: httpx.BaseTransport | None = None) -> None:
        base = (url or os.environ.get("MODEL0_URL", DEFAULT_URL)).rstrip("/")
        self._http = httpx.Client(base_url=base, timeout=timeout_s, transport=transport)

    def health(self) -> dict[str, Any]:
        return self._http.get("/health").json()

    def boundary(self, window: Iterable[Chunk], recording_id: str | None = None) -> dict[str, Any]:
        body = {"window": [{"kind": c.kind, "timestamp": c.timestamp, "text": c.text, "xml": c.xml} for c in window]}
        if recording_id is not None:
            body["recording_id"] = recording_id
        r = self._http.post("/boundary", json=body)
        r.raise_for_status()
        return r.json()

    def close(self) -> None:
        self._http.close()
