"""Keeps a folder's documents in the search index (KAN-86, KAN-87).

For each file: if mtime and size match what's stored, skip it; if they differ
but the content hash matches, just update the stored stats; otherwise extract,
chunk and re-index it. Files that disappear are removed from the index.

Zones (idr/zones.py) decide which files may be indexed. Every change is recorded
for list_recent_changes, and CSV and JSON files keep their previous version, so
"what changed?" has an answer.
"""
import difflib
import hashlib
import json
import logging
import os
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel

from search.embed import Embedder
from search.index import STOPWORDS, Index, words
from search.records import Hit, Record

from .chunk import chunk
from .extract import DOCLING_SUFFIXES, ExtractCache, docling_available, extract
from .zones import Zones, is_inside

log = logging.getLogger(__name__)

MAX_FILE_BYTES = 200_000_000  # larger files are skipped, not read into memory
VERSIONED_TYPES = {"csv", "json"}
MAX_VERSION_CHARS = 1_000_000  # larger CSV and JSON files are indexed but keep no previous version
KEEP_CHANGES = 10  # per file
MAX_DIFF_LINES = 200
MAX_PREVIOUS_CHARS = 4000  # what a tool returns; the whole previous version stays in the index file
MARKDOWN_TYPES = {"md", "markdown", "mdx"}
# What people call a file type when that isn't its extension.
TYPE_WORDS = {
    "yml": "yaml", "md": "markdown", "htm": "html", "py": "python", "js": "javascript", "ts": "typescript",
    "sh": "shell script", "tsv": "tab-separated", "txt": "text", "doc": "word", "docx": "word", "xls": "excel",
    "xlsx": "excel spreadsheet", "pptx": "powerpoint slides", "jpg": "image photo", "jpeg": "image photo",
    "png": "image", "tif": "image scan", "tiff": "image scan", "bmp": "image",
}

