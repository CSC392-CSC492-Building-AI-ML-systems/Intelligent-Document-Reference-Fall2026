"""``python -m capture.live list``: what is in the session store (KAN-166).

One line per finished session, newest first: when it started, its id, how many commands it holds, how far it has
come (Scrubbed, Tagged, Reviewed, the same stages the dashboard shows) and where it came from. Under that, every
capture under ``<store>/live/`` that has not been stopped yet, with how many commands its scrubbed stream holds.

It reads only header lines and event types: no command, output or diff is printed.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from contracts import loads_session
from contracts import store as session_store


def _stage(events: list[dict]) -> str:
    """Reviewed once a person corrected or accepted a tag, Tagged once any step has one, else Scrubbed
    (every session in the store went through the scrubber on its way in)."""
    kinds = {e.get("type") for e in events}
    if "correction" in kinds:
        return "Reviewed"
    if "annotation" in kinds:
        return "Tagged"
    return "Scrubbed"


def _when(started: object) -> str:
    """``2025-10-09 08:53Z`` from the header's ISO time, or the text as it is when it doesn't parse."""
    if not isinstance(started, str):
        return "?"
    try:
        t = datetime.fromisoformat(started.replace("Z", "+00:00"))
    except ValueError:
        return started
    return t.strftime("%Y-%m-%d %H:%MZ") if t.utcoffset() is not None else t.strftime("%Y-%m-%d %H:%M")


def session_row(path: Path) -> dict:
    """What the list shows for one session file. A file that can't be read is a row that says so."""
    try:
        header, events = loads_session(path.read_text(encoding="utf-8", errors="replace"), strict=False)
    except (OSError, ValueError) as e:
        return {"file": path.name, "id": None, "error": type(e).__name__ if isinstance(e, OSError) else str(e)}
    prov = header.get("provenance") if isinstance(header.get("provenance"), dict) else {}
    return {
        "file": path.name,
        "id": header.get("id"),
        "started": header.get("started"),
        "origin": header.get("origin"),
        "commands": sum(e.get("type") == "command" for e in events),
        "stage": _stage(events),
        "source": prov.get("source"),
        "consent": prov.get("consent"),
    }


def live_row(folder: Path) -> dict:
    """A capture that has not been stopped: its folder, and the commands in its scrubbed stream so far."""
    stream = folder / session_store.LIVE_FILE
    commands = 0
    if stream.is_file():
        try:
            with stream.open(encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    try:
                        commands += json.loads(line).get("type") == "command"
                    except (ValueError, AttributeError):
                        continue
        except OSError:
            pass
    return {"folder": folder.name, "path": str(folder), "commands": commands,
            "spool": (folder / session_store.SPOOL).is_dir()}


def listing(store: Path) -> dict:
    sessions = [session_row(p) for p in session_store.finished_files(store)]
    sessions.sort(key=lambda r: r.get("started") or "", reverse=True)
    live_root = store / session_store.LIVE_DIR
    live = [live_row(d) for d in sorted(live_root.iterdir())] if live_root.is_dir() else []
    return {"store": str(store), "sessions": sessions, "capturing": live}


def render(data: dict) -> str:
    sessions, live = data["sessions"], data["capturing"]
    n = len(sessions)
    out = [f"Session store: {data['store']}  ({n} session{'' if n == 1 else 's'})"]
    if not sessions:
        out.append("  No sessions yet. Add one with `python -m capture.live import FILE.cast ...` or start a capture.")
    else:
        rows = [("STARTED", "SESSION", "COMMANDS", "STAGE", "SOURCE / CONSENT")]
        for r in sessions:
            if r.get("error"):
                rows.append(("?", r["file"], "", "unreadable", r["error"]))
                continue
            where = " / ".join(str(v) for v in (r["source"], r["consent"]) if v) or "-"
            rows.append((_when(r["started"]), str(r["id"]), str(r["commands"]), r["stage"], where))
        widths = [max(len(row[i]) for row in rows) for i in range(4)]
        for row in rows:
            cells = [row[0].ljust(widths[0]), row[1].ljust(widths[1]), row[2].rjust(widths[2]),
                     row[3].ljust(widths[3]), row[4]]
            out.append(("  " + "  ".join(cells)).rstrip())
    if live:
        out += ["", "Not stopped yet (stop with `python -m capture.live stop --dir PATH`):"]
        for r in live:
            out.append(f"  {r['path']}  {r['commands']} command{'' if r['commands'] == 1 else 's'} so far")
    return "\n".join(out)


def cmd_list(a) -> int:
    store = Path(a.store or session_store.default_dir()).expanduser()
    data = listing(store)
    print(json.dumps(data, indent=2) if a.json else render(data))
    return 0
