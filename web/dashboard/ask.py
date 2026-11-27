"""The Ask screen's link to search (KAN-114).

The dashboard needs only the standard library. Search lives in knowledge/ (Group 6) and needs
pydantic, so it is imported on first use, and the Ask screen says what to install if that fails.

Sessions come from the dashboard's own folder and are re-read when a file changes, so a session
captured while the dashboard runs can be found without a restart. Documents come from --docs
folders. Each result knows which session file and step it came from, so the screen can link there.
"""

from __future__ import annotations

import os
import re
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path


KNOWLEDGE = next(p for p in Path(__file__).resolve().parents if (p / "knowledge" / "agent").is_dir()) / "knowledge"
MAX_QUESTION = 500
EMBEDDERS = ("none", "hash", "bge-small", "granite-small")
KINDS = ("terminal_event", "file_edit", "document")


class AskUnavailable(Exception):
    """Search can't run here; the message says what to do about it."""


@dataclass
class Source:
    number: int
    kind: str  # document | terminal_event | file_edit
    title: str  # the command, the edited file, or the document's section
    where: str  # "session id, time" or the document's path
    excerpt: str
    href: str | None = None  # the step in Session review, or the document's page with this section marked
    last_changed: str | None = None  # documents: the session that last changed the file
    summary: str = ""  # what the tagger or a reviewer said about this step
    exit_code: int | None = None  # commands: shown only when it failed


@dataclass
class Reply:
    question: str
    sources: list[Source] = field(default_factory=list)
    text: str = ""  # the model's answer; empty when the sources are plain search results
    model_tried: bool = False  # a model was asked, whether or not its answer was usable


@dataclass
class Row:
    """One record of the index, as the Records screen lists it."""
    record_id: str
    kind: str  # document | terminal_event | file_edit
    title: str
    where: str
    href: str | None = None  # the step in Session review, or the document's page with this section marked
    exit_code: int | None = None
    mistake: str = ""  # the kind of mistake the step was tagged with, "" when none
    summary: str = ""


# The record list's sortable columns: the SQL each one orders by, ascending first. "outcome" puts the steps
# that failed or were tagged a mistake first when ascending.
_PROBLEM = ("(COALESCE(json_extract(metadata, '$.exit_code'), 0) != 0 OR json_extract(metadata, '$.notes.mistake') IS NOT NULL"
            " OR EXISTS (SELECT 1 FROM json_each(records.metadata, '$.tags') WHERE value = 'mistake'))")
SORTS = {
    "kind": ["source"],
    "record": ["lower(COALESCE(json_extract(metadata, '$.command'), json_extract(metadata, '$.heading'), "
               "json_extract(metadata, '$.path'), id))"],
    "from": ["lower(COALESCE(json_extract(metadata, '$.session_id'), json_extract(metadata, '$.path')))",
             "json_extract(metadata, '$.ts')"],
    "outcome": [f"NOT {_PROBLEM}"],
}


def parse_sort(text: str) -> list[tuple[str, bool]]:
    """``"from,-outcome"`` -> [("from", False), ("outcome", True)]: at most two known columns, each once;
    a leading minus flips that column. Anything else is dropped."""
    out: list[tuple[str, bool]] = []
    for part in (text or "").split(",")[:2]:
        desc, key = part.startswith("-"), part.lstrip("-")
        if key in SORTS and key not in [k for k, _ in out]:
            out.append((key, desc))
    return out


@dataclass
class Listing:
    counts: dict[str, int] = field(default_factory=dict)  # records per kind, before any filter
    sessions: list[str] = field(default_factory=list)
    total: int = 0  # records matching the filter
    rows: list[Row] = field(default_factory=list)


@dataclass
class Detail:
    row: Row
    text: str  # the indexed text, in full
    metadata: dict


@dataclass
class Document:
    """One document as the index holds it (KAN-154): every section search can return, in the file's order."""
    path: str  # inside its --docs folder, never the machine's full path
    file_type: str
    sections: list[tuple[int, str, str]] = field(default_factory=list)  # (section number, heading or "", indexed text)


def document_href(record_id: str, chunk) -> str:
    """A document section's place on its document page."""
    from urllib.parse import quote

    return f"/document?id={quote(record_id)}" + (f"#c{chunk}" if isinstance(chunk, int) else "")


def _when(timestamp: str | None) -> str:
    return (timestamp or "")[:16].replace("T", " ")


def _without_goal(excerpt: str, goal: str) -> str:
    """The excerpt minus the goal text the index appends after the output, even when the excerpt cuts it short."""
    body = excerpt.removesuffix("...").rstrip()
    for length in range(len(goal), 7, -1):
        if body.endswith(goal[:length]):
            body = body[:-length].rstrip()
            return body + (" ..." if length < len(goal) and body else "")
    return excerpt