FILES_SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    path TEXT PRIMARY KEY, mtime REAL NOT NULL, size INTEGER NOT NULL, sha256 TEXT NOT NULL, chunks INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS file_versions (path TEXT PRIMARY KEY, text TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS changes (
    id INTEGER PRIMARY KEY, path TEXT NOT NULL, change TEXT NOT NULL, at REAL NOT NULL, file_type TEXT NOT NULL,
    previous TEXT, diff TEXT
);
CREATE INDEX IF NOT EXISTS changes_at ON changes (at);
"""


class Change(BaseModel):
    path: str
    change: Literal["added", "changed", "deleted"]
    at: str  # when, in UTC
    file_type: str
    previous: Optional[str] = None  # CSV and JSON: the version before this change, cut to MAX_PREVIOUS_CHARS
    diff: Optional[str] = None  # CSV and JSON: what this change did


def label_for(path: Path, file_type: str, chunk_index: int, heading: Optional[str]) -> str:
    """Words to find a chunk by that may not be in its text: its section, and on the first chunk the file's name,
    folder and type. Only the first, so a long file doesn't fill the results when its name matches."""
    parts = [heading] if heading else []
    if chunk_index == 0:
        parts += [path.parent.name, path.name, TYPE_WORDS.get(file_type, "")]
    return " ".join(part for part in parts if part)


def doc_key(path: str) -> str:
    return path if os.sep == "/" else path.lower()  # Windows paths are case-insensitive


def file_type_of(path: Path) -> str:
    return path.suffix.lower().lstrip(".") or path.name.lower()


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def comparable(text: str, file_type: str) -> list[str]:
    """Lines to diff. JSON is pretty-printed first, so a one-line file still gives a useful diff."""
    if file_type == "json":
        try:
            text = json.dumps(json.loads(text), indent=2, sort_keys=True, ensure_ascii=False)
        except ValueError:
            pass
    return text.splitlines()


def diff_of(old: str, new: str, path: str, file_type: str) -> str:
    lines = difflib.unified_diff(comparable(old, file_type), comparable(new, file_type),
                                 f"{path} (previous)", path, lineterm="", n=1)
    return "\n".join(list(lines)[:MAX_DIFF_LINES])


class DocumentIndex:
    def __init__(self, db_path: str, embedder: Optional[Embedder], zones: Optional[Zones] = None,
                 extract_cache: Optional[ExtractCache] = None):
        self.index = Index(db_path, embedder)
        self.index.db.executescript(FILES_SCHEMA)
        self.zones = zones or Zones()
        self.extract_cache = extract_cache

    def apply_zones(self, zones: Zones) -> int:
        """Switch to these zones. Whatever they no longer cover leaves the index, with its versions and history.
        Returns how many files left."""
        self.zones = zones
        gone = [p for (p,) in self.index.db.execute("SELECT path FROM files") if not zones.covers(Path(p))]
        for path in gone:
            self.remove_file(Path(path), forget=True)
        for (path,) in self.index.db.execute("SELECT DISTINCT path FROM changes").fetchall():
            if not zones.covers(Path(path)):
                self._forget(path)
        return len(gone)

    def index_file(self, path: Path) -> str:
        """Bring one file up to date. Returns indexed, unchanged, removed, excluded, unsupported, too_large or error."""
        try:
            return self._index_file(Path(path).resolve())
        except OSError as exc:  # one unreadable file must not stop a scan or the watcher
            log.warning("could not read %s: %s", path, exc)
            return "error"

    def _index_file(self, path: Path) -> str:
        key = path.as_posix()
        if not self.zones.covers(path):
            return "removed" if self.remove_file(path, forget=True) else "excluded"
        if not path.is_file():
            return "removed" if self.remove_file(path) else "unchanged"
        stat = path.stat()
        row = self.index.db.execute("SELECT mtime, size, sha256, chunks FROM files WHERE path = ?", (key,)).fetchone()
        if row and row[0] == stat.st_mtime and row[1] == stat.st_size:
            return "unchanged"
        if stat.st_size > MAX_FILE_BYTES:
            self.remove_file(path)
            log.warning("skipping %s: larger than %d bytes", path, MAX_FILE_BYTES)
            return "too_large"
        sha = file_sha256(path)
        if row and row[2] == sha:
            self._save_state(key, stat, sha, None)
            return "unchanged"

        text = self._extract(path, sha)
        file_type = file_type_of(path)
        if (text is None or not text.strip()) and path.suffix.lower() in DOCLING_SUFFIXES and docling_available():
            text = f"{path.name} (no text could be read from this file)"  # a photo with no text can still be found by name
        if text is None or not text.strip():
            self.remove_file(path)
            # Remember it so it isn't read again until it changes, unless installing Docling would let us read it.
            if path.suffix.lower() not in DOCLING_SUFFIXES:
                self._save_state(key, stat, sha, 0)
            return "unsupported"
        doc_id = "doc_" + hashlib.sha1(doc_key(key).encode()).hexdigest()[:12]
        markdown = file_type in MARKDOWN_TYPES or path.suffix.lower() in DOCLING_SUFFIXES  # Docling writes Markdown
        records = [Record(id=f"{doc_id}_{c.index}", source="document", text=c.text,
                          label=label_for(path, file_type, c.index, c.heading),
                          metadata={"path": key, "heading": c.heading, "chunk": c.index, "file_type": file_type,
                                    "mtime": stat.st_mtime, "sha256": sha})
                   for c in chunk(text, markdown=markdown)]
        self.index.remove(self.index.ids_for_path(key))
        self.index.add(records)
        self._save_state(key, stat, sha, len(records))
        self._record_change(key, "added" if not row or not row[3] else "changed", stat.st_mtime, file_type, text)
        return "indexed"

    def _extract(self, path: Path, sha: str) -> Optional[str]:
        if self.extract_cache is None or path.suffix.lower() not in DOCLING_SUFFIXES:
            return extract(path)
        text = self.extract_cache.get(sha)
        if text is None:
            text = extract(path)
            if text is not None:
                self.extract_cache.put(sha, text)
        return text

    def _save_state(self, key: str, stat: os.stat_result, sha: str, chunks: Optional[int]) -> None:
        with self.index.db:
            if chunks is None:
                self.index.db.execute("UPDATE files SET mtime = ?, size = ? WHERE path = ?", (stat.st_mtime, stat.st_size, key))
            else:
                self.index.db.execute("INSERT OR REPLACE INTO files VALUES (?, ?, ?, ?, ?)",
                                      (key, stat.st_mtime, stat.st_size, sha, chunks))

    def _record_change(self, key: str, change: str, at: float, file_type: str, text: Optional[str]) -> None:
        """Note a change, and for CSV and JSON files what it replaced. text is None when the file was deleted."""
        row = self.index.db.execute("SELECT text FROM file_versions WHERE path = ?", (key,)).fetchone()
        previous = row[0] if row else None
        keep = text is not None and file_type in VERSIONED_TYPES and len(text) <= MAX_VERSION_CHARS
        diff = diff_of(previous, text, key, file_type) if previous is not None and keep else None
        with self.index.db:
            self.index.db.execute("INSERT INTO changes (path, change, at, file_type, previous, diff) VALUES (?, ?, ?, ?, ?, ?)",
                                  (key, change, at, file_type, previous, diff))
            if keep:
                self.index.db.execute("INSERT OR REPLACE INTO file_versions VALUES (?, ?)", (key, text))
            else:
                self.index.db.execute("DELETE FROM file_versions WHERE path = ?", (key,))
            self.index.db.execute("DELETE FROM changes WHERE path = ? AND id NOT IN"
                                  " (SELECT id FROM changes WHERE path = ? ORDER BY id DESC LIMIT ?)",
                                  (key, key, KEEP_CHANGES))

    def _forget(self, key: str) -> None:
        with self.index.db:
            self.index.db.execute("DELETE FROM changes WHERE path = ?", (key,))
            self.index.db.execute("DELETE FROM file_versions WHERE path = ?", (key,))

    def remove_file(self, path: Path, forget: bool = False) -> bool:
        """Drop a file's records. forget also drops its history, for files that are excluded rather than deleted."""
        path = path.resolve()
        key = path.as_posix()
        ids = self.index.ids_for_path(key)
        self.index.remove(ids)
        with self.index.db:
            row = self.index.db.execute("SELECT chunks FROM files WHERE path = ?", (key,)).fetchone()
            gone = self.index.db.execute("DELETE FROM files WHERE path = ?", (key,)).rowcount
        if forget:
            self._forget(key)
        elif row and row[0]:
            self._record_change(key, "deleted", time.time(), file_type_of(path), None)
        return bool(ids or gone)

    def remove_tree(self, folder: Path) -> int:
        prefix = folder.resolve().as_posix().rstrip("/") + "/"
        paths = [r[0] for r in self.index.db.execute("SELECT path FROM files WHERE substr(path, 1, ?) = ?",
                                                     (len(prefix), prefix))]
        for p in paths:
            self.remove_file(Path(p))
        return len(paths)

    def scan(self, folder: Path) -> Counter:
        """Index every file under folder and drop records for files that are gone. If the folder or part of it
        can't be read, nothing is dropped: an unmounted disk must not wipe its records."""
        folder = Path(folder).resolve()
        outcomes: Counter = Counter()
        if not folder.is_dir():
            log.warning("not scanning %s: no such folder", folder)
            outcomes["missing"] += 1
            return outcomes
        unreadable = []
        seen = set()
        for root, dirs, files in os.walk(folder, onerror=unreadable.append):
            dirs[:] = [d for d in dirs if not self.zones.is_excluded(Path(root, d))]
            for name in files:
                path = Path(root, name)
                target = path.resolve()
                if path.is_symlink() and not is_inside(target, folder):  # a link out of the folder
                    outcomes["excluded"] += 1
                    continue
                seen.add(target.as_posix())
                outcomes[self.index_file(path)] += 1
        for error in unreadable:
            log.warning("could not list %s: %s", error.filename, error)
        if unreadable:
            return outcomes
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
        """Indexed text of a file, or of chunks start_chunk..end_chunk. None for files that aren't indexed or
        aren't covered by the zones, so this can't read anything outside them."""
        resolved = Path(path).resolve()
        if not self.zones.covers(resolved):
            return None
        rows = self.index.db.execute(
            "SELECT text, json_extract(metadata, '$.chunk') AS n FROM records"
            " WHERE json_extract(metadata, '$.path') = ? ORDER BY n", (resolved.as_posix(),)).fetchall()
        if not rows:
            return None
        end = len(rows) - 1 if end_chunk is None else end_chunk
        return "\n\n".join(text for text, n in rows if start_chunk <= n <= end)

    def list_recent_changes(self, since: str, query: Optional[str] = None, path_prefix: Optional[str] = None,
                            file_type: Optional[str] = None, limit: int = 20) -> list[Change]:
        """Changes since a date or time (ISO 8601; no zone means local time), newest first. With a query, changes
        whose path or diff has more of its words come first, and those with none are left out."""
        try:
            after = datetime.fromisoformat(since).timestamp()
        except ValueError as exc:
            raise ValueError(f"since must be a date like 2026-11-01, not {since!r}") from exc
        sql = "SELECT path, change, at, file_type, previous, diff FROM changes WHERE at >= ?"
        params: list = [after]
        if file_type:
            sql += " AND file_type = ?"
            params.append(file_type.lower().lstrip("."))
        rows = self.index.db.execute(sql + " ORDER BY at DESC, id DESC", params).fetchall()
        if path_prefix:
            prefix = Path(path_prefix).resolve()
            rows = [r for r in rows if is_inside(r[0], prefix)]
        if query:
            wanted = set(words(query)) - STOPWORDS or set(words(query))
            scored = [(len(wanted & set(words(f"{r[0]} {r[5] or ''}"))), r) for r in rows]
            rows = [r for score, r in sorted(scored, key=lambda s: s[0], reverse=True) if score]
        return [Change(path=path, change=change, at=datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                       file_type=kind, previous=previous[:MAX_PREVIOUS_CHARS] if previous else None, diff=diff)
                for path, change, at, kind, previous, diff in rows[:limit]]

    def stats(self) -> dict:
        files, chunks = self.index.db.execute(
            "SELECT count(*), coalesce(sum(chunks), 0) FROM files WHERE chunks > 0").fetchone()
        return {"files": files, "chunks": chunks}
