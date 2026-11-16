"""KAN-128: smoke Model 1 tagging, interviewer, generate_runbook and ask through the router.

With a local model served behind the router this script runs those four callers,
checks they return valid output, and records seconds per stage. Without a
reachable router it skips cleanly (exit 0) so weekly CI can always invoke it.
Pass ``--require-model`` to fail instead of skipping (local manual runs).
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
SAMPLE = REPO / "data" / "samples" / "schema_v1_sessions" / "mock-docker-build.events.jsonl"


def router_url() -> str:
    return os.environ.get("ROUTER_URL", "http://localhost:8000").rstrip("/")


def router_ready(timeout_s: float = 2.0) -> tuple[bool, str]:
    url = router_url() + "/health"
    try:
        with urllib.request.urlopen(url, timeout=timeout_s) as r:
            body = json.loads(r.read().decode() or "{}")
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError) as e:
        return False, f"router not reachable at {url}: {e}"
    if isinstance(body, dict) and body.get("ok") is False:
        return False, f"router unhealthy: {body}"
    return True, "ok"


def _time(label: str, fn):
    t0 = time.perf_counter()
    out = fn()
    return {"stage": label, "seconds": round(time.perf_counter() - t0, 3), "ok": True, "detail": out}


def stage_tag() -> str:
    from contracts import loads_session, validate_session
    from understanding.modelio import Guarded
    from understanding.modelio.router import RouterModel
    from understanding.streaming import annotate_session

    header, events = loads_session(SAMPLE.read_text(encoding="utf-8"))
    anns, _ = annotate_session(Guarded(RouterModel()), header, events)
    errs = validate_session(header, events + anns)
    if errs:
        raise RuntimeError("validate_session: " + "; ".join(errs[:3]))
    return f"{len(anns)} annotations"


def stage_interview() -> str:
    from contracts import loads_session
    from understanding.interview.core import questions
    from understanding.modelio import Guarded
    from understanding.modelio.router import RouterModel

    header, events = loads_session(SAMPLE.read_text(encoding="utf-8"))
    qs = questions(header, events, model=Guarded(RouterModel()))
    if not qs:
        Guarded(RouterModel()).complete(
            "interview", [], "Ask one short why-question about a failed docker build."
        )
        return "no chains; model complete ok"
    return f"{len(qs)} questions"


def stage_runbook() -> str:
    if str(REPO / "knowledge") not in sys.path:
        sys.path.insert(0, str(REPO / "knowledge"))
    from llm import router_complete
    from sessions.adapter import load_event_sessions
    from sessions.tools import SessionTools

    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / SAMPLE.name
        shutil.copy(SAMPLE, dest)
        tools = SessionTools(load_event_sessions(Path(tmp)))
        book = tools.generate_runbook(
            "Build the docker image", complete=router_complete("generate_artifact")
        )
    if book is None:
        raise RuntimeError("generate_runbook returned None")
    steps = getattr(book, "steps", None) or []
    return f"runbook steps={len(steps)}"


def stage_ask() -> str:
    if str(REPO / "knowledge") not in sys.path:
        sys.path.insert(0, str(REPO / "knowledge"))
    from agent.ask import ask
    from agent.knowledge import Knowledge
    from llm import router_complete
    from sessions.mock import load_sessions

    with tempfile.TemporaryDirectory() as tmp:
        k = Knowledge(str(Path(tmp) / "k.db"), None, load_sessions())
        ans = ask(k, "why could nginx not load the certificate?", complete=router_complete("qa"))
    if not getattr(ans, "text", None):
        raise RuntimeError("ask returned empty text")
    return f"answered_by={ans.answered_by}"


STAGES = (
    ("model1_tagging", stage_tag),
    ("interviewer", stage_interview),
    ("generate_runbook", stage_runbook),
    ("ask", stage_ask),
)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    out_path = None
    if "--out" in argv:
        out_path = Path(argv[argv.index("--out") + 1])
    require = "--require-model" in argv

    ready, reason = router_ready()
    report: dict = {"router_url": router_url(), "ready": ready, "reason": reason, "stages": []}
    if not ready:
        report["skipped"] = True
        if out_path:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"KAN-128 smoke: SKIP ({reason})")
        return 1 if require else 0

    for name, fn in STAGES:
        try:
            report["stages"].append(_time(name, fn))
        except Exception as e:
            report["stages"].append({"stage": name, "ok": False, "error": str(e)})
            if out_path:
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            print(f"KAN-128 smoke: FAIL at {name}: {e}", file=sys.stderr)
            return 1

    report["skipped"] = False
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for s in report["stages"]:
        print(f"{s['stage']}: {s['seconds']}s ({s['detail']})")
    print("KAN-128 smoke: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())