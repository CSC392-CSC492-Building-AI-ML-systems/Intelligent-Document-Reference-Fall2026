"""KAN-52 - speed and quality check on quantized models, one command, one results file.

Design: ../../docs/KAN-8-model-deployment.md (DEP-4) · Handover: ../HANDOVER.md section 10

What it does, per model file given with --model (one at a time, so only one model is in memory):

  1. Starts llama-server on CPU (``--device none -ngl 0``, the flags serve/model1.sh uses) on a free
     loopback port, puts the real router in front of it (``ROUTING_ENABLED=false``, nothing leaves the
     machine) and times one Model 1 annotation per prompt with the KAN-49 harness
     (``bench_latency.measure``): same prompts, same generation parameters, same response_format.
  2. Optionally runs ``llama-bench`` on the same file for raw prompt/generation throughput.
  3. Keeps each reply in memory only long enough to check it parses as an annotation_v1 record and,
     for a quantized file, whether it agrees with the unquantized file of the same family on
     tool/result/mistake. That is a fidelity check on the prompts used, not the quality test.
  4. Quality test: Model 1 tags on the **dev** split (``understanding/tagging/data/split_v1.json``),
     scored with ``tagging.score``, compared with ``evals.bench.compare`` against the pass rules in
     ``evals/rules.json`` and the rule-tagger floor. Needs the private event XML; without it the
     section says ``blocked`` and names what is missing. The test split is refused.
  5. Stops the server, then moves to the next file.

Speed is judged the way the ticket words it: a quantized file must be faster than the unquantized
file of the same family on the same prompts and machine (p50 and p95 both lower). No speed-up
threshold is invented here. The absolute target is ``p95_per_event_ms`` in eval/latency_target.json;
while it is unset, ``meets_target`` is null. The KAN-49 floor (the router's own cost, no inference)
is reported next to each row so a reader can see how much of a call is the model.

Exit codes: 0 every check passed; 1 a measured check failed (slower quant, a rule failed, a server
did not start); 2 nothing failed but at least one check could not be decided (target or rules unset,
no unquantized reference, no dev data). ``--split test`` is refused with exit 2 before anything runs.

Results hold sizes, hashes, timings and aggregate scores only - never prompt or reply text.

    python eval/quant_eval.py --label <machine> \\
        --model qwen2.5-0.5b,F16,$M/qwen2.5-0.5b-instruct-fp16.gguf \\
        --model qwen2.5-0.5b,Q4_K_M,$M/qwen2.5-0.5b-instruct-q4_k_m.gguf \\
        --stand-in qwen2.5-0.5b --n 10 --llama-bench
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

EVAL_DIR = Path(__file__).resolve().parent      # runtime/eval/
RUNTIME = EVAL_DIR.parent
REPO = RUNTIME.parent
UNDERSTANDING = REPO / "understanding"
for _p in (RUNTIME, REPO, UNDERSTANDING):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import bench_latency as bench  # noqa: E402  (KAN-49 harness: imported, not copied)

RESULT_SCHEMA = "autodocs_quant_eval_v1"
RESULTS_DIR = EVAL_DIR / "results"
RULES_PATH = REPO / "evals" / "rules.json"
KAN49_FLOOR = RESULTS_DIR / "latency_floor_jack-dev-mac-m5pro_20261105.json"
UNQUANTIZED = {"F32", "F16", "BF16"}
SCORED_FIELDS = ("tool", "result", "mistake")

PASS, FAIL, UNDECIDED = "pass", "fail", "undecided"


# --------------------------------------------------------------------------- #
# model files
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class ModelSpec:
    family: str
    quant: str
    path: Path

    @property
    def unquantized(self) -> bool:
        return self.quant.upper() in UNQUANTIZED

    @property
    def alias(self) -> str:
        return f"{self.family}-{self.quant}".lower()


def parse_model_arg(text: str) -> ModelSpec:
    """``family,QUANT,path`` -> ModelSpec. The quant label is what the row is reported as."""
    parts = text.split(",", 2)
    if len(parts) != 3 or not all(p.strip() for p in parts):
        raise argparse.ArgumentTypeError(f"--model wants family,QUANT,path; got {text!r}")
    family, quant, path = (p.strip() for p in parts)
    return ModelSpec(family=family, quant=quant.upper(), path=Path(os.path.expanduser(path)))


def file_record(spec: ModelSpec, with_hash: bool = True) -> dict[str, Any]:
    record: dict[str, Any] = {"family": spec.family, "quant": spec.quant, "file": spec.path.name,
                              "unquantized": spec.unquantized, "exists": spec.path.is_file()}
    if record["exists"]:
        record["bytes"] = spec.path.stat().st_size
        if with_hash:
            digest = hashlib.sha256()
            with spec.path.open("rb") as handle:
                for block in iter(lambda: handle.read(1 << 22), b""):
                    digest.update(block)
            record["sha256"] = digest.hexdigest()
    return record


# --------------------------------------------------------------------------- #
# serving one file: llama-server on CPU, the router in front
# --------------------------------------------------------------------------- #

def llama_server_command(binary: str, spec: ModelSpec, port: int, threads: int | None, ctx: int) -> list[str]:
    """The serve/model1.sh flags, on an ephemeral port, so the numbers are CPU numbers.

    ``--cache-ram 0`` turns off llama-server's host-memory prompt cache. Prompts are cycled when --n is
    larger than the prompt set; with the cache on, a repeated prompt is answered from cache in a fraction
    of the time (seen on the first run: an 8k-token prompt went from 113 s cold to 6 s repeated), which
    measures the cache, not the model. A real recording never repeats an event, so the cache stays off.
    The slot still reuses the KV of a shared prefix between consecutive prompts, as in production."""
    cmd = [binary, "-m", str(spec.path), "--alias", spec.alias, "--jinja", "--device", "none", "-ngl", "0",
           "-c", str(ctx), "-np", "1", "--cache-ram", "0", "--host", "127.0.0.1", "--port", str(port),
           "--no-webui"]
    if threads:
        cmd += ["--threads", str(threads)]
    return cmd


def wait_ready(base: str, proc: subprocess.Popen | None, timeout_s: float) -> None:
    """Poll llama-server's /health until it answers 200 (it says 503 while loading)."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if proc is not None and proc.poll() is not None:
            raise RuntimeError(f"llama-server exited with code {proc.returncode} before it was ready")
        try:
            with urllib.request.urlopen(f"{base}/health", timeout=5) as resp:  # readiness probe, not a model call
                if resp.status == 200:
                    return
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(1.0)
    raise TimeoutError(f"llama-server not ready after {timeout_s:.0f} s")


