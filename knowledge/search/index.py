"""Hybrid index over Records: SQLite FTS5 (BM25) plus sqlite-vec vectors, fused with RRF.

This is search() from docs/KAN-17-idr.md. Without an embedder it is keyword
only (the copilot and the session tools need nothing more). With one, every
record is also embedded, and the keyword and vector rankings are combined with
Reciprocal Rank Fusion (Cormack, Clarke and Büttcher, SIGIR 2009; k = 60).

Labels, such as a file's name or a command, also get a small vote of their own. A
query that names a file can rank it first on keywords and past 100th on vectors, and
without this that average loses to files that are merely fine on both. Only the few
best matches count, at half weight: on the retrieval benchmarks more than that made
results worse, because many records share a word with a query's label.

Secret-tagged records are never stored, so no query or filter can return them.
"""
import json
import re
import sqlite3
from typing import Iterable, Optional

from .embed import Embedder
from .records import Hit, Record

FILTERS = {"session_id", "tags", "path_prefix", "file_type"}
RRF_K = 60
LABEL_WEIGHT = 4.0  # a word in a record's label counts this many times a word in its text
LABEL_VOTE_TOP = 5  # how many of the best label matches get a vote
LABEL_VOTE = 0.5  # how much that vote counts, against 1.0 for the keyword and vector rankings

# Words that match almost everything. Keyword search leaves them out; the vector half still sees the whole query.
STOPWORDS = frozenset("""
    a about an and are as at be but by can could did do does for from had has have how i if in into is it its me my of
    on or our should so that the their them then there these they this to up us was we were what when where which who
    why will with would you your
""".split())

SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
    rowid INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, source TEXT NOT NULL,
    text TEXT NOT NULL, metadata TEXT NOT NULL, label TEXT NOT NULL DEFAULT ''
);
CREATE VIRTUAL TABLE IF NOT EXISTS records_fts USING fts5(text, label, content='records', content_rowid='rowid');
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def words(text: str) -> list[str]:
    """Lowercase words, split the way FTS5 splits them: pg_hba.conf is pg, hba and conf."""
    return re.findall(r"[^\W_]+", text.lower())


def match_query(query: str) -> str:
    """Any of the query's meaningful words, each quoted so punctuation like '-' or ':' can't break FTS5 syntax.
    A query made only of stopwords keeps them, so it can still match."""
    unique = list(dict.fromkeys(words(query)))
    return " OR ".join(f'"{w}"' for w in [w for w in unique if w not in STOPWORDS] or unique)


