"""Model calls for Group 6. They go through the router (runtime/, Group 3), never straight to a model.

    pip install -e ../runtime              # once, from knowledge/
    ROUTER_URL=http://localhost:8000       # where the router listens (this is the default)

local_only is the default: documents and command output stay on this machine
unless someone decides otherwise for a task. Search and the session tools need no
model, and everything that uses one still answers without it.
"""
import re
import secrets
from typing import Callable

Complete = Callable[[str], str]


def router_complete(task: str, local_only: bool = True, temperature: float = 0.2, *, require_cloud: bool = False) -> Complete:
    """A prompt -> text function that calls the router. task is qa, generate_artifact and so on: cloud approval is per task."""

    def complete(prompt: str) -> str:
        try:
            from model_router.client import RouterClient
        except ImportError as exc:
            raise RuntimeError(f"the router client isn't installed; run pip install -e ../runtime ({exc})") from exc

        params = {"require_cloud": True} if require_cloud else {}
        reply = RouterClient().chat([{"role": "user", "content": prompt}], task=task, local_only=local_only,
                                    temperature=temperature, **params)
        return reply.text

    return complete


def data_block(tag: str, text: str) -> tuple[str, str]:
    """Recorded text for a prompt, as (name, block): the block is the text between <name> and </name>.

    The prompt tells the model that what is inside is data, so the text must not be able to end the block
    early. The name is the tag plus a random suffix chosen per call (``sources-3f9a1c07``) that recorded
    text can't guess, so no spelling of a closing tag in it (``</sources x>``, fullwidth or zero-width
    look-alikes) is the real one. As a second layer, anything in the text that starts like a tag of that
    name (``<sources``, ``</ SOURCES``) has its ``<`` turned into ``[``. The prompt must name the block by
    the returned name."""
    name = f"{tag}-{secrets.token_hex(4)}"
    inner = re.sub(rf"<(\s*/?\s*{re.escape(tag)})", r"[\1", text, flags=re.IGNORECASE)
    return name, f"<{name}>\n{inner}\n</{name}>"