def stop_process(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=30)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=30)


@contextmanager
def serve_through_router(spec: ModelSpec, args: argparse.Namespace) -> Iterator[Any]:
    """Yield a RouterClient whose router talks to this one file. Everything is stopped on exit."""
    from model_router.client import RouterClient

    port = bench._free_port()
    log = tempfile.NamedTemporaryFile(prefix=f"quant-eval-{spec.alias}-", suffix=".log", delete=False)
    proc = subprocess.Popen(llama_server_command(args.llama_server, spec, port, args.threads, args.ctx),
                            stdout=log, stderr=subprocess.STDOUT)
    service = client = None
    try:
        wait_ready(f"http://127.0.0.1:{port}", proc, args.load_timeout)
        service = bench.RouterService(f"http://127.0.0.1:{port}/v1", spec.alias)
        client = RouterClient(service.url, timeout_s=args.timeout)
        yield client
    finally:
        if client is not None:
            client.close()
        if service is not None:
            service.stop()
        stop_process(proc)
        log.close()


ServeFactory = Callable[[ModelSpec, argparse.Namespace], Any]


# --------------------------------------------------------------------------- #
# speed: the KAN-49 harness against each file
# --------------------------------------------------------------------------- #

def text_keeping_caller(client: Any, replies: list[str | None]) -> bench.Caller:
    """bench.router_caller, plus the reply text kept in memory for the fidelity check (never written)."""

    def call(prompt: str, schema: dict | None) -> bench.CallOutcome:
        reply = client.chat([{"role": "user", "content": prompt}], task=bench.TASK,
                            **bench.tagging_parameters(schema))
        replies.append(reply.text or "")
        prompt_tokens, completion_tokens = bench._usage(reply.raw)
        return bench.CallOutcome(completion_chars=len(reply.text or ""), completion_tokens=completion_tokens,
                                 prompt_tokens=prompt_tokens, route_target=reply.target or None,
                                 route_rule=reply.rule or None, route_model=reply.model or None,
                                 fallback=reply.fallback)

    return call


