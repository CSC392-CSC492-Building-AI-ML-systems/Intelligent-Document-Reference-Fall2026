"""Model 0 (boundary detection) prompt construction.

Ported from host_pipeline.ipynb. Model 0 is called once per <user_input> /
<system_output> chunk with a sliding window of the previous chunks as
context, and answers whether that chunk starts a new event.
"""
import re
from typing import Dict, List

SYSTEM_PROMPT = """Your task is to analyze terminal XML logs and determine whether the timestamp in the TARGET LINE belongs to a "new event" or an "old event".

### DEFINITION OF A NEW EVENT:
1. **Explicit Prompts:** The very first `<user_input>` that immediately follows a shell prompt (e.g., `demo@faiserver:~$`).
2. **Phase Transitions:** In automated logs, moving from one major build stage to another (e.g., from 'fai-mirror finished' to 'Copying the nfsroot').
3. **Internal Logic:** Shifts from downloading to processing.

### WHAT IS *NOT* A NEW EVENT (OLD EVENT):
- **User Input / Keystrokes:** A user typing a command, including pressing the Enter key (a newline `\n`), is just the completion of the input phase.
- **Incomplete Tasks:** Continuous system output without a clear phase shift.

CRITICAL INSTRUCTION: You must classify ONLY the timestamp found in the "### TARGET LINE" section. Do NOT extract timestamps from the "### CONTEXT" section. Output only the timestamp and the classification. Do NOT use brackets, periods, explanations, or markdown formatting."""

WINDOW_SIZE = 15
MAX_PROMPT_TOKENS = 4000
MAX_NEW_TOKENS = 32

CHUNK_RE = re.compile(r"<(user_input|system_output)\b[^>]*?(?:/>|>.*?</\1>)", flags=re.DOTALL)
TIME_RE = re.compile(r'timestamp="([\d\.]+)"')


def _truncate_single_chunk(raw_text: str, tag_type: str, max_lines: int = 15) -> str:
    if tag_type != "system_output" or raw_text.endswith("/>"):
        return raw_text
    first_close = raw_text.find(">")
    last_open = raw_text.rfind("</")
    if first_close == -1 or last_open == -1:
        return raw_text

    opening_tag = raw_text[: first_close + 1]
    closing_tag = raw_text[last_open:]
    lines = raw_text[first_close + 1 : last_open].split("\n")
    if len(lines) > max_lines:
        head = "\n".join(lines[:5])
        tail = "\n".join(lines[-5:])
        return f"{opening_tag}{head}\n\n... [TRUNCATED {len(lines) - 10} LINES] ...\n\n{tail}{closing_tag}"
    return raw_text


def _compress_context_window(chunks: List[Dict[str, str]], max_total_lines: int = 25) -> str:
    if sum(len(c["text"].split("\n")) for c in chunks) <= max_total_lines:
        return "\n".join(c["text"] for c in chunks)

    result = []
    for idx, c in enumerate(chunks):
        raw_text = c["text"]
        keep = idx < 5 or idx >= len(chunks) - 5
        if not keep and "<system_output" in raw_text and not raw_text.endswith("/>"):
            first_close = raw_text.find(">")
            last_open = raw_text.rfind("</")
            if first_close != -1 and last_open != -1:
                raw_text = f"{raw_text[:first_close + 1]}... [TRUNCATED TO SAVE SPACE] ...{raw_text[last_open:]}"
        result.append(raw_text)
    return "\n".join(result)


def extract_chunks(xml_content: str) -> List[Dict[str, str]]:
    chunks = []
    for match in CHUNK_RE.finditer(xml_content):
        raw_text = match.group(0)
        if len(raw_text) > 4000:
            raw_text = raw_text[:2000] + "\n...[MASSIVE LINE TRUNCATED]...\n" + raw_text[-2000:]
        text = _truncate_single_chunk(raw_text, match.group(1), max_lines=15)
        ts = TIME_RE.search(text)
        if ts:
            chunks.append({"ts": ts.group(1), "text": text})
    return chunks


def build_prompt(chunks: List[Dict[str, str]], i: int) -> str:
    """Phi-4 chat-formatted prompt classifying chunk i."""
    window = chunks[max(0, i - WINDOW_SIZE + 1) : i + 1]
    context_chunks, target = window[:-1], window[-1]

    context_text = (
        _compress_context_window(context_chunks, max_total_lines=25)
        if context_chunks
        else "No previous context available."
    )
    target_text = target["text"]
    if len(context_text) > 8000:
        context_text = "... [EARLIER CONTEXT TRUNCATED] ...\n" + context_text[-8000:]
    if len(target_text) > 2000:
        target_text = target_text[:1000] + "\n... [TARGET MIDDLE TRUNCATED] ...\n" + target_text[-1000:]

    input_data = (
        f"### CONTEXT (Previous Events):\n{context_text}\n\n"
        f"### TARGET LINE (Extract and Classify THIS Timestamp):\n{target_text}"
    )
    return f"<|im_start|>user<|im_sep|>{SYSTEM_PROMPT}\n\n{input_data}<|im_end|><|im_start|>assistant<|im_sep|>"


def is_new_event(model_output: str) -> bool:
    return "new" in model_output.lower()
