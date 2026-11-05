"""Group 2's AnnotationStandard v1.0 <-> event schema v1 annotations, and the goal tree.

AnnotationStandard (understanding/tagging/schema/annotation_v1.schema.json,
KAN-37) is the label record Model 1 writes and Richelle's labelled set uses.
An ``annotation`` event in events-v1 carries the same body; the only
difference is how the labelled event is named:

* AnnotationStandard: ``recording_id`` + ``idx`` (0-based position of the
  event among the recording's Model 0 events, i.e. its ``command`` events in
  time order) and optionally ``event_id`` (an evidence id);
* events-v1: ``target`` (an event id inside the session file).

``to_standard`` and ``from_standard`` convert one record each way without
losing a field. ``goal_tree`` turns the ``depth`` transitions into the
goal/subgoal tree (KAN-6 / KAN-43).
"""

from __future__ import annotations

from typing import Any, Iterable, Sequence

from .events import ANNOTATION_STANDARD, annotation_errors, evidence_id, parse_evidence_id

# AnnotationStandard body fields, in schema order.
STANDARD_FIELDS = ("goal", "tool", "subtools", "result", "mistake", "mistake_note", "secrets", "summary", "depth", "meta")
REQUIRED = ("goal", "tool", "result", "mistake")


def command_order(events: Iterable[dict]) -> list[str]:
    """Ids of the session's command events in time order: AnnotationStandard's idx."""
    cmds = [e for e in events if e.get("type") == "command"]
    return [e["id"] for e in sorted(cmds, key=lambda e: (e.get("t", 0), e["id"]))]


def to_standard(session_id: str, annotation: dict, events: Sequence[dict]) -> dict:
    """An events-v1 annotation as an AnnotationStandard record."""
    order = command_order(events)
    if annotation["target"] not in order:
        raise ValueError(f"annotation {annotation.get('id')}: target {annotation['target']!r} is not a command event")
    rec: dict[str, Any] = {
        "schema_version": ANNOTATION_STANDARD,
        "recording_id": session_id,
        "event_id": evidence_id(session_id, annotation["target"]),
        "idx": order.index(annotation["target"]),
    }
    rec.update({k: annotation[k] for k in STANDARD_FIELDS if k in annotation})
    return rec


def from_standard(record: dict, events: Sequence[dict], *, ann_id: str, model: str | None = None) -> dict:
    """An AnnotationStandard record as an events-v1 annotation event of this session."""
    missing = [k for k in ("idx", *REQUIRED) if k not in record]
    if missing:
        raise ValueError(f"AnnotationStandard record is missing {missing}")
    order = command_order(events)
    target = None
    if record.get("event_id"):
        _, target = parse_evidence_id(record["event_id"])
    if target is None:
        if not 0 <= record["idx"] < len(order):
            raise ValueError(f"idx {record['idx']} out of range: session has {len(order)} commands")
        target = order[record["idx"]]
    elif target not in order or order.index(target) != record["idx"]:
        raise ValueError(f"event_id {record['event_id']!r} does not match idx {record['idx']}")
    ann: dict[str, Any] = {"type": "annotation", "id": ann_id, "target": target}
    ann.update({k: record[k] for k in STANDARD_FIELDS if k in record})
    ann["schema_version"] = record.get("schema_version", ANNOTATION_STANDARD)
    if model is not None:
        ann["model"] = model
    errs = annotation_errors(ann, f"annotation {ann_id}")
    if errs:
        raise ValueError("; ".join(errs))
    return ann


def goal_tree(annotations: Sequence[dict]) -> tuple[list[dict], dict[str, str]]:
    """Build the goal tree from annotations in event order.

    ``depth`` is the old Model 1 transition: -1 opens a subgoal under the
    current goal (this event is its first step), 0 or missing continues the
    current goal, N >= 1 means this event finishes N levels (it belongs to the
    current goal, which then closes, and so on N times). Closing the top-level
    goal ends the task; the next event starts a new top-level goal.

    Returns (nodes, node_of): nodes are ``{"id", "goal", "parent", "opened_by",
    "events"}`` with parent ``None`` for a top-level goal; node_of maps every
    annotation id to its node id.
    """
    nodes: list[dict] = []
    node_of: dict[str, str] = {}
    stack: list[dict] = []

    def open_node(ann: dict) -> dict:
        node = {"id": f"g{len(nodes) + 1}", "goal": ann.get("goal"), "parent": stack[-1]["id"] if stack else None,
                "opened_by": ann["id"], "events": []}
        nodes.append(node)
        stack.append(node)
        return node

    for ann in annotations:
        depth = ann.get("depth")
        depth = depth if isinstance(depth, int) and not isinstance(depth, bool) else 0
        node = open_node(ann) if (not stack or depth == -1) else stack[-1]
        node["events"].append(ann["id"])
        node_of[ann["id"]] = node["id"]
        for _ in range(max(depth, 0)):
            if stack:
                stack.pop()
    return nodes, node_of


def root_of(nodes: Sequence[dict], node_id: str) -> str:
    by_id = {n["id"]: n for n in nodes}
    n = by_id[node_id]
    while n["parent"] is not None:
        n = by_id[n["parent"]]
    return n["id"]