def parse_replies(rows: list[bench.PromptRow], samples: list[bench.Sample],
                  replies: list[str | None]) -> dict[tuple[str, int], dict | None]:
    """First reply per distinct prompt -> parsed annotation record (None when it does not parse)."""
    try:
        from tagging.model1 import parse_model_output  # type: ignore
    except Exception:
        return {}
    out: dict[tuple[str, int], dict | None] = {}
    texts = iter(replies)
    for row, sample in zip(rows, samples):
        text = next(texts) if sample.ok else None
        key = (row.recording_id, row.idx)
        if key in out:
            continue
        record = None
        if text is not None:
            record, _ = parse_model_output(text, idx=row.idx, recording_id=row.recording_id,
                                           curr_depth=row.curr_depth)
        out[key] = record
    return out


def llama_bench(binary: str, spec: ModelSpec, threads: int | None, n_prompt: int, n_gen: int,
                reps: int) -> dict[str, Any]:
    cmd = [binary, "-m", str(spec.path), "-dev", "none", "-ngl", "0", "-p", str(n_prompt), "-n", str(n_gen),
           "-r", str(reps), "-o", "json"]
    if threads:
        cmd += ["-t", str(threads)]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=1800, check=True)
        rows = json.loads(out.stdout)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        return {"status": "error", "error": type(exc).__name__}
    result: dict[str, Any] = {"status": "ok", "n_prompt": n_prompt, "n_gen": n_gen, "repetitions": reps,
                              "build": rows[0].get("build_commit") if rows else None}
    for row in rows:
        kind = "pp" if row.get("n_prompt") else "tg"
        result[f"{kind}_tokens_per_second"] = round(float(row["avg_ts"]), 2)
        result[f"{kind}_stdev"] = round(float(row.get("stddev_ts", 0.0)), 2)
        result["threads"] = row.get("n_threads")
    return result


def run_speed(specs: list[ModelSpec], rows: list[bench.PromptRow], args: argparse.Namespace,
              serve: ServeFactory = serve_through_router) -> tuple[dict[str, dict], dict[str, dict]]:
    """Per file: latency summary + parse rate. Returns (speed rows, parsed records by alias)."""
    schema_for, _ = bench.schema_source()
    speed: dict[str, dict] = {}
    parsed: dict[str, dict] = {}
    for spec in specs:
        entry: dict[str, Any] = {"family": spec.family, "quant": spec.quant}
        print(f"[speed] {spec.alias}: serving and timing {len(rows)} calls", file=sys.stderr)
        try:
            with serve(spec, args) as client:
                replies: list[str | None] = []
                samples = bench.measure(text_keeping_caller(client, replies), rows, schema_for,
                                        warmup=args.warmup)
                warm = len(replies) - sum(1 for s in samples if s.ok)
                replies = replies[warm:]          # drop warm-up replies; only timed ones are matched
        except Exception as exc:  # a file that will not serve is a failed row, not the end of the run
            entry.update(status="error", error=bench._error_label(exc))
            speed[spec.alias] = entry
            continue
        records = parse_replies(rows, samples, replies)
        parsed[spec.alias] = records
        summary = bench.summarize(samples)
        entry.update(status="ok" if summary["ok"] else "error", summary=summary,
                     samples=[asdict(s) for s in samples],
                     replies={"distinct_prompts": len(records),
                              "parsed_as_annotation": sum(1 for r in records.values() if r is not None)})
        if args.llama_bench:
            entry["llama_bench"] = llama_bench(args.llama_bench_binary, spec, args.threads,
                                               args.bench_prompt, args.bench_gen, args.bench_reps)
        speed[spec.alias] = entry
    return speed, parsed


