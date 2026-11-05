"""Shared record and hit types for every Group 6 source.

Sources write Records into one index; search() returns Hits. The design is in
docs/KAN-17-idr.md ("Shared interface").
"""
from typing import Literal, Optional

from pydantic import BaseModel, Field

Source = Literal["terminal_event", "file_edit", "document"]

# AnnotationStandard v2 tags whose records no tool may ever return.
SECRET_TAGS = frozenset({"password", "passwordPrompt", "passwordAgain", "secret"})


class Record(BaseModel):
    id: str
    source: Source
    text: str
    metadata: dict = Field(default_factory=dict)
    label: str = ""  # extra words to find it by, such as a file's name; searched but never shown

    @property
    def is_secret(self) -> bool:
        return not SECRET_TAGS.isdisjoint(self.metadata.get("tags", ()))

    def citation(self) -> str:
        """Where the record came from: "session <id> @ HH:MM:SSZ" or "<path> › <heading>"."""
        m = self.metadata
        if "session_id" in m:
            return f"session {m['session_id']} @ {m['ts'][11:19]}Z"
        return " › ".join(part for part in (m.get("path"), m.get("heading")) if part)


class SourceHit(BaseModel):
    """A hit as the MCP tools return it: what it is, where it came from and the matching text (KAN-94)."""
    record_id: str
    source: Source
    citation: str
    excerpt: str
    score: float
    path: Optional[str] = None  # documents and file edits
    heading: Optional[str] = None  # documents
    chunk: Optional[int] = None  # documents: pass to get_document for the surrounding text
    session_id: Optional[str] = None  # terminal events and file edits
    timestamp: Optional[str] = None
    command: Optional[str] = None
    exit_code: Optional[int] = None
    tags: list[str] = Field(default_factory=list)
    last_changed: Optional[str] = None  # documents: the session that last changed this file, when one is recorded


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

    def labeled(self) -> SourceHit:
        m = self.metadata
        return SourceHit(record_id=self.record_id, source=self.source, citation=self.citation, excerpt=" ".join(self.excerpt.split()), score=round(self.score, 5),
                         path=m.get("path"), heading=m.get("heading"), chunk=m.get("chunk"), session_id=m.get("session_id"), timestamp=m.get("ts"),
                         command=m.get("command"), exit_code=m.get("exit_code"), tags=m.get("tags", []),
                         last_changed=m.get("last_changed", {}).get("citation"))
