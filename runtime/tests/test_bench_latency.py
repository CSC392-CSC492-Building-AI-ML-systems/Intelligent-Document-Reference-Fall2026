"""KAN-49: the latency harness measures what it says it measures, and nothing else.

What is checked here without any model: the statistics, the "no prompt text in results"
guarantee, the unset-target behaviour, and one real end-to-end floor run over loopback.

What is deliberately skipped, with the ticket that would provide the resource:
- a real per-event number needs a served local model (KAN-50) on the agreed lab hardware
  (KAN-101, which is not named anywhere);
- Model 0 per-decision latency needs the Model 0 weights and service (KAN-50).
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest

RUNTIME = Path(__file__).resolve().parents[1]
if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))

import bench_latency as bench  # noqa: E402

# The harness's floor mode runs the real router; that package arrives with PR #13 (KAN-9).
try:  # pragma: no cover - import probe
    import model_router  # noqa: F401

    HAVE_ROUTER = True
except Exception:  # pragma: no cover
    HAVE_ROUTER = False

needs_router = pytest.mark.skipif(
    not HAVE_ROUTER,
    reason="needs runtime/model_router, which arrives with the KAN-9 router (PR #13); "
           "this branch is based on origin/main, which does not have it",
)


# --------------------------------------------------------------------------- #
# statistics
# --------------------------------------------------------------------------- #

def test_percentile_is_nearest_rank_and_documented():
    values = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]
    assert bench.percentile(values, 50) == 5.0        # ceil(0.5*10) = 5 -> 5th smallest
    assert bench.percentile(values, 95) == 10.0       # ceil(0.95*10) = 10
    assert bench.percentile([4.0], 95) == 4.0
    assert bench.percentile([], 95) is None


def _sample(ms: float, ok: bool = True, tokens: int | None = None) -> bench.Sample:
    return bench.Sample(i=0, recording_id="r", idx=0, prompt_chars=100, prompt_sha256="0" * 64,
                        schema_chars=10, ok=ok, ms=ms, completion_tokens=tokens)


def test_summary_counts_failures_and_ignores_them_in_percentiles():
    summary = bench.summarize([_sample(10), _sample(20), _sample(999, ok=False)])
    assert (summary["calls"], summary["ok"], summary["failed"]) == (3, 2, 1)
    assert summary["max_ms"] == 20


def test_missing_usage_gives_null_tokens_not_zero():
    summary = bench.summarize([_sample(10), _sample(20)])
    assert summary["completion_tokens_total"] is None
    assert summary["tokens_per_second"] is None
    assert "usage" in summary["tokens_note"]


def test_tokens_per_second_only_when_every_call_reported_usage():
    full = bench.summarize([_sample(500, tokens=50), _sample(500, tokens=50)])
    assert full["completion_tokens_total"] == 100
    assert full["tokens_per_second"] == pytest.approx(100.0, rel=0.01)
    partial = bench.summarize([_sample(500, tokens=50), _sample(500)])
    assert partial["tokens_per_second"] is None


def test_router_overhead_is_a_pairwise_difference():
    router = [_sample(12), _sample(14)]
    direct = [_sample(2), _sample(4)]
    overhead = bench.pairwise_overhead(router, direct)
    assert overhead["pairs"] == 2 and overhead["p50_ms"] == 10.0


# --------------------------------------------------------------------------- #
# the target must stay a named, documented parameter - never invented
# --------------------------------------------------------------------------- #

def test_target_file_exists_and_names_one_parameter():
    target = bench.load_target()
    assert target["parameter"] == bench.TARGET_PARAM
    assert bench.MODEL0_TARGET_PARAM in target


def test_target_is_either_unset_or_says_who_agreed_it_and_on_what_hardware():
    """Guards the rule in the handoff: no number without a machine and an owner."""
    target = bench.load_target()
    value = bench.target_value(target)
    if value is None:
        assert target["status"] == "unset"
        assert target["why_null"], "an unset target must say why it is unset"
        assert "KAN-52" in target["needed_before"]
    else:
        assert target["agreed_at"] and target["agreed_by"], "a set target needs a date and a person"
        assert target["hardware"], "a latency target without a machine is meaningless"


def test_evaluate_target_is_null_while_the_target_is_unset():
    unset = {bench.TARGET_PARAM: None}
    assert bench.evaluate_target(unset, 1234.0) is None
    assert bench.evaluate_target({bench.TARGET_PARAM: 2000}, 1234.0) is True
    assert bench.evaluate_target({bench.TARGET_PARAM: 1000}, 1234.0) is False
    assert bench.evaluate_target({bench.TARGET_PARAM: 1000}, None) is None


# --------------------------------------------------------------------------- #
# prompts and the privacy guarantee
# --------------------------------------------------------------------------- #

def test_committed_synthetic_fixture_parses_and_is_marked_synthetic():
    rows = bench.read_prompt_rows(bench.SYNTHETIC_PROMPTS)
    assert len(rows) >= 3
    assert all(row.synthetic for row in rows)
    assert all(len(row.prompt) > 1000 for row in rows), "a fixture far smaller than a real prompt is not a baseline"


def test_prompts_file_without_a_prompt_field_says_how_to_make_one(tmp_path):
    bad = tmp_path / "bad.jsonl"
    bad.write_text('{"recording_id": "x"}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="tagging.model1 prompts"):
        bench.read_prompt_rows(bad)


def test_take_cycles_and_reports_it():
    rows = [bench.PromptRow(prompt="a"), bench.PromptRow(prompt="b")]
    used, cycled = bench.take(rows, 5)
    assert len(used) == 5 and cycled is True
    used, cycled = bench.take(rows, 2)
    assert len(used) == 2 and cycled is False


def test_write_result_refuses_a_payload_holding_prompt_text(tmp_path):
    rows = [bench.PromptRow(prompt="SECRET EVENT XML " * 10)]
    with pytest.raises(AssertionError, match="prompt text"):
        bench.write_result({"oops": rows[0].prompt}, rows, tmp_path / "r.json")


def test_error_labels_carry_no_message_text():
    class Boom(Exception):
        pass

    assert bench._error_label(Boom("prompt text leaked here")) == "Boom"


# --------------------------------------------------------------------------- #
# one real floor run, over loopback, with no model
# --------------------------------------------------------------------------- #

@needs_router
def test_floor_run_measures_the_stack_and_writes_no_text(tmp_path, capsys):
    out = tmp_path / "floor.json"
    code = bench.main(["floor", "--label", "pytest", "--n", "4", "--warmup", "1", "--out", str(out)])
    assert code == 0
    payload = json.loads(out.read_text(encoding="utf-8"))

    assert payload["schema"] == bench.RESULT_SCHEMA and payload["mode"] == "floor"
    assert payload["runs"]["router"]["summary"]["ok"] == 4
    assert payload["runs"]["direct"]["summary"]["ok"] == 4
    assert payload["runs"]["router"]["summary"]["p95_ms"] > 0

    # Every call went to the local stub with routing off, which is how production measures.
    for sample in payload["runs"]["router"]["samples"]:
        assert sample["route_target"] == "local" and sample["route_rule"] == "routing_disabled"
        assert sample["prompt_chars"] > 0 and len(sample["prompt_sha256"]) == 64
        assert sample["completion_tokens"] is None  # the stub reports no usage; never report 0

    # Honesty fields: no inference happened, and the machine is not claimed to be the lab machine.
    assert payload["hardware"]["is_agreed_lab_hardware"] is False
    assert any("no model" in line or "stub" in line for line in payload["not_measured"])
    assert payload["meets_target"] is None

    # No prompt or completion text anywhere in the file.
    blob = out.read_text(encoding="utf-8")
    for row in bench.read_prompt_rows(bench.SYNTHETIC_PROMPTS):
        assert row.prompt[:80] not in blob
    assert bench.STUB_REPLY[:60] not in blob

    printed = capsys.readouterr().out
    assert "not the agreed lab hardware" in printed
    assert "UNSET" in printed or "meets_target" in printed


@needs_router
def test_floor_with_require_target_fails_while_the_target_is_unset(tmp_path):
    out = tmp_path / "floor2.json"
    code = bench.main(["floor", "--label", "pytest", "--n", "2", "--warmup", "0",
                       "--out", str(out), "--require-target"])
    target_is_set = bench.target_value(bench.load_target()) is not None
    assert code == (0 if target_is_set else 2)
    assert out.exists(), "the measurement is still written; only the target check fails"


@needs_router
def test_stub_server_reports_no_usage_block():
    """The stub must not invent token counts: a fabricated usage would fake tok/s."""
    stub = bench.StubLocalServer()
    try:
        import httpx

        body = httpx.post(f"{stub.url}/v1/chat/completions", json={"messages": []}, timeout=10).json()
    finally:
        stub.stop()
    assert "usage" not in body
    assert body["choices"][0]["message"]["content"] == bench.STUB_REPLY


# --------------------------------------------------------------------------- #
# what cannot be measured yet
# --------------------------------------------------------------------------- #

def test_model0_mode_refuses_to_time_a_stand_in(capsys):
    code = bench.main(["model0", "--label", "pytest"])
    assert code == 3
    message = capsys.readouterr().err
    assert "KAN-50" in message and "NOT measured" in message


@needs_router
def test_served_mode_exits_cleanly_when_no_model_is_served(capsys):
    """No router, no numbers: exit 3 naming the ticket that provides the model."""
    code = bench.main(["served", "--label", "pytest", "--router-url", "http://127.0.0.1:1"])
    assert code == 3
    assert "KAN-50" in capsys.readouterr().err


@pytest.mark.skipif(
    not os.environ.get("AUTODOCS_BENCH_ROUTER_URL"),
    reason="needs a served local model behind a running router (KAN-50) on the agreed lab hardware "
           "(KAN-101; that machine is not named in Jira or the repo). Set AUTODOCS_BENCH_ROUTER_URL "
           "and AUTODOCS_BENCH_PROMPTS to run the real per-event measurement.",
)
@needs_router
def test_served_mode_measures_real_per_event_latency(tmp_path):
    prompts = os.environ.get("AUTODOCS_BENCH_PROMPTS")
    assert prompts, "set AUTODOCS_BENCH_PROMPTS to a prompts JSONL from `tagging.model1 prompts`"
    out = tmp_path / "served.json"
    code = bench.main(["served", "--label", os.environ.get("AUTODOCS_BENCH_LABEL", "unnamed-machine"),
                       "--router-url", os.environ["AUTODOCS_BENCH_ROUTER_URL"], "--prompts", prompts,
                       "--n", "5", "--warmup", "1", "--out", str(out)])
    assert code in (0, 4)  # 4 = measured, but over an agreed target
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["runs"]["router"]["summary"]["ok"] >= 1


# --------------------------------------------------------------------------- #
# model0 mode against the real Model 0 service, with a fake llama.cpp behind it (KAN-50)
# --------------------------------------------------------------------------- #

class _FakeLlamaServer:
    """Answers /health and /completion like llama-server, with no model."""

    def __init__(self):
        import json as _json
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        prompts = self.prompts = []

        class Handler(BaseHTTPRequestHandler):
            def _send(self, body):
                data = _json.dumps(body).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):  # noqa: N802
                self._send({"status": "ok"})

            def do_POST(self):  # noqa: N802
                body = _json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                prompts.append(body["prompt"])
                ts = body["grammar"].split('"')[1].split(",")[0]
                self._send({"content": f"{ts}, old event"})

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


def _serve(app):
    import uvicorn

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=bench._free_port(), log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.02)
    return server, f"http://127.0.0.1:{server.config.port}"


def test_model0_mode_times_the_service_with_distinct_windows(tmp_path):
    from model0.config import Model0Settings
    from model0.service import LlamaServerClassifier, create_app

    llama = _FakeLlamaServer()
    settings = Model0Settings(llama.url, "test-model", "Q4_K_M", 5)
    server, url = _serve(create_app(LlamaServerClassifier(llama.url), settings))
    try:
        out = tmp_path / "m0.json"
        code = bench.main(["model0", "--label", "pytest", "--model0-url", url, "--n", "3", "--warmup", "1",
                           "--out", str(out)])
    finally:
        server.should_exit = True
        llama.stop()
    assert code == 0
    result = json.loads(out.read_text())
    assert result["mode"] == "model0" and result["runs"]["model0"]["summary"]["ok"] == 3
    assert result["stack"]["service_health"]["quant"] == "Q4_K_M"
    assert len(set(llama.prompts)) == 4  # warmup + 3, all different: no free prompt-cache hits
    assert "demo@box" not in out.read_text()  # timings only, no window text


def test_model0_mode_refuses_a_service_that_is_not_backed_by_llama_cpp(capsys):
    from fastapi import FastAPI

    app = FastAPI()
    app.get("/health")(lambda: {"status": "ok", "backend": "fake"})
    server, url = _serve(app)
    try:
        assert bench.main(["model0", "--label", "pytest", "--model0-url", url]) == 3
    finally:
        server.should_exit = True
    assert "NOT measured" in capsys.readouterr().err
