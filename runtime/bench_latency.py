"""KAN-49 - per-event latency harness for the model-deployment epic (KAN-8).

Design: ../docs/KAN-8-model-deployment.md

What this measures, and what it cannot
--------------------------------------
"Latency per event" is the wall time of one model call for one captured terminal
event, through the path production uses and nothing else:

    RouterClient.chat -> router (FastAPI) -> local OpenAI-compatible server -> model

The harness splits that path into the part it can time on any machine and the
part it cannot time until a model is actually served:

  ``floor``   Real measurement, runs anywhere. Starts the real router over
              loopback HTTP in front of a *stub* local server that answers
              instantly with a canned annotation, and times both
              (a) the full client -> router -> server path, and
              (b) the identical request straight to the stub server.
              (a) minus (b) is the router's own dispatch cost; (b) is the
              harness + HTTP + serialization cost. There is NO inference in
              this mode. A floor number is not a model latency and must never
              be reported as one.

  ``served``  Real per-event model latency. Needs a local model being served
              (KAN-50) on the hardware the team agreed to measure on (that
              machine is not named anywhere - see the blocker filed with this
              ticket). Not runnable before KAN-50.

  ``model0``  Per-boundary-decision latency of the Model 0 boundary classifier,
              through its service (KAN-50: runtime/serve/model0.sh, python -m model0). Exits 3
              without measuring when that service is not up, rather than timing a stand-in.

  ``synthetic`` Regenerates the committed synthetic prompt fixture. Needs
              ``understanding/tagging`` importable. The fixture is fake event
              XML, so no real recording is needed to run ``floor``.

The target
----------
The pass/fail threshold is not in this file. It is one named parameter,
``p95_per_event_ms``, in ``eval/latency_target.json``, and it is UNSET. Jira
KAN-49 says "the proposal sets the numeric latency target at M1", but no number
appears in Jira, in epic KAN-8 or anywhere in this repository. The harness
therefore reports ``target: null`` and ``meets_target: null`` and never picks a
number. ``--require-target`` turns an unset target into a failure (exit 2);
KAN-52's check should pass it.

Privacy
-------
Prompts carry event XML from real recordings. Result files hold sizes, hashes
and timings only - never prompt or completion text. ``_assert_no_text`` enforces
that before anything is written. This mirrors ``model_router/log.py``, which
logs a prompt hash and never the prompt.

Usage
-----
    python bench_latency.py floor --n 200 --label <machine-name>
    python bench_latency.py served --prompts <prompts.jsonl> --n 50 --label <machine-name>
    python bench_latency.py model0 --label <machine-name>
    python bench_latency.py synthetic --out eval/bench_prompts_synthetic.jsonl
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import socket
import statistics
import subprocess
import sys
import threading
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Iterable

ROOT = Path(__file__).resolve().parent          # runtime/
REPO = ROOT.parent
EVAL_DIR = ROOT / "eval"
RESULTS_DIR = EVAL_DIR / "results"
TARGET_PATH = EVAL_DIR / "latency_target.json"
SYNTHETIC_PROMPTS = EVAL_DIR / "bench_prompts_synthetic.jsonl"

#: The one name the latency target is known by. KAN-52 reads this key.
TARGET_PARAM = "p95_per_event_ms"
MODEL0_TARGET_PARAM = "model0_p95_per_decision_ms"

TASK = "tag_event"
RESULT_SCHEMA = "autodocs_latency_v1"

# Tickets that own the resources this harness cannot create for itself.
NEEDS_SERVED_MODEL = "KAN-50 (quantized Model 1/Model 0 actually served)"
NEEDS_LAB_HARDWARE = "KAN-101 (access to the agreed lab hardware, which is unnamed)"
NEEDS_TARGET = "KAN-49 blocker (the M1 per-event latency target is written nowhere)"

# A stub reply shaped like one annotation record. Fixed text, no inference.
STUB_REPLY = json.dumps(
    {
        "schema_version": "1.0",
        "recording_id": "stub",
        "idx": 0,
        "goal": "Stub reply from the latency harness; no model ran",
        "tool": "none",
        "result": "unknown",
        "mistake": "none",
        "summary": "Stub reply from the latency harness; no model ran.",
        "depth": 0,
    }
)


# --------------------------------------------------------------------------- #
# environment provenance
# --------------------------------------------------------------------------- #

def _sysctl(name: str) -> str | None:
    try:
        out = subprocess.run(["sysctl", "-n", name], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() or None


def hardware(is_agreed_lab: bool = False) -> dict[str, Any]:
    """What machine this actually ran on. Never claims to be the lab machine."""
    mem = _sysctl("hw.memsize")
    return {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu": _sysctl("machdep.cpu.brand_string") or platform.processor() or None,
        "logical_cpus": os.cpu_count(),
        "memory_bytes": int(mem) if mem and mem.isdigit() else None,
        "python": platform.python_version(),
        "accelerator": None,
        "is_agreed_lab_hardware": bool(is_agreed_lab),
        "agreed_lab_hardware": None,
        "note": (
            "Epic KAN-8 and KAN-49 both say latency is measured 'on the agreed lab hardware', "
            "but no machine is named in Jira or in this repository. This record names the machine "
            "that was actually measured; is_agreed_lab_hardware stays false until someone names the "
            f"lab machine. Access to it is {NEEDS_LAB_HARDWARE}."
        ),
    }


def git_provenance() -> dict[str, Any]:
    def run(*args: str) -> str | None:
        try:
            out = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            return None
        return out.stdout.strip() or None

    return {"commit": run("rev-parse", "HEAD"), "branch": run("rev-parse", "--abbrev-ref", "HEAD")}


# --------------------------------------------------------------------------- #
# the target: a named, documented, unset parameter
# --------------------------------------------------------------------------- #

def load_target(path: Path = TARGET_PATH) -> dict[str, Any]:
    """Read eval/latency_target.json. A missing file is not an error, it is 'unset'."""
    if not path.exists():
        return {
            "parameter": TARGET_PARAM,
            TARGET_PARAM: None,
            "status": "unset",
            "why": f"{path} does not exist",
            "owner": None,
            "blocker": NEEDS_TARGET,
        }
    data = json.loads(path.read_text(encoding="utf-8"))
    data.setdefault("parameter", TARGET_PARAM)
    data.setdefault("status", "set" if data.get(TARGET_PARAM) is not None else "unset")
    return data


def target_value(target: dict[str, Any], param: str = TARGET_PARAM) -> float | None:
    value = target.get(param)
    return float(value) if isinstance(value, (int, float)) else None


def evaluate_target(target: dict[str, Any], p95_ms: float | None, param: str = TARGET_PARAM) -> bool | None:
    """True/False against the target, or None when the target or the measurement is missing."""
    limit = target_value(target, param)
    if limit is None or p95_ms is None:
        return None
    return p95_ms <= limit


# --------------------------------------------------------------------------- #
# prompts
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class PromptRow:
    """One event's prompt, in the shape ``tagging.model1.prompt_rows`` writes."""

    prompt: str
    recording_id: str = ""
    idx: int = 0
    curr_depth: int = 0
    synthetic: bool = False


