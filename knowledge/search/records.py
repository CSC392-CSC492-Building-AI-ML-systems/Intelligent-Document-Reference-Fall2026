"""Shared record and hit types for every Group 6 source.

Sources write Records into one index; search() returns Hits. The design is in
docs/KAN-17-idr.md ("Shared interface").
"""
from typing import Literal

from pydantic import BaseModel, Field

Source = Literal["terminal_event", "file_edit", "document"]

# AnnotationStandard v2 tags whose records no tool may ever return.
SECRET_TAGS = frozenset({"password", "passwordPrompt", "passwordAgain", "secret"})


class Record(BaseModel):
    id: str
    source: Source
    text: str
    metadata: dict = Field(default_factory=dict)

    @property
    def is_secret(self) -> bool:
        return not SECRET_TAGS.isdisjoint(self.metadata.get("tags", ()))

    def citation(self) -> str:
        """Where the record came from: "session <id> @ HH:MM:SSZ" or "<path> › <heading>"."""
        m = self.metadata
        if "session_id" in m:
            return f"session {m['session_id']} @ {m['ts'][11:19]}Z"
        return " › ".join(part for part in (m.get("path"), m.get("heading")) if part)


class Hit(BaseModel):
    record_id: str
    source: Source
    score: float
    excerpt: str
    citation: str
    metadata: dict = Field(default_factory=dict)

    @classmethod
    def from_record(cls, record: Record, score: float = 0.0, excerpt: str = "") -> "Hit":
        return cls(record_id=record.id, source=record.source, score=score,
                   excerpt=excerpt or record.text[:240], citation=record.citation(),
                   metadata=record.metadata)
