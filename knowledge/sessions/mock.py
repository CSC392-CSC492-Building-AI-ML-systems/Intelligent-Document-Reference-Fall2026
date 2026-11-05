"""Loads the mock terminal sessions in data/samples/mock_events/ (KAN-89).

    python -m sessions.mock            # from knowledge/: one line per session

Each event becomes a Record the search engine can index. The format is
described in data/samples/mock_events/README.md.
"""
import json
from pathlib import Path

from .events import Event

MOCK_DIR = Path(__file__).resolve().parents[2] / "data" / "samples" / "mock_events"


def load_sessions(directory: Path = MOCK_DIR) -> list[Event]:
    """Every event from every session file, in session order then time order."""
    events = []
    for path in sorted((directory / "sessions").glob("*.json")):
        session = json.loads(path.read_text(encoding="utf-8"))
        for raw in session["events"]:
            events.append(Event(session_id=session["session_id"], **raw))
    return sorted(events, key=lambda e: (e.session_id, e.ts))


def load_answer_key(directory: Path = MOCK_DIR) -> dict:
    return json.loads((directory / "answer_key.json").read_text(encoding="utf-8"))


if __name__ == "__main__":
    by_session: dict[str, list[Event]] = {}
    for event in load_sessions():
        by_session.setdefault(event.session_id, []).append(event)
    for session_id, events in by_session.items():
        mistakes = sum(e.is_mistake for e in events)
        print(f"{session_id}: {len(events)} events, {mistakes} mistakes")
