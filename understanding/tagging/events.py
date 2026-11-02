"""Read Model 1 event XML (Parser 1 output) and rebuild the commands typed in each event.

Commands are rebuilt from the shell's echo, not from the raw keystrokes, so tab
completion is included. Input with no echo (password prompts) is never kept.

The event XML comes from real recordings, so it stays out of git. It is read
from ``data/private/model_1/inputs/`` at the repo root, or from the folder in
``AUTODOCS_EVENT_XML_DIR``.
"""
from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

HIDDEN_INPUT = "<hidden input>"
INPUTS = Path(
    os.environ.get(
        "AUTODOCS_EVENT_XML_DIR",
        Path(__file__).resolve().parents[2] / "data" / "private" / "model_1" / "inputs",
    )
)

# Parser 0 strips characters that are illegal in XML, including ESC and BEL, so
# escape sequences arrive without their leading ESC (e.g. "[?2004h", "]0;title").
# Final bytes are limited to the ones terminals actually emit here so that text
# such as "[sudo]" is not mistaken for an escape sequence.
_OSC = re.compile(r"\]0;[^\n]*?(?=\[|\$ |# |\n|$)")
_CSI = re.compile(r"\[[0-9;?]*[mKGHJPXABCD@~]|\[\?[0-9;]+[hl]")
# Backspace (0x08) is also stripped from the echo, so the DEL keystroke is used.
_DEL = "\x7f"


@dataclass
class Command:
    text: str
    output: str


@dataclass
class Event:
    idx: int
    start: float
    end: float
    commands: list[Command] = field(default_factory=list)
    output: str = ""


def clean(text: str) -> str:
    text = _OSC.sub("", text)
    text = _CSI.sub("", text)
    out: list[str] = []
    for ch in text:
        if ch == "\b":
            if out:
                out.pop()
        elif ch == "\r":
            continue
        else:
            out.append(ch)
    return "".join(out)


def _is_enter(text: str) -> bool:
    return "\r" in text or "\n" in text


def _parse_event(idx: int, node: ET.Element) -> Event:
    nodes = [n for n in node if n.tag in ("user_input", "system_output")]
    times = [float(n.get("timestamp", "0")) for n in nodes]
    event = Event(idx=idx, start=times[0] if times else 0.0, end=times[-1] if times else 0.0)

    echo: list[str] = []
    typed_any = False
    out_buf: list[str] = []
    all_out: list[str] = []

    def commit(text: str) -> None:
        if event.commands:
            event.commands[-1].output = clean("".join(out_buf)).strip()
        out_buf.clear()
        event.commands.append(Command(text=text, output=""))

    for n in nodes:
        content = n.text or ""
        if n.tag == "user_input":
            if _is_enter(content) and typed_any:
                line = clean("".join(echo)).strip()
                commit(line if line else HIDDEN_INPUT)
                echo.clear()
                typed_any = False
            elif content == "":
                # A control key (Ctrl-C, Ctrl-D) that Parser 0 stripped.
                typed_any = True
            elif not _is_enter(content):
                typed_any = True
                echo.extend("\b" * content.count(_DEL))
        else:
            all_out.append(content)
            if typed_any:
                echo.append(content)
            else:
                out_buf.append(content)

    if typed_any:
        tail = clean("".join(echo)).strip()
        if tail.split("\n", 1)[0].strip() in ("logout", "exit"):
            commit("exit")
            out_buf.append(tail.split("\n", 1)[1] if "\n" in tail else "")
        elif tail:
            out_buf.extend(echo)
    if event.commands:
        event.commands[-1].output = clean("".join(out_buf)).strip()
    event.output = clean("".join(all_out))
    return event


def parse_event_xml(idx: int, xml: str) -> Event:
    return _parse_event(idx, ET.fromstring(xml))


def load_events(xml_path: str | Path) -> list[Event]:
    root = ET.parse(xml_path).getroot()
    return [_parse_event(i, ev) for i, ev in enumerate(root.iter("event"))]
