"""Real-model smoke test (KAN-128): every model caller through the router to a served model.

    python -m evals.model_smoke                     # router at $ROUTER_URL, default http://localhost:8000
    python -m evals.model_smoke --router http://localhost:8000 --out data/private/model_smoke

Start a local model (llama.cpp's ``llama-server``, or Ollama or vLLM; ``LOCAL_BASE_URL``)
and the router in front of it (runtime/README.md) first. Each stage sends its real
prompts through the router to that model and checks the reply the way the product does:

* ``model1_tagging``: live annotation with Model 1 (``understanding.modelio.router.model1``,
  KAN-127) on a sample session. Every reply must match the AnnotationStandard reply schema.
* ``interviewer``: the "why?" interviewer's rephrasing (``understanding.interview``).
  A rephrasing the interviewer's own checks accept counts; a rejected one falls back to
  the template.
* ``generate_runbook``: ``knowledge`` writes a runbook for a recorded goal. The reply
  must be a numbered list (``written_by: model``).
* ``ask``: ``knowledge`` answers a question over the sample documents and the session.
  The answer must cite a source (``answered_by: model``).
* ``model0``: skipped until Model 0 is served (KAN-50).

A stage passes when the model's output was used. A fallback (template questions,
recorded commands, search results) is a failure here, even though the product still
works, because the point is that the model's output is valid. Seconds per stage are
recorded. Every call is ``local_only``: nothing goes to a cloud model.

With no router, or a router whose local model doesn't answer, every stage is skipped
with the reason and the exit status is 0, so the weekly job (KAN-110) can run it on any
machine. Exit status is 1 if a stage failed. Results go to ``<out>/summary.json``; the
inputs are synthetic samples, but replies are kept under the gitignored ``data/private/``.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
SAMPLES = ROOT / "data" / "samples"
SESSION = SAMPLES / "schema_v1_sessions" / "mock-nginx-port.events.jsonl"
DOCS = SAMPLES / "docs"
DEFAULT_OUT = ROOT / "data" / "private" / "model_smoke"
GOAL = "Serve the site on port 8080 instead of 80"
QUESTION = "Why did sudo nginx -t fail after changing the listen port?"
PROBE_TIMEOUT_S = 120.0  # the first call can load the model


class Skip(Exception):
    """This stage can't run on this machine; the message says why."""


def _paths() -> None:
    for p in (ROOT, ROOT / "runtime", ROOT / "knowledge"):
        if str(p) not in sys.path:
            sys.path.append(str(p))


def probe(router_url: str) -> str | None:
    """None if the router answers and its local model does; otherwise why not."""
    try:
        import httpx
    except ImportError:
        return "httpx is not installed (runtime/requirements.txt)"
    try:
        r = httpx.get(router_url.rstrip("/") + "/health", timeout=5)
        r.raise_for_status()
        local = r.json().get("local_model")
    except (httpx.HTTPError, ValueError) as e:
        return f"no router at {router_url} ({type(e).__name__})"
    try:
        r = httpx.post(router_url.rstrip("/") + "/v1/chat/completions", timeout=PROBE_TIMEOUT_S,
                       json={"messages": [{"role": "user", "content": "Reply with the word OK."}],
                             "task": "qa", "local_only": True, "max_tokens": 8, "temperature": 0})
    except httpx.HTTPError as e:
        return f"the router's local model ({local}) didn't answer ({type(e).__name__})"
    if r.status_code != 200:
        return f"the router's local model ({local}) didn't answer (HTTP {r.status_code})"
    return None


class Recording:
    """Wraps a model; keeps each reply so the stage can check it."""

    def __init__(self, model: Any) -> None:
        self.model = model
        self.replies: list[str] = []
        self.errors: list[str] = []

    def complete(self, task: str, evidence_ids: list[str], prompt: str) -> str:
        try:
            reply = self.model.complete(task, evidence_ids, prompt)
        except Exception as e:
            self.errors.append(type(e).__name__)
            raise
        self.replies.append(reply)
        return reply


def _session() -> tuple[dict, list[dict]]:
    from contracts import loads_session

    return loads_session(SESSION.read_text(encoding="utf-8"))


def stage_model1_tagging(router_url: str) -> dict:
    from jsonschema import Draft202012Validator

    from contracts import validate_session
    from understanding.modelio import Guarded
    from understanding.modelio.router import MODEL1_NAME, annotation_reply_schema, model1
    from understanding.streaming import annotate_session

    header, events = _session()
    raw = [e for e in events if e["type"] in ("command", "file_edit", "resize")]
    rec = Recording(model1())
    anns, sa = annotate_session(Guarded(rec), header, raw, model_name=MODEL1_NAME)
    check = Draft202012Validator(annotation_reply_schema())
    bad = 0
    for reply in rec.replies:
        start, end = reply.find("{"), reply.rfind("}")
        try:
            obj = json.loads(reply[start:end + 1]) if start != -1 else None
        except ValueError:
            obj = None
        bad += obj is None or any(True for _ in check.iter_errors(obj))
    problems = validate_session(header, raw + anns)
    ok = bool(rec.replies) and not bad and not rec.errors and not problems and sa.refused == 0
    return {"ok": ok, "calls": len(rec.replies) + len(rec.errors), "annotations": len(anns),
            "replies_not_matching_schema": bad, "errors": rec.errors, "session_problems": problems[:5],
            "refused_prompts": sa.refused, "goals": [a["goal"] for a in anns][:5]}


