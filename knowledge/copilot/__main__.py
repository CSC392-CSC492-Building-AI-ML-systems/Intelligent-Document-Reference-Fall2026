"""Terminal copilot commands (KAN-98).

    python -m copilot serve [--port 8766]                      # the local API the shell hook calls
    python -m copilot check "sudo nginx -t" --exit 1           # what hint would this failure get?
    python -m copilot --sessions runs/ serve                   # real sessions instead of the mock ones
"""
import argparse
import logging
import sys
from pathlib import Path
from typing import Optional

from sessions.adapter import load_events
from sessions.tools import SessionTools

from .api import DEFAULT_PORT, HintServer
from .hints import Hinter

log = logging.getLogger("copilot")


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m copilot", description=__doc__.split("\n")[0])
    parser.add_argument("--sessions", type=Path, help="folder of *.events.jsonl files (default: the mock sessions)")
    sub = parser.add_subparsers(dest="action", required=True)
    serve = sub.add_parser("serve", help="run the local API the shell hook calls")
    serve.add_argument("--port", type=int, default=DEFAULT_PORT)
    check = sub.add_parser("check", help="print the hint a failure would get")
    check.add_argument("command")
    check.add_argument("--exit", type=int, default=1, dest="exit_code")
    check.add_argument("--cwd")
    check.add_argument("--columns", type=int, default=100)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(asctime)s %(name)s %(message)s")
    sys.stdout.reconfigure(errors="replace")

    hinter = Hinter(SessionTools(load_events(args.sessions)))
    if args.action == "check":
        hint = hinter.hint(args.command, args.exit_code, cwd=args.cwd, columns=args.columns)
        print(hint.text if hint else "No hint.")
        return 0

    with HintServer(hinter, args.port) as server:
        log.info("listening on http://127.0.0.1:%s", server.server_address[1])
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
