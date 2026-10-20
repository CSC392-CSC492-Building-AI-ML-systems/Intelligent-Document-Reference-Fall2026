"""Model 1 (event annotation) prompt construction and output parsing.

Ported from host_pipeline.ipynb. Model 1 is called once per segmented
<event>; each prompt carries the running depth computed from earlier
answers, so events must be processed in order.
"""
import json
import re
import xml.etree.ElementTree as ET
from typing import List, Optional, Tuple

MODEL_ID = "Qwen/Qwen2.5-7B-Instruct"
MAX_MODEL_LEN = 8192
MAX_NEW_TOKENS = 2000
SUMMARY_WORD_LIMIT = 50
MAX_EVENT_CHARS = 3000

FEWSHOTS_BLOCK = """
EXAMPLES (for reference only)

EXAMPLE A — Starting a backup subtask (depth=-1)
neighbor_tail:
  - id=0 depth=0  summary="List project directory contents"
  - id=1 depth=0  summary="Inspect size of source and data folders"
currDepth: 0
input xml:
<event>
  <user_input>t</user_input><system_output>t</system_output>
  <user_input>a</user_input><system_output>a</system_output>
  <user_input>r</user_input><system_output>r</system_output>
  <user_input> </user_input><system_output> </system_output>
  <user_input>-</user_input><system_output>-</system_output>
  <user_input>c</user_input><system_output>c</system_output>
  <user_input>z</user_input><system_output>z</system_output>
  <user_input>f</user_input><system_output>f</system_output>
  <user_input> </user_input><system_output> </system_output>
  <user_input>b</user_input><system_output>b</system_output>
  <user_input>a</user_input><system_output>a</system_output>
  <user_input>c</user_input><system_output>c</system_output>
  <user_input>k</user_input><system_output>k</system_output>
  <user_input>u</user_input><system_output>u</system_output>
  <user_input>p</user_input><system_output>p</system_output>
  <user_input>.</user_input><system_output>.</system_output>
  <user_input>t</user_input><system_output>t</system_output>
  <user_input>a</user_input><system_output>a</system_output>
  <user_input>r</user_input><system_output>r</system_output>
  <user_input> </user_input><system_output> </system_output>
  <user_input>s</user_input><system_output>s</system_output>
  <user_input>r</user_input><system_output>r</system_output>
  <user_input>c</user_input><system_output>c</system_output>
  <system_output>Creating backup.tar...</system_output>
</event>
output:
{"annotation": "Create compressed backup archive of source data", "depth": -1}

═══════════════════════════════════════════════════════════════════════════════

EXAMPLE B — Continuing backup subtask (depth=0)
neighbor_tail:
  - id=2 depth=-1 summary="Create compressed backup archive of source data"
currDepth: -1
input xml:
<event>
  <user_input>l</user_input><system_output>l</system_output>
  <user_input>s</user_input><system_output>s</system_output>
  <user_input> </user_input><system_output> </system_output>
  <user_input>-</user_input><system_output>-</system_output>
  <user_input>l</user_input><system_output>l</system_output>
  <user_input>h</user_input><system_output>h</system_output>
  <user_input> </user_input><system_output> </system_output>
  <user_input>b</user_input><system_output>b</system_output>
  <user_input>a</user_input><system_output>a</system_output>
  <user_input>c</user_input><system_output>c</system_output>
  <user_input>k</user_input><system_output>k</system_output>
  <user_input>u</user_input><system_output>u</system_output>
  <user_input>p</user_input><system_output>p</system_output>
  <user_input>.</user_input><system_output>.</system_output>
  <user_input>t</user_input><system_output>t</system_output>
  <user_input>a</user_input><system_output>a</system_output>
  <user_input>r</user_input><system_output>r</system_output>
  <system_output>-rw-r--r-- 1 user staff 42M backup.tar</system_output>
</event>
output:
{"annotation": "Verify backup archive and check file size", "depth": 0}

═══════════════════════════════════════════════════════════════════════════════

EXAMPLE C — Finishing backup subtask (depth=+1)
neighbor_tail:
  - id=2 depth=-1 summary="Create compressed backup archive of source data"
  - id=3 depth=0  summary="Verify backup archive and check file size"
currDepth: -1
input xml:
<event>
  <user_input>m</user_input><user_input>v</user_input><user_input> </user_input>
  <user_input>b</user_input><user_input>a</user_input><user_input>c</user_input>
  <system_output>Moved to archive/</system_output>
</event>
output:
{"annotation": "Move backup to archive folder and complete backup task", "depth": 1}

═══════════════════════════════════════════════════════════════════════════════

EXAMPLE D — Starting test/debug subtask (depth=-1)
currDepth: 0
input xml:
<event>
  <user_input>p</user_input><user_input>y</user_input><user_input>t</user_input><user_input>e</user_input><user_input>s</user_input><user_input>t</user_input>
  <system_output>===== test session starts =====</system_output>
</event>
output:
{"annotation": "Start pytest test run for project", "depth": -1}

═══════════════════════════════════════════════════════════════════════════════

EXAMPLE E — Nested editor within environment setup (depth=-1)
currDepth: -1
input xml:
<event>
  <user_input>v</user_input><user_input>i</user_input><user_input>m</user_input>
  <system_output>Opening vim...</system_output>
</event>
output:
{"annotation": "Open config file in vim during environment setup", "depth": -1}

═══════════════════════════════════════════════════════════════════════════════

EXAMPLE F — Exit editor, stay in parent task (depth=+1)
currDepth: -2
input xml:
<event>
  <user_input>:</user_input><user_input>w</user_input><user_input>q</user_input>
  <system_output>(venv) $</system_output>
</event>
output:
{"annotation": "Save config changes and exit vim", "depth": 1}
"""