def stage_interviewer(router_url: str) -> dict:
    from understanding.interview.core import questions
    from understanding.modelio import Guarded
    from understanding.modelio.router import RouterModel

    header, events = _session()
    template = questions(header, events)
    if not template:
        raise Skip("the sample session has nothing to ask about")
    rec = Recording(RouterModel(local_only=True))
    asked = questions(header, events, model=Guarded(rec))
    accepted = sum(1 for a, t in zip(asked, template) if a["question"] != t["question"])
    return {"ok": accepted > 0 and not rec.errors, "questions": len(asked), "rephrased_by_model": accepted,
            "errors": rec.errors, "sample": [q["question"] for q in asked][:3]}


def _router_complete(task: str) -> Callable[[str], str]:
    from llm import router_complete  # knowledge/llm.py

    return router_complete(task, local_only=True)


def stage_generate_runbook(router_url: str) -> dict:
    from sessions.adapter import adapt
    from sessions.tools import SessionTools

    header, events = _session()
    tools = SessionTools(adapt(header, events))
    book = tools.generate_runbook(GOAL, complete=_router_complete("generate_artifact"))
    if book is None:
        return {"ok": False, "error": f"no recorded goal matches {GOAL!r}"}
    return {"ok": book.written_by == "model", "written_by": book.written_by, "steps": book.text[:600]}


def stage_ask(router_url: str) -> dict:
    from agent.ask import ask
    from agent.knowledge import Knowledge
    from search.embed import HashEmbedder
    from sessions.adapter import adapt

    header, events = _session()
    with tempfile.TemporaryDirectory() as tmp:
        k = Knowledge(str(Path(tmp) / "k.db"), HashEmbedder(), adapt(header, events))
        k.documents.scan(DOCS)
        answer = ask(k, QUESTION, complete=_router_complete("qa"))
    return {"ok": answer.answered_by == "model", "answered_by": answer.answered_by,
            "citations": len(answer.citations), "answer": answer.text[:600]}


def stage_model0(router_url: str) -> dict:
    raise Skip("Model 0 isn't served yet (KAN-50)")


STAGES: list[tuple[str, Callable[[str], dict]]] = [
    ("model1_tagging", stage_model1_tagging),
    ("interviewer", stage_interviewer),
    ("generate_runbook", stage_generate_runbook),
    ("ask", stage_ask),
    ("model0", stage_model0),
]


def run(router_url: str, out: Path, only: list[str] | None = None) -> dict:
    _paths()
    os.environ["ROUTER_URL"] = router_url  # RouterClient() in every caller reads it
    stages = [(n, f) for n, f in STAGES if not only or n in only]
    summary: dict[str, Any] = {"router": router_url, "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "stages": {}}
    why_not = probe(router_url)
    summary["model"] = None if why_not else _local_model(router_url)
    for name, fn in stages:
        if why_not:
            summary["stages"][name] = {"status": "skipped", "reason": why_not}
            continue
        t0 = time.perf_counter()
        try:
            result = fn(router_url)
            status = "passed" if result.pop("ok") else "failed"
            entry = {"status": status, **result}
        except Skip as e:
            entry = {"status": "skipped", "reason": str(e)}
        except Exception as e:  # noqa: BLE001 - a broken stage is a failed stage, the rest still run
            entry = {"status": "failed", "error": f"{type(e).__name__}: {e}"[:500]}
        entry["seconds"] = round(time.perf_counter() - t0, 2)
        summary["stages"][name] = entry
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return summary


def _local_model(router_url: str) -> str | None:
    import httpx

    try:
        return httpx.get(router_url.rstrip("/") + "/health", timeout=5).json().get("local_model")
    except (httpx.HTTPError, ValueError):
        return None


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m evals.model_smoke", description=__doc__.split("\n\n")[0])
    p.add_argument("--router", default=os.environ.get("ROUTER_URL", "http://localhost:8000"))
    p.add_argument("--out", type=Path, default=DEFAULT_OUT)
    p.add_argument("--stage", action="append", choices=[n for n, _ in STAGES], help="run only this stage (repeatable)")
    a = p.parse_args(argv)
    summary = run(a.router, a.out, a.stage)
    print(f"router {summary['router']}, model {summary['model'] or '-'}")
    for name, s in summary["stages"].items():
        detail = s.get("reason") or s.get("error") or ""
        secs = f" {s['seconds']:.1f} s" if "seconds" in s else ""
        print(f"  {s['status']:7} {name}{secs}{'  ' + detail if detail else ''}")
    print(f"results: {a.out / 'summary.json'}")
    return 1 if any(s["status"] == "failed" for s in summary["stages"].values()) else 0