def read_prompt_rows(path: Path) -> list[PromptRow]:
    rows: list[PromptRow] = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        obj = json.loads(line)
        if "prompt" not in obj:
            raise ValueError(f"{path}:{lineno}: no 'prompt' field. Write prompts with "
                             "`python -m tagging.model1 prompts --split dev --out <file>` from understanding/.")
        rows.append(
            PromptRow(
                prompt=obj["prompt"],
                recording_id=str(obj.get("recording_id", "")),
                idx=int(obj.get("idx", 0)),
                curr_depth=int(obj.get("curr_depth", 0)),
                synthetic=bool(obj.get("synthetic", False)),
            )
        )
    if not rows:
        raise ValueError(f"{path} has no prompts")
    return rows


def take(rows: list[PromptRow], n: int | None) -> tuple[list[PromptRow], bool]:
    """First ``n`` rows, cycling if there are fewer. Returns (rows, cycled)."""
    if n is None or n == len(rows):
        return list(rows), False
    if n <= len(rows):
        return rows[:n], False
    out = [rows[i % len(rows)] for i in range(n)]
    return out, True


def _import_tagging() -> tuple[Any, Any] | None:
    """(build_prompt, generation_schema) from understanding/tagging, or None."""
    folder = REPO / "understanding"
    if not (folder / "tagging").is_dir():
        return None
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
    try:
        from tagging.model1_prompt import build_prompt  # type: ignore
        from tagging.model1_schema import generation_schema  # type: ignore
    except Exception:
        return None
    return build_prompt, generation_schema


def schema_source() -> tuple[Callable[[PromptRow], dict] | None, str]:
    """A per-row generation-schema builder, and a one-line description of where it came from."""
    imported = _import_tagging()
    if imported is None:
        return None, (
            "none - understanding/tagging is not importable here, so no response_format was sent. "
            "Constrained decoding adds real cost on a real server; rerun where understanding/ exists "
            "before quoting a constrained number."
        )
    _, generation_schema = imported
    def build(row: PromptRow) -> dict:
        return generation_schema(idx=row.idx, recording_id=row.recording_id or "bench", curr_depth=row.curr_depth)
    return build, "tagging.model1_schema.generation_schema (annotation_v1), sent as OpenAI response_format"


# --------------------------------------------------------------------------- #
# synthetic prompt fixture
# --------------------------------------------------------------------------- #

