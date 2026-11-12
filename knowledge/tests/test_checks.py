"""The usefulness and latency checks (KAN-100)."""
import json

from copilot.checks import CASES, TARGET_MS, main, run_latency, run_usefulness, write_sessions
from copilot.hints import Hinter
from copilot.live import LiveSessions
from sessions.mock import load_sessions
from sessions.tools import SessionTools


def test_every_labeled_failure_gets_the_right_hint_or_the_right_silence():
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    result = run_usefulness(cases, Hinter(SessionTools(load_sessions())))
    assert [r["command"] for r in result["rows"] if not r["ok"]] == []
    helpful, silent = result["fixed_before_got_the_right_hint"], result["stayed_silent_when_it_should"]
    assert helpful[1] >= 10 and silent[1] >= 10  # enough of each kind to mean something


def test_a_hint_that_misses_the_fix_counts_against_it():
    cases = [{"command": "sudo nginx -t", "exit_code": 1, "expect": "something else entirely"},
             {"command": "ls", "exit_code": 2, "expect": "a hint that never comes"},
             {"command": "sudo nginx -t", "exit_code": 1}]
    result = run_usefulness(cases, Hinter(SessionTools(load_sessions())))
    assert [r["ok"] for r in result["rows"]] == [False, False, False]
    assert result["fixed_before_got_the_right_hint"] == (0, 2)
    assert result["hints_shown_that_were_right"] == (0, 2)


def test_the_check_exits_nonzero_when_a_case_fails(tmp_path, monkeypatch, capsys):
    bad = tmp_path / "cases.json"
    bad.write_text(json.dumps([{"command": "ls", "exit_code": 2, "expect": "never"}]), encoding="utf-8")
    monkeypatch.setattr("copilot.checks.CASES", bad)
    assert main(["usefulness"]) == 1
    assert "FAIL" in capsys.readouterr().out


def test_the_synthetic_store_holds_a_fixable_failure(tmp_path):
    command = write_sessions(tmp_path, 100)
    live = LiveSessions(tmp_path)
    assert len(live.tools.events) >= 100
    assert Hinter(live.tools, live=live).hint(command, 1) is not None


def test_latency_reports_percentiles_on_mock_and_live_stores():
    mock = run_latency(None, False, 5)
    assert mock["events"] == len(load_sessions()) and 0 < mock["p50_ms"] <= mock["p95_ms"] <= mock["max_ms"]
    assert mock["target_ms"] == TARGET_MS
    live = run_latency(100, True, 3)
    assert live["live"] and live["events"] >= 100