def kan49_floor(path: Path = KAN49_FLOOR) -> dict[str, Any] | None:
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return {"file": str(path.relative_to(RUNTIME)), "label": data.get("label"),
            "measured_at": data.get("measured_at"),
            "router_p50_ms": data["runs"]["router"]["summary"]["p50_ms"],
            "router_p95_ms": data["runs"]["router"]["summary"]["p95_ms"],
            "router_dispatch_p50_ms": data["derived"]["router_dispatch_overhead"].get("p50_ms"),
            "note": "KAN-49 baseline: the stack's own cost with a stub model, no inference."}


def compare_speed(specs: list[ModelSpec], speed: dict[str, dict], floor: dict | None) -> list[dict]:
    """One row per quantized file against the unquantized file of its family."""
    rows = []
    for spec in specs:
        if spec.unquantized:
            continue
        row: dict[str, Any] = {"family": spec.family, "quant": spec.quant, "reference": None}
        refs = [s for s in specs if s.family == spec.family and s.unquantized]
        q = speed.get(spec.alias, {})
        if q.get("status") != "ok":
            row.update(status=FAIL, why="the quantized file did not serve")
        elif not refs:
            row.update(status=UNDECIDED, why="no unquantized file of this family was measured")
        else:
            ref = speed.get(refs[0].alias, {})
            row["reference"] = refs[0].quant
            if ref.get("status") != "ok":
                row.update(status=UNDECIDED, why="the unquantized reference did not serve")
            else:
                qs, rs = q["summary"], ref["summary"]
                row["p50_speedup"] = round(rs["p50_ms"] / qs["p50_ms"], 3)
                row["p95_speedup"] = round(rs["p95_ms"] / qs["p95_ms"], 3)
                if qs.get("tokens_per_second") and rs.get("tokens_per_second"):
                    row["tokens_per_second_ratio"] = round(qs["tokens_per_second"] / rs["tokens_per_second"], 3)
                faster = qs["p50_ms"] < rs["p50_ms"] and qs["p95_ms"] < rs["p95_ms"]
                row.update(status=PASS if faster else FAIL,
                           why="p50 and p95 both lower than the unquantized file" if faster
                           else "not faster than the unquantized file at p50 and p95")
        if floor and q.get("status") == "ok":
            p50 = q["summary"]["p50_ms"]
            row["share_of_p50_not_stack"] = round(1 - floor["router_p50_ms"] / p50, 6) if p50 else None
        rows.append(row)
    return rows


def fidelity(specs: list[ModelSpec], parsed: dict[str, dict]) -> list[dict]:
    """Quantized vs unquantized replies on the same prompts: do the scored tags agree?"""
    out = []
    for spec in specs:
        refs = [s for s in specs if s.family == spec.family and s.unquantized]
        if spec.unquantized or not refs or spec.alias not in parsed or refs[0].alias not in parsed:
            continue
        q, r = parsed[spec.alias], parsed[refs[0].alias]
        both = [k for k in q if q[k] is not None and r.get(k) is not None]
        fields = {f: (round(sum(q[k].get(f) == r[k].get(f) for k in both) / len(both), 4) if both else None)
                  for f in SCORED_FIELDS}
        out.append({"family": spec.family, "quant": spec.quant, "reference": refs[0].quant,
                    "prompts": len(q), "both_parsed": len(both), "raw_agreement": fields})
    return out


