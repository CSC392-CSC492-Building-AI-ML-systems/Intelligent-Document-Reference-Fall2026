"""The event the session tools work on (KAN-89, KAN-91).

Both the mock sessions (sessions.mock) and real sessions (sessions.adapter) load into this.
Each one becomes a Record the search engine can index.
"""
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

from search.records import Record

# Notes worth finding an event by. They are searched but not shown as its text.
SEARCHED_NOTES = ("goal", "summary", "why", "mistakeReason")


class Event(BaseModel):
    id: str
    session_id: str
    ts: datetime
    kind: Literal["command", "file_edit"]
    goal_path: list[str]
    tags: list[str] = Field(default_factory=list)
    notes: dict[str, str] = Field(default_factory=dict)
    command: Optional[str] = None  # on a file_edit, the command that made it, when known
    # command events
    cwd: Optional[str] = None
    exit_code: Optional[int] = None  # None when unknown, as in imported recordings
    output_tail: str = ""
    # file_edit events
    path: Optional[str] = None
    diff: Optional[str] = None  # None when the file is binary or too large to diff

    @model_validator(mode="after")
    def _fields_match_kind(self):
        if self.kind == "command" and self.command is None:
            raise ValueError(f"{self.id}: a command event needs a command")
        if self.kind == "file_edit" and self.path is None:
            raise ValueError(f"{self.id}: a file_edit event needs a path")
        return self

    @property
    def is_mistake(self) -> bool:
        """Tagged as a mistake, or (when untagged) a command known to have exited non-zero."""
        return "mistake" in self.tags or (self.kind == "command" and self.exit_code not in (0, None))

    @property
    def is_success(self) -> bool:
        return "successResult" in self.tags or (self.kind == "command" and self.exit_code == 0)

    def to_record(self) -> Record:
        if self.kind == "command":
            source, text = "terminal_event", f"{self.command}\n{self.output_tail}"
        else:
            source, text = "file_edit", f"edit {self.path}\n{self.diff or ''}"
        text = f"{text}\n{' > '.join(self.goal_path)}".strip()
        metadata = self.model_dump(mode="json", exclude={"id", "output_tail", "diff"}, exclude_none=True)
        # An event's name is its command or file and its goal, as a document's is its path. Without one, documents
        # outvote events on every query that shares a word with a file name.
        name = [self.command if self.kind == "command" else self.path, *self.goal_path]
        label = " ".join(filter(None, [*name, *(self.notes.get(note) for note in SEARCHED_NOTES)]))
        return Record(id=self.id, source=source, text=text, metadata=metadata, label=label)
