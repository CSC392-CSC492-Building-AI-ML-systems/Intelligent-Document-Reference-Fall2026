"""Real-model smoke test (KAN-128): every model caller through the router to a served model.

    python -m evals.real_model                      # router at $ROUTER_URL, default http://localhost:8000
    python -m evals.real_model --router http://localhost:8000 --out runs/kan128-smoke.json
    python -m evals.real_model --require-model      # exit 1 instead of skipping when there is no model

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
* ``model0``: Model 0's boundary service (KAN-50, ``$MODEL0_URL``, default
  http://127.0.0.1:8081) decides every chunk of the sample session. Every answer must be in
  Model 0's format for that chunk's timestamp. Model 0 isn't behind the router, so this stage
  runs without one, and is skipped when the service, or the model behind it, isn't up.

A stage passes when the model's output was used. A fallback (template questions,
recorded commands, search results) is a failure here, even though the product still
works, because the point is that the model's output is valid. Seconds per stage are
recorded. Every call is ``local_only``: nothing goes to a cloud model.

With no router, or a router whose local model doesn't answer, every router stage is skipped
with the reason and the exit status is 0, so the weekly job (KAN-110) can run it on any
machine (``--require-model`` makes that exit 1). Exit status is 1 if a stage failed.
The report goes to ``--out`` (default ``data/private/real_model/summary.json``); the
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
DEFAULT_OUT = ROOT / "data" / "private" / "real_model" / "summary.json"
GOAL = "Serve the site on port 8080 instead of 80"
QUESTION = "Why did sudo nginx -t fail after changing the listen port?"
PROBE_TIMEOUT_S = 120.0  # the first call can load the model


class Skip(Exception):
    """This stage can't run on this machine; the message says why."""


def _paths() -> None:
    for p in (ROOT, ROOT / "runtime", ROOT / "knowledge"):
        if str(p) not in sys.path:
            sys.path.append(str(p))


def router_url() -> str:
    return os.environ.get("ROUTER_URL", "http://localhost:8000").rstrip("/")


def router_ready(timeout_s: float = 5.0, url: str | None = None) -> tuple[bool, str]:
    """(True, "ok") if the router's /health answers, else (False, why not)."""
    url = (url or router_url()).rstrip("/")
    try:
        import httpx
    except ImportError:
        return False, "httpx is not installed (runtime/requirements.txt)"
    try:
        r = httpx.get(url + "/health", timeout=timeout_s)
        r.raise_for_status()
        r.json()
    except (httpx.HTTPError, ValueError) as e:
        return False, f"no router at {url} ({type(e).__name__})"
    return True, "ok"


def probe(router_url: str) -> str | None:
    """None if the router answers and its local model does; otherwise why not."""
    ready, reason = router_ready(url=router_url)
    if not ready:
        return reason
    import httpx

    local = _local_model(router_url)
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
        try:
            k.documents.scan(DOCS)
            answer = ask(k, QUESTION, complete=_router_complete("qa"))
        finally:
            k.documents.index.db.close()  # Windows can't remove the folder while the database is open
    return {"ok": answer.answered_by == "model", "answered_by": answer.answered_by,
            "citations": len(answer.citations), "answer": answer.text[:600]}


def model0_url() -> str:
    return os.environ.get("MODEL0_URL", "http://127.0.0.1:8081").rstrip("/")


def _model0_chunks() -> list:
    """The sample session as Parser 0 chunks: the prompt, what was typed, what was printed.

    Timestamps are the session's seconds with two decimals, the way Parser 0 writes them."""
    from model0.prompt import Chunk

    _, events = _session()
    chunks = []
    for e in events:
        if e["type"] != "command":
            continue
        t = float(e["t"])
        chunks.append(Chunk("system_output", f"{max(t - 0.5, 0):.2f}", f"demo@box:{e.get('cwd') or '~'}$ "))
        chunks.append(Chunk("user_input", f"{t:.2f}", e["command"] + "\n"))
        if e.get("output"):
            chunks.append(Chunk("system_output", f"{t + 0.5:.2f}", e["output"]))
    return chunks