# --------------------------------------------------------------------------- #
# quality: dev split, frozen-rules comparison
# --------------------------------------------------------------------------- #

def _repo_relative(provenance: dict) -> dict:
    """Rules provenance with the file path relative to the repo, so results carry no home directory."""
    out = dict(provenance)
    path = out.get("path")
    if path and Path(path).is_absolute() and Path(path).resolve().is_relative_to(REPO):
        out["path"] = str(Path(path).resolve().relative_to(REPO))
    return out


def load_ruleset(path: Path = RULES_PATH) -> Any:
    from evals.bench import rules as R
    return R.load_rules(path, require_complete=False)


def missing_dev_inputs(inputs_dir: Path, split: str = "dev") -> list[str]:
    from tagging.model1 import recordings_for  # type: ignore
    return [rid for rid in recordings_for(split) if not (inputs_dir / f"{rid}_parsed.xml").is_file()]


def _sha256_records(records: list[dict]) -> str:
    blob = "\n".join(json.dumps(r, sort_keys=True) for r in sorted(records, key=lambda r: (r["recording_id"], r["idx"])))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def tag_candidate(candidate_id: str, kind: str, gold: list[dict], preds: list[dict], n_sessions: int,
                  provenance: dict) -> dict:
    from tagging.score import score  # type: ignore
    report = score(gold, preds)
    from evals.bench.compare import validate_candidate
    return validate_candidate({
        "candidate_id": candidate_id, "kind": kind, "split": "dev", "n_sessions": n_sessions,
        "n_events": report["n_events"], "gold_sha256": _sha256_records(gold),
        "predictions_sha256": _sha256_records(preds) if preds else None, "missing_sessions": [],
        "metrics": {"tags": {"mean_macro_f1": report["mean_macro_f1"],
                             **{f"{f}_macro_f1": report["fields"][f]["macro_f1"] for f in SCORED_FIELDS}}},
        "provenance": provenance,
    })


def run_quality(specs: list[ModelSpec], args: argparse.Namespace, serve: ServeFactory = serve_through_router,
                inputs_dir: Path | None = None) -> dict[str, Any]:
    """Tag the dev split with each file, score it, and compare against evals/rules.json."""
    from evals.bench import compare as C
    from evals.bench import rules as R

    rs = load_ruleset(Path(args.rules))
    R.guard_split(rs, "dev", final_audit=False)
    section: dict[str, Any] = {"split": "dev", "rules": _repo_relative(R.provenance(rs)),
                               "freeze_readiness": rs.freeze_readiness()}
    try:
        from tagging.model1 import INPUTS, annotate_recording, event_xmls, recordings_for  # type: ignore
        from tagging.score import filter_split, load_jsonl  # type: ignore
        from tagging.baseline import rule_predictions  # type: ignore
    except Exception as exc:
        section.update(status="blocked", why=f"understanding/tagging is not importable ({type(exc).__name__})")
        return section
    inputs_dir = inputs_dir or INPUTS
    missing = missing_dev_inputs(inputs_dir)
    if missing:
        section.update(status="blocked", missing_recordings=missing,
                       why=("the dev split's event XML is not on this machine. It comes from real recordings and "
                            "stays out of git (understanding/README.md); put it in data/private/model_1/inputs/ "
                            "or point AUTODOCS_EVENT_XML_DIR at it, then re-run."))
        return section

    dev_ids = recordings_for("dev")
    gold = filter_split(load_jsonl(UNDERSTANDING / "tagging" / "data" / "labels_v1.jsonl"), "dev")
    gold_ids = {g["recording_id"] for g in gold}
    candidates = [tag_candidate("model1.rule_v1", "rule-floor", gold, rule_predictions(dev_ids, inputs_dir),
                                len(dev_ids), {"model": "understanding/tagging/baseline.py rule_tag"})]
    failures: dict[str, int] = {}
    for spec in specs:
        print(f"[quality] {spec.alias}: tagging the dev split", file=sys.stderr)
        preds: list[dict] = []
        try:
            with serve(spec, args) as client:
                from model_router.integrations.model1 import router_complete
                for rid in dev_ids:
                    run = annotate_recording(rid, event_xmls(inputs_dir / f"{rid}_parsed.xml"),
                                             lambda p, s: router_complete(p, s, client))
                    preds.extend(r for r in run.predictions if r["recording_id"] in gold_ids)
                    failures[spec.alias] = failures.get(spec.alias, 0) + len(run.failures)
        except Exception as exc:
            failures[spec.alias] = -1
            section.setdefault("errors", {})[spec.alias] = bench._error_label(exc)
            continue
        candidates.append(tag_candidate(f"model1.{spec.alias}", "quantized", gold, preds, len(dev_ids),
                                        {"model": spec.path.name, "quant": spec.quant,
                                         "decoding": "model_router.integrations.model1.tagging_params"}))
    report = C.compare(candidates, rs, split="dev", mode="auto")
    section.update(status="measured", mode=report["mode"], unparsed_events=failures,
                   floor=report["floor"], candidates=[
                       {k: row[k] for k in ("candidate_id", "kind", "n_events", "values", "floor_delta",
                                            "verdict", "checks", "predictions_sha256")}
                       for row in report["candidates"]],
                   warnings=report["warnings"])
    return section


