"""The one way pipeline stages should call a model.

    from model_router.client import RouterClient

    llm = RouterClient()  # ROUTER_URL, default http://localhost:8000
    reply = llm.chat([{"role": "user", "content": "Tag: docker ps -a"}], task="tag_event")
    print(reply.text, reply.target, reply.rule)
"""

import os
from dataclasses import dataclass
from typing import Any

import httpx


@dataclass(frozen=True)
class RouterReply:
    text: str
    target: str  # "local" or "cloud"
    rule: str  # the policy rule that decided
    model: str
    fallback: bool
    raw: dict[str, Any]


class RouterClient:
    def __init__(self, base_url: str | None = None, timeout_s: float = 330.0, transport: httpx.BaseTransport | None = None):
        url = base_url or os.environ.get("ROUTER_URL", "http://localhost:8000")
        self._client = httpx.Client(base_url=url.rstrip("/"), timeout=timeout_s, transport=transport)

    def chat(
        self, messages: list[dict[str, Any]], *, task: str | None = None, local_only: bool = False, **params: Any
    ) -> RouterReply:
        """Send a chat request through the router. `task` scopes cloud approval; declare it."""
        response = self._client.post(
            "/v1/chat/completions", json={**params, "messages": messages, "task": task, "local_only": local_only}
        )
        response.raise_for_status()
        body = response.json()
        return RouterReply(
            text=body["choices"][0]["message"]["content"],
            target=response.headers.get("x-route-target", ""),
            rule=response.headers.get("x-route-rule", ""),
            model=response.headers.get("x-route-model", ""),
            fallback=response.headers.get("x-route-fallback") == "true",
            raw=body,
        )

    def close(self) -> None:
        self._client.close()
