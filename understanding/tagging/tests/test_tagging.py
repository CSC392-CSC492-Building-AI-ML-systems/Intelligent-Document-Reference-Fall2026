import json
from collections import Counter
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from tagging import baseline
from tagging.events import HIDDEN_INPUT, INPUTS, load_events
from tagging.score import agreement, cohen_kappa, key, load_jsonl, macro_f1, score

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "schema" / "annotation_v1.schema.json").read_text(encoding="utf-8"))
LABELS = load_jsonl(ROOT / "data" / "labels_v1.jsonl")
SPLIT = json.loads((ROOT / "data" / "split_v1.json").read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA)

needs_event_xml = pytest.mark.skipif(
    not all((INPUTS / f"{rec}_parsed.xml").exists() for rec in SPLIT["dev"] + SPLIT["test"]),
    reason=f"event XML is not in git; put it in {INPUTS} or set AUTODOCS_EVENT_XML_DIR",
)

CORE = {"idx": 0, "goal": "Install asciinema", "tool": "apt", "result": "success", "mistake": "none"}


def errors(record):
    return [e.message for e in VALIDATOR.iter_errors(record)]


# Schema

def test_schema_is_valid_json_schema():
    Draft202012Validator.check_schema(SCHEMA)


def test_schema_examples_validate():
    for example in SCHEMA["examples"]:
        assert errors(example) == []


def test_core_record_validates_and_old_fields_are_still_allowed():
    assert errors(CORE) == []
    assert errors({**CORE, "summary": "User installs asciinema", "depth": -1}) == []


@pytest.mark.parametrize("field", ["idx", "goal", "tool", "result", "mistake"])
def test_each_core_field_is_required(field):
    record = dict(CORE)
    del record[field]
    assert errors(record)


@pytest.mark.parametrize(
    "change",
    [
        {"result": "worked"},
        {"mistake": "bad_luck"},
        {"tool": "Apt"},
        {"tool": "/usr/bin/apt"},
        {"tool": "a" * 41},
        {"idx": -1},
        {"depth": -2},
        {"unexpected": 1},
    ],
)
def test_invalid_values_are_rejected(change):
    assert errors({**CORE, **change})


def test_schema_compiles_for_constrained_decoding():
    lmfe = pytest.importorskip("lmformatenforcer")
    parser = lmfe.JsonSchemaParser(SCHEMA)
    text = json.dumps(CORE)
    for ch in text:
        assert ch in parser.get_allowed_characters()
        parser = parser.add_character(ch)
    assert parser.can_end()


# Labeled set and split

def test_every_label_validates():
    for record in LABELS:
        assert errors(record) == [], (key(record), errors(record))


def test_labels_are_unique():
    keys = [key(r) for r in LABELS]
    assert len(keys) == len(set(keys))


@needs_event_xml
def test_labels_cover_every_event_of_their_recording():
    per_recording = Counter(r["recording_id"] for r in LABELS)
    for rec, n in per_recording.items():
        events = load_events(INPUTS / f"{rec}_parsed.xml")
        assert n == len(events), rec
        assert sorted(r["idx"] for r in LABELS if r["recording_id"] == rec) == list(range(len(events)))


def test_split_is_by_session_and_covers_every_labeled_recording():
    dev, test = set(SPLIT["dev"]), set(SPLIT["test"])
    assert not dev & test
    assert {r["recording_id"] for r in LABELS} == dev | test
    assert not (dev | test) & set(SPLIT["excluded"])


# Event rebuilding

@needs_event_xml
def test_commands_are_rebuilt_from_the_echo_and_passwords_are_hidden():
    events = load_events(INPUTS / "1727009412_parsed.xml")
    assert [c.text for c in events[0].commands] == ["ssh 10.0.7.138"]
    assert [c.text for c in events[1].commands] == [HIDDEN_INPUT]
    assert [c.text for c in events[2].commands] == ["sudo apt install asciinema", HIDDEN_INPUT]


@needs_event_xml
def test_backspace_is_applied():
    events = load_events(INPUTS / "1727009556_parsed.xml")
    assert events[0].commands[0].text == "ssh 10.0.7.138"


@needs_event_xml
def test_tab_completion_is_kept():
    events = load_events(INPUTS / "rene.annotated1_parsed.xml")
    assert events[0].commands[0].text == "cd deerhacks/"


# Scorer

def test_macro_f1_perfect_and_all_wrong():
    assert macro_f1(["a", "b", "a"], ["a", "b", "a"]) == 1.0
    assert macro_f1(["a", "a"], ["b", "b"]) == 0.0


def test_macro_f1_hand_computed():
    # a: tp=1 fp=0 fn=1 -> 2/3; b: tp=1 fp=1 fn=0 -> 2/3; mean 2/3
    assert macro_f1(["a", "a", "b"], ["a", "b", "b"]) == pytest.approx(2 / 3)


def test_missing_predictions_count_as_wrong():
    gold = [{**CORE, "recording_id": "r", "idx": 0}, {**CORE, "recording_id": "r", "idx": 1}]
    report = score(gold, [gold[0]])
    assert report["fields"]["tool"]["accuracy"] == 0.5


def test_cohen_kappa_hand_computed():
    assert cohen_kappa(["a", "b"], ["a", "b"]) == 1.0
    # observed 0.5, expected 0.5 -> 0
    assert cohen_kappa(["a", "a", "b", "b"], ["a", "b", "a", "b"]) == pytest.approx(0.0)


def test_agreement_of_a_label_file_with_itself_is_perfect():
    report = agreement(LABELS, LABELS)
    assert report["n_shared_events"] == len(LABELS)
    assert all(f["kappa"] == 1.0 for f in report["fields"].values())


# Baselines

@needs_event_xml
def test_baseline_predictions_validate_and_never_copy_output():
    report, preds = baseline.run()
    assert len(preds) == len(LABELS)
    for p in preds:
        assert errors(p) == []
        assert p["goal"] == "Respond to a prompt" or p["goal"] == f"Run {p['tool']}"
    for p in baseline.majority_predictions(LABELS, report["majority_values_from_dev"]):
        assert errors(p) == []


@needs_event_xml
def test_rule_baseline_beats_majority_on_every_split():
    report, _ = baseline.run()
    for split, by_name in report["splits"].items():
        assert by_name["rule"]["mean_macro_f1"] > by_name["majority"]["mean_macro_f1"], split


@needs_event_xml
def test_documented_baseline_matches_a_fresh_run():
    report, _ = baseline.run()
    committed = json.loads(baseline.RESULTS.read_text(encoding="utf-8"))
    assert committed == report