# The notebook's Model 0 marks the first chunk after a shell prompt as a new
# event; this regex approximates that so Model 1 can be benchmarked alone.
_SHELL_PROMPT_RE = re.compile(r"[$#]\s*$")


def load_events(segmented_xml: str) -> List[str]:
    """<event> elements from Model 0's segmented output, serialized."""
    root = ET.fromstring(segmented_xml.encode("utf-8"))
    return [ET.tostring(ev, encoding="unicode") for ev in root.iter("event")]


def segment_by_shell_prompt(xml_content: str) -> List[str]:
    """Heuristic stand-in for Model 0: start an event at each <user_input>
    that follows output ending in a shell prompt."""
    root = ET.fromstring(xml_content.encode("utf-8"))
    events: List[ET.Element] = []
    after_prompt = True
    for child in root:
        if child.tag == "user_input" and after_prompt:
            events.append(ET.Element("event"))
        elif not events:
            events.append(ET.Element("event"))
        events[-1].append(child)
        if child.tag == "system_output":
            after_prompt = bool(_SHELL_PROMPT_RE.search(child.text or ""))
        else:
            after_prompt = False
    return [ET.tostring(ev, encoding="unicode") for ev in events]


def build_instruction(event_xml: str, idx: int, curr_depth: int) -> str:
    if len(event_xml) > MAX_EVENT_CHARS:
        event_xml = (
            event_xml[:1000]
            + f"\n\n... [ ✂️ SYSTEM OUTPUT TRUNCATED - HIDDEN {len(event_xml) - MAX_EVENT_CHARS} CHARACTERS ] ...\n\n"
            + event_xml[-2000:]
        )
    targets_xml = f'<target id="{idx}">\n{event_xml}\n</target>'

    return f"""<task>
You are an expert terminal session annotator. Identify goals/subgoals and generate concise action summaries.
</task>

<think_first>
- Keep reasoning CONCISE and FOCUSED
- In <think>...</think>: analyze the command, check depth logic, then conclude
- Aim for 2-3 sentences of reasoning maximum
- Skip obvious observations
- Use neighbors ONLY for continuity; do not invent context.
</think_first>

<rules>
- the user's keystrokes appear separately; combine them to form the full command before interpreting it
- depth is an integer (≥ -1); -1 for subevent (new task started), 0 for same level (still doing the same task), >0 to exit levels (ended one or multiple tasks)
- maintain stack invariant: currDepth ≤ 0; if depth == -1 then currDepth -= 1; if depth > 0 then currDepth += depth
- write action-oriented summaries; avoid "user", "they", "typed", "inputs", "enters a command
- depth is relative to the previous events and nothing else"
</rules>

<output_format>
You MUST wrap your reasoning in <think>...</think> tags.
After the closing </think> tag, you MUST output EXACTLY ONE valid JSON object on a new line. Do not output anything after the JSON.
{{"annotation": "<action summary ≤{SUMMARY_WORD_LIMIT} words>", "depth": <integer ≥ -1>}}
</output_format>

DEPTH SEMANTICS:
- depth = -1: STARTING a new subtask (entering deeper level)
- depth = 0:  CONTINUING at same level (ongoing work)
- depth = +1: FINISHING a subtask (returning to parent level)

<examples>
{FEWSHOTS_BLOCK}
</examples>

<inputs>
  <curr_depth>{curr_depth}</curr_depth>
  <target_events>\n{targets_xml}\n  </target_events>
</inputs>"""


def parse_output(text: str) -> Optional[Tuple[int, str]]:
    """First {"annotation", "depth"} object after any </think> block."""
    if "</think>" in text:
        text = text.split("</think>")[-1].strip()
    dec = json.JSONDecoder()
    i = 0
    while True:
        start = text.find("{", i)
        if start == -1:
            return None
        try:
            obj, end = dec.raw_decode(text, start)
        except ValueError:
            i = start + 1
            continue
        if isinstance(obj, dict) and "depth" in obj and "annotation" in obj:
            try:
                return int(obj["depth"]), str(obj["annotation"])
            except (TypeError, ValueError):
                pass
        i = end


def next_depth(curr_depth: int, depth: Optional[int]) -> int:
    if depth == -1:
        return curr_depth - 1
    if depth is not None and depth > 0:
        return curr_depth + depth
    return curr_depth