class Index:
    def __init__(self, path: str = ":memory:", embedder: Optional[Embedder] = None):
        self.db = sqlite3.connect(path, check_same_thread=False)  # callers serialize access (see idr.server)
        self.db.execute("PRAGMA journal_mode=WAL")
        columns = [row[1] for row in self.db.execute("PRAGMA table_info(records)")]
        if columns and "label" not in columns:
            raise ValueError(f"{path} was built by an older version; delete it to rebuild")
        self.db.executescript(SCHEMA)
        self.embedder = embedder
        if embedder:
            import sqlite_vec

            self.db.enable_load_extension(True)
            sqlite_vec.load(self.db)
            self.db.enable_load_extension(False)
            self._check_embedder(embedder)
            self.db.execute(f"CREATE VIRTUAL TABLE IF NOT EXISTS records_vec USING vec0(embedding float[{embedder.dim}])")

    def _check_embedder(self, embedder: Embedder) -> None:
        """Vectors from different models can't be compared, so one index file keeps one model."""
        row = self.db.execute("SELECT value FROM settings WHERE key = 'embedder'").fetchone()
        if row is None:
            with self.db:
                self.db.execute("INSERT INTO settings VALUES ('embedder', ?)", (embedder.name,))
        elif row[0] != embedder.name:
            raise ValueError(f"index was built with {row[0]!r}, not {embedder.name!r}; delete it to rebuild")

    def add(self, records: Iterable[Record]) -> int:
        """Store records, replacing any with the same id. Unchanged records are left alone, so reopening
        an index doesn't embed them again. Returns how many were stored."""
        changed = [r for r in records if not self._is_stored(r)]
        keep = [r for r in changed if not r.is_secret]
        texts = [f"{r.label}\n{r.text}" if r.label else r.text for r in keep]
        vectors = self.embedder.embed_documents(texts) if self.embedder and keep else []
        with self.db:
            for record in changed:
                self._remove(record.id)
            for n, record in enumerate(keep):
                cur = self.db.execute(
                    "INSERT INTO records (id, source, text, metadata, label) VALUES (?, ?, ?, ?, ?)",
                    (record.id, record.source, record.text, json.dumps(record.metadata), record.label))
                self.db.execute("INSERT INTO records_fts (rowid, text, label) VALUES (?, ?, ?)",
                                (cur.lastrowid, record.text, record.label))
                if vectors:
                    self.db.execute("INSERT INTO records_vec (rowid, embedding) VALUES (?, ?)",
                                    (cur.lastrowid, json.dumps(vectors[n])))
        return len(keep)

    def remove(self, record_ids: Iterable[str]) -> None:
        with self.db:
            for record_id in record_ids:
                self._remove(record_id)

    def _is_stored(self, record: Record) -> bool:
        row = self.db.execute("SELECT text, metadata, label FROM records WHERE id = ?", (record.id,)).fetchone()
        return row == (record.text, json.dumps(record.metadata), record.label)

    def text_of(self, record_id: str) -> Optional[str]:
        row = self.db.execute("SELECT text FROM records WHERE id = ?", (record_id,)).fetchone()
        return row[0] if row else None

    def ids_for_sources(self, sources: Iterable[str]) -> list[str]:
        sources = list(sources)
        sql = f"SELECT id FROM records WHERE source IN ({', '.join('?' * len(sources))})"
        return [r[0] for r in self.db.execute(sql, sources)]

    def ids_for_path(self, path: str) -> list[str]:
        return [r[0] for r in self.db.execute(
            "SELECT id FROM records WHERE json_extract(metadata, '$.path') = ?", (path,))]

    def _remove(self, record_id: str) -> None:
        row = self.db.execute("SELECT rowid, text, label FROM records WHERE id = ?", (record_id,)).fetchone()
        if row:
            self.db.execute("INSERT INTO records_fts (records_fts, rowid, text, label) VALUES ('delete', ?, ?, ?)", row)
            if self.embedder:
                self.db.execute("DELETE FROM records_vec WHERE rowid = ?", (row[0],))
            self.db.execute("DELETE FROM records WHERE rowid = ?", (row[0],))

    def search(self, query: str, sources: Optional[list[str]] = None,
               filters: Optional[dict] = None, k: int = 10) -> list[Hit]:
        filters = filters or {}
        unknown = set(filters) - FILTERS
        if unknown:
            raise ValueError(f"unknown filters: {sorted(unknown)}; allowed: {sorted(FILTERS)}")
        where, params = self._where(sources, filters)
        keyword = self._keyword(query, where, params, k if not self.embedder else max(4 * k, 50))
        if not self.embedder:
            return [hit for hit, _ in keyword][:k]

        vector = self._vector(query, where, params, max(4 * k, 50))
        named = self._keyword(query, where, params, LABEL_VOTE_TOP, in_label=True)
        fused: dict[str, float] = {}
        hits: dict[str, Hit] = {}
        for ranking, vote in ((keyword, 1.0), (vector, 1.0), (named, LABEL_VOTE)):
            for rank, (hit, _) in enumerate(ranking, 1):
                fused[hit.record_id] = fused.get(hit.record_id, 0.0) + vote / (RRF_K + rank)
                hits.setdefault(hit.record_id, hit)  # keyword hits come first and carry a snippet
        best = sorted(fused, key=fused.get, reverse=True)[:k]
        return [hits[rid].model_copy(update={"score": fused[rid]}) for rid in best]

    @staticmethod
    def _where(sources: Optional[list[str]], filters: dict) -> tuple[list[str], list]:
        clauses, params = [], []
        if sources:
            clauses.append(f"r.source IN ({', '.join('?' * len(sources))})")
            params += sources
        if "session_id" in filters:
            clauses.append("json_extract(r.metadata, '$.session_id') = ?")
            params.append(filters["session_id"])
        for tag in filters.get("tags", ()):
            clauses.append("EXISTS (SELECT 1 FROM json_each(r.metadata, '$.tags') WHERE value = ?)")
            params.append(tag)
        if "path_prefix" in filters:
            prefix = filters["path_prefix"].rstrip("/")  # a folder, so "work" doesn't match "workshop"
            clauses.append("(json_extract(r.metadata, '$.path') = ?"
                           " OR substr(json_extract(r.metadata, '$.path'), 1, ?) = ?)")
            params += [prefix, len(prefix) + 1, prefix + "/"]
        if "file_type" in filters:
            clauses.append("json_extract(r.metadata, '$.file_type') = ?")
            params.append(filters["file_type"].lower().lstrip("."))
        return clauses, params

    def _keyword(self, query: str, where: list[str], params: list, n: int, in_label: bool = False) -> list[tuple[Hit, float]]:
        fts_query = match_query(query)
        if not fts_query:
            return []
        if in_label:
            fts_query = f"label : ({fts_query})"
        rank = f"bm25(records_fts, 1.0, {LABEL_WEIGHT})"
        sql = (f"SELECT r.id, r.source, r.text, r.metadata, {rank},"
               " snippet(records_fts, 0, '', '', ' ... ', 24)"
               " FROM records_fts JOIN records r ON r.rowid = records_fts.rowid"
               " WHERE records_fts MATCH ?" + "".join(f" AND {c}" for c in where) +
               f" ORDER BY {rank} LIMIT ?")
        rows = self.db.execute(sql, [fts_query, *params, n])
        return [(self._hit(rid, src, text, meta, -rank, snip), -rank) for rid, src, text, meta, rank, snip in rows]

    def _vector(self, query: str, where: list[str], params: list, n: int) -> list[tuple[Hit, float]]:
        if not query.strip():
            return []
        vec = json.dumps(self.embedder.embed_query(query))
        # Filter inside the nearest-neighbour step. Filtering its results instead would lose a source's
        # few records among the many closer ones from other sources.
        only = f" AND rowid IN (SELECT r.rowid FROM records r WHERE {' AND '.join(where)})" if where else ""
        sql = (f"WITH knn AS (SELECT rowid, distance FROM records_vec WHERE embedding MATCH ? AND k = ?{only})"
               " SELECT r.id, r.source, r.text, r.metadata, knn.distance FROM knn JOIN records r ON r.rowid = knn.rowid"
               " ORDER BY knn.distance")
        rows = self.db.execute(sql, [vec, n, *params])
        return [(self._hit(rid, src, text, meta, -dist, ""), -dist) for rid, src, text, meta, dist in rows]

    @staticmethod
    def _hit(rid: str, source: str, text: str, metadata: str, score: float, excerpt: str) -> Hit:
        record = Record(id=rid, source=source, text=text, metadata=json.loads(metadata))
        return Hit.from_record(record, score=score, excerpt=excerpt)