def _fake_event_xml(seed: int, output_lines: int) -> str:
    """Fake event XML in Parser 0's shape. Invented commands, no real recording."""
    body = "\n".join(f"file_{seed}_{i}.txt  {1000 + i} bytes" for i in range(output_lines))
    return (
        "<event>\n"
        f'  <user_input timestamp="{seed}.10">ls -la /srv/app_{seed}</user_input>\n'
        f'  <user_input timestamp="{seed}.11">\n</user_input>\n'
        f'  <system_output timestamp="{seed}.12">{body}\n</system_output>\n'
        f'  <user_input timestamp="{seed}.20">make build</user_input>\n'
        f'  <user_input timestamp="{seed}.21">\n</user_input>\n'
        f'  <system_output timestamp="{seed}.22">cc -c main.c\nmake: *** [build] Error 1\n</system_output>\n'
        "</event>"
    )


def write_synthetic_prompts(out: Path, sizes: Iterable[int] = (1, 8, 40, 120, 400)) -> list[PromptRow]:
    """Build the committed fixture: real prompt template, fake events, no real data."""
    imported = _import_tagging()
    if imported is None:
        raise SystemExit(
            "Cannot build synthetic prompts: understanding/tagging is not importable from "
            f"{REPO}. The fixture is committed at {SYNTHETIC_PROMPTS.relative_to(ROOT)}; "
            "regenerate it from a checkout that has understanding/ (see docs/KAN-8-model-deployment.md)."
        )
    build_prompt, _ = imported
    rows = []
    for i, lines in enumerate(sizes):
        prompt = build_prompt(
            event_xml=_fake_event_xml(i + 1, lines),
            idx=i,
            recording_id="synthetic-bench",
            curr_depth=0,
            neighbors=[],
        )
        rows.append(PromptRow(prompt=prompt, recording_id="synthetic-bench", idx=i, curr_depth=0, synthetic=True))
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps({**asdict(row), "note": "synthetic fixture for bench_latency.py (KAN-49); "
                                                            "fake event XML, no real recording"}) + "\n")
    return rows


# --------------------------------------------------------------------------- #
# the stub local model server (floor mode only)
# --------------------------------------------------------------------------- #

class StubLocalServer:
    """An OpenAI-compatible chat server on loopback that answers instantly.

    It runs no model and deliberately returns no ``usage`` block, so token counts
    and tokens/second stay null in floor results instead of looking measured.
    """

    def __init__(self, reply_text: str = STUB_REPLY) -> None:
        self.requests = 0
        server_self = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", 0))
                self.rfile.read(length)
                server_self.requests += 1
                data = json.dumps(
                    {
                        "id": "stub",
                        "object": "chat.completion",
                        "model": "stub-no-inference",
                        "choices": [{"index": 0, "message": {"role": "assistant", "content": reply_text},
                                     "finish_reason": "stop"}],
                    }
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args: Any) -> None:
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()


def _free_port() -> int:
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    return port


class RouterService:
    """The real router app under uvicorn on loopback, pointed at a given local backend."""

    def __init__(self, local_base_url: str, local_model: str, log_path: Path | None = None) -> None:
        import uvicorn  # local import: only floor mode needs the server

        from model_router.app import create_app
        from model_router.config import Settings
        from model_router.router import build_router

        self.settings = Settings(
            routing_enabled=False,          # nothing is classified, nothing leaves the machine
            cloud_allowed=False,
            local_base_url=local_base_url,
            local_model=local_model,
            decision_log_path=str(log_path) if log_path else "",
        )
        self.port = _free_port()
        self._server = uvicorn.Server(
            uvicorn.Config(create_app(build_router(self.settings)), host="127.0.0.1",
                           port=self.port, log_level="warning")
        )
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()
        deadline = time.monotonic() + 30
        while not self._server.started:
            if time.monotonic() > deadline:
                raise RuntimeError("router service did not start")
            time.sleep(0.02)
        self.url = f"http://127.0.0.1:{self.port}"

    def stop(self) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=10)


# --------------------------------------------------------------------------- #
# one timed call
# --------------------------------------------------------------------------- #

@dataclass
class Sample:
    i: int
    recording_id: str
    idx: int
    prompt_chars: int
    prompt_sha256: str
    schema_chars: int | None
    ok: bool
    ms: float
    completion_chars: int | None = None
    completion_tokens: int | None = None
    prompt_tokens: int | None = None
    route_target: str | None = None
    route_rule: str | None = None
    route_model: str | None = None
    fallback: bool | None = None
    error: str | None = None


@dataclass
class CallOutcome:
    completion_chars: int | None = None
    completion_tokens: int | None = None
    prompt_tokens: int | None = None
    route_target: str | None = None
    route_rule: str | None = None
    route_model: str | None = None
    fallback: bool | None = None


Caller = Callable[[str, dict | None], CallOutcome]


def _usage(body: dict[str, Any]) -> tuple[int | None, int | None]:
    """(prompt_tokens, completion_tokens) when the server reported usage, else (None, None)."""
    usage = body.get("usage") if isinstance(body, dict) else None
    if not isinstance(usage, dict):
        return None, None
    def pick(*names: str) -> int | None:
        for name in names:
            value = usage.get(name)
            if isinstance(value, int):
                return value
        return None
    return pick("prompt_tokens", "input_tokens"), pick("completion_tokens", "output_tokens")


