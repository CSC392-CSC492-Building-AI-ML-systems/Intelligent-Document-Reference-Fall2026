"""Keeps a folder's documents in the search index (KAN-86).

For each file: if mtime and size match what's stored, skip it; if they differ
but the content hash matches, just update the stored stats; otherwise extract,
chunk and re-index it. Files that disappear are removed from the index.

Default exclusions keep secrets and noise out (KAN-87 makes them configurable).
"""
import fnmatch
import hashlib
import os
from collections import Counter
from pathlib import Path
from typing import Iterable, Optional

from search.embed import Embedder
from search.index import Index
from search.records import Hit, Record

from .chunk import chunk
from .extract import extract

DEFAULT_EXCLUDES = (
    ".git", ".hg", ".svn", "node_modules", ".venv", "venv", "__pycache__", ".pytest_cache",
    ".ssh", ".gnupg", ".env", ".env.*", "*.pem", "*.key", "id_rsa*", "id_ed25519*", "*.db", "*.sqlite*",
)

FILES_SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    path TEXT PRIMARY KEY, mtime REAL NOT NULL, size INTEGER NOT NULL, sha256 TEXT NOT NULL, chunks INTEGER NOT NULL
);
"""


def doc_key(path: str) -> str:
    return path if os.sep == "/" else path.lower()  # Windows paths are case-insensitive


class DocumentIndex:
    def __init__(self, db_path: str, embedder: Optional[Embedder], excludes: Iterable[str] = DEFAULT_EXCLUDES):
        self.index = Index(db_path, embedder)
        self.index.db.executescript(FILES_SCHEMA)
        self.excludes = tuple(excludes)

    def is_excluded(self, path: Path) -> bool:
        return any(fnmatch.fnmatch(part, pattern) for part in path.parts for pattern in self.excludes)

    def index_file(self, path: Path) -> str:
        """Bring one file up to date. Returns indexed, unchanged, removed, excluded or unsupported."""
        path = path.resolve()
        key = path.as_posix()
        if self.is_excluded(path):
            return "removed" if self.remove_file(path) else "excluded"
        if not path.is_file():
            return "removed" if self.remove_file(path) else "unchanged"
        stat = path.stat()
        row = self.index.db.execute("SELECT mtime, size, sha256 FROM files WHERE path = ?", (key,)).fetchone()
        if row and row[0] == stat.st_mtime and row[1] == stat.st_size:
            return "unchanged"
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        if row and row[2] == sha:
            self._save_state(key, stat, sha, None)
            return "unchanged"

        text = extract(path)
        if text is None or not text.strip():
            self.remove_file(path)
            return "unsupported"
        doc_id = "doc_" + hashlib.sha1(doc_key(key).encode()).hexdigest()[:12]
        file_type = path.suffix.lower().lstrip(".") or path.name.lower()
        records = [Record(id=f"{doc_id}_{c.index}", source="document", text=c.text,
                          metadata={"path": key, "heading": c.heading, "chunk": c.index, "file_type": file_type,
                                    "mtime": stat.st_mtime, "sha256": sha})
                   for c in chunk(text)]
        self.index.remove(self.index.ids_for_path(key))
        self.index.add(records)
        self._save_state(key, stat, sha, len(records))
        return "indexed"

    def _save_state(self, key: str, stat: os.stat_result, sha: str, chunks: Optional[int]) -> None:
        with self.index.db:
            if chunks is None:
                self.index.db.execute("UPDATE files SET mtime = ?, size = ? WHERE path = ?", (stat.st_mtime, stat.st_size, key))
            else:
                self.index.db.execute("INSERT OR REPLACE INTO files VALUES (?, ?, ?, ?, ?)",
                                      (key, stat.st_mtime, stat.st_size, sha, chunks))

    def remove_file(self, path: Path) -> bool:
        key = path.resolve().as_posix()
        ids = self.index.ids_for_path(key)
        self.index.remove(ids)
        with self.index.db:
            gone = self.index.db.execute("DELETE FROM files WHERE path = ?", (key,)).rowcount
        return bool(ids or gone)

    def remove_tree(self, folder: Path) -> int:
        prefix = folder.resolve().as_posix().rstrip("/") + "/"
        paths = [r[0] for r in self.index.db.execute("SELECT path FROM files WHERE substr(path, 1, ?) = ?",
                                                     (len(prefix), prefix))]
        for p in paths:
            self.remove_file(Path(p))
        return len(paths)

    def scan(self, folder: Path) -> Counter:
        """Index every file under folder and drop records for files that are gone."""
        folder = folder.resolve()
        seen, outcomes = set(), Counter()
        for root, dirs, files in os.walk(folder):
            dirs[:] = [d for d in dirs if not self.is_excluded(Path(root, d))]
            for name in files:
                path = Path(root, name)
                seen.add(path.resolve().as_posix())
                outcomes[self.index_file(path)] += 1
        prefix = folder.as_posix().rstrip("/") + "/"
        for (stored,) in self.index.db.execute("SELECT path FROM files WHERE substr(path, 1, ?) = ?",
                                               (len(prefix), prefix)).fetchall():
            if stored not in seen:
                self.remove_file(Path(stored))
                outcomes["removed"] += 1
        return outcomes

    def search_documents(self, query: str, k: int = 5, path_prefix: Optional[str] = None,
                         file_type: Optional[str] = None) -> list[Hit]:
        filters = {}
        if path_prefix:
            filters["path_prefix"] = Path(path_prefix).resolve().as_posix()
        if file_type:
            filters["file_type"] = file_type
        return self.index.search(query, sources=["document"], filters=filters, k=k)

    def get_document(self, path: str, start_chunk: int = 0, end_chunk: Optional[int] = None) -> Optional[str]:
        """Indexed text of a file, or of chunks start_chunk..end_chunk. None for files that aren't indexed,
        so this can't read anything outside the watched folders."""
        key = Path(path).resolve().as_posix()
        rows = self.index.db.execute(
            "SELECT text, json_extract(metadata, '$.chunk') AS n FROM records"
            " WHERE json_extract(metadata, '$.path') = ? ORDER BY n", (key,)).fetchall()
        if not rows:
            return None
        end = len(rows) - 1 if end_chunk is None else end_chunk
        return "\n\n".join(text for text, n in rows if start_chunk <= n <= end)

    def stats(self) -> dict:
        files, chunks = self.index.db.execute("SELECT count(*), coalesce(sum(chunks), 0) FROM files").fetchone()
        return {"files": files, "chunks": chunks}
