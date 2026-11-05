"""Turns a failed command into one hint line, when an earlier session fixed the same failure (KAN-98).

Shell hooks never see a command's output, so the match uses what they do see: the
command, its exit code and the directory. A keyword search finds past mistakes, and
the hint says what worked then and which session it came from. Nothing here runs
a command, and secret-tagged events are never indexed or used as steps.
"""
from typing import Optional

from pydantic import BaseModel

from search.index import words
from sessions.events import Event
from sessions.tools import Fix, SessionTools, describe, program

MIN_CONFIDENCE = 0.6
# Signals, not failures: Ctrl-C, Ctrl-\, a closed pipe, kill, and Ctrl-Z (146 on BSD and macOS, 148 on Linux).
STOPPED = {130, 131, 141, 143, 146, 148}


class Hint(BaseModel):
    text: str
    confidence: float
    fix: Fix


def command_words(command: str) -> set[str]:
    parts = words(command)
    return set(parts[1:] if parts[:1] == ["sudo"] else parts)


def confidence(past: Event, command: str, exit_code: int, cwd: Optional[str]) -> float:
    """How sure we are that a past mistake is this failure: mostly the command, then the exit code and directory."""
    now, then = command_words(command), command_words(past.command)
    overlap = len(now & then) / len(now | then) if now | then else 0.0
    return round(0.8 * overlap + 0.1 * (past.exit_code == exit_code) + 0.1 * (past.cwd == cwd), 3)


def clean(text: str) -> str:
    """One line of printable text, so session data can't move the cursor or send escape codes to the terminal."""
    return "".join(c for c in " ".join(text.split()) if c.isprintable())


def hint_line(reason: Optional[str], steps: list[str], citation: str, columns: int) -> str:
    """Fits the terminal: the steps give way first, then the citation."""
    columns = max(columns, 20) - 1  # a full-width line can wrap
    head = f"autodocs: {clean(reason).rstrip('.')}. " if reason else "autodocs: this failed before. "
    head += "What worked: "
    tail = f"  [{clean(citation)}]"
    body = clean("; ".join(steps))
    room = columns - len(head) - len(tail)
    if room < 12:  # not enough left for a useful command with the citation on
        tail, room = "", columns - len(head)
    if len(body) > room:
        body = body[:max(room - 3, 0)] + "..."
    return (head + body + tail)[:columns]


class Hinter:
    def __init__(self, tools: SessionTools):
        self.tools = tools

    def hint(self, command: str, exit_code: int, cwd: Optional[str] = None, columns: int = 100) -> Optional[Hint]:
        """A hint for this failure, or None if it isn't a failure, isn't like a past one or was never fixed."""
        if exit_code == 0 or exit_code in STOPPED or not command.strip():
            return None
        candidates = []
        for hit in self.tools.index.search(command, sources=["terminal_event"], k=50):
            past = self.tools.by_id.get(hit.record_id)
            if past and past.is_mistake and program(past.command) == program(command):
                score = confidence(past, command, exit_code, cwd)
                if score >= MIN_CONFIDENCE:
                    candidates.append((score, past.ts, past.id))
        for score, _, event_id in sorted(candidates, reverse=True):
            past = self.tools.by_id[event_id]
            fix = self.tools.fix_for(past)
            if fix:
                done = [describe(self.tools.by_id[h.record_id]) for h in [*fix.steps, fix.success]]
                text = hint_line(past.notes.get("mistakeReason"), done, fix.success.citation, columns)
                return Hint(text=text, confidence=score, fix=fix)
        return None