# --------------------------------------------------------------------------- #
# verdict
# --------------------------------------------------------------------------- #

def verdict(speed_rows: list[dict], target: dict, speed: dict[str, dict], quality: dict) -> dict[str, Any]:
    checks: list[dict] = []
    for row in speed_rows:
        checks.append({"check": f"faster_than_unquantized.{row['family']}.{row['quant']}",
                       "status": row["status"], "why": row.get("why")})
    limit = bench.target_value(target)
    for alias, entry in speed.items():
        if entry.get("status") != "ok" or entry["quant"] in UNQUANTIZED:
            continue
        met = bench.evaluate_target(target, entry["summary"]["p95_ms"])
        checks.append({"check": f"p95_target.{alias}", "status": UNDECIDED if met is None else (PASS if met else FAIL),
                       "why": f"{bench.TARGET_PARAM} is unset in eval/latency_target.json" if limit is None
                       else f"p95 {entry['summary']['p95_ms']} ms vs {limit} ms"})
    if quality.get("status") != "measured":
        checks.append({"check": "quality.dev", "status": UNDECIDED, "why": quality.get("why")})
    elif quality.get("mode") != "gate":
        checks.append({"check": "quality.dev", "status": UNDECIDED,
                       "why": "evals/rules.json is not frozen, so the comparison ran in report mode (no pass marks)"})
    else:
        for row in quality["candidates"]:
            if row["kind"] == "quantized":
                checks.append({"check": f"quality.dev.{row['candidate_id']}",
                               "status": PASS if row["verdict"] == "pass" else FAIL, "why": row["verdict"]})
    statuses = {c["status"] for c in checks}
    overall = FAIL if FAIL in statuses else (UNDECIDED if UNDECIDED in statuses or not checks else PASS)
    return {"overall": overall, "checks": checks}


EXIT = {PASS: 0, FAIL: 1, UNDECIDED: 2}


# --------------------------------------------------------------------------- #
# results
# --------------------------------------------------------------------------- #

FORBIDDEN_FRAGMENTS = ("<event", "<user_input", "<system_output")


