"""Model 0 boundary service: ``POST /boundary`` and ``GET /health`` on 127.0.0.1:8081.

    python -m model0                       # from runtime/, after runtime/serve/model0.sh is up
    python -m model0 --port 8081 --host 127.0.0.1
    python -m model0 --backend light       # no llama.cpp and no GPU: model0/light.py answers in under a millisecond

Request: ``{"window": [{"kind": "user_input"|"system_output", "timestamp": "12.40", "text": "..."}],
"recording_id": "optional"}``, the last 1..15 chunks in time order; the last one is classified.
Answer: ``{"timestamp", "new_event", "score", "label", "model", "quant", "window", "latency_ms"}``.
``score`` is the model's probability of "new" (from llama.cpp's token probabilities), or null if
the server did not report them.

Privacy: chunk text comes from real recordings, so nothing here logs it. The log line has sizes and
milliseconds only, like the router's decision log.
"""

from __future__ import annotations

import argparse
import logging
import math
import os
import sys
import time
from dataclasses import dataclass, replace
from typing import Any, Protocol

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from model0.config import Model0Settings
from model0.prompt import KINDS, WINDOW, Chunk, build_prompt, parse_reply, reply_grammar

DEFAULT_PORT = 8081
BACKENDS = ("llama", "light")
log = logging.getLogger("model0")


@dataclass(frozen=True)
class Decision:
    timestamp: str
    new_event: bool
    score: float | None


class Classifier(Protocol):
    """What the service needs from a backend. ``backend`` names it in /health and in answers."""

    backend: str

    def classify(self, prompt: str, timestamp: str) -> Decision: ...

    def ready(self) -> bool: ...


class BackendError(RuntimeError):
    """The backend could not be reached or did not answer."""


class LlamaServerClassifier:
    """Model 0 in a llama.cpp server: greedy, and constrained to ``<timestamp>, new|old event``."""

    backend = "llama.cpp"

    def __init__(self, base_url: str, timeout_s: float = 120.0, transport: httpx.BaseTransport | None = None) -> None:
        self._http = httpx.Client(base_url=base_url, timeout=timeout_s, transport=transport)

    def classify(self, prompt: str, timestamp: str) -> Decision:
        body = {
            "prompt": prompt,
            "grammar": reply_grammar(timestamp),
            "n_predict": 24,
            "temperature": 0.0,
            "cache_prompt": True,
            "n_probs": 5,
        }
        try:
            r = self._http.post("/completion", json=body)  # router-exempt: Model 0 boundary classifier
            r.raise_for_status()
            data = r.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise BackendError(f"llama.cpp server failed: {type(exc).__name__}") from exc
        ts, new_event = parse_reply(str(data.get("content", "")))
        return Decision(ts, new_event, new_probability(data.get("completion_probabilities")))

    def ready(self) -> bool:
        try:
            return self._http.get("/health", timeout=5).status_code == 200
        except httpx.HTTPError:
            return False


def new_probability(probs: Any) -> float | None:
    """P("new") / (P("new") + P("old")) at the first generated token where the two labels compete.

    llama.cpp lists the top candidates of each generated token (``top_logprobs``, or ``probs`` in
    older servers). Returns None when neither label shows up, rather than guessing."""
    if not isinstance(probs, list):
        return None
    for step in probs:
        if not isinstance(step, dict):
            continue
        found: dict[str, float] = {}
        for cand in step.get("top_logprobs") or step.get("probs") or []:
            token = str(cand.get("token", cand.get("tok_str", ""))).strip().lower()
            if token in ("new", "old") and token not in found:
                p = math.exp(cand["logprob"]) if "logprob" in cand else cand.get("prob")
                if isinstance(p, (int, float)):
                    found[token] = float(p)
        if found:
            total = found.get("new", 0.0) + found.get("old", 0.0)
            return round(found.get("new", 0.0) / total, 6) if total > 0 else None
    return None


class ChunkIn(BaseModel):
    kind: str = Field(pattern="^(" + "|".join(KINDS) + ")$")
    timestamp: str = Field(pattern=r"^\d+(\.\d+)?$")
    text: str = ""
    xml: bool = False  # text is already XML-escaped (straight out of Parser 0)


class BoundaryIn(BaseModel):
    window: list[ChunkIn] = Field(min_length=1, max_length=WINDOW)
    recording_id: str | None = None


def create_app(classifier: Classifier, settings: Model0Settings) -> FastAPI:
    app = FastAPI(title="AutoDocs Model 0 boundary service")

    @app.get("/health")
    def health() -> dict[str, Any]:
        ready = classifier.ready()
        return {"status": "ok" if ready else "unavailable", "backend": classifier.backend, "backend_ready": ready,
                "model": settings.model, "quant": settings.quant, "window": WINDOW}

    @app.post("/boundary")
    def boundary(req: BoundaryIn) -> dict[str, Any]:
        window = [Chunk(c.kind, c.timestamp, c.text, c.xml) for c in req.window]
        target = window[-1]
        prompt = build_prompt(window)
        t0 = time.perf_counter()
        try:
            # a backend that reads the window itself (model0.light) is given it; the others get the prompt
            by_window = getattr(classifier, "classify_window", None)
            decision = by_window(window) if by_window else classifier.classify(prompt, target.timestamp)
        except BackendError as exc:
            raise HTTPException(503, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(502, "Model 0 answered outside its format") from exc
        ms = round((time.perf_counter() - t0) * 1000, 1)
        if decision.timestamp != target.timestamp:
            raise HTTPException(502, "Model 0 answered for a different timestamp")
        log.info("boundary window=%d prompt_chars=%d new_event=%s ms=%.1f",
                 len(window), len(prompt), decision.new_event, ms)
        return {"timestamp": decision.timestamp, "new_event": decision.new_event, "score": decision.score,
                "label": "new event" if decision.new_event else "old event", "model": settings.model,
                "quant": settings.quant, "backend": classifier.backend, "window": len(window), "latency_ms": ms}

    return app


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m model0", description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1", help="loopback only (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--backend", choices=BACKENDS, default=None,
                        help="llama: the fine-tuned Phi-4 in a llama.cpp server (default). light: the built-in "
                             "window-shape classifier, no model server and no GPU. Also $MODEL0_BACKEND")
    args = parser.parse_args(argv)
    if args.host not in ("127.0.0.1", "::1", "localhost"):
        print(f"--host {args.host}: the Model 0 service has no authentication and binds loopback only", file=sys.stderr)
        return 2
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    classifier, settings = build_backend(args.backend or os.environ.get("MODEL0_BACKEND", "llama"))
    uvicorn.run(create_app(classifier, settings), host=args.host, port=args.port, log_level="warning")
    return 0


def build_backend(name: str) -> tuple[Classifier, Model0Settings]:
    """The classifier for ``--backend`` and the labels its answers carry, so a result always says
    which model produced it: the light backend never reports itself as the fine-tuned Phi-4."""
    settings = Model0Settings.from_env()
    if name == "light":
        from model0.light import LightClassifier

        light = LightClassifier()
        return light, replace(settings, model=light.model.version, quant="none")
    if name != "llama":
        raise ValueError(f"unknown Model 0 backend {name!r}: use one of {', '.join(BACKENDS)}")
    return LlamaServerClassifier(settings.llama_url, settings.timeout_s), settings
