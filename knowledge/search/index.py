"""Keyword index over Records: SQLite FTS5 with BM25 ranking.

This is the keyword half of search() in docs/KAN-17-idr.md. KAN-86 adds
sqlite-vec vectors and fuses the two with Reciprocal Rank Fusion.

Secret-tagged records are never stored, so no query or filter can return them.
"""
import json
import re
import sqlite3
from typing import Iterable, Optional

from .records import Hit, Record

FILTERS = {"session_id", "tags", "path_prefix"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
    rowid INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, source TEXT NOT NULL,
    text TEXT NOT NULL, metadata TEXT NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS records_fts USING fts5(text, content='records', content_rowid='rowid');
"""


def words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def match_query(query: str) -> str:
    """Any of the query's words, each quoted so punctuation like '-' or ':' can't break FTS5 syntax."""
    return " OR ".join(f'"{w}"' for w in dict.fromkeys(words(query)))


class Index:
    def __init__(self, path: str = ":memory:"):
        self.db = sqlite3.connect(path)
        self.db.executescript(SCHEMA)

    def add(self, records: Iterable[Record]) -> int:
        """Store records, replacing any with the same id. Returns how many were stored."""
        stored = 0
        with self.db:
            for record in records:
                self._remove(record.id)
                if record.is_secret:
                    continue
                cur = self.db.execute(
                    "INSERT INTO records (id, source, text, metadata) VALUES (?, ?, ?, ?)",
                    (record.id, record.source, record.text, json.dumps(record.metadata)))
                self.db.execute("INSERT INTO records_fts (rowid, text) VALUES (?, ?)", (cur.lastrowid, record.text))
                stored += 1
        return stored

    def _remove(self, record_id: str) -> None:
        row = self.db.execute("SELECT rowid, text FROM records WHERE id = ?", (record_id,)).fetchone()
        if row:
            self.db.execute("INSERT INTO records_fts (records_fts, rowid, text) VALUES ('delete', ?, ?)", row)
            self.db.execute("DELETE FROM records WHERE rowid = ?", (row[0],))

    def search(self, query: str, sources: Optional[list[str]] = None,
               filters: Optional[dict] = None, k: int = 10) -> list[Hit]:
        filters = filters or {}
        unknown = set(filters) - FILTERS
        if unknown:
            raise ValueError(f"unknown filters: {sorted(unknown)}; allowed: {sorted(FILTERS)}")
        fts_query = match_query(query)
        if not fts_query:
            return []

        sql = ["SELECT r.id, r.source, r.text, r.metadata, bm25(records_fts),",
               "       snippet(records_fts, 0, '', '', ' ... ', 24)",
               "FROM records_fts JOIN records r ON r.rowid = records_fts.rowid",
               "WHERE records_fts MATCH ?"]
        params: list = [fts_query]
        if sources:
            sql.append(f"AND r.source IN ({', '.join('?' * len(sources))})")
            params += sources
        if "session_id" in filters:
            sql.append("AND json_extract(r.metadata, '$.session_id') = ?")
            params.append(filters["session_id"])
        for tag in filters.get("tags", ()):
            sql.append("AND EXISTS (SELECT 1 FROM json_each(r.metadata, '$.tags') WHERE value = ?)")
            params.append(tag)
        if "path_prefix" in filters:
            prefix = filters["path_prefix"]
            sql.append("AND substr(json_extract(r.metadata, '$.path'), 1, ?) = ?")
            params += [len(prefix), prefix]
        sql.append("ORDER BY bm25(records_fts) LIMIT ?")
        params.append(k)

        hits = []
        for rid, source, text, metadata, rank, snip in self.db.execute("\n".join(sql), params):
            record = Record(id=rid, source=source, text=text, metadata=json.loads(metadata))
            hits.append(Hit.from_record(record, score=-rank, excerpt=snip))
        return hits
