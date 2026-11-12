"""Documents and terminal sessions in one index (KAN-94, KAN-95).

Both sources write Records into the same SQLite file, so one search ranks them
against each other: keyword and vector rankings over everything, fused with RRF.
The per-source tools keep working on the same index. A document that terminal
sessions edited links to the session that last changed it.
"""
from pathlib import Path
from typing import Optional, get_args

from idr.indexer import DocumentIndex
from idr.zones import Zones
from search.embed import Embedder
from search.records import Hit, Source
from sessions.events import Event
from sessions.tools import SessionTools

SOURCES = get_args(Source)


class Knowledge:
    def __init__(self, db_path: str, embedder: Optional[Embedder], events: list[Event],
                 zones: Optional[Zones] = None):
        self.documents = DocumentIndex(db_path, embedder, zones)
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
        hits = self.documents.index.search(query, sources=sources, filters=filters, k=k)
        return [self._with_last_change(hit) for hit in hits]

    def last_change(self, path: str) -> Optional[dict]:
        """The session that last changed this file, or None if no session recorded an edit to it."""
        history = self.sessions.get_file_history(path)
        if not history:
            return None
        newest = history[0]
        change = {"record_id": newest.record_id, "citation": newest.citation, "session_id": newest.metadata["session_id"],
                  "timestamp": newest.metadata["ts"]}
        why = newest.metadata.get("notes", {}).get("summary")
        return {**change, "why": why} if why else change

    def _with_last_change(self, hit: Hit) -> Hit:
        if hit.source != "document":
            return hit
        change = self.last_change(hit.metadata["path"])
        return hit.model_copy(update={"metadata": {**hit.metadata, "last_changed": change}}) if change else hit
