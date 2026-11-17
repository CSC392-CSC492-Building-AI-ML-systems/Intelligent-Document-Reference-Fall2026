"""Production model calls go through the model router (runtime/model_router, KAN-9).

    from understanding.modelio import Guarded
    from understanding.modelio.router import RouterModel, model1

    model = Guarded(RouterModel())          # RouterClient(), ROUTER_URL, default http://localhost:8000
    StreamingAnnotator(model, header)

    StreamingAnnotator(Guarded(model1()), header, model_name=MODEL1_NAME)   # live annotation with Model 1 (KAN-127)

``RouterModel`` speaks this pipeline's ``complete(task, evidence_ids, prompt)``
and sends each call to the router with the router's own task name, so the
router's cloud policy (CLOUD_TASKS) applies to it. Nothing here talks to a
model directly.

``model1()`` is the ``RouterModel`` that live annotation uses for Model 1: task
``tag_event``, local only (prompts hold real command output; KAN-55 keeps
``tag_event`` out of CLOUD_TASKS), and the decoding KAN-38 scored Model 1 with:
temperature 0, seed 42, at most 700 new tokens, and the reply constrained to the
AnnotationStandard v1.0 fields the streaming annotator reads
(``annotation_reply_schema``). The prompt is the streaming annotator's own
(``understanding.streaming.annotator.build_prompt``, the training-record
format), not KAN-38's Parser 1 XML prompt, so KAN-40's scores don't carry over
as they are; KAN-44 measures streaming against batch.
"""

from __future__ import annotations

import copy
import json
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

# this pipeline's task -> the router's task name (runtime/model_router: tag_event, summarize, qa, generate_artifact)
ROUTER_TASKS = {
    "annotate": "tag_event",
    "summarize": "summarize",
    "answer": "qa",
    "interview": "qa",
    "postmortem_wording": "generate_artifact",
}

MODEL1_NAME = "model1"  # the ``model`` field of the annotations it writes
MODEL1_MAX_TOKENS = 700
MODEL1_SEED = 42
_RUNTIME = Path(__file__).resolve().parents[2] / "runtime"
_SCHEMA = Path(__file__).resolve().parents[1] / "tagging" / "schema" / "annotation_v1.schema.json"
# what the streaming annotator reads from a reply (artifacts.trainrec.core.ANN_FIELDS)
_REPLY_FIELDS = ("goal", "tool", "subtools", "result", "mistake", "mistake_note", "secrets", "summary", "depth")
_REPLY_REQUIRED = ("goal", "tool", "result", "mistake", "summary", "depth")
# keys constrained decoders reject (runtime/model_router/integrations/model1.py); parse_labels still checks the reply
_DECODER_UNSUPPORTED = ("uniqueItems", "description")


def _strip(schema: Any) -> Any:
    if isinstance(schema, dict):
        return {k: _strip(v) for k, v in schema.items() if k not in _DECODER_UNSUPPORTED}
    if isinstance(schema, list):
        return [_strip(v) for v in schema]
    return schema


@lru_cache(maxsize=1)
def _frozen() -> dict:
    return json.loads(_SCHEMA.read_text(encoding="utf-8"))


def annotation_reply_schema() -> dict:
    """The reply the streaming annotator asks for, as a JSON schema for constrained decoding.

    Field definitions come from the frozen AnnotationStandard v1.0 schema
    (understanding/tagging/schema/annotation_v1.schema.json). Bookkeeping fields
    (schema_version, recording_id, idx) are left out: the annotator adds the
    session's own ids. summary and depth are required, as in KAN-38."""
    props = _frozen()["properties"]
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(_REPLY_REQUIRED),
        "properties": {k: _strip(copy.deepcopy(props[k])) for k in _REPLY_FIELDS},
    }


def model1_params() -> dict[str, Any]:
    """Chat-completion parameters for Model 1 tagging, as in KAN-38/KAN-55."""
    return {
        "temperature": 0.0,
        "max_tokens": MODEL1_MAX_TOKENS,
        "seed": MODEL1_SEED,
        "response_format": {"type": "json_schema",
                            "json_schema": {"name": "annotation", "schema": annotation_reply_schema()}},
    }


def _router_client() -> Any:
    try:
        from model_router.client import RouterClient
    except ImportError:
        # not installed with `pip install -e runtime`: use the copy in this repo
        if str(_RUNTIME) not in sys.path:
            sys.path.append(str(_RUNTIME))
        try:
            from model_router.client import RouterClient
        except ImportError as e:
            raise RuntimeError(f"the model router client can't be imported ({e}); "
                               "install runtime/requirements.txt or `pip install -e runtime`") from e
    return RouterClient()


class RouterModel:
    name = "model-router"

    def __init__(self, client: Any = None, local_only: bool = False,
                 params: dict[str, dict[str, Any]] | None = None) -> None:
        self.client = client if client is not None else _router_client()
        self.local_only = local_only
        self.params = params or {}  # this pipeline's task -> extra chat parameters (temperature, response_format, ...)

    def complete(self, task: str, evidence_ids: list[str], prompt: str) -> str:
        if task not in ROUTER_TASKS:
            raise KeyError(f"no router task for {task!r}")
        messages = [{"role": "user", "content": prompt}]
        extra = self.params.get(task, {})
        if hasattr(self.client, "chat"):
            reply = self.client.chat(messages, task=ROUTER_TASKS[task], local_only=self.local_only, **extra)
            return reply.text if hasattr(reply, "text") else str(reply)
        return self.client.complete(messages, task=ROUTER_TASKS[task], local_only=self.local_only, **extra)


def model1(client: Any = None) -> RouterModel:
    """Model 1 for live annotation: ``annotate`` as ``tag_event``, local only, with Model 1's decoding."""
    m = RouterModel(client=client, local_only=True, params={"annotate": model1_params()})
    m.name = MODEL1_NAME
    return m