def tagging_parameters(schema: dict | None) -> dict[str, Any]:
    """Exactly the generation parameters production tags with."""
    if schema is not None:
        from model_router.integrations.model1 import tagging_params
        return tagging_params(schema)
    from model_router.integrations.model1 import SEED, TAG_MAX_TOKENS
    return {"temperature": 0.0, "max_tokens": TAG_MAX_TOKENS, "seed": SEED}


def router_caller(client: Any) -> Caller:
    """Time the production path: RouterClient -> router -> local server."""

    def call(prompt: str, schema: dict | None) -> CallOutcome:
        reply = client.chat([{"role": "user", "content": prompt}], task=TASK, **tagging_parameters(schema))
        prompt_tokens, completion_tokens = _usage(reply.raw)
        return CallOutcome(
            completion_chars=len(reply.text or ""),
            completion_tokens=completion_tokens,
            prompt_tokens=prompt_tokens,
            route_target=reply.target or None,
            route_rule=reply.rule or None,
            route_model=reply.model or None,
            fallback=reply.fallback,
        )

    return call


def direct_caller(backend: Any) -> Caller:
    """Time the same request straight at the local server, bypassing the router.

    Only the harness does this, and only in floor mode, where the "local server" is this
    file's own stub on an ephemeral loopback port. Subtracting it from the router path is
    the only way to price the router's own dispatch cost.
    # router-exempt: harness baseline against its own in-process stub; no model, no real prompt path
    """

    def call(prompt: str, schema: dict | None) -> CallOutcome:
        body = backend.complete([{"role": "user", "content": prompt}], tagging_parameters(schema))
        prompt_tokens, completion_tokens = _usage(body)
        text = body.get("choices", [{}])[0].get("message", {}).get("content", "")
        return CallOutcome(
            completion_chars=len(text or ""),
            completion_tokens=completion_tokens,
            prompt_tokens=prompt_tokens,
            route_target="direct",
            route_rule="harness_baseline_no_router",
            route_model=getattr(backend, "model", None),
        )

    return call


def _error_label(exc: BaseException) -> str:
    """Exception class (and HTTP status, when there is one). Never the message: it can echo a prompt."""
    status = getattr(getattr(exc, "response", None), "status_code", None)
    return f"{type(exc).__name__}" + (f" (HTTP {status})" if status else "")


def measure(caller: Caller, rows: list[PromptRow], schema_for: Callable[[PromptRow], dict] | None,
            warmup: int = 0) -> list[Sample]:
    """Time one call per row. Warm-up calls run first and are not recorded."""
    for i in range(min(warmup, len(rows))):
        row = rows[i % len(rows)]
        try:
            caller(row.prompt, schema_for(row) if schema_for else None)
        except Exception:  # a failed warm-up is not a result
            pass

    samples: list[Sample] = []
    for i, row in enumerate(rows):
        schema = schema_for(row) if schema_for else None
        schema_chars = len(json.dumps(schema)) if schema is not None else None
        start = time.perf_counter()
        try:
            outcome = caller(row.prompt, schema)
            ms = (time.perf_counter() - start) * 1000
            samples.append(Sample(
                i=i, recording_id=row.recording_id, idx=row.idx, prompt_chars=len(row.prompt),
                prompt_sha256=hashlib.sha256(row.prompt.encode("utf-8")).hexdigest(),
                schema_chars=schema_chars, ok=True, ms=round(ms, 3),
                **{k: v for k, v in asdict(outcome).items()},
            ))
        except Exception as exc:  # a dead model must not end the run
            ms = (time.perf_counter() - start) * 1000
            samples.append(Sample(
                i=i, recording_id=row.recording_id, idx=row.idx, prompt_chars=len(row.prompt),
                prompt_sha256=hashlib.sha256(row.prompt.encode("utf-8")).hexdigest(),
                schema_chars=schema_chars, ok=False, ms=round(ms, 3), error=_error_label(exc),
            ))
    return samples


# --------------------------------------------------------------------------- #
# statistics
# --------------------------------------------------------------------------- #

