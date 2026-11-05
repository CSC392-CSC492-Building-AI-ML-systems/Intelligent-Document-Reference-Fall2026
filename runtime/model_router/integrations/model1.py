"""Model 1 tagging through the router (KAN-55), for Group 2's understanding/tagging/model1.py.

That runner tags a recording with ``annotate_recording(recording_id, xmls, complete)``, where
``complete(prompt, schema)`` returns the model's text. Today ``complete`` loads vLLM in-process.
To go through the router instead, install the router into understanding/'s venv and pass
``router_complete``:

    pip install -e ../runtime                                  # from understanding/
    from model_router.integrations.model1 import router_complete
    run = annotate_recording(recording_id, xmls, router_complete)

It asks the router for what ``complete_with_vllm`` asks vLLM for: temperature 0, at most 700 new
tokens, seed 42, and output constrained to the annotation JSON schema. The schema is sent as an
OpenAI ``response_format``. vLLM's and llama.cpp's OpenAI-compatible servers enforce it. A cloud
provider may only treat it as a hint, and ``parse_model_output`` still validates every record.

Tagging is declared as task ``tag_event``. The prompt carries event XML from real recordings, so
leave ``tag_event`` out of CLOUD_TASKS unless the cloud is approved for that data.
"""

from functools import lru_cache
from typing import Any

from model_router.client import RouterClient

TASK = "tag_event"
TAG_MAX_TOKENS = 700
SEED = 42
# Keys the constrained decoder rejects; model1.parse_model_output still checks them afterwards.
DECODER_UNSUPPORTED_KEYS = ("uniqueItems",)


def decoder_schema(schema: Any) -> Any:
    """Copy of ``schema`` without keys the decoder rejects."""
    if isinstance(schema, dict):
        return {k: decoder_schema(v) for k, v in schema.items() if k not in DECODER_UNSUPPORTED_KEYS}
    if isinstance(schema, list):
        return [decoder_schema(v) for v in schema]
    return schema


def tagging_params(schema: dict) -> dict[str, Any]:
    """Chat-completion parameters equivalent to model1.constrained_sampling_params."""
    return {
        "temperature": 0.0,
        "max_tokens": TAG_MAX_TOKENS,
        "seed": SEED,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "annotation", "schema": decoder_schema(schema)},
        },
    }


@lru_cache(maxsize=1)
def _default_client() -> RouterClient:
    return RouterClient()


def router_complete(prompt: str, schema: dict, client: RouterClient | None = None) -> str:
    """Drop-in for model1's ``complete(prompt, schema)``: the model's text, through the router."""
    reply = (client or _default_client()).chat(
        [{"role": "user", "content": prompt}], task=TASK, **tagging_params(schema)
    )
    return (reply.text or "").strip()
