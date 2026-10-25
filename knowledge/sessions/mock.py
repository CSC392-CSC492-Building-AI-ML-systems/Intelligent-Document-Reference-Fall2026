"""Loads the mock terminal sessions in data/samples/mock_events/ (KAN-89).

    python -m sessions.mock            # from knowledge/: one line per session

Each event becomes a Record the search engine can index. The format is
described in data/samples/mock_events/README.md.
"""
import json
from datetime import datetime
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

from search.records import Record

MOCK_DIR = Path(__file__).resolve().parents[2] / "data" / "samples" / "mock_events"


class Event(BaseModel):
    id: str
    session_id: str
    ts: datetime
    kind: Literal["command", "file_edit"]
    goal_path: list[str]
    tags: list[str] = Field(default_factory=list)
    notes: dict[str, str] = Field(default_factory=dict)
    # command events
    command: Optional[str] = None
    cwd: Optional[str] = None
    exit_code: Optional[int] = None
    output_tail: str = ""
    # file_edit events
    path: Optional[str] = None
    diff: Optional[str] = None

    @model_validator(mode="after")
    def _fields_match_kind(self):
        if self.kind == "command" and (self.command is None or self.exit_code is None):
            raise ValueError(f"{self.id}: a command event needs command and exit_code")
        if self.kind == "file_edit" and (self.path is None or self.diff is None):
            raise ValueError(f"{self.id}: a file_edit event needs path and diff")
        return self

    @property
    def is_mistake(self) -> bool:
        """Tagged as a mistake, or (when untagged) a command that exited non-zero."""
        return "mistake" in self.tags or (self.kind == "command" and self.exit_code != 0)

    @property
    def is_success(self) -> bool:
        return "successResult" in self.tags or (self.kind == "command" and self.exit_code == 0)

    def to_record(self) -> Record:
        if self.kind == "command":
            source, text = "terminal_event", f"{self.command}\n{self.output_tail}"
        else:
            source, text = "file_edit", f"edit {self.path}\n{self.diff}"
        text = f"{text}\n{' > '.join(self.goal_path)}".strip()
        metadata = self.model_dump(mode="json", exclude={"id", "output_tail", "diff"}, exclude_none=True)
        return Record(id=self.id, source=source, text=text, metadata=metadata)


def load_sessions(directory: Path = MOCK_DIR) -> list[Event]:
    """Every event from every session file, in session order then time order."""
    events = []
    for path in sorted((directory / "sessions").glob("*.json")):
        session = json.loads(path.read_text(encoding="utf-8"))
        for raw in session["events"]:
            events.append(Event(session_id=session["session_id"], **raw))
    return sorted(events, key=lambda e: (e.session_id, e.ts))


def load_answer_key(directory: Path = MOCK_DIR) -> dict:
    return json.loads((directory / "answer_key.json").read_text(encoding="utf-8"))


if __name__ == "__main__":
    by_session: dict[str, list[Event]] = {}
    for event in load_sessions():
        by_session.setdefault(event.session_id, []).append(event)
    for session_id, events in by_session.items():
        mistakes = sum(e.is_mistake for e in events)
        print(f"{session_id}: {len(events)} events, {mistakes} mistakes")
