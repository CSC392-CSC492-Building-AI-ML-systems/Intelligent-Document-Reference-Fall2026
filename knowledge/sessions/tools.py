"""AutoDocs tools over terminal sessions (KAN-90): search_events and how_did_i_fix.

    python -m sessions.tools search "nginx certificate"              # from knowledge/
    python -m sessions.tools search "error" --tag mistake
    python -m sessions.tools fix "Peer authentication failed for user"
    python -m sessions.tools fix "Job for nginx.service failed" --command "sudo systemctl restart nginx"

They run on the mock sessions in data/samples/mock_events/ until real tagged
events arrive (KAN-91).
"""
import argparse
import re
import sys
from typing import Optional

from pydantic import BaseModel

from search.index import Index, words
from search.records import SECRET_TAGS, Hit
from sessions.mock import Event, load_sessions

# Share of the error's words a past mistake must contain to count as the same failure.
MIN_COVERAGE = 0.6
SESSION_SOURCES = ("terminal_event", "file_edit")
SUDO_OPTIONS_WITH_VALUE = {"-C", "-D", "-g", "-h", "-p", "-R", "-r", "-T", "-t", "-U", "-u"}


class Fix(BaseModel):
    mistake: Hit
    steps: list[Hit]
    success: Hit


def program(command: Optional[str]) -> str:
    """The program a command runs, past any VAR=value prefixes and sudo with its options."""
    parts = (command or "").split()
    while parts and re.match(r"\w+=", parts[0]):
        parts = parts[1:]
    if parts[:1] == ["sudo"]:
        parts = parts[1:]
        while parts and parts[0].startswith("-"):
            parts = parts[2:] if parts[0] in SUDO_OPTIONS_WITH_VALUE else parts[1:]
    return parts[0] if parts else ""


def as_hit(event: Event) -> Hit:
    return Hit.from_record(event.to_record())


class SessionTools:
    def __init__(self, events: list[Event], index: Optional[Index] = None):
        self.events = sorted(events, key=lambda e: (e.session_id, e.ts))
        self.by_id = {e.id: e for e in self.events}
        self.index = index or Index()
        # The index may be shared with documents and kept on disk, so it can hold events from an earlier run.
        self.index.remove(set(self.index.ids_for_sources(SESSION_SOURCES)) - set(self.by_id))
        self.index.add(e.to_record() for e in self.events)

    def search_events(self, query: str, k: int = 10, session_id: Optional[str] = None,
                      tags: Optional[list[str]] = None) -> list[Hit]:
        """Keyword search over commands, output, file edits and goal names."""
        filters: dict = {}
        if session_id:
            filters["session_id"] = session_id
        if tags:
            filters["tags"] = tags
        return self.index.search(query, sources=list(SESSION_SOURCES), filters=filters, k=k)

    def how_did_i_fix(self, error: str, command: Optional[str] = None) -> Optional[Fix]:
        """Find a past mistake with this error, then what fixed it: the next successResult in
        the same subgoal and the steps in between. None if it was never fixed."""
        wanted = set(words(error))
        if not wanted:
            return None
        candidates = []
        for hit in self.index.search(error, sources=["terminal_event"], k=50):
            event = self.by_id[hit.record_id]
            coverage = len(wanted & set(words(event.to_record().text))) / len(wanted)
            if event.is_mistake and coverage >= MIN_COVERAGE:
                candidates.append((event.command == command, coverage, hit.score, event.id))
        for *_, event_id in sorted(candidates, reverse=True):
            fix = self.fix_for(self.by_id[event_id])
            if fix:
                return fix
        return None

    def fix_for(self, mistake: Event) -> Optional[Fix]:
        """What fixed this mistake, or None if nothing later in its subgoal did."""
        later = [e for e in self.events if e.session_id == mistake.session_id
                 and e.goal_path == mistake.goal_path and e.ts > mistake.ts]
        success = next((e for e in later if "successResult" in e.tags), None)
        if success is None:  # untagged sessions: the next run of the same program that exited 0
            success = next((e for e in later if e.kind == "command" and e.exit_code == 0
                            and program(e.command) == program(mistake.command)), None)
        if success is None or not SECRET_TAGS.isdisjoint(success.tags):
            return None
        steps = [e for e in later if e.ts < success.ts and SECRET_TAGS.isdisjoint(e.tags)]
        return Fix(mistake=as_hit(mistake), steps=[as_hit(e) for e in steps], success=as_hit(success))


def describe(event: Event) -> str:
    return event.command if event.kind == "command" else f"edit {event.path}"


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m sessions.tools", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="tool", required=True)
    search = sub.add_parser("search", help="search_events: find past commands, output and edits")
    search.add_argument("query")
    search.add_argument("-k", type=int, default=5)
    search.add_argument("--session")
    search.add_argument("--tag", action="append", dest="tags")
    fix = sub.add_parser("fix", help="how_did_i_fix: how was this error fixed before?")
    fix.add_argument("error")
    fix.add_argument("--command")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(errors="replace")

    tools = SessionTools(load_sessions())
    if args.tool == "search":
        hits = tools.search_events(args.query, k=args.k, session_id=args.session, tags=args.tags)
        for n, hit in enumerate(hits, 1):
            tags = f"  [{', '.join(hit.metadata['tags'])}]" if hit.metadata.get("tags") else ""
            print(f"{n}. {hit.citation}{tags}\n   {' '.join(hit.excerpt.split())}")
        if not hits:
            print("No matching events.")
        return 0

    result = tools.how_did_i_fix(args.error, command=args.command)
    if result is None:
        print("No earlier fix found for that error.")
        return 1
    mistake = tools.by_id[result.mistake.record_id]
    print(f"Same failure in {result.mistake.citation}  ({' > '.join(mistake.goal_path)})")
    print(f"  FAILED  {mistake.command}   (exit {mistake.exit_code})")
    if mistake.notes.get("mistakeReason"):
        print(f"          why: {mistake.notes['mistakeReason']}")
    for step in result.steps:
        print(f"  then    {describe(tools.by_id[step.record_id])}")
    print(f"  WORKED  {describe(tools.by_id[result.success.record_id])}   ({result.success.citation})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
