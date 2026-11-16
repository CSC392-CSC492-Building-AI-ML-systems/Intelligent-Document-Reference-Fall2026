"""The Ask screen's link to search (KAN-114).

The dashboard needs only the standard library. Search lives in knowledge/ (Group 6) and needs
pydantic, so it is imported on first use, and the Ask screen says what to install if that fails.

Sessions come from the dashboard's own folder and are re-read when a file changes, so a session
captured while the dashboard runs can be found without a restart. Documents come from --docs
folders. Each result knows which session file and step it came from, so the screen can link there.
"""

from __future__ import annotations

import re
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path


KNOWLEDGE = next(p for p in Path(__file__).resolve().parents if (p / "knowledge" / "agent").is_dir()) / "knowledge"
MAX_QUESTION = 500
EMBEDDERS = ("none", "hash", "bge-small", "granite-small")


class AskUnavailable(Exception):
    """Search can't run here; the message says what to do about it."""


@dataclass
class Source:
    number: int
    kind: str  # document | terminal_event | file_edit
    title: str  # the command, the edited file, or the document's section
    where: str  # "session id, time" or the document's path
    excerpt: str
    href: str | None = None  # the step in Session review; None for a document
    last_changed: str | None = None  # documents: the session that last changed the file
    summary: str = ""  # what the tagger or a reviewer said about this step
    exit_code: int | None = None  # commands: shown only when it failed


@dataclass
class Reply:
    question: str
    sources: list[Source] = field(default_factory=list)
    text: str = ""  # the model's answer; empty when the sources are plain search results
    model_tried: bool = False  # a model was asked, whether or not its answer was usable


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
        self._ask, self._complete = ask, (router_complete("qa") if self.answers else None)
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
            return Source(c.number, c.source, c.heading or path.name, shown, excerpt, None, c.last_changed)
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
