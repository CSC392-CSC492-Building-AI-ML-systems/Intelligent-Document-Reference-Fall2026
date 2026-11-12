"""Generation schema for KAN-38.

The frozen file ``annotation_v1.schema.json`` is the contract Groups 3-6 read.
Model 1 is constrained to a copy of that contract with three differences:

- ``recording_id`` and ``schema_version`` are fixed strings. ``idx`` is a
  one-value enum: lm-format-enforcer crashes on an integer ``const``.
- ``summary`` and ``depth`` are required. The web app and the goal tree still
  read them. ``depth`` is an enum that keeps the task stack at or below 0.
- ``meta`` is absent. Label bookkeeping is not a model output.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from tagging.score import DEFAULT_SPLIT as SPLIT_PATH

ROOT = Path(__file__).resolve().parent
SCHEMA_PATH = ROOT / "schema" / "annotation_v1.schema.json"

_FROZEN: dict | None = None


def frozen_schema() -> dict:
    global _FROZEN
    if _FROZEN is None:
        _FROZEN = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return _FROZEN


def allowed_depths(curr_depth: int) -> list[int]:
    """Depths that keep the stack valid. curr_depth <= 0; more negative is deeper."""
    if curr_depth > 0:
        curr_depth = 0
    return [-1, *range(0, -curr_depth + 1)]


def advance_depth(curr_depth: int, depth: int) -> int:
    if depth == -1:
        return curr_depth - 1
    if depth > 0:
        return curr_depth + depth
    return curr_depth


def generation_schema(*, idx: int, recording_id: str, curr_depth: int) -> dict:
    """Schema passed to constrained decoding for one event."""
    src = frozen_schema()
    names = (
        "goal",
        "tool",
        "subtools",
        "result",
        "mistake",
        "mistake_note",
        "secrets",
        "summary",
    )
    properties: dict = {
        "schema_version": {"const": "1.0"},
        "recording_id": {"type": "string", "const": recording_id},
        "idx": {"type": "integer", "enum": [idx]},
    }
    for name in names:
        prop = copy.deepcopy(src["properties"][name])
        prop.pop("description", None)
        properties[name] = prop
    properties["depth"] = {"type": "integer", "enum": allowed_depths(curr_depth)}
    return {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "schema_version",
            "recording_id",
            "idx",
            "goal",
            "tool",
            "result",
            "mistake",
            "summary",
            "depth",
        ],
        "properties": properties,
    }
