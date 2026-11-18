"""KAN-52: the quantized-model speed and quality check decides only what it measured.

No model is needed. The speed comparison and the verdict are checked on synthetic numbers; one run goes
end to end through the real router in front of the KAN-49 stub server (no inference), and the dev-split
quality path runs on fake event XML. Real numbers come from running eval/quant_eval.py on served GGUFs.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import pytest

RUNTIME = Path(__file__).resolve().parents[1]
for _p in (RUNTIME, RUNTIME / "eval"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import bench_latency as bench  # noqa: E402
import quant_eval as qe  # noqa: E402

try:  # pragma: no cover - import probe
    import model_router  # noqa: F401
    import tagging.model1  # noqa: F401
    import evals.bench.rules  # noqa: F401

    HAVE_STACK = True
except Exception:  # pragma: no cover
    HAVE_STACK = False

needs_stack = pytest.mark.skipif(not HAVE_STACK, reason="needs runtime/model_router, understanding/tagging and evals/bench")


def _summary(p50: float, p95: float, tps: float | None = None) -> dict:
    return {"ok": 5, "p50_ms": p50, "p95_ms": p95, "tokens_per_second": tps}


def _specs(tmp_path: Path, *quants: str) -> list[qe.ModelSpec]:
    return [qe.ModelSpec("fam", q, tmp_path / f"{q}.gguf") for q in quants]


# --------------------------------------------------------------------------- #
# model arguments
# --------------------------------------------------------------------------- #

def test_model_arg_parses_and_marks_unquantized(tmp_path):
    spec = qe.parse_model_arg(f"qwen2.5-0.5b,f16,{tmp_path}/a.gguf")
    assert (spec.family, spec.quant, spec.unquantized) == ("qwen2.5-0.5b", "F16", True)
    assert qe.parse_model_arg("x,Q4_K_M,/m/b.gguf").unquantized is False
    assert qe.parse_model_arg("x,bf16,/m/b.gguf").unquantized is True


@pytest.mark.parametrize("bad", ["only-a-name", "fam,Q4_K_M", "fam,,/p.gguf", ",Q4,/p.gguf"])
def test_model_arg_rejects_malformed(bad):
    with pytest.raises(argparse.ArgumentTypeError):
        qe.parse_model_arg(bad)


def test_file_record_hashes_without_reading_names_into_text(tmp_path):
    path = tmp_path / "m.gguf"
    path.write_bytes(b"GGUF" + b"\0" * 100)
    rec = qe.file_record(qe.ModelSpec("fam", "Q4_K_M", path))
    assert rec["bytes"] == 104 and len(rec["sha256"]) == 64 and rec["file"] == "m.gguf"
    assert "sha256" not in qe.file_record(qe.ModelSpec("fam", "Q4_K_M", path), with_hash=False)


def test_server_command_is_cpu_only_and_loopback(tmp_path):
    spec = qe.ModelSpec("fam", "Q4_K_M", tmp_path / "m.gguf")
    cmd = qe.llama_server_command("llama-server", spec, 5555, 5, 8192)
    joined = " ".join(cmd)
    assert "--device none" in joined and "-ngl 0" in joined and "--host 127.0.0.1" in joined
    assert "--jinja" in cmd and cmd[cmd.index("--threads") + 1] == "5"
    assert cmd[cmd.index("--cache-ram") + 1] == "0"  # repeated prompts must not be served from cache


# --------------------------------------------------------------------------- #
# speed comparison
# --------------------------------------------------------------------------- #

def test_quant_faster_than_unquantized_passes(tmp_path):
    specs = _specs(tmp_path, "F16", "Q4_K_M")
    speed = {"fam-f16": {"status": "ok", "quant": "F16", "summary": _summary(1000, 1500, 20)},
             "fam-q4_k_m": {"status": "ok", "quant": "Q4_K_M", "summary": _summary(500, 600, 40)}}
    floor = {"router_p50_ms": 1.5}
    [row] = qe.compare_speed(specs, speed, floor)
    assert row["status"] == qe.PASS and row["reference"] == "F16"
    assert row["p50_speedup"] == 2.0 and row["p95_speedup"] == 2.5 and row["tokens_per_second_ratio"] == 2.0
    assert row["share_of_p50_not_stack"] == pytest.approx(1 - 1.5 / 500)


def test_quant_slower_at_p95_fails(tmp_path):
    specs = _specs(tmp_path, "F16", "Q8_0")
    speed = {"fam-f16": {"status": "ok", "quant": "F16", "summary": _summary(1000, 1100)},
             "fam-q8_0": {"status": "ok", "quant": "Q8_0", "summary": _summary(900, 1200)}}
    [row] = qe.compare_speed(specs, speed, None)
    assert row["status"] == qe.FAIL


def test_no_unquantized_reference_is_undecided_not_pass(tmp_path):
    specs = _specs(tmp_path, "Q4_K_M")
    speed = {"fam-q4_k_m": {"status": "ok", "quant": "Q4_K_M", "summary": _summary(10, 20)}}
    [row] = qe.compare_speed(specs, speed, None)
    assert row["status"] == qe.UNDECIDED and "no unquantized" in row["why"]


def test_quant_that_did_not_serve_fails(tmp_path):
    specs = _specs(tmp_path, "F16", "Q4_K_M")
    speed = {"fam-f16": {"status": "ok", "quant": "F16", "summary": _summary(10, 20)},
             "fam-q4_k_m": {"status": "error", "quant": "Q4_K_M", "error": "TimeoutError"}}
    [row] = qe.compare_speed(specs, speed, None)
    assert row["status"] == qe.FAIL


def test_fidelity_counts_agreement_only_where_both_parsed(tmp_path):
    specs = _specs(tmp_path, "F16", "Q4_K_M")
    rec = lambda tool, result: {"tool": tool, "result": result, "mistake": "none"}  # noqa: E731
    parsed = {"fam-f16": {("r", 0): rec("ls", "success"), ("r", 1): rec("make", "failure"), ("r", 2): rec("x", "success")},
              "fam-q4_k_m": {("r", 0): rec("ls", "success"), ("r", 1): rec("make", "success"), ("r", 2): None}}
    [row] = qe.fidelity(specs, parsed)
    assert row["both_parsed"] == 2
    assert row["raw_agreement"] == {"tool": 1.0, "result": 0.5, "mistake": 1.0}


# --------------------------------------------------------------------------- #
# verdict and exit codes
# --------------------------------------------------------------------------- #

UNSET_TARGET = {"p95_per_event_ms": None}
SET_TARGET = {"p95_per_event_ms": 1000}
OK_SPEED = {"fam-q4_k_m": {"status": "ok", "quant": "Q4_K_M", "summary": _summary(500, 600)}}
GATED_PASS = {"status": "measured", "mode": "gate",
              "candidates": [{"candidate_id": "model1.fam-q4_k_m", "kind": "quantized", "verdict": "pass"}]}


def test_unset_target_and_unfrozen_rules_are_undecided():
    rows = [{"family": "fam", "quant": "Q4_K_M", "status": qe.PASS}]
    v = qe.verdict(rows, UNSET_TARGET, OK_SPEED, {"status": "measured", "mode": "report", "candidates": []})
    assert v["overall"] == qe.UNDECIDED and qe.EXIT[v["overall"]] == 2
    assert {c["check"]: c["status"] for c in v["checks"]}["p95_target.fam-q4_k_m"] == qe.UNDECIDED


def test_everything_measured_and_passing_exits_zero():
    rows = [{"family": "fam", "quant": "Q4_K_M", "status": qe.PASS}]
    v = qe.verdict(rows, SET_TARGET, OK_SPEED, GATED_PASS)
    assert v["overall"] == qe.PASS and qe.EXIT[v["overall"]] == 0


def test_a_failed_check_beats_undecided():
    rows = [{"family": "fam", "quant": "Q4_K_M", "status": qe.FAIL}]
    v = qe.verdict(rows, UNSET_TARGET, OK_SPEED, {"status": "blocked", "why": "no XML"})
    assert v["overall"] == qe.FAIL and qe.EXIT[v["overall"]] == 1


def test_over_target_fails_and_gated_quality_fail_fails():
    slow = {"fam-q4_k_m": {"status": "ok", "quant": "Q4_K_M", "summary": _summary(900, 1500)}}
    assert qe.verdict([], SET_TARGET, slow, GATED_PASS)["overall"] == qe.FAIL
    failed = {**GATED_PASS, "candidates": [{**GATED_PASS["candidates"][0], "verdict": "fail"}]}
    assert qe.verdict([], SET_TARGET, OK_SPEED, failed)["overall"] == qe.FAIL


def test_test_split_is_refused_before_anything_runs(tmp_path, capsys):
    model = tmp_path / "m.gguf"
    model.write_bytes(b"GGUF")

    def never(*_a, **_k):
        raise AssertionError("nothing may be served for a refused split")

    code = qe.main(["--label", "t", "--model", f"fam,Q4_K_M,{model}", "--split", "test",
                    "--out", str(tmp_path / "out.json")], serve=never)
    assert code == 2 and not (tmp_path / "out.json").exists()
    assert "dev only" in capsys.readouterr().err


def test_missing_model_file_exits_one(tmp_path):
    code = qe.main(["--label", "t", "--model", f"fam,Q4_K_M,{tmp_path}/absent.gguf",
                    "--out", str(tmp_path / "o.json")], serve=lambda *a: None)
    assert code == 1


# --------------------------------------------------------------------------- #
# privacy of the results file
# --------------------------------------------------------------------------- #

def test_results_refuse_event_xml_and_prompt_text():
    rows = bench.read_prompt_rows(bench.SYNTHETIC_PROMPTS)
    with pytest.raises(AssertionError):
        qe.assert_no_text({"x": "<event>\n <user_input>ls</user_input></event>"}, rows)
    with pytest.raises(AssertionError):
        qe.assert_no_text({"x": rows[0].prompt[:200]}, rows)
    qe.assert_no_text({"p50_ms": 1.0, "sha256": "ab" * 32}, rows)


def test_committed_results_hold_no_text():
    for path in sorted((RUNTIME / "eval" / "results").glob("quant_*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        qe.assert_no_text(payload, bench.read_prompt_rows(bench.SYNTHETIC_PROMPTS))
        assert payload["schema"] == qe.RESULT_SCHEMA
        quality = payload["quality"]
        assert quality.get("split") == "dev" or quality.get("status") == "not_run"
        assert payload["hardware"]["is_agreed_lab_hardware"] is False
        assert str(Path.home()) not in path.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- #
# end to end through the real router, stub model (no inference)
# --------------------------------------------------------------------------- #

class _SlowClient:
    """A RouterClient that takes a fixed extra time per call, so speed has a known answer."""

    def __init__(self, client, delay_s: float):
        self._client, self._delay = client, delay_s

    def chat(self, *a, **k):
        time.sleep(self._delay)
        return self._client.chat(*a, **k)


def stub_serve(delays: dict[str, float]):
    @contextmanager
    def serve(spec: qe.ModelSpec, args: argparse.Namespace):
        from model_router.client import RouterClient

        stub = bench.StubLocalServer()
        service = bench.RouterService(f"{stub.url}/v1", spec.alias)
        client = RouterClient(service.url, timeout_s=30)
        try:
            yield _SlowClient(client, delays.get(spec.quant, 0.0))
        finally:
            client.close()
            service.stop()
            stub.stop()
    return serve


@needs_stack
def test_end_to_end_through_router_writes_a_clean_result(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTODOCS_EVENT_XML_DIR", str(tmp_path / "no-xml-here"))
    f16, q4 = tmp_path / "f16.gguf", tmp_path / "q4.gguf"
    f16.write_bytes(b"GGUF-f16")
    q4.write_bytes(b"GGUF-q4")
    out = tmp_path / "quant.json"
    code = qe.main(["--label", "test-machine", "--model", f"fam,F16,{f16}", "--model", f"fam,Q4_K_M,{q4}",
                    "--stand-in", "fam", "--n", "4", "--warmup", "1", "--out", str(out)],
                   serve=stub_serve({"F16": 0.08, "Q4_K_M": 0.0}))
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["ticket"] == "KAN-52" and payload["schema"] == qe.RESULT_SCHEMA
    assert {r["status"] for r in payload["runs"].values()} == {"ok"}
    assert payload["runs"]["fam-q4_k_m"]["summary"]["calls"] == 4
    [row] = payload["speed_vs_unquantized"]
    assert row["status"] == qe.PASS and row["p50_speedup"] > 1
    assert all(m["stand_in_for_model1"] for m in payload["models"])
    # the stub has no inference and the target is unset, so the run must not claim a pass
    assert code == 2 and payload["verdict"]["overall"] == qe.UNDECIDED
    assert payload["quality"]["status"] in ("blocked", "measured")
    blob = out.read_text(encoding="utf-8")
    assert bench.STUB_REPLY[:60] not in blob and "<event" not in blob


# --------------------------------------------------------------------------- #
# dev-split quality path on fake event XML
# --------------------------------------------------------------------------- #

def _fake_inputs(folder: Path, recordings: list[str]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for i, rid in enumerate(recordings):
        events = "\n".join(bench._fake_event_xml(10 * i + j + 1, 2) for j in range(3))
        (folder / f"{rid}_parsed.xml").write_text(f"<recording>\n{events}\n</recording>\n", encoding="utf-8")


@needs_stack
def test_quality_blocked_without_dev_xml_names_what_is_missing(tmp_path):
    args = qe.build_parser().parse_args(["--label", "t", "--model", f"fam,Q4_K_M,{tmp_path}/m.gguf"])
    section = qe.run_quality([], args, serve=stub_serve({}), inputs_dir=tmp_path / "empty")
    assert section["status"] == "blocked" and section["missing_recordings"]
    assert "data/private/model_1/inputs" in section["why"]
    assert section["rules"]["version"] and section["freeze_readiness"]
    assert not Path(section["rules"].get("path") or "x").is_absolute()  # no home directory in results


@needs_stack
def test_quality_on_dev_scores_and_compares_without_gating_unfrozen_rules(tmp_path):
    from tagging.model1 import recordings_for

    inputs = tmp_path / "inputs"
    _fake_inputs(inputs, recordings_for("dev"))
    args = qe.build_parser().parse_args(["--label", "t", "--model", f"fam,Q4_K_M,{tmp_path}/m.gguf"])
    spec = qe.ModelSpec("fam", "Q4_K_M", tmp_path / "m.gguf")
    section = qe.run_quality([spec], args, serve=stub_serve({}), inputs_dir=inputs)
    assert section["status"] == "measured" and section["split"] == "dev"
    ids = [c["candidate_id"] for c in section["candidates"]]
    assert ids == ["model1.rule_v1", "model1.fam-q4_k_m"]
    # rules-v1 is a draft: report mode, no pass marks, and the verdict says so
    assert section["mode"] == "report" and {c["verdict"] for c in section["candidates"]} == {"ungated"}
    v = qe.verdict([], UNSET_TARGET, {}, section)
    assert v["overall"] == qe.UNDECIDED
    assert "<event" not in json.dumps(section)