def stage_model0(router_url: str) -> dict:
    """Model 0 boundary decisions from the served model (KAN-50), at ``$MODEL0_URL``.

    Model 0 isn't behind the router (it is its own service), so this stage runs even when the
    router is down. It passes when the service answers every chunk of the sample session in
    Model 0's format, for that chunk's timestamp. Whether each decision is right is the
    benchmark's job (evals.bench), not this smoke test's."""
    import httpx

    from model0.client import Model0Client
    from model0.prompt import WINDOW

    url = model0_url()
    client = Model0Client(url, timeout_s=PROBE_TIMEOUT_S)
    try:
        try:
            health = client.health()
        except (httpx.HTTPError, ValueError) as e:
            raise Skip(f"no Model 0 service at {url} ({type(e).__name__})")
        if not health.get("backend_ready"):
            raise Skip(f"the Model 0 service at {url} has no model behind it ({health.get('backend')} not ready)")
        chunks = _model0_chunks()
        decisions, errors, ms = [], [], []
        for i, target in enumerate(chunks):
            try:
                d = client.boundary(chunks[max(0, i + 1 - WINDOW):i + 1], recording_id="smoke")
            except httpx.HTTPStatusError as e:
                errors.append(f"{target.timestamp}: HTTP {e.response.status_code}")
                continue
            except httpx.HTTPError as e:
                errors.append(f"{target.timestamp}: {type(e).__name__}")
                continue
            if d.get("timestamp") != target.timestamp or d.get("label") not in ("new event", "old event"):
                errors.append(f"{target.timestamp}: answer {d.get('timestamp')!r} {d.get('label')!r}")
                continue
            decisions.append((target, d))
            ms.append(float(d.get("latency_ms") or 0))
    finally:
        client.close()
    typed = [d for c, d in decisions if c.kind == "user_input"]
    ms.sort()
    return {"ok": bool(decisions) and not errors, "model": health.get("model"), "quant": health.get("quant"),
            "chunks": len(chunks), "decisions": len(decisions), "new_events": sum(d["new_event"] for _, d in decisions),
            "commands_marked_new": sum(d["new_event"] for d in typed), "commands": len(typed),
            "errors": errors[:5], "median_ms": ms[len(ms) // 2] if ms else None, "max_ms": ms[-1] if ms else None}


STAGES: list[tuple[str, Callable[[str], dict]]] = [
    ("model1_tagging", stage_model1_tagging),
    ("interviewer", stage_interviewer),
    ("generate_runbook", stage_generate_runbook),
    ("ask", stage_ask),
    ("model0", stage_model0),
]


NO_ROUTER = {"model0"}  # stages that don't go through the router


def run(router_url: str, out: Path, only: list[str] | None = None) -> dict:
    _paths()
    os.environ["ROUTER_URL"] = router_url  # RouterClient() in every caller reads it
    stages = [(n, f) for n, f in STAGES if not only or n in only]
    summary: dict[str, Any] = {"router": router_url, "router_url": router_url, "model0_url": model0_url(),
                               "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "stages": {}}
    why_not = probe(router_url)
    summary.update(ready=why_not is None, reason=why_not or "ok", skipped=why_not is not None,
                   model=None if why_not else _local_model(router_url))
    for name, fn in stages:
        if why_not and name not in NO_ROUTER:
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
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return summary


def _local_model(router_url: str) -> str | None:
    import httpx

    try:
        return httpx.get(router_url.rstrip("/") + "/health", timeout=5).json().get("local_model")
    except (httpx.HTTPError, ValueError):
        return None


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m evals.real_model", description=__doc__.split("\n\n")[0])
    p.add_argument("--router", default=None, help="router URL (default $ROUTER_URL, else http://localhost:8000)")
    p.add_argument("--model0", default=None, help="Model 0 service URL (default $MODEL0_URL, else http://127.0.0.1:8081)")
    p.add_argument("--out", type=Path, default=DEFAULT_OUT, help="JSON report path")
    p.add_argument("--require-model", action="store_true", help="exit 1 instead of skipping when there is no model")
    p.add_argument("--stage", action="append", choices=[n for n, _ in STAGES], help="run only this stage (repeatable)")
    a = p.parse_args(argv)
    if a.model0:
        os.environ["MODEL0_URL"] = a.model0
    summary = run(a.router or router_url(), a.out, a.stage)
    print(f"router {summary['router']}, model {summary['model'] or '-'}")
    for name, s in summary["stages"].items():
        detail = s.get("reason") or s.get("error") or ""
        secs = f" {s['seconds']:.1f} s" if "seconds" in s else ""
        print(f"  {s['status']:7} {name}{secs}{'  ' + detail if detail else ''}")
    print(f"results: {a.out}")
    failed = any(s["status"] == "failed" for s in summary["stages"].values())
    if summary["skipped"]:
        print(f"KAN-128 smoke: SKIP ({summary['reason']})")
        return 1 if a.require_model or failed else 0
    return 1 if failed else 0
