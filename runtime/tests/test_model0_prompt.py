"""KAN-50: the Model 0 prompt is laid out exactly like its training rows (synthetic chunks only)."""

import json
from pathlib import Path

import pytest

from model0 import prompt
from model0.dataset import check, parse_row
from model0.prompt import (INSTRUCTION, STRIPPED, Chunk, build_input, build_prompt, cut_lines, parse_reply,
                           reply_grammar)

FIXTURES = Path(__file__).resolve().parents[1] / "eval"


def u(ts, text=""):
    return Chunk("user_input", ts, text)


def s(ts, text=""):
    return Chunk("system_output", ts, text)


def test_layout_of_a_short_window():
    window = [s("1.0", "demo@box:~$ "), u("2.5", "l"), u("2.6", "s\n"), s("2.7", "a.txt  b.txt"), u("3.1")]
    assert build_input(window) == (
        "### CONTEXT (Previous Events):\n"
        '<system_output timestamp="1.0">demo@box:~$ </system_output>\n'
        '<user_input timestamp="2.5">l</user_input>\n'
        '<user_input timestamp="2.6">s\n</user_input>\n'
        '<system_output timestamp="2.7">a.txt  b.txt</system_output>\n'
        "\n### TARGET LINE (Extract and Classify THIS Timestamp):\n"
        '<user_input timestamp="3.1"/>'
    )


def test_chat_wrapper_is_the_model_cards():
    p = build_prompt([u("12.40", "s")])
    assert p.startswith("<|im_start|>user<|im_sep|>" + INSTRUCTION + "\n\n### CONTEXT (Previous Events):\n")
    assert p.endswith('<user_input timestamp="12.40">s</user_input><|im_end|><|im_start|>assistant<|im_sep|>')


def test_text_is_xml_escaped_unless_it_already_is():
    assert build_input([s("1", 'a < b && "c"')]).endswith('<system_output timestamp="1">a &lt; b &amp;&amp; "c"</system_output>')
    assert build_input([Chunk("system_output", "1", "a &lt; b", xml=True)]).endswith(">a &lt; b</system_output>")


def test_phase1_cuts_long_output_to_first_and_last_five_lines():
    text = "\n".join(f"line{i}" for i in range(20))
    assert cut_lines(text) == ("line0\nline1\nline2\nline3\nline4\n\n... [TRUNCATED 10 LINES] ...\n\n"
                               "line15\nline16\nline17\nline18\nline19")
    fifteen = "\n".join(["x"] * 15)
    assert cut_lines(fifteen) == fifteen
    assert cut_lines(cut_lines(text)) == cut_lines(text)  # idempotent: rebuilt training rows stay the same


def test_phase1_never_cuts_user_input_but_cuts_the_target_output():
    long = "\n".join(["k"] * 30)
    assert "TRUNCATED" not in build_input([u("1", long), u("2")])
    assert "[TRUNCATED 20 LINES]" in build_input([u("1"), s("2", long)])


def test_phase2_strips_the_middle_outputs_only_past_25_lines():
    six = "\n".join(["o"] * 6)
    window = [s(str(i), six) if i % 2 else u(str(i), "k") for i in range(14)] + [u("14", "x")]
    # 7 outputs of 6 lines = 42 > 25: the outputs at positions 5 and 7 (the middle four are 5..8) lose their text
    text = build_input(window)
    assert text.count(STRIPPED) == 2
    assert f'<system_output timestamp="5">{STRIPPED}</system_output>' in text
    assert f'<system_output timestamp="7">{STRIPPED}</system_output>' in text
    assert '<user_input timestamp="6">k</user_input>' in text  # user input in the middle is kept
    small = [s(str(i), "o") if i % 2 else u(str(i), "k") for i in range(15)]
    assert STRIPPED not in build_input(small)


def test_only_the_last_fifteen_chunks_are_used():
    window = [u(str(i), "k") for i in range(20)]
    text = build_input(window)
    assert 'timestamp="4"' not in text and 'timestamp="5"' in text and text.endswith('<user_input timestamp="19">k</user_input>')


def test_chunks_are_validated():
    with pytest.raises(ValueError):
        Chunk("stdout", "1.0")
    with pytest.raises(ValueError):
        Chunk("user_input", "1,0")
    with pytest.raises(ValueError):
        build_input([])


def test_replies_parse_and_the_grammar_pins_the_timestamp():
    assert parse_reply("12.40, old event") == ("12.40", False)
    assert parse_reply(" 111.602501, new event") == ("111.602501", True)
    with pytest.raises(ValueError):
        parse_reply("new event")
    assert reply_grammar("12.40") == 'root ::= "12.40, " ("new" | "old") " event"'


def test_golden_window_matches_the_committed_input():
    """A synthetic 15-chunk window that exercises both phases; the golden was checked by hand."""
    case = json.loads((FIXTURES / "model0_window_synthetic.json").read_text(encoding="utf-8"))
    window = [Chunk(**c) for c in case["window"]]
    assert build_input(window) == (FIXTURES / "model0_window_synthetic.input.txt").read_text(encoding="utf-8")


def test_rows_in_the_training_format_rebuild_exactly():
    """The same check `python -m model0.dataset train.jsonl` runs on all 1374 published rows."""
    case = json.loads((FIXTURES / "model0_window_synthetic.json").read_text(encoding="utf-8"))
    window = [Chunk(**c) for c in case["window"]]
    row = {"instruction": INSTRUCTION, "input": build_input(window), "output": f"{window[-1].timestamp}, new event"}
    parsed = parse_row(row)
    assert parsed.new_event and parsed.timestamp == window[-1].timestamp
    assert check([parsed]) == []
    assert check([parse_row({**row, "instruction": row["instruction"] + " "})]) == [0]


def test_window_constant_matches_the_dataset_card():
    assert prompt.WINDOW == 15 and prompt.CONTEXT == 14
