"""Checks for the terminal hints (KAN-100). Run them on your own machine, from knowledge/.

    python -m copilot.checks usefulness                       # labeled failures: the right hint, or the right silence?
    python -m copilot.checks latency                          # time from request to hint on the mock sessions
    python -m copilot.checks latency --events 10000 --live    # a big store, with capture appending as it does live

latency exits 1 if the 95th percentile is over the target. It measures the API. The hook adds a fork and curl
(about 15 ms on Linux), and the shell's own capture hooks, if any, run on top of that.
"""
import argparse
import http.client
import json
import statistics
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Optional

from sessions.mock import load_sessions
from sessions.tools import SessionTools

from .api import HintServer, RateLimit
from .hints import Hinter
from .live import LiveSessions

TARGET_MS = 200
CASES = Path(__file__).with_name("usefulness_cases.json")
HEADER = {"type": "session", "schema": "events-v1", "origin": "mock", "started": "2026-01-01T00:00:00+00:00",
          "provenance": {"source": "check", "consent": "synthetic", "license": "CC0-1.0"},
          "redaction": {"version": "synthetic", "replaced": {}}}


def run_usefulness(cases: list[dict], hinter: Hinter) -> dict:
    """Each case is a failure, with the text a good hint must contain, or none if it should stay silent."""
    rows = []
    for case in cases:
        hint = hinter.hint(case["command"], case["exit_code"], cwd=case.get("cwd"), columns=400, error=case.get("error", ""))
        expected = case.get("expect")
        ok = (hint is None) if expected is None else (hint is not None and expected in hint.text)
        rows.append({**case, "hint": hint.text if hint else None, "ok": ok})
    helpful = [r for r in rows if r.get("expect")]
    silent = [r for r in rows if not r.get("expect")]
    shown = [r for r in rows if r["hint"]]
    return {
        "rows": rows,
        "fixed_before_got_the_right_hint": (sum(r["ok"] for r in helpful), len(helpful)),
        "stayed_silent_when_it_should": (sum(r["ok"] for r in silent), len(silent)),
        "hints_shown_that_were_right": (sum(r["ok"] for r in shown), len(shown)),
    }


def write_sessions(folder: Path, events: int, per_session: int = 50) -> str:
    """Synthetic sessions of failures and fixes. Returns a failing command that one of them fixed."""
    n = 0
    for s in range(max(events // per_session, 1)):
        lines = [json.dumps({**HEADER, "id": f"check-{s}"})]
        for i in range(per_session // 3 + 1):
            tool = f"tool{s}x{i}"
            for command, code, output in ((f"{tool} --run", 1, f"error: {tool} needs a config file"),
                                          (f"touch {tool}.conf", 0, ""), (f"{tool} --run", 0, "done")):
                n += 1
                lines.append(json.dumps({"type": "command", "id": f"c{n}", "t": float(n), "t_end": n + 0.5, "duration": 0.5,
                                         "command": command, "cwd": "/srv", "exit_code": code, "output": output,
                                         "output_truncated": False}))
        path = folder / f"s{s}" / "session.events.jsonl"
        path.parent.mkdir(parents=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return "tool0x0 --run"


def measure(port: int, command: str, runs: int, before_each=None) -> list[float]:
    timings = []
    body = f"command={command.replace(' ', '+')}&exit_code=1&cwd=%2Fsrv&columns=120"
    for _ in range(runs):
        if before_each:
            before_each()
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        started = time.perf_counter()
        connection.request("POST", "/hint", body=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
        response = connection.getresponse()
        response.read()
        timings.append((time.perf_counter() - started) * 1000)
        if response.status != 200:
            raise RuntimeError(f"expected a hint, got status {response.status}")
    return timings


def run_latency(events: Optional[int], live: bool, runs: int) -> dict:
    """Milliseconds from request to hint, through the real API."""
    with tempfile.TemporaryDirectory() as folder:
        before_each = None
        if events:
            root = Path(folder)
            command = write_sessions(root, events)
            started = time.perf_counter()
            store = LiveSessions(root)
            load_ms = (time.perf_counter() - started) * 1000
            hinter = Hinter(store.tools, live=store)
            count = len(store.tools.events)
            if live:
                capturing = root / "now" / "live.events.jsonl"
                (root / "now" / ".spool").mkdir(parents=True)  # what a running capture looks like from outside
                capturing.write_text(json.dumps({**HEADER, "id": "now"}) + "\n", encoding="utf-8")
                appended = [0]

                def before_each():  # what capture's daemon does for each finished command
                    appended[0] += 1
                    n = appended[0]
                    with capturing.open("a", encoding="utf-8") as f:
                        f.write(json.dumps({"type": "command", "id": f"c{n}", "t": float(n), "t_end": n + 0.5, "duration": 0.5,
                                            "command": f"echo {n}", "cwd": "/srv", "exit_code": 0, "output": str(n),
                                            "output_truncated": False}) + "\n")
        else:
            load_ms = 0.0
            events_loaded = load_sessions()
            hinter = Hinter(SessionTools(events_loaded))
            command = "sudo nginx -t"
            count = len(events_loaded)
        with HintServer(hinter, port=0, rate=RateLimit(0, 0)) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                timings = measure(server.server_address[1], command, runs, before_each)
            finally:
                server.shutdown()
    timings.sort()
    return {"events": count, "live": live, "runs": runs, "load_ms": round(load_ms),
            "p50_ms": round(statistics.median(timings), 1), "p95_ms": round(timings[int(len(timings) * 0.95) - 1], 1),
            "max_ms": round(timings[-1], 1), "target_ms": TARGET_MS}


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m copilot.checks", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="check", required=True)
    sub.add_parser("usefulness", help="labeled failures on the mock sessions")
    latency = sub.add_parser("latency", help="time from request to hint")
    latency.add_argument("--events", type=int, help="use this many synthetic events instead of the mock sessions")
    latency.add_argument("--live", action="store_true", help="with --events: append to a live file before each request")
    latency.add_argument("--runs", type=int, default=50)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(errors="replace")

    if args.check == "usefulness":
        result = run_usefulness(json.loads(CASES.read_text(encoding="utf-8")), Hinter(SessionTools(load_sessions())))
        for row in result["rows"]:
            said = row["hint"][:90] if row["hint"] else "(silent)"
            print(f"{'ok  ' if row['ok'] else 'FAIL'}  {row['command'][:44]:44}  exit {row['exit_code']:<3}  {said}")
        print()
        for name in ("fixed_before_got_the_right_hint", "stayed_silent_when_it_should", "hints_shown_that_were_right"):
            print(f"{name.replace('_', ' ')}: {result[name][0]} of {result[name][1]}")
        return 0 if all(r["ok"] for r in result["rows"]) else 1

    result = run_latency(args.events, args.live, args.runs)
    print(json.dumps(result))
    return 0 if result["p95_ms"] <= TARGET_MS else 1


if __name__ == "__main__":
    sys.exit(main())
