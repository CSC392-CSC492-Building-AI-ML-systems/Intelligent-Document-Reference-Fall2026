"""Annotate each event as soon as it is closed, from past context only.

    ann = StreamingAnnotator(model, header)
    for ev in live_events:            # command / file_edit / resize, in time order
        for out in ann.feed(ev):      # annotation events (AnnotationStandard v1.0), emitted immediately
            ...
    ann.tree.to_dict()                # current goal/subgoal tree, built from each label's depth

The prompt is built from ``self.history`` (events already seen) only, so the
model cannot see the future: the same input format as training records
(trainrec.compact), which keeps training and serving consistent. The reply is
Group 2's AnnotationStandard v1.0 body (understanding/tagging/schema/
annotation_v1.schema.json); ``parse_labels`` and the training answers both go
through ``trainrec.response_labels``, so they always have the same fields.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

from contracts import evidence_id
from contracts.events import ANNOTATION_STANDARD, MISTAKES
from artifacts.trainrec.core import ANN_FIELDS, CONTEXT_EVENTS, compact, response_labels

# A command that is nothing but scrubbed values: "<PASSWORD_1>" (the scrubber's placeholder shape).
HIDDEN_ONLY = re.compile(r"\s*(?:<[A-Z]+(?:_[A-Z]+)*_\d+>\s*)+")

INSTRUCTIONS = (
    "You annotate one terminal event for a learner (AnnotationStandard v1.0). Using only the events shown, "
    "reply with one JSON object with exactly these keys: "
    '{"goal": str (imperative phrase, max 200 chars), "tool": str (lowercase program name, "none" if no command), '
    '"subtools": [str], "result": "success"|"failure"|"partial"|"unknown", '
    '"mistake": ' + "|".join(f'"{m}"' for m in MISTAKES) + ', "mistake_note": str, '
    '"secrets": ["password_prompt"|"credential_in_output"], "summary": str, '
    '"depth": int (-1 starts a subtask, 0 continues the current goal, N finishes N levels)}.'
)


def build_prompt(history: Sequence[dict], labels: dict[str, dict], target: dict, n_context: int = CONTEXT_EVENTS) -> str:
    lines = [INSTRUCTIONS, "", "Earlier events:"]
    for e in list(history)[-n_context:]:
        c = compact(e)
        if e["id"] in labels:
            c["label"] = labels[e["id"]]
        lines.append(json.dumps(c, ensure_ascii=False))
    lines += ["", "Event to annotate:", json.dumps(compact(target), ensure_ascii=False)]
    return "\n".join(lines)


def parse_labels(reply: Any, fallback_goal: str = "Run a command") -> dict[str, Any]:
    """Total: never raises. Extracts the first JSON object; every field is
    type-checked, and bad or missing values become safe defaults."""
    obj: Any = {}
    if isinstance(reply, str):
        start, end = reply.find("{"), reply.rfind("}")
        if start != -1 and end > start:
            try:
                obj = json.loads(reply[start : end + 1])
            except (json.JSONDecodeError, RecursionError, ValueError):
                obj = {}
    return response_labels(obj if isinstance(obj, dict) else {}, fallback_goal)


@dataclass
class Node:
    id: str  # goal node id (g1, g2, ...)
    goal: str | None
    opened_by: str  # annotation id
    annotations: list[str] = field(default_factory=list)
    children: list["Node"] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"id": self.id, "goal": self.goal, "opened_by": self.opened_by, "annotations": list(self.annotations),
                "children": [c.to_dict() for c in self.children]}


class GoalTree:
    """The live goal/subgoal tree, from AnnotationStandard ``depth`` transitions.

    Same rule as ``contracts.annotation_v1.goal_tree`` (which builds it from a
    finished session): -1 opens a subgoal (this event is its first step), 0
    continues the current goal, N >= 1 means this event finishes N levels.
    Closing the top-level goal ends the task; the next event starts a new one."""

    def __init__(self) -> None:
        self.roots: list[Node] = []
        self.nodes: dict[str, Node] = {}
        self.node_of: dict[str, str] = {}
        self._stack: list[Node] = []

    def add(self, ann_id: str, goal: str | None, depth: int) -> str:
        if not self._stack or depth == -1:
            node = Node(f"g{len(self.nodes) + 1}", goal, ann_id)
            self.nodes[node.id] = node
            (self._stack[-1].children if self._stack else self.roots).append(node)
            self._stack.append(node)
        node = self._stack[-1]
        node.annotations.append(ann_id)
        self.node_of[ann_id] = node.id
        del self._stack[max(len(self._stack) - max(depth, 0), 0):]  # at most what is open (depth can be huge)
        return node.id

    @property
    def current(self) -> Node | None:
        return self._stack[-1] if self._stack else None

    def to_dict(self) -> list[dict]:
        return [r.to_dict() for r in self.roots]


class StreamingAnnotator:
    def __init__(self, model, header: dict, n_context: int = CONTEXT_EVENTS, model_name: str = "streaming") -> None:
        if "version" not in (header.get("redaction") or {}):
            raise ValueError("refusing to annotate an unscrubbed session")
        self.model = model
        self.sid = header["id"]
        self.n_context = n_context
        self.model_name = model_name
        self.history: list[dict] = []
        self.labels: dict[str, dict] = {}
        self.tree = GoalTree()
        self._n = 0
        self.failures = 0
        self.refused = 0  # prompts the guard refused to send
        self.unannotated: list[str] = []  # events skipped because the model was unavailable, in order
        self._held: dict | None = None

    def feed(self, ev: dict) -> list[dict]:
        """Take the next closed event; return annotation events ready now.

        A command is held until the next event: if that is a file_edit made by
        the command (same moment, from the same precmd), the edit is annotated
        instead, since it says more than ``vim app.py``. Call ``flush()`` at
        the end of each precmd (or at the end of a session)."""
        if ev.get("type") not in ("command", "file_edit"):
            return []
        out: list[dict] = []
        if self._held is not None:
            if ev["type"] == "file_edit" and ev.get("command_id") == self._held["id"]:
                self.history.append(self._held)  # context, not annotated
                self._held = None
                return self._annotate(ev)
            out += self.flush()
        if ev["type"] == "command":
            self._held = ev
            return out
        return out + self._annotate(ev)

    def flush(self) -> list[dict]:
        held, self._held = self._held, None
        return self._annotate(held) if held is not None else []

    def _annotate(self, ev: dict) -> list[dict]:
        if ev.get("type") == "command" and HIDDEN_ONLY.fullmatch(ev.get("command") or ""):
            # the whole line was a scrubbed value (a password typed at the shell, KAN-157): there is
            # nothing to tag, and a tag would make the placeholder a goal ("Use <PASSWORD_1>")
            self.history.append(ev)
            return []
        prompt = build_prompt(self.history, self.labels, ev, self.n_context)
        try:
            reply = self.model.complete("annotate", [evidence_id(self.sid, ev["id"])], prompt)
        except KeyError:  # no reply (replay miss): skip, keep streaming
            self.failures += 1
            self.history.append(ev)
            return []
        except RuntimeError as e:  # e.g. understanding.modelio.UnscrubbedPrompt: never send it, never stop the stream
            if type(e).__name__ == "ModelUnavailable":  # model or router down (KAN-139): keep streaming, note the gap
                self.failures += 1
                self.unannotated.append(ev["id"])
                self.history.append(ev)
                return []
            if type(e).__name__ != "UnscrubbedPrompt":
                raise
            self.refused += 1
            self.history.append(ev)
            return []
        labels = parse_labels(reply, _fallback_goal(ev))
        self._n += 1
        ann_id = f"sa{self._n}"
        self.tree.add(ann_id, labels["goal"], labels["depth"])
        self.labels[ev["id"]] = labels
        self.history.append(ev)
        body = {k: labels[k] for k in ANN_FIELDS if labels[k] not in ("", [])}
        return [{"type": "annotation", "id": ann_id, "target": ev["id"], **body,
                 "schema_version": ANNOTATION_STANDARD, "model": self.model_name}]


def _fallback_goal(ev: dict) -> str:
    if ev.get("type") == "file_edit":
        return f"Edit {str(ev.get('path', 'a file')).replace(chr(92), '/').rsplit('/', 1)[-1]}"
    return "Run a command"


def annotate_session(model, header: dict, events: Iterable[dict], **kw) -> tuple[list[dict], StreamingAnnotator]:
    """Batch helper: stream a finished session through the annotator."""
    from artifacts.trainrec.core import time_order

    sa = StreamingAnnotator(model, header, **kw)
    out = []
    for ev in time_order(events):
        out += sa.feed(ev)
    out += sa.flush()
    return out, sa