def assert_no_text(payload: dict, rows: list[bench.PromptRow]) -> None:
    """Prompts, replies and event XML never reach the results file."""
    bench._assert_no_text(payload, rows)
    blob = json.dumps(payload, default=str)
    for row in rows:  # also as JSON-escaped text: a prompt's newlines are "\\n" inside the file
        for probe in (row.prompt[:80], row.prompt[-80:]):
            probe = json.dumps(probe.strip())[1:-1]
            if len(probe) >= 24 and probe in blob:
                raise AssertionError("result contains prompt text; results hold sizes and hashes only")
    for fragment in FORBIDDEN_FRAGMENTS:
        if fragment in blob:
            raise AssertionError(f"result contains event XML ({fragment!r}); results hold aggregates only")


def default_out(label: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in label)
    return RESULTS_DIR / f"quant_{safe}_{stamp}.json"


def write_result(payload: dict, rows: list[bench.PromptRow], out: Path) -> Path:
    assert_no_text(payload, rows)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(bench.dumps_result(payload), encoding="utf-8")
    return out


def print_report(payload: dict) -> None:
    print(f"\nKAN-52 quant check - {payload['label']} ({payload['measured_at']})")
    print(f"  machine: {payload['hardware']['cpu']}, lab hardware: {payload['hardware']['is_agreed_lab_hardware']}")
    for alias, entry in payload["runs"].items():
        if entry.get("status") != "ok":
            print(f"  {alias:<24} {entry.get('status')}: {entry.get('error')}")
            continue
        s = entry["summary"]
        lb = entry.get("llama_bench", {})
        print(f"  {alias:<24} n={s['ok']} p50={s['p50_ms']} ms p95={s['p95_ms']} ms tok/s={s['tokens_per_second']}"
              f" parsed={entry['replies']['parsed_as_annotation']}/{entry['replies']['distinct_prompts']}"
              + (f" | llama-bench pp={lb.get('pp_tokens_per_second')} tg={lb.get('tg_tokens_per_second')}" if lb else ""))
    for row in payload["speed_vs_unquantized"]:
        print(f"  speed {row['family']} {row['quant']} vs {row['reference']}: {row['status']}"
              f" (p50 x{row.get('p50_speedup')}, p95 x{row.get('p95_speedup')})")
    print(f"  quality (dev): {payload['quality']['status']} - {payload['quality'].get('why') or payload['quality'].get('mode')}")
    print(f"  overall: {payload['verdict']['overall']}")


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="quant_eval.py", description=__doc__.split("\n\n")[0],
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--label", required=True, help="name of the machine these numbers belong to")
    p.add_argument("--model", action="append", type=parse_model_arg, required=True,
                   help="family,QUANT,path to a GGUF; repeat. F16/BF16/F32 rows are the unquantized reference")
    p.add_argument("--stand-in", action="append", default=[], metavar="FAMILY",
                   help="mark a family as a stand-in for Model 1 (not the model that ships)")
    p.add_argument("--split", default="dev", help="quality split; only dev is allowed (test is refused)")
    p.add_argument("--prompts", default=None, help="speed prompts JSONL (default: the synthetic KAN-49 fixture)")
    p.add_argument("--n", type=int, default=10, help="timed calls per file (prompts are cycled)")
    p.add_argument("--warmup", type=int, default=1, help="untimed calls per file first")
    p.add_argument("--threads", type=int, default=5, help="llama.cpp threads (KAN-50 used 5)")
    p.add_argument("--ctx", type=int, default=8192, help="llama-server context (serve/model1.sh uses 8192)")
    p.add_argument("--timeout", type=float, default=900.0, help="per-call timeout, seconds")
    p.add_argument("--load-timeout", type=float, default=900.0, help="seconds to wait for a model to load")
    p.add_argument("--llama-server", default=shutil.which("llama-server") or "llama-server")
    p.add_argument("--llama-bench", action="store_true", help="also run llama-bench on each file")
    p.add_argument("--llama-bench-binary", default=shutil.which("llama-bench") or "llama-bench")
    p.add_argument("--bench-prompt", type=int, default=512)
    p.add_argument("--bench-gen", type=int, default=128)
    p.add_argument("--bench-reps", type=int, default=2)
    p.add_argument("--skip-quality", action="store_true", help="speed only; quality is recorded as not run")
    p.add_argument("--rules", default=str(RULES_PATH))
    p.add_argument("--require-target", action="store_true", help="kept for the KAN-49 contract: unset target -> exit 2")
    p.add_argument("--hardware-is-agreed-lab", action="store_true")
    p.add_argument("--no-hash", action="store_true", help="skip sha256 of the model files")
    p.add_argument("--context", default=None, help="free text recorded with the result (machine state, base)")
    p.add_argument("--out", default=None)
    return p


