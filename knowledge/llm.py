"""Model calls for Group 6. They go through the router (runtime/, Group 3), never straight to a model.

    pip install -e ../runtime              # once, from knowledge/
    ROUTER_URL=http://localhost:8000       # where the router listens (this is the default)

local_only is the default: documents and command output stay on this machine
unless someone decides otherwise for a task. Search and the session tools need no
model, and everything that uses one still answers without it.
"""
from typing import Callable

Complete = Callable[[str], str]


def router_complete(task: str, local_only: bool = True, temperature: float = 0.2) -> Complete:
    """A prompt -> text function that calls the router. task is qa, generate_artifact and so on: cloud approval is per task."""

    def complete(prompt: str) -> str:
        try:
            from model_router.client import RouterClient
        except ImportError as exc:
            raise RuntimeError(f"the router client isn't installed; run pip install -e ../runtime ({exc})") from exc

        reply = RouterClient().chat([{"role": "user", "content": prompt}], task=task, local_only=local_only,
                                    temperature=temperature)
        return reply.text

    return complete
