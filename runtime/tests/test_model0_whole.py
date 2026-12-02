"""KAN-153: Model 0 scored on whole recordings (every chunk, not a sample of windows)."""

import json
from pathlib import Path

from model0 import light, whole

RESULTS = Path(__file__).resolve().parents[1] / "eval" / "results"
PROMPT = "[?2004huser@box:~$ "  # what bash prints for a prompt, as Parser 0's XML holds it


def recording_xml(commands, start=1.0):
    """A Parser 0 document: for each command a prompt, the letters typed and echoed, Enter and one line of
    output. Returns the XML, and the timestamp of each prompt and of each first key."""
    lines, prompts, first_keys, t = ['<recording version="2" width="80" height="24">'], [], [], start
    for command in commands:
        prompts.append(f"{t:.3f}")
        lines.append(f'<system_output timestamp="{t:.3f}">{PROMPT}</system_output>')
        t += 2.0
        for n, letter in enumerate(command):
            if n == 0:
                first_keys.append(f"{t:.3f}")
            lines.append(f'<user_input timestamp="{t:.3f}">{letter}</user_input>')
            lines.append(f'<system_output timestamp="{t + 0.002:.3f}">{letter}</system_output>')
            t += 0.1
        lines.append(f'<user_input timestamp="{t:.3f}">\n</user_input>')
        lines.append(f'<system_output timestamp="{t + 0.05:.3f}">done\n</system_output>')
        t += 0.5
    return "\n".join(lines + ["</recording>"]), prompts, first_keys


def test_parse_reads_every_chunk_and_finds_the_labelled_ones():
    xml, prompts, first_keys = recording_xml(["ls", "pwd"])
    rec = whole.parse(xml, f"{prompts[0]}\n{first_keys[1]}\n\n")
    assert len(rec.chunks) == (3 + 2 * 2) + (3 + 2 * 3)  # per command: a prompt, Enter, output, and two chunks a letter
    assert [rec.chunks[i].timestamp for i in sorted(rec.gold)] == [prompts[0], first_keys[1]]
    assert rec.unmatched == 0


def test_a_label_that_is_no_chunks_timestamp_is_counted_not_dropped_silently():
    xml, prompts, _ = recording_xml(["ls"])
    rec = whole.parse(xml, f"{prompts[0]}\n999.000\n")
    assert len(rec.gold) == 1 and rec.unmatched == 1


def test_first_keys_are_one_per_command_and_never_a_later_letter():
    xml, _, first_keys = recording_xml(["ls", "pwd", "id"])
    rec = whole.parse(xml, "")
    found = [c.timestamp for c, v in zip(rec.chunks, rec.first_keys(rec.prompts)) if v]
    assert found == first_keys


def test_exact_counting_gives_no_credit_for_the_neighbouring_chunk():
    assert whole.count([10], frozenset({11}), 0) == (0, 1, 1)
    assert whole.count([11], frozenset({11}), 0) == (1, 0, 0)


def test_within_k_joins_close_marks_into_one_boundary_and_matches_a_near_label():
    # marks on the prompt (10) and the first key (11) are one boundary; the label is on the key
    assert whole.count([10, 11], frozenset({11}), 1) == (1, 0, 0)
    assert whole.count([10, 11], frozenset({11}), 0) == (1, 1, 0)
    assert whole.count([9], frozenset({11}), 2) == (1, 0, 0)
    assert whole.count([8], frozenset({11}), 2) == (0, 1, 1)


def test_one_label_cannot_make_two_boundaries_right():
    assert whole.count([10, 14], frozenset({12}), 2) == (1, 1, 0)


def test_a_missed_label_is_counted():
    assert whole.count([], frozenset({3, 9}), 2) == (0, 0, 2)


def test_score_counts_the_rules_and_the_model_on_the_same_chunks():
    xml, prompts, first_keys = recording_xml(["ls", "pwd", "id"])
    rec = whole.parse(xml, "\n".join(first_keys))
    report = whole.score([rec], light.load())
    assert report["recordings"] == 1 and report["chunks"] == len(rec.chunks) and report["labelled_boundaries"] == 3
    first_key = report["segmenters"]["rule.first_key"]
    assert first_key["marks"] == 3 and first_key["exact"] == {
        "boundaries": 3, "right": 3, "wrong": 0, "missed": 0, "precision": 1.0, "recall": 1.0, "f1": 1.0}
    # the prompt rule marks the chunk before each label: wrong exactly, right within one chunk
    prompt = report["segmenters"]["rule.prompt"]
    assert prompt["exact"]["right"] == 0 and prompt["within_1"]["right"] == 3 and prompt["within_1"]["wrong"] == 0
    assert set(report["segmenters"]) == {"rule.first_key", "rule.prompt", "light@0.5", "light@0.9", "model0.steps",
                                         "model0.steps+groups"}
    assert sum(k["chunks"] for k in report["by_kind_of_chunk"].values() if isinstance(k, dict)) == len(rec.chunks)