class Asker:
    def __init__(self, sessions_dir: Path, docs: list[Path] | None = None, embedder: str = "none", answers: bool = False):
        self.sessions_dir = Path(sessions_dir)
        self.docs = [Path(d) for d in docs or []]
        self.embedder = embedder
        self.answers = answers
        self.lock = threading.Lock()  # one SQLite connection, so one search at a time
        self._knowledge = None

    def _load(self):
        """Build the index on first use: the documents once, the sessions through a live view."""
        if self._knowledge is not None:
            return
        if str(KNOWLEDGE) not in sys.path:
            sys.path.insert(0, str(KNOWLEDGE))
        try:
            from agent.ask import ask
            from agent.knowledge import Knowledge
            from copilot.live import LiveSessions
            from idr.zones import Zones
            from llm import router_complete
            from search.embed import FastEmbedder, HashEmbedder
        except ImportError as e:
            raise AskUnavailable(f"Ask needs the search packages ({e.name} is missing). "
                                 "Install them with: pip install -r knowledge/requirements.txt") from None
        embedder = {"none": lambda: None, "hash": HashEmbedder}.get(self.embedder, lambda: FastEmbedder(self.embedder))()
        folders = tuple(d.resolve() for d in self.docs if d.is_dir())
        knowledge = Knowledge(":memory:", embedder, [], Zones(include=folders) if folders else None)
        for folder in folders:
            knowledge.documents.scan(folder)
        self._live = LiveSessions(self.sessions_dir, index=knowledge.documents.index)
        cloud_only = os.getenv("CLOUD_ONLY") == "true"
        self._ask = ask
        self._complete = (router_complete("qa", local_only=not cloud_only, require_cloud=cloud_only)
                          if self.answers else None)
        self._knowledge = knowledge

    def _href(self, record_id: str) -> str | None:
        """The step's place in Session review, if its file is one the dashboard serves."""
        from urllib.parse import quote

        session_id, _, event_id = record_id.rpartition("#")
        found = self._live.current.get(session_id)
        # The same rule the /session/ route applies: any finished file under the folder, sub-folders
        # included (the session store keeps one per capture).
        # Symlinks whose real location is outside the folder are not served (generator.session_files), so never linked.
        from .generator import session_files, session_name

        try:
            if not found or found[0].resolve() not in {p.resolve() for p in session_files(self.sessions_dir)}:
                return None
        except (OSError, RuntimeError):
            return None
        return f"/session/{quote(session_name(self.sessions_dir, found[0]))}?step={quote(event_id)}#detail"

    def _source(self, c) -> Source:
        if c.source == "document":
            path = Path(c.path or "")
            base = next((d.resolve() for d in self.docs if d.is_dir() and path.is_relative_to(d.resolve())), None)
            shown = path.relative_to(base).as_posix() if base else path.name
            # The title is the section heading, so the excerpt starts after it and its Markdown marker.
            excerpt = re.sub(r"^#+\s*", "", c.excerpt).removeprefix(c.heading or "").strip()
            return Source(c.number, c.source, c.heading or path.name, shown, excerpt,
                          document_href(c.record_id, c.chunk), c.last_changed)
        event = self._knowledge.sessions.by_id.get(c.record_id)
        title = c.command if c.source == "terminal_event" else f"Edit {c.path}"
        # The indexed text is the command, its output and its goal. The title already says the command and the
        # summary says the goal, so the excerpt keeps only what the terminal printed.
        if c.source == "terminal_event":
            excerpt = c.excerpt.removeprefix(c.command or "").strip()
        else:  # a file edit is indexed as "edit <path>" and its diff; drop that and the diff's two file lines
            excerpt = re.sub(r"^--- \S+ \+\+\+ \S+ ", "", c.excerpt.removeprefix(f"edit {c.path}").strip())
        excerpt = _without_goal(excerpt, " > ".join(event.goal_path) if event else "")
        return Source(c.number, c.source, title or c.citation, f"{c.session_id}, {_when(c.timestamp)}", excerpt,
                      self._href(c.record_id), summary=(event.notes.get("summary", "") if event else ""),
                      exit_code=c.exit_code if c.source == "terminal_event" else None)

    # -- Records screen (KAN-23): the same index, listed instead of searched ---------------------

    def _shown_path(self, path: str) -> str:
        """A document's path as the screens show it: inside its --docs folder, never the machine's full path."""
        p = Path(path or "")
        base = next((d.resolve() for d in self.docs if d.is_dir() and p.is_relative_to(d.resolve())), None)
        return p.relative_to(base).as_posix() if base else p.name

    def _row(self, record_id: str, kind: str, metadata: dict) -> Row:
        if kind == "document":
            shown = self._shown_path(metadata.get("path", ""))
            return Row(record_id, kind, str(metadata.get("heading") or shown), shown,
                       document_href(record_id, metadata.get("chunk")))
        notes = metadata.get("notes") if isinstance(metadata.get("notes"), dict) else {}
        title = str(metadata.get("command") or "") if kind == "terminal_event" else f"Edit {metadata.get('path', '')}"
        code = metadata.get("exit_code")
        tags = metadata.get("tags") if isinstance(metadata.get("tags"), list) else []
        return Row(record_id, kind, title or record_id, f"{metadata.get('session_id', '')}, {_when(metadata.get('ts'))}",
                   self._href(record_id), code if isinstance(code, int) and kind == "terminal_event" else None,
                   str(notes.get("mistake") or ("mistake" if "mistake" in tags else "")), str(notes.get("summary") or ""))

    def _refresh(self):
        self._load()
        self._knowledge.sessions = self._live.refresh()
        return self._knowledge.documents.index.db

    def browse(self, kind: str = "", session: str = "", mistakes: bool = False, contains: str = "",
               offset: int = 0, limit: int = 50, sort: list[tuple[str, bool]] | None = None) -> Listing:
        """A page of the index's records: in ``sort`` order (see SORTS), then the default order, oldest
        session step first and documents by path."""
        import json

        with self.lock:
            db = self._refresh()
            counts = dict(db.execute("SELECT source, count(*) FROM records GROUP BY source").fetchall())
            sessions = [r[0] for r in db.execute(
                "SELECT DISTINCT json_extract(metadata, '$.session_id') FROM records WHERE source != 'document' ORDER BY 1") if r[0]]
            where, params = [], []
            if kind in KINDS:
                where.append("source = ?")
                params.append(kind)
            if session:
                where.append("json_extract(metadata, '$.session_id') = ?")
                params.append(session)
            if mistakes:
                where.append("EXISTS (SELECT 1 FROM json_each(records.metadata, '$.tags') WHERE value = 'mistake')")
            if contains:
                where.append("instr(lower(text), lower(?)) > 0")
                params.append(contains[:MAX_QUESTION])
            clause = (" WHERE " + " AND ".join(where)) if where else ""
            total = db.execute("SELECT count(*) FROM records" + clause, params).fetchone()[0]
            chosen = "".join(f"{expr}{' DESC' if desc else ''}, " for key, desc in (sort or []) if key in SORTS
                             for expr in SORTS[key])  # fixed SQL from SORTS, never text from the address
            found = db.execute(
                "SELECT id, source, metadata FROM records" + clause + " ORDER BY " + chosen + "source = 'document', "
                "json_extract(metadata, '$.session_id'), json_extract(metadata, '$.ts'), json_extract(metadata, '$.path'), "
                "json_extract(metadata, '$.chunk'), rowid LIMIT ? OFFSET ?", [*params, max(1, limit), max(0, offset)]).fetchall()
            rows = [self._row(rid, source, json.loads(meta)) for rid, source, meta in found]
        return Listing(counts, sessions, total, rows)

    def record(self, record_id: str) -> Detail | None:
        """One record in full, or None when the index has no record with that id."""
        import json

        with self.lock:
            db = self._refresh()
            found = db.execute("SELECT source, text, metadata FROM records WHERE id = ?", (record_id,)).fetchone()
            if found is None:
                return None
            metadata = json.loads(found[2])
            row = self._row(record_id, found[0], metadata)
        if found[0] == "document":  # never show where the folder is on this machine
            metadata = {**metadata, "path": row.where}
        return Detail(row, found[1], metadata)

    def document(self, record_id: str) -> Document | None:
        """The whole document one of its sections belongs to, or None when the index has no such section.
        The text is what was indexed, so the page shows exactly what search read, and no file is opened here."""
        import json

        with self.lock:
            db = self._refresh()
            found = db.execute("SELECT metadata FROM records WHERE id = ? AND source = 'document'", (record_id,)).fetchone()
            if found is None:
                return None
            metadata = json.loads(found[0])
            path = metadata.get("path", "")
            rows = db.execute(
                "SELECT text, metadata FROM records WHERE source = 'document' AND json_extract(metadata, '$.path') = ? "
                "ORDER BY json_extract(metadata, '$.chunk'), rowid", (path,)).fetchall()
        sections = []
        for n, (text, meta) in enumerate(rows):
            meta = json.loads(meta)
            chunk = meta.get("chunk")
            sections.append((chunk if isinstance(chunk, int) else n, str(meta.get("heading") or ""), text))
        return Document(self._shown_path(path), str(metadata.get("file_type") or ""), sections)

    def ask(self, question: str) -> Reply:
        question = " ".join(question.split())[:MAX_QUESTION]
        if not question:
            return Reply("")
        with self.lock:
            self._load()
            self._knowledge.sessions = self._live.refresh()
        answer = self._ask(self._knowledge, question, complete=self._complete, lock=self.lock)
        with self.lock:
            sources = [self._source(c) for c in answer.citations]
        return Reply(question, sources, answer.text if answer.answered_by == "model" else "", bool(self._complete))
