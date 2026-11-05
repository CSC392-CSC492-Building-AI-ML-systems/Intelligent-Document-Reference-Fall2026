"""KAN-40: paired, session-resampled comparison against the baseline."""
import json
import os
import subprocess
import sys

import pytest

from tagging.baseline import rule_predictions
from tagging.compare import LABELS, REPO, compare, load_rule, verdict
from tagging.events import INPUTS
from tagging.score import filter_split, load_jsonl

RULE = load_rule()
RESULT = REPO / "tagging" / "results" / "kan40_v1.json"
TEST_PREDS = REPO.parent / "data" / "private" / "tagging" / "model1_preds_test_00d5038.jsonl"


def event(rec, idx, tool="apt", result="success", mistake="none"):
    return {"recording_id": rec, "idx": idx, "goal": "g", "tool": tool, "result": result, "mistake": mistake}


def sessions(n, per=3):
    return [
        event(f"s{s}", i, tool=("apt", "ssh", "tar")[i % 3], result=("success", "failure")[i % 2])
        for s in range(n)
        for i in range(per)
    ]


def wrong(records):
    return [{**r, "tool": "none", "result": "unknown", "mistake": "other"} for r in records]


def test_pass_rule_is_fixed_before_results():
    assert RULE["margin"] > 0
    assert RULE["resample_unit"] == "session"
    assert RULE["min_test_sessions"] >= 12


@pytest.mark.parametrize(
    "low, high, n, expected",
    [
        (0.30, 0.50, 12, "pass"),
        (-0.05, 0.10, 12, "fail"),
        (0.05, 0.30, 12, "inconclusive"),
        (0.30, 0.50, 2, "provisional"),
    ],
)
def test_verdict(low, high, n, expected):
    assert verdict(low, high, n, {**RULE, "margin": 0.10}) == expected


def test_identical_taggers_have_zero_gap_and_fail():
    gold = sessions(12)
    report = compare(gold, gold, gold, RULE)
    assert report["gap"]["mean_macro_f1"] == 0
    assert report["gap"]["interval"] == [0, 0]
    assert report["verdict"] == "fail"


def test_perfect_model_against_wrong_baseline_passes():
    gold = sessions(12)
    report = compare(gold, gold, wrong(gold), RULE)
    assert report["gap"]["mean_macro_f1"] == 1.0
    assert report["verdict"] == "pass"


def test_too_few_sessions_is_provisional_even_with_a_large_gap():
    gold = sessions(2)
    assert compare(gold, gold, wrong(gold), RULE)["verdict"] == "provisional"


def test_missing_model_predictions_count_as_wrong():
    gold = sessions(12)
    report = compare(gold, [], gold, RULE)
    assert report["model"]["fields"]["tool"]["accuracy"] == 0
    assert report["per_event"][0]["tool"]["model"] == "<missing>"


def test_same_seed_gives_same_interval():
    gold = sessions(12)
    model = gold[:20] + wrong(gold[20:])
    assert compare(gold, model, wrong(gold), RULE)["gap"] == compare(gold, model, wrong(gold), RULE)["gap"]


def test_report_never_copies_free_text():
    gold = sessions(12)
    report = compare(gold, gold, wrong(gold), RULE)
    for row in report["per_event"]:
        assert set(row) == {"recording_id", "idx", "tool", "result", "mistake"}


def test_one_setting_moves_the_split_for_runner_guard_and_scorer(tmp_path):
    split = tmp_path / "split_new.json"
    split.write_text(json.dumps({"dev": ["d1"], "test": ["t1", "t2"]}), encoding="utf-8")
    check = (
        "from tagging.model1 import recordings_for\n"
        "from tagging.model1_prompt import check_examples\n"
        "from tagging.score import filter_split\n"
        "assert recordings_for('test') == ['t1', 't2']\n"
        "assert [r['recording_id'] for r in filter_split([{'recording_id': 't2'}, {'recording_id': 'd1'}], 'test')] == ['t2']\n"
        "try:\n"
        "    check_examples([{'recording_id': 't1'}], 'other')\n"
        "except ValueError:\n"
        "    pass\n"
        "else:\n"
        "    raise AssertionError('test session accepted as a shot')\n"
    )
    env = {**os.environ, "AUTODOCS_TAG_SPLIT": str(split)}
    subprocess.run([sys.executable, "-c", check], cwd=REPO, env=env, check=True)


@pytest.mark.skipif(
    not TEST_PREDS.exists() or not INPUTS.exists(),
    reason="Model 1 test predictions and event XML are not in git",
)
def test_committed_result_matches_a_fresh_run():
    committed = json.loads(RESULT.read_text(encoding="utf-8"))
    gold = filter_split(load_jsonl(LABELS), "test")
    fresh = compare(gold, load_jsonl(TEST_PREDS), rule_predictions(sorted({g["recording_id"] for g in gold})), RULE)
    assert {k: committed[k] for k in fresh} == fresh
    assert committed["model"]["mean_macro_f1"] == 0.7415
    assert committed["baseline"]["mean_macro_f1"] == 0.3899