def main(argv: list[str] | None = None, serve: ServeFactory = serve_through_router) -> int:
    args = build_parser().parse_args(argv)
    if args.split != "dev":
        print(f"refusing --split {args.split}: KAN-52 compares on dev only. The held-out test split is scored "
              "once, at the final audit (KAN-40, KAN-118).", file=sys.stderr)
        return 2
    specs: list[ModelSpec] = args.model
    missing = [str(s.path) for s in specs if not s.path.is_file()]
    if missing:
        print("model file(s) not found: " + ", ".join(missing), file=sys.stderr)
        return 1
    prompts_path = Path(args.prompts) if args.prompts else bench.SYNTHETIC_PROMPTS
    rows, cycled = bench.take(bench.read_prompt_rows(prompts_path), args.n)

    speed, parsed = run_speed(specs, rows, args, serve)
    floor = kan49_floor()
    speed_rows = compare_speed(specs, speed, floor)
    quality = ({"status": "not_run", "why": "--skip-quality"} if args.skip_quality
               else run_quality(specs, args, serve))
    target = bench.load_target()
    result_verdict = verdict(speed_rows, target, speed, quality)
    _, schema_desc = bench.schema_source()
    payload = {
        "schema": RESULT_SCHEMA,
        "ticket": "KAN-52",
        "label": args.label,
        "measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git": bench.git_provenance(),
        "run_context": args.context,
        "hardware": bench.hardware(args.hardware_is_agreed_lab),
        "models": [{**file_record(s, not args.no_hash), "stand_in_for_model1": s.family in args.stand_in}
                   for s in specs],
        "stack": {
            "path": "RouterClient -> router (FastAPI/uvicorn, loopback, ROUTING_ENABLED=false, CLOUD_ALLOWED=false) "
                    "-> llama-server on CPU (--device none -ngl 0 -np 1)",
            "threads": args.threads, "ctx": args.ctx, "prompt_cache": "off (--cache-ram 0)",
            "response_format": schema_desc,
            "generation_params": "model_router.integrations.model1.tagging_params (temperature 0, max_tokens 700, seed 42)",
            "prompts": {"source": str(prompts_path.relative_to(RUNTIME) if prompts_path.is_relative_to(RUNTIME)
                                      else prompts_path), "used": len(rows), "cycled": cycled,
                        "synthetic": all(r.synthetic for r in rows), "warmup_calls_discarded": args.warmup},
            "one_model_in_memory_at_a_time": True,
        },
        "kan49_baseline": floor,
        "target": target,
        "runs": speed,
        "speed_vs_unquantized": speed_rows,
        "fidelity_vs_unquantized": {
            "what": "agreement of tool/result/mistake between a quantized file's reply and the unquantized file's "
                    "reply to the same prompt. Says whether quantization changed the answer on these prompts; it is "
                    "not the quality test (no gold labels).",
            "rows": fidelity(specs, parsed),
        },
        "quality": quality,
        "verdict": result_verdict,
    }
    out = Path(args.out) if args.out else default_out(args.label)
    write_result(payload, rows, out)
    print_report(payload)
    print(f"\nwrote {out}")
    code = EXIT[result_verdict["overall"]]
    if code == 0 and args.require_target and bench.target_value(target) is None:
        code = 2
    return code


if __name__ == "__main__":
    sys.exit(main())
