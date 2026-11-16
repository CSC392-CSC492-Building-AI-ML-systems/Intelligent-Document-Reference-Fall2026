"""Terminal copilot commands (KAN-98, KAN-99).

    python -m copilot serve [--port 8768]                      # the local API the shell hook calls
    python -m copilot check "sudo nginx -t" --exit 1           # what hint would this failure get?
    python -m copilot --sessions runs/ serve                   # real sessions, picked up as capture writes them
"""
import argparse
import logging
import sys
from pathlib import Path
from typing import Optional

from sessions.adapter import default_session_dir
from sessions.mock import load_sessions

from .api import DEFAULT_PORT, MIN_GAP_S, SAME_HINT_GAP_S, HintServer, RateLimit
from .hints import Hinter
from .live import LiveSessions

log = logging.getLogger("copilot")


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m copilot", description=__doc__.split("\n")[0])
    parser.add_argument("--sessions", type=Path, help="folder of session files (default: the session store, $AUTODOCS_SESSIONS or ~/.autodocs/sessions, else the mock sessions)")
    sub = parser.add_subparsers(dest="action", required=True)
    serve = sub.add_parser("serve", help="run the local API the shell hook calls")
    serve.add_argument("--port", type=int, default=DEFAULT_PORT)
    serve.add_argument("--min-gap", type=float, default=MIN_GAP_S, help="seconds between any two hints")
    serve.add_argument("--same-hint-gap", type=float, default=SAME_HINT_GAP_S, help="seconds before the same fix is suggested again")
    check = sub.add_parser("check", help="print the hint a failure would get")
    check.add_argument("command")
    check.add_argument("--exit", type=int, default=1, dest="exit_code")
    check.add_argument("--cwd")
    check.add_argument("--columns", type=int, default=100)
    check.add_argument("--error", help="the command's error output, if you have it")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(asctime)s %(name)s %(message)s")
    sys.stdout.reconfigure(errors="replace")

    # with no --sessions: the session store, watched even before it exists (the mock sessions until then)
    if args.sessions is not None:
        live = LiveSessions(args.sessions)
    else:
        live = LiveSessions(default_session_dir(), fallback=load_sessions())
    hinter = Hinter(live.tools, live=live)
    if args.action == "check":
        hint = hinter.hint(args.command, args.exit_code, cwd=args.cwd, columns=args.columns, error=args.error)
        print(hint.text if hint else "No hint.")
        return 0

    with HintServer(hinter, args.port, RateLimit(args.min_gap, args.same_hint_gap)) as server:
        log.info("listening on http://127.0.0.1:%s", server.server_address[1])
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