def test_the_light_model_finds_every_command_of_a_plain_bash_recording():
    xml, _, first_keys = recording_xml(["ls", "pwd", "id", "date"])
    rec = whole.parse(xml, "\n".join(first_keys))
    light_score = whole.score([rec], light.load())["segmenters"]["light@0.5"]
    assert light_score["within_2"]["missed"] == 0


def test_pairs_leaves_out_a_recording_with_no_label_file(tmp_path):
    xml_dir, time_dir = tmp_path / "xml", tmp_path / "time"
    xml_dir.mkdir()
    time_dir.mkdir()
    (xml_dir / "100_parsed.xml").write_text("<recording/>", encoding="utf-8")
    (xml_dir / "200.xml").write_text("<recording/>", encoding="utf-8")
    (xml_dir / "300_parsed.xml").write_text("<recording/>", encoding="utf-8")
    (time_dir / "100.time.txt").write_text("1.0\n", encoding="utf-8")
    (time_dir / "200.time.txt").write_text("1.0\n", encoding="utf-8")
    assert [x.name for x, _ in whole.pairs(xml_dir, time_dir)] == ["100_parsed.xml", "200.xml"]


def test_pairs_takes_the_label_file_named_for_the_whole_id_over_an_empty_short_one(tmp_path):
    xml_dir, time_dir = tmp_path / "xml", tmp_path / "time"
    xml_dir.mkdir()
    time_dir.mkdir()
    (xml_dir / "rec.take1_parsed.xml").write_text("<recording/>", encoding="utf-8")
    (time_dir / "rec.time.txt").write_text("", encoding="utf-8")  # as in the earlier teams' folder
    (time_dir / "rec.take1.time.txt").write_text("1.0\n", encoding="utf-8")
    assert [labels.name for _, labels in whole.pairs(xml_dir, time_dir)] == ["rec.take1.time.txt"]


def test_pairs_leaves_out_a_recording_whose_only_label_file_is_empty(tmp_path):
    xml_dir, time_dir = tmp_path / "xml", tmp_path / "time"
    xml_dir.mkdir()
    time_dir.mkdir()
    (xml_dir / "100_parsed.xml").write_text("<recording/>", encoding="utf-8")
    (time_dir / "100.time.txt").write_text("", encoding="utf-8")
    assert whole.pairs(xml_dir, time_dir) == []


def test_command_line_writes_a_report_with_no_recording_text(tmp_path, capsys):
    xml_dir, time_dir = tmp_path / "xml", tmp_path / "time"
    xml_dir.mkdir()
    time_dir.mkdir()
    xml, _, first_keys = recording_xml(["cat secret-plan.txt", "ls"])
    (xml_dir / "renee_parsed.xml").write_text(xml, encoding="utf-8")
    (time_dir / "renee.time.txt").write_text("\n".join(first_keys), encoding="utf-8")
    out = tmp_path / "r.json"
    assert whole.main([str(xml_dir), str(time_dir), "--out", str(out), "--source", "a test"]) == 0
    text = out.read_text(encoding="utf-8")
    report = json.loads(text)
    assert report["recordings"] == 1 and report["light_held_out"] is False and len(report["inputs_sha256"]) == 64
    assert "secret-plan" not in text and "renee" not in text and "user@box" not in text
    assert "1 recordings" in capsys.readouterr().out


def test_command_line_says_so_when_nothing_is_paired(tmp_path, capsys):
    assert whole.main([str(tmp_path), str(tmp_path)]) == 2
    assert "no <id>.xml" in capsys.readouterr().err


def test_the_committed_report_is_counts_only_and_adds_up():
    report = json.loads((RESULTS / "model0_light_whole_20261125.json").read_text(encoding="utf-8"))
    assert report["ticket"] == "KAN-153" and report["light_held_out"] is False
    assert report["chunks"] == sum(r["chunks"] for r in report["per_recording"])
    assert report["labelled_boundaries"] == sum(r["labelled"] for r in report["per_recording"])
    for segmenter in report["segmenters"].values():
        for counted in ("exact", "within_1", "within_2"):
            s = segmenter[counted]
            assert s["right"] + s["wrong"] == s["boundaries"]
            assert s["right"] + s["missed"] == report["labelled_boundaries"]
    assert all(set(r) == {"chunks", "labelled", "commands", "light_marks"} for r in report["per_recording"])
