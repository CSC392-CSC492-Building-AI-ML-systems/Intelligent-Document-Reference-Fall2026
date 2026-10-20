import json
from pathlib import Path

from bench import model0_prompts, model1_prompts
from bench.latency import load_xml, main, segment_xml, session_duration_s
from bench.stats import percentile

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "samples" / "fake_session.cast"


def test_parser0_keeps_every_input_and_output_event():
    xml = load_xml(SAMPLE)
    cast_events = SAMPLE.read_text(encoding="utf-8").strip().splitlines()[1:]
    assert len(model0_prompts.extract_chunks(xml)) == len(cast_events)
    assert session_duration_s(xml) > 30


def test_model0_prompt_uses_window_and_target():
    chunks = model0_prompts.extract_chunks(load_xml(SAMPLE))
    first = model0_prompts.build_prompt(chunks, 0)
    assert "No previous context available." in first
    later = model0_prompts.build_prompt(chunks, 40)
    target = later.split("### TARGET LINE (Extract and Classify THIS Timestamp):")[1]
    assert f'timestamp="{chunks[40]["ts"]}"' in target
    assert f'timestamp="{chunks[40 - model0_prompts.WINDOW_SIZE]["ts"]}"' not in later
    assert later.startswith("<|im_start|>user<|im_sep|>") and later.endswith("<|im_start|>assistant<|im_sep|>")


def test_segment_xml_starts_event_at_each_trigger():
    xml = load_xml(SAMPLE)
    chunks = model0_prompts.extract_chunks(xml)
    triggers = [chunks[10]["ts"], chunks[50]["ts"]]
    events = model1_prompts.load_events(segment_xml(xml, triggers))
    assert len(events) == 3


def test_shell_prompt_heuristic_splits_one_event_per_command():
    events = model1_prompts.segment_by_shell_prompt(load_xml(SAMPLE))
    # 8 commands typed in the sample, plus the leading prompt output.
    assert len(events) == 9


def test_model1_output_parsing_and_depth():
    text = '<think>starts a test run</think>\n{"annotation": "Run pytest", "depth": -1}'
    assert model1_prompts.parse_output(text) == (-1, "Run pytest")
    assert model1_prompts.parse_output("no json here") is None
    assert model1_prompts.next_depth(0, -1) == -1
    assert model1_prompts.next_depth(-2, 2) == 0
    assert model1_prompts.next_depth(-1, None) == -1


def test_model1_truncates_large_events():
    prompt = model1_prompts.build_instruction("<event>" + "x" * 10_000 + "</event>", 3, -1)
    assert "SYSTEM OUTPUT TRUNCATED" in prompt
    assert "<curr_depth>-1</curr_depth>" in prompt


def test_percentile_nearest_rank():
    assert percentile([1, 2, 3, 4], 50) == 2
    assert percentile([1, 2, 3, 4], 95) == 4


def test_echo_run_writes_report(tmp_path):
    out = tmp_path / "report.json"
    segmented = tmp_path / "segmented.xml"
    main(["--model", "model0", "--backend", "echo", "--input", str(SAMPLE),
          "--out", str(out), "--save-segmented", str(segmented)])
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["summary"]["count"] == len(report["calls"]) - 2
    assert report["real_time_factor"] is not None

    out1 = tmp_path / "report1.json"
    main(["--model", "model1", "--backend", "echo", "--input", str(segmented),
          "--segmented", "--warmup", "0", "--out", str(out1)])
    report1 = json.loads(out1.read_text(encoding="utf-8"))
    assert report1["calls"] and all(c["parsed"] for c in report1["calls"])
