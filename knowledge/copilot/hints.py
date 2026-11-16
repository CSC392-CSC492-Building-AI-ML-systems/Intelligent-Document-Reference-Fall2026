"""Turns a failed command into one hint line, when an earlier session fixed the same failure (KAN-98, KAN-99).

Shell hooks never see a command's output, so the match starts from what they do see:
the command, its exit code and the directory. When live capture has already recorded
this failure, its trimmed error output sharpens the match: the same error from a
different command line counts, and a different error from the same command doesn't.

A keyword search finds past mistakes, and the hint says what worked then and which
session it came from. Nothing here runs a command, and secret-tagged events are
never indexed or used as steps.
"""
import time
from typing import Optional, Protocol

from pydantic import BaseModel

from search.index import words
from sessions.events import Event
from sessions.tools import MIN_COVERAGE, Fix, SessionTools, describe, program

MIN_CONFIDENCE = 0.6
DIFFERENT_ERROR = 0.2  # with less of the error's words in common than this, it's a different failure
MIN_ERROR_WORDS = 3  # fewer than this isn't an error message: captured output can be empty or just a prompt
RECENT_S = 120  # a recorded failure older than this isn't the one that just happened
ERROR_LINES = 5  # errors are at the end of the output
CAPTURE_WAIT_S = 0.1  # capture's own hook runs at the same moment, so give it a chance to finish
CAPTURE_POLL_S = 0.02
# Signals, not failures: Ctrl-C, Ctrl-\, a closed pipe, kill, and Ctrl-Z (146 on BSD and macOS, 148 on Linux).
STOPPED = {130, 131, 141, 143, 146, 148}


class Live(Protocol):
    """Where up-to-date tools come from when sessions are being captured (copilot.live)."""

    def refresh(self) -> SessionTools: ...

    def fresh(self) -> SessionTools: ...

    def is_capturing(self) -> bool: ...


class Hint(BaseModel):
    text: str
    confidence: float
    fix: Fix


def command_words(command: str) -> set[str]:
    parts = words(command)
    return set(parts[1:] if parts[:1] == ["sudo"] else parts)


def confidence(past: Event, command: str, exit_code: int, cwd: Optional[str], error: str = "") -> float:
    """How sure we are that a past mistake is this failure: mostly the command, then the exit code and directory.
    If the error text is known, it can raise that for a different command line or lower it for a different error."""
    now, then = command_words(command), command_words(past.command)
    overlap = len(now & then) / len(now | then) if now | then else 0.0
    score = 0.8 * overlap + 0.1 * (past.exit_code == exit_code) + 0.1 * (past.cwd == cwd)
    wanted = set(words(error))
    seen = set(words(past.output_tail))
    if len(wanted) >= MIN_ERROR_WORDS and seen:  # otherwise there's nothing to compare, so the command decides
        coverage = len(wanted & seen) / len(wanted)
        if coverage >= MIN_COVERAGE:
            score = max(score, 0.7 + 0.3 * coverage)
        elif coverage < DIFFERENT_ERROR:
            score *= 0.5
    return round(score, 3)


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
    def __init__(self, tools: SessionTools, live: Optional[Live] = None):
        self.tools = tools
        self.live = live

    def recent_error(self, command: str, now: Optional[float] = None) -> Optional[str]:
        """The end of this command's output if capture just recorded it failing, or None if it hasn't."""
        now = time.time() if now is None else now
        run = self.tools.last_failure(command)
        if run is None or now - run.ts.timestamp() > RECENT_S:
            return None
        return "\n".join(run.output_tail.splitlines()[-ERROR_LINES:])

    def _live_error(self, command: str) -> str:
        """Only waits when a capture is running and hasn't recorded this failure yet."""
        self.tools = self.live.refresh()
        error = self.recent_error(command)
        if error is None and self.live.is_capturing():
            deadline = time.monotonic() + CAPTURE_WAIT_S
            while error is None and time.monotonic() < deadline:
                time.sleep(CAPTURE_POLL_S)
                self.tools = self.live.refresh()
                error = self.recent_error(command)
        return error or ""

    def hint(self, command: str, exit_code: int, cwd: Optional[str] = None, columns: int = 100,
             error: Optional[str] = None) -> Optional[Hint]:
        """A hint for this failure, or None if it isn't a failure, isn't like a past one or was never fixed.
        With live sessions and no error given, the error comes from what capture recorded."""
        if exit_code == 0 or exit_code in STOPPED or not command.strip():
            return None
        if self.live:  # a session finished or deleted since the last hint counts now (KAN-136)
            self.tools = self.live.fresh()
        if error is None:
            error = self._live_error(command) if self.live else ""
        candidates = []
        for hit in self.tools.index.search(f"{command} {error}", sources=["terminal_event"], k=50):
            past = self.tools.by_id.get(hit.record_id)
            if past and past.is_mistake and program(past.command) == program(command):
                score = confidence(past, command, exit_code, cwd, error)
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
