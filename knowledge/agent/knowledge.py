"""Documents and terminal sessions in one index (KAN-94).

Both sources write Records into the same SQLite file, so one search ranks them
against each other: keyword and vector rankings over everything, fused with RRF.
The per-source tools keep working on the same index.
"""
from pathlib import Path
from typing import Iterable, Optional, get_args

from idr.indexer import DEFAULT_EXCLUDES, DocumentIndex
from search.embed import Embedder
from search.records import Hit, Source
from sessions.mock import Event
from sessions.tools import SessionTools

SOURCES = get_args(Source)


class Knowledge:
    def __init__(self, db_path: str, embedder: Optional[Embedder], events: list[Event],
                 excludes: Iterable[str] = DEFAULT_EXCLUDES):
        self.documents = DocumentIndex(db_path, embedder, excludes)
        self.sessions = SessionTools(events, index=self.documents.index)

    def search(self, query: str, k: int = 10, sources: Optional[list[str]] = None,
               session_id: Optional[str] = None, tags: Optional[list[str]] = None,
               path_prefix: Optional[str] = None, file_type: Optional[str] = None) -> list[Hit]:
        """The best k records from any source, or only from the given sources."""
        unknown = set(sources or ()) - set(SOURCES)
        if unknown:
            raise ValueError(f"unknown sources: {sorted(unknown)}; allowed: {list(SOURCES)}")
        filters: dict = {}
        if session_id:
            filters["session_id"] = session_id
        if tags:
            filters["tags"] = tags
        if path_prefix:  # not resolved: file edits can name paths from another machine
            filters["path_prefix"] = Path(path_prefix).expanduser().as_posix()
        if file_type:
            filters["file_type"] = file_type
        return self.documents.index.search(query, sources=sources, filters=filters, k=k)
