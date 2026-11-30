"""python -m artifacts.generate script|dockerfile [SESSION ...] [-o FILE] [--base IMAGE]

Each SESSION is a session file or a session id in the session store (``python -m capture.live list`` shows
them); with none, the newest session in the store (KAN-169).

Merges the sessions into a canonical procedure (procedures.canonical_procedure)
and renders it. Refuses sessions that weren't scrubbed.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from contracts import loads_session
from contracts import store as session_store
from understanding.procedures import canonical_procedure, make_run

from .core import to_dockerfile, to_script


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m artifacts.generate")
    p.add_argument("kind", choices=["script", "dockerfile"])
    p.add_argument("sessions", nargs="*", help="session files or ids (default: the newest in the session store)")
    p.add_argument("-o", "--output", type=Path)
    p.add_argument("--base", default=None,
                   help="base image (default: from the package manager the steps use, else ubuntu:24.04)")
    p.add_argument("--min-support", type=float, default=0.5)
    a = p.parse_args(argv)
    try:
        a.sessions = [session_store.find(ref) for ref in a.sessions or [None]]
    except FileNotFoundError as e:
        print(str(e), file=sys.stderr)
        return 2
    runs = []
    for f in a.sessions:
        h, evs = loads_session(f.read_text(encoding="utf-8"), strict=False)
        if "version" not in (h.get("redaction") or {}):
            print(f"refusing {f.name}: not scrubbed", file=sys.stderr)
            return 1
        runs.append(make_run(h, evs))
    proc = canonical_procedure(runs, a.min_support)
    title = "Procedure from " + ", ".join(r.session for r in runs)
    text = to_script(proc, title) if a.kind == "script" else to_dockerfile(proc, a.base, title)
    if a.output:
        a.output.parent.mkdir(parents=True, exist_ok=True)
        a.output.write_text(text, encoding="utf-8", newline="\n")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
