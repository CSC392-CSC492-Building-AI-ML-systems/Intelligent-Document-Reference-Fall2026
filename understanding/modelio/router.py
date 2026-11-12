"""Production model calls go through the model router (runtime/model_router, KAN-9).

    from understanding.modelio import Guarded
    from understanding.modelio.router import RouterModel

    model = Guarded(RouterModel())          # RouterClient(), ROUTER_URL, default http://localhost:8000
    StreamingAnnotator(model, header)

``RouterModel`` speaks this pipeline's ``complete(task, evidence_ids, prompt)``
and sends each call to the router with the router's own task name, so the
router's cloud policy (CLOUD_TASKS) applies to it. Nothing here talks to a
model directly.
"""

from __future__ import annotations

from typing import Any

# this pipeline's task -> the router's task name (runtime/model_router: tag_event, summarize, qa, generate_artifact)
ROUTER_TASKS = {
    "annotate": "tag_event",
    "summarize": "summarize",
    "answer": "qa",
    "interview": "qa",
    "postmortem_wording": "generate_artifact",
}


class RouterModel:
    name = "model-router"

    def __init__(self, client: Any = None, local_only: bool = False) -> None:
        if client is None:
            from model_router.client import RouterClient  # runtime/ on PYTHONPATH

            client = RouterClient()
        self.client = client
        self.local_only = local_only

    def complete(self, task: str, evidence_ids: list[str], prompt: str) -> str:
        if task not in ROUTER_TASKS:
            raise KeyError(f"no router task for {task!r}")
        messages = [{"role": "user", "content": prompt}]
        if hasattr(self.client, "chat"):
            reply = self.client.chat(messages, task=ROUTER_TASKS[task], local_only=self.local_only)
            return reply.text if hasattr(reply, "text") else str(reply)
        return self.client.complete(messages, task=ROUTER_TASKS[task], local_only=self.local_only)
