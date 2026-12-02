"""Human review of tags (KAN-39).

  python -m understanding.review list    [SESSION] [--unreviewed] [--mistakes] [--json]
  python -m understanding.review correct SESSION.events.jsonl ANNOTATION --author HANDLE --set summary="..." --set mistake=typo
  python -m understanding.review accept  SESSION.events.jsonl ANNOTATION [ANNOTATION ...] --author HANDLE

SESSION is a session file or a session id in the session store (``python -m capture.live list`` shows them);
``list`` with none takes the newest session in the store (KAN-169).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from contracts import store as session_store

from .core import ReviewError, accept, load, make_corrections, rows


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m understanding.review")
    sub = p.add_subparsers(dest="cmd", required=True)
    ls = sub.add_parser("list")
    ls.add_argument("session", nargs="?", help="session file or id (default: the newest in the session store)")
    ls.add_argument("--unreviewed", action="store_true")
    ls.add_argument("--mistakes", action="store_true")
    ls.add_argument("--json", action="store_true")
    co = sub.add_parser("correct")
    co.add_argument("session", help="session file, or a session id in the store")
    co.add_argument("annotation")
    co.add_argument("--author", required=True)
    co.add_argument("--set", action="append", default=[], metavar="FIELD=VALUE", required=True)
    ac = sub.add_parser("accept")
    ac.add_argument("session", help="session file, or a session id in the store")
    ac.add_argument("annotations", nargs="+")
    ac.add_argument("--author", required=True)
    a = p.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        a.session = session_store.find(a.session)
    except FileNotFoundError as e:
        print(str(e), file=sys.stderr)
        return 2

    try:
        if a.cmd == "list":
            h, events = load(a.session)
            if h.get("_skipped_lines"):
                print(f"warning: {a.session.name}: skipped {h['_skipped_lines']} damaged line(s)", file=sys.stderr)
            items = rows(events, unreviewed=a.unreviewed, mistakes=a.mistakes)
            if a.json:
                print(json.dumps(items, indent=2, ensure_ascii=False))
            else:
                for r in items:
                    flag = "✓" if r["reviewed"] else " "
                    mark = f"MISTAKE({r['mistake']}) " if r["mistake"] not in (None, "none") else ""
                    print(f"[{flag}] {r['id']:>5} on {r['target']:<5} {mark}{r['result'] or '?':<8} {r['event'] or ''}")
                    print(f"        goal: {r['goal']}  ·  {r['summary']}")
                print(f"{len(items)} annotation(s)")
            return 0
        if a.cmd == "correct":
            changes = {}
            for item in a.set:
                if "=" not in item:
                    raise ReviewError(f"--set needs FIELD=VALUE, got {item!r}")
                k, v = item.split("=", 1)
                changes[k.strip()] = v
            written = make_corrections(a.session, a.annotation, changes, a.author)
        else:
            written = [ev for ann in a.annotations for ev in accept(a.session, ann, a.author)]
    except ReviewError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"appended {len(written)} correction(s): " + ", ".join(f"{w['id']} {w['field']}" for w in written))
    return 0


if __name__ == "__main__":
    sys.exit(main())
