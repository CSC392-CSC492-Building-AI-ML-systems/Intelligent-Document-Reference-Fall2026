"""KAN-38: Model 1 emits AnnotationStandard tags without reading the gold set."""
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from tagging.events import INPUTS
from tagging.model1 import (
    annotate_recording,
    extract_json_object,
    parse_model_output,
    prompt_rows,
)
from tagging.model1_prompt import SYNTHETIC_EXAMPLES, build_prompt, check_examples
from tagging.model1_schema import allowed_depths, frozen_schema, generation_schema
from tagging.score import load_jsonl

ROOT = Path(__file__).resolve().parents[1]
LABELS = load_jsonl(ROOT / "data" / "labels_v1.jsonl")
SPLIT = json.loads((ROOT / "data" / "split_v1.json").read_text(encoding="utf-8"))
FROZEN = Draft202012Validator(frozen_schema())
GOLD_GOALS = [row["goal"] for row in LABELS]

needs_event_xml = pytest.mark.skipif(
    not all((INPUTS / f"{rec}_parsed.xml").exists() for rec in SPLIT["dev"] + SPLIT["test"]),
    reason=f"event XML is not in git; put it in {INPUTS} or set AUTODOCS_EVENT_XML_DIR",
)


def _record(**overrides):
    record = {
        "schema_version": "1.0",
        "recording_id": "session",
        "idx": 0,
        "goal": "Install curl with apt",
        "tool": "apt",
        "result": "success",
        "mistake": "none",
        "summary": "Install curl with apt.",
        "depth": -1,
    }
    record.update(overrides)
    return record


def test_generation_schema_is_a_stricter_view_of_the_frozen_schema():
    schema = generation_schema(idx=2, recording_id="session", curr_depth=0)
    record = _record(idx=2, depth=0)
    assert list(Draft202012Validator(schema).iter_errors(record)) == []
    assert list(FROZEN.iter_errors(record)) == []
    assert "meta" not in schema["properties"]
    assert schema["properties"]["idx"]["enum"] == [2]
    assert schema["properties"]["depth"]["enum"] == [-1, 0]


def test_depth_enum_follows_the_open_stack():
    assert allowed_depths(0) == [-1, 0]
    assert allowed_depths(-2) == [-1, 0, 1, 2]
    schema = generation_schema(idx=0, recording_id="session", curr_depth=0)
    climbed = _record(depth=1)
    assert list(Draft202012Validator(schema).iter_errors(climbed))


def test_generation_schema_compiles_for_constrained_decoding():
    lmfe = pytest.importorskip("lmformatenforcer")
    schema = generation_schema(idx=0, recording_id="session", curr_depth=-1)
    parser = lmfe.JsonSchemaParser(schema)
    text = json.dumps(_record(depth=0))
    for ch in text:
        assert ch in parser.get_allowed_characters()
        parser = parser.add_character(ch)
    assert parser.can_end()


def test_default_prompt_does_not_contain_gold_goals_or_the_label_file():
    source = (ROOT / "model1_prompt.py").read_text(encoding="utf-8")
    assert "labels_v1" not in source
    for recording_id in SPLIT["dev"] + SPLIT["test"]:
        prompt = build_prompt(
            event_xml="<event></event>",
            idx=0,
            recording_id=recording_id,
            curr_depth=0,
            neighbors=[],
        )
        for goal in GOLD_GOALS:
            assert goal not in prompt
    assert {row["recording_id"] for row in SYNTHETIC_EXAMPLES} == {"example"}


def test_test_labels_and_the_same_session_cannot_be_examples():
    test_row = next(row for row in LABELS if row["recording_id"] in SPLIT["test"])
    with pytest.raises(ValueError, match="test split"):
        check_examples([test_row], "1727009412")
    same_session = next(row for row in LABELS if row["recording_id"] == "1727009412")
    with pytest.raises(ValueError, match="session being tagged"):
        build_prompt(
            event_xml="<event></event>",
            idx=1,
            recording_id="1727009412",
            curr_depth=0,
            neighbors=[],
            examples=[same_session],
        )


def test_parser_keeps_a_valid_completion_and_drops_a_secret():
    raw = 'thinking\n{"tool": "Apt", "goal": "Install curl with apt", "result": "Success", "mistake": "none", "summary": "Install curl with apt.", "depth": -1}'
    record, reason = parse_model_output(raw, idx=4, recording_id="session", curr_depth=0)
    assert reason == ""
    assert record["tool"] == "apt"
    assert record["result"] == "success"
    assert record["idx"] == 4
    assert list(FROZEN.iter_errors(record)) == []

    pathed, path_reason = parse_model_output(
        json.dumps(_record(tool="/usr/bin/apt")),
        idx=0,
        recording_id="session",
        curr_depth=0,
    )
    assert path_reason == ""
    assert pathed["tool"] == "apt"

    leaked = _record(mistake_note="-----BEGIN OPENSSH PRIVATE KEY-----")
    dropped, why = parse_model_output(json.dumps(leaked), idx=0, recording_id="session", curr_depth=0)
    assert dropped is None
    assert why == "a field contained a secret"
    assert "PRIVATE KEY" not in why


def test_parser_reads_the_last_object_after_a_think_block():
    text = '</think>\n{"idx": 0, "goal": "nope"}\n{"tool": "rm", "goal": "Remove the old log file", "result": "failure", "mistake": "permission", "summary": "Remove the old log file.", "depth": 0}'
    found = extract_json_object(text)
    assert found["tool"] == "rm"


def test_annotation_chains_depth_and_passes_the_previous_summary():
    seen = []

    def complete(prompt, schema):
        seen.append(prompt)
        depth = -1 if len(seen) == 1 else 0
        return json.dumps(_record(depth=depth, summary=f"Step {len(seen)}"))

    run = annotate_recording("session", ["<event>one</event>", "<event>two</event>"], complete)
    assert [row["depth"] for row in run.predictions] == [-1, 0]
    assert run.failures == []
    assert "Step 1" in seen[1]
    assert "<event>two</event>" in seen[1]


@needs_event_xml
def test_prompt_dump_covers_the_split_and_stays_off_the_gold_goals():
    rows = prompt_rows("dev")
    assert len(rows) == 9
    assert {row["recording_id"] for row in rows} == set(SPLIT["dev"])
    assert all(row["chained"] is False and row["curr_depth"] == 0 for row in rows)
    blob = "\n".join(row["prompt"] for row in rows)
    for goal in GOLD_GOALS:
        assert goal not in blob
    assert len(prompt_rows("test")) == 10
