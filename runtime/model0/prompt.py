"""The Model 0 prompt, rebuilt exactly as the training data was written.

Model 0 (``Jaiccc/model_0_streaming_timestamp``, a LoRA adapter on Phi-4) was fine-tuned on
``Jaiccc/model0_boundary_predict_streaming``. Every training row is ``instruction`` + ``input`` ->
``output``, where ``input`` is a 15-chunk window of Parser 0 XML (14 context chunks and the target
chunk) and ``output`` is ``"<timestamp>, new event"`` or ``"<timestamp>, old event"``.

The model only works on prompts laid out the way it was trained, so this module reproduces that
layout byte for byte (``tests/test_model0_prompt.py`` checks it, and ``python -m model0.dataset``
rebuilds every row of the published training file):

* chunks render as ``<user_input timestamp="T">text</user_input>`` or ``<system_output ...>``,
  with ``<tag timestamp="T"/>`` for an empty chunk, joined by single newlines;
* phase 1 (dataset card): a ``system_output`` chunk longer than 15 lines keeps its first 5 and
  last 5 lines around ``... [TRUNCATED N LINES] ...``. ``user_input`` is never cut. The target
  chunk is cut the same way;
* phase 2 (dataset card): when the context's ``system_output`` chunks add up to more than 25 lines,
  the text of the ``system_output`` chunks in the middle of the window (all but the 5 oldest and the
  5 newest) is replaced by ``... [TRUNCATED TO SAVE SPACE] ...``. The card says "25 total lines";
  counting only ``system_output`` lines is the reading that matches all 472 training rows that were
  not compressed (the largest has exactly 25);
* the chat wrapper is the model card's ChatML string, ``<|im_start|>user<|im_sep|>...``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from xml.sax.saxutils import escape

WINDOW = 15  # chunks per decision: 14 of context and the target (dataset card)
CONTEXT = WINDOW - 1
KINDS = ("user_input", "system_output")

MAX_CHUNK_LINES = 15  # phase 1: a system_output longer than this is cut
KEEP_LINES = 5  # ... to its first and last 5 lines
MAX_CONTEXT_LINES = 25  # phase 2: more system_output lines than this in the context compresses it
KEEP_CHUNKS = 5  # ... keeping the 5 oldest and 5 newest chunks whole
STRIPPED = "... [TRUNCATED TO SAVE SPACE] ..."

CONTEXT_HEADER = "### CONTEXT (Previous Events):\n"
TARGET_HEADER = "\n\n### TARGET LINE (Extract and Classify THIS Timestamp):\n"

# The dataset's instruction, unchanged (one value across all 1374 rows).
INSTRUCTION = (
    'Your task is to analyze terminal XML logs and determine whether the timestamp in the TARGET LINE belongs to a "new event" or an "old event".\n'
    '\n'
    '### DEFINITION OF A NEW EVENT:\n'
    '1. **Explicit Prompts:** The very first `<user_input>` that immediately follows a shell prompt (e.g., `demo@faiserver:~$`).\n'
    "2. **Phase Transitions:** In automated logs, moving from one major build stage to another (e.g., from 'fai-mirror finished' to 'Copying the nfsroot').\n"
    '3. **Internal Logic:** Shifts from downloading to processing.\n'
    '\n'
    '### WHAT IS *NOT* A NEW EVENT (OLD EVENT):\n'
    '- **User Input / Keystrokes:** A user typing a command, including pressing the Enter key (a newline `\\n`), is just the completion of the input phase.\n'
    '- **Incomplete Tasks:** Continuous system output without a clear phase shift.\n'
    '\n'
    'CRITICAL INSTRUCTION: You must classify ONLY the timestamp found in the "### TARGET LINE" section. Do NOT extract timestamps from the "### CONTEXT" section. Output only the timestamp and the classification. Do NOT use brackets, periods, explanations, or markdown formatting.\n'
    '\n'
    'Output Format Example 1: 39.229814, old event\n'
    'Output Format Example 2: 111.602501, new event'
)

_TIMESTAMP = re.compile(r"\d+(?:\.\d+)?")
_REPLY = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*,\s*(new|old) event\b", re.I)


@dataclass(frozen=True)
class Chunk:
    """One Parser 0 chunk: what the user typed, or what the terminal printed, at ``timestamp``.

    ``timestamp`` is kept as the caller's string (seconds since the recording started, e.g.
    ``"12.40"``): the model is asked to repeat it, so it must not be reformatted. ``text`` is plain
    text; XML special characters are escaped when the chunk is rendered. ``xml=True`` means ``text``
    is already escaped (it came out of Parser 0's XML) and is used as it is.
    """

    kind: str
    timestamp: str
    text: str = ""
    xml: bool = False

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"kind must be one of {KINDS}, got {self.kind!r}")
        if not _TIMESTAMP.fullmatch(self.timestamp):
            raise ValueError(f"timestamp must be seconds like '12.40', got {self.timestamp!r}")

    @property
    def body(self) -> str:
        return self.text if self.xml else escape(self.text)


def cut_lines(text: str) -> str:
    """Phase 1: a long output keeps its first and last 5 lines."""
    lines = text.split("\n")
    if len(lines) <= MAX_CHUNK_LINES:
        return text
    dropped = len(lines) - 2 * KEEP_LINES
    return "\n".join(lines[:KEEP_LINES]) + f"\n\n... [TRUNCATED {dropped} LINES] ...\n\n" + "\n".join(lines[-KEEP_LINES:])


def _phase1(chunk: Chunk) -> str:
    return cut_lines(chunk.body) if chunk.kind == "system_output" else chunk.body


def render(kind: str, timestamp: str, body: str) -> str:
    if body == "":
        return f'<{kind} timestamp="{timestamp}"/>'
    return f'<{kind} timestamp="{timestamp}">{body}</{kind}>'


def build_input(window: list[Chunk]) -> str:
    """The training row's ``input`` for a window whose last chunk is the one to classify.

    A window shorter than 15 (the start of a recording) is used as it is: the training data always had
    14 context chunks, so decisions on the first 14 chunks of a recording are outside what it saw.
    Only the last 15 chunks are used when more are given."""
    if not window:
        raise ValueError("the window needs at least the target chunk")
    window = window[-WINDOW:]
    context, target = window[:-1], window[-1]
    bodies = [_phase1(c) for c in context]
    system_lines = sum(len(b.split("\n")) for c, b in zip(context, bodies) if c.kind == "system_output")
    if system_lines > MAX_CONTEXT_LINES:
        for i, c in enumerate(context):
            if KEEP_CHUNKS <= i < len(context) - KEEP_CHUNKS and c.kind == "system_output":
                bodies[i] = STRIPPED
    lines = "\n".join(render(c.kind, c.timestamp, b) for c, b in zip(context, bodies))
    return CONTEXT_HEADER + lines + TARGET_HEADER + render(target.kind, target.timestamp, _phase1(target))


def build_prompt(window: list[Chunk]) -> str:
    """The full text sent to the model, in the model card's ChatML layout."""
    return f"<|im_start|>user<|im_sep|>{INSTRUCTION}\n\n{build_input(window)}<|im_end|><|im_start|>assistant<|im_sep|>"


def reply_grammar(timestamp: str) -> str:
    """GBNF that only allows the trained answer for this target: ``<timestamp>, new|old event``."""
    return f'root ::= "{timestamp}, " ("new" | "old") " event"'


def parse_reply(text: str) -> tuple[str, bool]:
    """``"12.40, old event"`` -> ``("12.40", False)``. Raises ValueError on anything else."""
    m = _REPLY.match(text or "")
    if not m:
        raise ValueError(f"not a Model 0 answer: {text[:80]!r}")
    return m.group(1), m.group(2).lower() == "new"
