"""Model 1 prompt for AnnotationStandard tags (KAN-38).

The examples are synthetic. This module does not read the labeled set. A caller
who passes examples cannot use the test split, or the same session as the
event being tagged. Tune on dev only.
"""
from __future__ import annotations

import json

from tagging.model1_schema import SPLIT_PATH

SYNTHETIC_EXAMPLES: list[dict] = [
    {
        "schema_version": "1.0",
        "recording_id": "example",
        "idx": 0,
        "goal": "Install curl with apt",
        "tool": "apt",
        "subtools": ["sudo"],
        "result": "success",
        "mistake": "none",
        "secrets": ["password_prompt"],
        "summary": "Install curl with apt.",
        "depth": -1,
    },
    {
        "schema_version": "1.0",
        "recording_id": "example",
        "idx": 1,
        "goal": "Start the API server",
        "tool": "npm",
        "result": "failure",
        "mistake": "environment",
        "mistake_note": "npm start fails because PORT is unset",
        "summary": "Start the API server.",
        "depth": 0,
    },
    {
        "schema_version": "1.0",
        "recording_id": "example",
        "idx": 2,
        "goal": "Remove the old log file",
        "tool": "rm",
        "result": "failure",
        "mistake": "permission",
        "summary": "Remove the old log file.",
        "depth": 1,
    },
]

_RULES = """
You tag one terminal event with the AnnotationStandard fields. Output one JSON object and nothing else.

- goal: imperative phrase, at most 200 characters. The main thing this event is trying to do.
- tool: program that does that main work. Lowercase, no path, no version (python3 -> python). sudo is not the tool (sudo apt install -> apt; put sudo in subtools). A password prompt uses the program that asked (ssh, passwd). Ctrl-D, exit and logout are exit. Use none if no command runs.
- result: success if that goal was reached by the end of the event, even after mistakes; failure if it was not; partial if a side step worked and the main step did not; unknown if the outcome is not on screen.
- mistake: the first mistake that caused an error or wasted a step. One of none, typo, wrong_usage, permission, missing_dependency, version_mismatch, environment, other.
- summary: one action sentence, at most 50 words, shown in the app. Do not write user, typed, or enters.
- depth: -1 starts a subtask, 0 continues the current one, a positive integer finishes that many subtasks. After applying depth, the stack must stay at or below 0.
- secrets: password_prompt if the user typed at a password prompt; credential_in_output if a password, key or token was printed. Never copy the secret into any field.
- subtools: programs used only in support (cd, ls, man, sudo).
- mistake_note: one line on the mistake and the fix, when there was a mistake.

One tool, one result, and one mistake. Tag the main goal of the event.
""".strip()


def check_examples(examples: list[dict], recording_id: str) -> None:
    """Refuse shots that would leak the held-out test split or the target session."""
    test_ids = set(json.loads(SPLIT_PATH.read_text(encoding="utf-8"))["test"])
    for example in examples:
        source = str(example.get("recording_id", ""))
        if source in test_ids:
            raise ValueError(f"example recording {source} is in the test split")
        if source == recording_id:
            raise ValueError(f"example recording {source} is the session being tagged")


def _neighbors_xml(neighbors: list[dict]) -> str:
    if not neighbors:
        return "    <neighbor>(none)</neighbor>"
    lines = []
    for neighbor in neighbors[-8:]:
        summary = str(neighbor.get("summary", "")).replace("<", "").replace(">", "")
        lines.append(
            f'    <neighbor id="{neighbor["idx"]}" depth="{neighbor["depth"]}">{summary}</neighbor>'
        )
    return "\n".join(lines)


def _examples_xml(examples: list[dict]) -> str:
    blocks = []
    for example in examples:
        blocks.append(
            "  <example>\n"
            f"    <output>{json.dumps(example, ensure_ascii=False)}</output>\n"
            "  </example>"
        )
    return "\n".join(blocks)


def build_prompt(
    *,
    event_xml: str,
    idx: int,
    recording_id: str,
    curr_depth: int,
    neighbors: list[dict],
    examples: list[dict] | None = None,
) -> str:
    """Prompt for one event. Default examples are synthetic, not the 19 labels."""
    chosen = SYNTHETIC_EXAMPLES if examples is None else examples
    if examples is not None:
        check_examples(chosen, recording_id)
    return f"""<task>
Tag the target event. Copy schema_version "1.0", recording_id "{recording_id}" and idx {idx} into the JSON.
</task>

<rules>
{_RULES}
</rules>

<examples>
{_examples_xml(chosen)}
</examples>

<inputs>
  <recording_id>{recording_id}</recording_id>
  <idx>{idx}</idx>
  <curr_depth>{curr_depth}</curr_depth>
  <neighbors>
{_neighbors_xml(neighbors)}
  </neighbors>
  <target>
{event_xml}
  </target>
</inputs>"""
