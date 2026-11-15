"""python -m artifacts.postmortem [SESSION] [-o out.md] [--json]

SESSION is a session file, or a session id in the session store
($AUTODOCS_SESSIONS, else ~/.autodocs/sessions; contracts/store.py). Without
it, the most recently finished session in the store.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from contracts import read_session
from contracts import store as session_store

from .core import postmortems, render


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m artifacts.postmortem")
    p.add_argument("session", nargs="?", help="session file or id (default: the newest in the session store)")
    p.add_argument("-o", "--output", type=Path)
    p.add_argument("--json", action="store_true", help="structured reports instead of Markdown")
    a = p.parse_args(argv)
    try:
        a.session = session_store.find(a.session)
    except FileNotFoundError as e:
        print(str(e), file=sys.stderr)
        return 2
    try:
        header, events = read_session(a.session)
    except (OSError, ValueError) as e:
        print(f"error: {a.session.name}: {e}", file=sys.stderr)
        return 2
    if header.get("_skipped_lines"):
        print(f"warning: {a.session.name}: skipped {header['_skipped_lines']} damaged line(s)", file=sys.stderr)
    if "version" not in (header.get("redaction") or {}):
        print("refusing: session was not scrubbed (no redaction block)", file=sys.stderr)
        return 1
    reports = postmortems(header, events)
    if a.json:
        text = json.dumps(reports, indent=2, ensure_ascii=False) + "\n"
    elif reports:
        text = "\n".join(render(r)[0] for r in reports)
    else:
        text = f"No incidents found in {header['id']}.\n"
    if a.output:
        a.output.write_text(text, encoding="utf-8")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