def percentile(values: list[float], q: float) -> float | None:
    """Nearest-rank percentile: the smallest value at or above q% of the sorted sample."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(q / 100 * len(ordered)))
    return round(ordered[min(rank, len(ordered)) - 1], 3)


def summarize(samples: list[Sample]) -> dict[str, Any]:
    ok = [s for s in samples if s.ok]
    times = [s.ms for s in ok]
    completion_tokens = [s.completion_tokens for s in ok]
    total_tokens = sum(t for t in completion_tokens if t is not None) if completion_tokens else 0
    tokens_known = bool(completion_tokens) and all(t is not None for t in completion_tokens)
    seconds = sum(times) / 1000 if times else 0.0
    return {
        "calls": len(samples),
        "ok": len(ok),
        "failed": len(samples) - len(ok),
        "p50_ms": percentile(times, 50),
        "p95_ms": percentile(times, 95),
        "p99_ms": percentile(times, 99),
        "mean_ms": round(statistics.fmean(times), 3) if times else None,
        "stdev_ms": round(statistics.stdev(times), 3) if len(times) > 1 else None,
        "min_ms": round(min(times), 3) if times else None,
        "max_ms": round(max(times), 3) if times else None,
        "percentile_method": "nearest-rank over successful calls only",
        "prompt_chars_p50": percentile([float(s.prompt_chars) for s in ok], 50),
        "prompt_chars_max": max((s.prompt_chars for s in ok), default=None),
        "completion_tokens_total": total_tokens if tokens_known else None,
        "tokens_per_second": round(total_tokens / seconds, 2) if tokens_known and seconds else None,
        "tokens_note": None if tokens_known else
                       "the server returned no usage block, so token counts and tokens/second are unknown "
                       "(reported as null, not zero)",
        "errors": sorted({s.error for s in samples if s.error}),
    }


def pairwise_overhead(router: list[Sample], direct: list[Sample]) -> dict[str, Any]:
    """Router dispatch cost: the same prompt through the router minus straight to the server."""
    diffs = [r.ms - d.ms for r, d in zip(router, direct) if r.ok and d.ok]
    if not diffs:
        return {"pairs": 0}
    return {
        "pairs": len(diffs),
        "p50_ms": percentile(diffs, 50),
        "p95_ms": percentile(diffs, 95),
        "mean_ms": round(statistics.fmean(diffs), 3),
        "method": "per-prompt difference (router path minus direct path), same prompts in the same order",
    }


# --------------------------------------------------------------------------- #
# writing results
# --------------------------------------------------------------------------- #

def _assert_no_text(payload: Any, rows: list[PromptRow]) -> None:
    """Refuse to write a result that carries prompt or reply text."""
    blob = json.dumps(payload, default=str)
    for row in rows:
        for probe in (row.prompt[:80], row.prompt[-80:]):
            probe = probe.strip()
            if len(probe) >= 24 and probe in blob:
                raise AssertionError("result contains prompt text; results must hold sizes and hashes only")
    if STUB_REPLY[:60] in blob:
        raise AssertionError("result contains completion text; results must hold sizes and hashes only")


def default_out(mode: str, label: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in label)
    return RESULTS_DIR / f"latency_{mode}_{safe}_{stamp}.json"


def dumps_result(payload: dict[str, Any]) -> str:
    """Indented JSON, but one line per timed call: readable metadata, small diffs."""
    body = {**payload, "runs": {name: dict(run) for name, run in payload.get("runs", {}).items()}}
    blocks: dict[str, str] = {}
    for name, run in body["runs"].items():
        samples = run.get("samples")
        if not isinstance(samples, list):
            continue
        token = f"@@SAMPLES::{name}@@"
        lines = ",\n".join("        " + json.dumps(s, separators=(",", ":"), default=str) for s in samples)
        blocks[token] = "[\n" + lines + "\n      ]" if lines else "[]"
        run["samples"] = token
    text = json.dumps(body, indent=2, sort_keys=False, default=str)
    for token, block in blocks.items():
        text = text.replace(f'"{token}"', block)
    return text + "\n"


def write_result(payload: dict[str, Any], rows: list[PromptRow], out: Path) -> Path:
    _assert_no_text(payload, rows)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(dumps_result(payload), encoding="utf-8")
    return out


def print_report(payload: dict[str, Any]) -> None:
    print(f"\n{payload['mode']} - {payload['label']}  ({payload['measured_at']})")
    print(f"  machine : {payload['hardware']['cpu']} / {payload['hardware']['platform']}")
    print(f"  lab machine? {'yes' if payload['hardware']['is_agreed_lab_hardware'] else 'NO - not the agreed lab hardware'}")
    print(f"  path    : {payload['stack']['path']}")
    for name, run in payload["runs"].items():
        s = run["summary"]
        print(f"  {name:<8} n={s['calls']:<5} ok={s['ok']:<5} p50={s['p50_ms']} ms  p95={s['p95_ms']} ms  "
              f"max={s['max_ms']} ms  tok/s={s['tokens_per_second']}")
    if payload.get("derived", {}).get("router_dispatch_overhead"):
        o = payload["derived"]["router_dispatch_overhead"]
        if o.get("pairs"):
            print(f"  router dispatch overhead: p50={o['p50_ms']} ms  p95={o['p95_ms']} ms")
    target = payload["target"]
    if target_value(target) is None:
        print(f"  target  : {TARGET_PARAM} is UNSET - {target.get('why') or target.get('why_null') or 'not agreed'}")
        print(f"            meets_target=null. Blocker: {NEEDS_TARGET}")
    else:
        print(f"  target  : {TARGET_PARAM}={target_value(target)} ms -> meets_target={payload['meets_target']}")
    print("  measured here:")
    for line in payload["measured"]:
        print(f"    + {line}")
    print("  NOT measured here:")
    for line in payload["not_measured"]:
        print(f"    - {line}")


# --------------------------------------------------------------------------- #
# modes
# --------------------------------------------------------------------------- #

def run_floor(args: argparse.Namespace) -> int:
    from model_router.backends import ChatBackend
    from model_router.client import RouterClient

    prompts_path = Path(args.prompts) if args.prompts else SYNTHETIC_PROMPTS
    if not prompts_path.exists():
        print(f"no prompts at {prompts_path}. Build the synthetic fixture with "
              f"`python bench_latency.py synthetic`, or pass --prompts with the output of "
              f"`python -m tagging.model1 prompts --split dev --out <file>`.", file=sys.stderr)
        return 1
    source_rows = read_prompt_rows(prompts_path)
    rows, cycled = take(source_rows, args.n)
    schema_for, schema_desc = schema_source()

    stub = StubLocalServer()
    service = RouterService(f"{stub.url}/v1", "stub-no-inference",
                            log_path=Path(args.decision_log) if args.decision_log else None)
    client = RouterClient(service.url, timeout_s=args.timeout)
    backend = ChatBackend("stub-direct", f"{stub.url}/v1", "stub-no-inference", timeout_s=args.timeout)
    try:
        router_samples = measure(router_caller(client), rows, schema_for, warmup=args.warmup)
        direct_samples = measure(direct_caller(backend), rows, schema_for, warmup=args.warmup)
    finally:
        client.close()
        backend.close()
        service.stop()
        stub.stop()

    target = load_target()
    payload = {
        "schema": RESULT_SCHEMA,
        "ticket": "KAN-49",
        "mode": "floor",
        "label": args.label,
        "measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git": git_provenance(),
        "run_context": args.context,
        "hardware": hardware(args.hardware_is_agreed_lab),
        "stack": {
            "path": "RouterClient -> router (FastAPI/uvicorn, loopback) -> stub local server (no inference)",
            "local_model": "stub-no-inference (canned annotation, returns no usage block)",
            "router_settings": {"routing_enabled": False, "cloud_allowed": False,
                                "classifier_called": False, "decision_log": bool(args.decision_log)},
            "response_format": schema_desc,
            "generation_params": "model_router.integrations.model1.tagging_params (temperature 0, max_tokens 700, seed 42)",
            "prompts": {"source": str(prompts_path.relative_to(ROOT) if prompts_path.is_relative_to(ROOT) else prompts_path),
                        "available": len(source_rows), "used": len(rows), "cycled": cycled,
                        "synthetic": all(r.synthetic for r in rows), "warmup_calls_discarded": args.warmup},
        },
        "measured": [
            "harness + loopback HTTP + JSON serialization cost of one per-event call (the 'direct' run)",
            "the router's own dispatch cost per call: policy precheck, logging, FastAPI hop ('router' minus 'direct')",
            "the real router code and the real generation parameters and response_format production uses",
            f"on this machine only: {platform.platform()}",
        ],
        "not_measured": [
            "model inference time: there is no model in this mode, the local server is a stub",
            f"tokens/second and output length: needs a real server reporting usage - {NEEDS_SERVED_MODEL}",
            f"per-event latency on the agreed lab hardware - {NEEDS_LAB_HARDWARE}",
            "Model 0 boundary-decision latency: run the model0 mode once KAN-50 provides the weights",
            "constrained-decoding cost: a stub does not enforce response_format",
        ],
        "target": target,
        "meets_target": None,
        "meets_target_note": (
            "null on purpose. A floor measurement contains no inference, so it cannot be compared with a "
            f"per-event target even once {TARGET_PARAM} is agreed. Only the served mode can."
        ),
        "runs": {
            "router": {"summary": summarize(router_samples), "samples": [asdict(s) for s in router_samples]},
            "direct": {"summary": summarize(direct_samples), "samples": [asdict(s) for s in direct_samples]},
        },
        "derived": {"router_dispatch_overhead": pairwise_overhead(router_samples, direct_samples)},
        "stub_requests_served": stub.requests,
    }
    out = Path(args.out) if args.out else default_out("floor", args.label)
    write_result(payload, rows, out)
    print_report(payload)
    print(f"\nwrote {out}")
    if args.require_target and target_value(target) is None:
        print(f"FAIL: --require-target was passed and {TARGET_PARAM} is unset ({NEEDS_TARGET})", file=sys.stderr)
        return 2
    return 0


def run_served(args: argparse.Namespace) -> int:
    import httpx

    from model_router.client import RouterClient

    router_url = args.router_url or os.environ.get("ROUTER_URL", "http://localhost:8000")
    try:
        health = httpx.get(f"{router_url.rstrip('/')}/health", timeout=5).json()
    except Exception as exc:
        print(f"no router at {router_url}: {_error_label(exc)}\n"
              f"served mode needs the router running and a local model actually being served.\n"
              f"  that model is {NEEDS_SERVED_MODEL}\n"
              f"  the machine to measure on is {NEEDS_LAB_HARDWARE}\n"
              f"Nothing was measured and nothing was written. Run `floor` for what is measurable here.",
              file=sys.stderr)
        return 3
    if not args.prompts:
        print("served mode needs --prompts (write them with `python -m tagging.model1 prompts "
              "--split dev --out <file>` from understanding/; they stay under data/private/).", file=sys.stderr)
        return 1

    source_rows = read_prompt_rows(Path(args.prompts))
    rows, cycled = take(source_rows, args.n)
    schema_for, schema_desc = schema_source()
    client = RouterClient(router_url, timeout_s=args.timeout)
    try:
        samples = measure(router_caller(client), rows, schema_for, warmup=args.warmup)
    finally:
        client.close()

    target = load_target()
    summary = summarize(samples)
    payload = {
        "schema": RESULT_SCHEMA,
        "ticket": "KAN-49",
        "mode": "served",
        "label": args.label,
        "measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git": git_provenance(),
        "run_context": args.context,
        "hardware": hardware(args.hardware_is_agreed_lab),
        "stack": {
            "path": f"RouterClient -> router {router_url} -> local server reported by /health",
            "local_model": health.get("local_model"),
            "router_settings": {k: health.get(k) for k in
                                ("routing_enabled", "cloud_allowed", "cloud_tasks", "cloud_configured")},
            "response_format": schema_desc,
            "generation_params": "model_router.integrations.model1.tagging_params (temperature 0, max_tokens 700, seed 42)",
            "prompts": {"source": str(args.prompts), "available": len(source_rows), "used": len(rows),
                        "cycled": cycled, "synthetic": all(r.synthetic for r in rows),
                        "warmup_calls_discarded": args.warmup},
        },
        "measured": [
            "per-event wall time of one Model 1 annotation through the production path, including inference",
            "tokens/second when the local server reports a usage block",
        ],
        "not_measured": [
            "Model 0 boundary-decision latency (run the model0 mode)",
            "quality: use understanding/tagging/score.py (KAN-52)",
        ],
        "target": target,
        "meets_target": evaluate_target(target, summary["p95_ms"]),
        "runs": {"router": {"summary": summary, "samples": [asdict(s) for s in samples]}},
        "derived": {},
    }
    out = Path(args.out) if args.out else default_out("served", args.label)
    write_result(payload, rows, out)
    print_report(payload)
    print(f"\nwrote {out}")
    if args.require_target and target_value(target) is None:
        print(f"FAIL: --require-target was passed and {TARGET_PARAM} is unset ({NEEDS_TARGET})", file=sys.stderr)
        return 2
    if payload["meets_target"] is False:
        print(f"FAIL: p95 {summary['p95_ms']} ms is over {TARGET_PARAM}={target_value(target)} ms", file=sys.stderr)
        return 4
    return 0


MODEL0_WINDOW = EVAL_DIR / "model0_window_synthetic.json"


def model0_windows(n: int, path: Path = MODEL0_WINDOW) -> list[list[dict]]:
    """n distinct 15-chunk windows from the synthetic fixture: every timestamp is shifted by the sample number.

    In a recording, consecutive windows share the instruction but not the context (the window slides), so
    llama.cpp can reuse the cached instruction and nothing more. Shifting the timestamps reproduces that;
    repeating one window would be served from the prompt cache and look far faster than it is."""
    base = json.loads(path.read_text(encoding="utf-8"))["window"]
    out = []
    for i in range(n):
        out.append([{**c, "timestamp": f"{float(c['timestamp']) + 100 * (i + 1):.3f}"} for c in base])
    return out


def run_model0(args: argparse.Namespace) -> int:
    """Model 0 per-decision latency through its service. Refuses to time a stand-in for the classifier."""
    import httpx

    service_url = args.model0_url or os.environ.get("MODEL0_URL")
    health: dict[str, Any] = {}
    if service_url:
        try:
            health = httpx.get(f"{service_url.rstrip('/')}/health", timeout=10).json()
        except Exception as exc:  # noqa: BLE001 - any failure means there is nothing to time
            health = {"error": _error_label(exc)}
    if health.get("status") != "ok" or health.get("backend") != "llama.cpp":
        print(
            "Model 0 per-boundary-decision latency was NOT measured.\n"
            f"  It needs the quantized Model 0 weights and its CPU service: {NEEDS_SERVED_MODEL} "
            "(runtime/serve/model0.sh, then python -m model0).\n"
            f"  MODEL0_URL is {'set to ' + service_url if service_url else 'not set'}; /health said {health or 'nothing'}. "
            "This harness only times a service whose /health reports status ok and the llama.cpp backend, "
            "never a stand-in classifier.",
            file=sys.stderr,
        )
        return 3
    windows = model0_windows(args.n + args.warmup)
    times: list[float] = []
    samples: list[dict[str, Any]] = []
    with httpx.Client(base_url=service_url.rstrip("/"), timeout=args.timeout) as http:
        for i, window in enumerate(windows):
            t0 = time.perf_counter()
            r = http.post("/boundary", json={"window": window})
            ms = round((time.perf_counter() - t0) * 1000, 1)
            if i < args.warmup:
                continue
            ok = r.status_code == 200
            body = r.json() if ok else {}
            samples.append({"i": i - args.warmup, "ok": ok, "ms": ms, "status": r.status_code,
                            "service_ms": body.get("latency_ms"), "new_event": body.get("new_event")})
            if ok:
                times.append(ms)
            print(f"  decision {i - args.warmup + 1}/{args.n}: {ms:.0f} ms", file=sys.stderr)
    target = load_target()
    p95 = percentile(times, 95)
    payload = {
        "schema": RESULT_SCHEMA,
        "ticket": "KAN-50",
        "mode": "model0",
        "label": args.label,
        "measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git": git_provenance(),
        "run_context": args.context,
        "hardware": hardware(args.hardware_is_agreed_lab),
        "stack": {"path": f"POST {service_url}/boundary -> llama.cpp server", "service_health": health,
                  "windows": f"{MODEL0_WINDOW.name} with shifted timestamps, 15 chunks each (synthetic)",
                  "warmup_calls_discarded": args.warmup},
        "measured": ["wall time of one Model 0 boundary decision through its HTTP service, inference included"],
        "not_measured": ["accuracy (this run uses one synthetic window)", "other quantizations (KAN-52)"],
        "target": target,
        "meets_target": evaluate_target(target, p95, MODEL0_TARGET_PARAM),
        "runs": {"model0": {"summary": {"calls": len(samples), "ok": len(times), "p50_ms": percentile(times, 50),
                                        "p95_ms": p95, "min_ms": min(times, default=None),
                                        "max_ms": max(times, default=None),
                                        "percentile_method": "nearest-rank over successful calls only"},
                            "samples": samples}},
    }
    out = Path(args.out) if args.out else default_out("model0", args.label)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(dumps_result(payload), encoding="utf-8")
    print(f"p50 {payload['runs']['model0']['summary']['p50_ms']} ms, p95 {p95} ms over {len(times)} decisions; wrote {out}")
    return 0 if times else 1


def run_synthetic(args: argparse.Namespace) -> int:
    out = Path(args.out) if args.out else SYNTHETIC_PROMPTS
    rows = write_synthetic_prompts(out)
    sizes = ", ".join(str(len(r.prompt)) for r in rows)
    print(f"wrote {len(rows)} synthetic prompts to {out} (chars: {sizes})")
    return 0


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bench_latency.py",
        description=__doc__.split("Usage")[0].strip(),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    modes = parser.add_subparsers(dest="mode", required=True)

    def common(sub: argparse.ArgumentParser) -> None:
        sub.add_argument("--label", required=True, help="name of the machine these numbers belong to")
        sub.add_argument("--n", type=int, default=None, help="number of events to time (cycles the prompts if fewer)")
        sub.add_argument("--warmup", type=int, default=5, help="unrecorded calls before timing (default 5)")
        sub.add_argument("--prompts", default=None, help="prompts JSONL from `tagging.model1 prompts`")
        sub.add_argument("--out", default=None, help="result file (default eval/results/latency_<mode>_<label>_<date>.json)")
        sub.add_argument("--timeout", type=float, default=600.0, help="per-call timeout in seconds")
        sub.add_argument("--require-target", action="store_true",
                         help=f"exit 2 when {TARGET_PARAM} is unset (for KAN-52's check)")
        sub.add_argument("--hardware-is-agreed-lab", action="store_true",
                         help="only pass this on the machine the team agreed is the lab hardware")
        sub.add_argument("--context", default=None,
                         help="free text recorded in the result: where the code was run from, which base, "
                              "anything a reader needs to reproduce it")

    floor = modes.add_parser("floor", help="measurable anywhere: harness + router cost, stub model, no inference")
    common(floor)
    floor.add_argument("--decision-log", default=None, help="write the router's decision log here (off by default)")

    served = modes.add_parser("served", help="real per-event latency against a served model (needs KAN-50)")
    common(served)
    served.add_argument("--router-url", default=None, help="router base URL (default $ROUTER_URL)")

    model0 = modes.add_parser("model0", help="Model 0 per-decision latency through its service (refuses a stand-in)")
    model0.add_argument("--label", default="unmeasured")
    model0.add_argument("--model0-url", default=None, help="the Model 0 service (default $MODEL0_URL)")
    model0.add_argument("--n", type=int, default=5, help="decisions to time (default 5; CPU decisions take seconds)")
    model0.add_argument("--warmup", type=int, default=1, help="untimed decisions first (default 1)")
    model0.add_argument("--timeout", type=float, default=900.0)
    model0.add_argument("--out", default=None)
    model0.add_argument("--context", default=None)
    model0.add_argument("--hardware-is-agreed-lab", action="store_true")

    synthetic = modes.add_parser("synthetic", help="regenerate the committed synthetic prompt fixture")
    synthetic.add_argument("--out", default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return {"floor": run_floor, "served": run_served, "model0": run_model0, "synthetic": run_synthetic}[args.mode](args)


if __name__ == "__main__":
    sys.exit(main())
