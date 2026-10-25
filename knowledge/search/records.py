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


class Hit(BaseModel):
    record_id: str
    source: Source
    score: float
    excerpt: str
    citation: str
    metadata: dict = Field(default_factory=dict)
