"""KAN-153: a step's tag says what was typed into its command while it ran, read from the recording at import."""

import json
from pathlib import Path

import pytest

pytest.importorskip("pyte", reason="model0.screens replays the screen with pyte")

from contracts import read_session  # noqa: E402
from web.dashboard import pipeline, review  # noqa: E402

SCREENS = pipeline.REPO / "data" / "samples" / "SYNTHETIC_screens_v1"
STEPS = pipeline.REPO / "data" / "samples" / "SYNTHETIC_steps_v1"
PROVENANCE = {"source": "samples", "consent": "synthetic", "license": "CC0-1.0"}


def imported(tmp_path, cast: Path):
    got = pipeline.import_recording(cast.read_text(encoding="utf-8"), tmp_path, **PROVENANCE)
    path = tmp_path / got.name
    _, events = read_session(path)
    command = {e["id"]: e["command"] for e in events if e.get("type") == "command"}
    notes = {command[a["target"]]: (a.get("meta") or {}) for a in events if a.get("type") == "annotation"}
    return path, notes


def test_each_command_gets_what_was_done_in_its_own_program(tmp_path):
    _, notes = imported(tmp_path, SCREENS / "tuned_on" / "vim_edits-bash5.2-plain.cast")
    assert notes["vim todo.txt"]["inside"].startswith("saved todo.txt (")
    assert notes["vim app.py"]["inside"].startswith("saved app.py, searched for 'total', left without saving the last changes (")
    assert notes["vim app.py"]["inside_from"] == "model0-screens-v1"
    assert "inside" not in notes["cat todo.txt"] and "inside" not in notes["grep -c sum app.py"]
    assert notes["vim app.py"]["depth_from"].startswith("model0-groups")  # beside the grouper's own notes


def test_answers_are_counted_and_a_typed_password_is_never_in_the_note(tmp_path):
    cast = STEPS / "tuned_on" / "questions-bash5.0-bracket.cast"
    path, notes = imported(tmp_path, cast)
    said = [m["inside"] for m in notes.values() if m.get("inside")]
    assert any("password (not shown)" in s for s in said) and any("answer" in s for s in said)
    assert "correct-horse-demo" not in path.read_text(encoding="utf-8")


def test_the_steps_screen_shows_the_note_escaped_and_not_for_an_unscrubbed_session(tmp_path):
    path, _ = imported(tmp_path, SCREENS / "tuned_on" / "vim_edits-bash5.2-plain.cast")
    header, events, steps = review._steps(path)
    step = next(s for s in steps if s.ev.get("command") == "vim app.py")
    shown = review.render_detail(path.name, step, events, set(), set(), "t", "")
    assert "While it ran: saved app.py, searched for &#x27;total&#x27;" in shown and "model0-screens-v1" in shown
    assert "While it ran" not in review.render_detail(path.name, step, events, set(), set(), "t", "", scrubbed=False)
    assert review._inside({"meta": {"inside": "<b>x</b>"}}) == "<p class=inside>While it ran: &lt;b&gt;x&lt;/b&gt;.</p>"
    assert review._inside({"meta": {"inside": ""}}) == review._inside({"meta": "odd"}) == review._inside(None) == ""


def test_tagging_again_keeps_the_note_since_the_recording_is_gone(tmp_path, monkeypatch):
    path, _ = imported(tmp_path, SCREENS / "tuned_on" / "vim_edits-bash5.2-plain.cast")
    rules = pipeline.tag

    def other_tagger(header, events, tagger="rules"):
        return [{**a, "model": pipeline.MODEL_TAGGER, "meta": {"depth_from": "x"}} for a in rules(header, events, "rules")]

    monkeypatch.setattr(pipeline, "tag", other_tagger)
    assert pipeline.tag_session(path, "model1") > 0
    _, events = read_session(path)
    command = {e["id"]: e["command"] for e in events if e.get("type") == "command"}
    again = [a for a in events if a.get("type") == "annotation" and a.get("model") == pipeline.MODEL_TAGGER]
    kept = {command[a["target"]]: a["meta"] for a in again}
    assert kept["vim todo.txt"]["inside"].startswith("saved todo.txt (") and kept["vim todo.txt"]["inside_from"] == "model0-screens-v1"
    assert "inside" not in kept["cat todo.txt"]


def test_a_recording_without_typed_keys_gets_no_note_and_a_failing_reader_stops_nothing(tmp_path, monkeypatch):
    _, notes = imported(tmp_path / "a", pipeline.SAMPLE_RECORDINGS / "nginx-fix.cast")
    assert notes and not any("inside" in m for m in notes.values())
    pipeline.typed_into("", [], [])  # puts runtime/ on the path
    from model0 import screens

    monkeypatch.setattr(screens, "inside", lambda *a, **k: 1 / 0)
    _, notes = imported(tmp_path / "b", SCREENS / "tuned_on" / "vim_edits-bash5.2-plain.cast")
    assert notes and not any("inside" in m for m in notes.values())


def test_a_note_goes_to_the_command_whose_enter_is_nearest_and_only_within_the_window():
    cast = "\n".join(json.dumps(x) for x in [
        {"version": 2, "width": 80, "height": 24},
        [0.0, "o", "\x1b[?2004h$ "], [1.0, "i", "x"], [1.0, "o", "x"], [1.1, "i", "\r"], [1.1, "o", "\r\n\x1b[?2004l\rName: "],
        [2.0, "i", "s"], [2.0, "o", "s"], [2.1, "i", "\r"], [2.1, "o", "\r\nok\r\n\x1b[?2004h$ "]]) + "\n"
    events = [{"type": "command", "id": "c1", "t": 1.2, "command": "x"}, {"type": "command", "id": "c2", "t": 9.0, "command": "y"}]
    tags = [{"type": "annotation", "id": "a1", "target": "c1"}, {"type": "annotation", "id": "a2", "target": "c2"}]
    pipeline.typed_into(cast, events, tags)
    assert tags[0]["meta"]["inside"] == "1 answer to its questions" and "meta" not in tags[1]


def test_a_note_goes_through_the_recording_s_scrubber_once_more(monkeypatch):
    """A note reads the screen with the editing applied, where a value the stream scrubber missed is whole."""
    from capture.scrubbing import Scrubber

    pipeline.typed_into("", [], [])  # puts runtime/ on the path
    from model0 import lines, screens

    monkeypatch.setattr(lines, "describe", lambda step: "searched for '172.16.0.17'")
    cast = (SCREENS / "tuned_on" / "vim_edits-bash5.2-plain.cast").read_text(encoding="utf-8")
    chunks, size, resizes = screens.parse_cast(cast)
    enter = float(chunks[screens.inside(chunks, size, resizes)[0]["enter"]].timestamp)
    events = [{"type": "command", "id": "c1", "t": enter, "command": "vim app.py"}]
    tags = [{"type": "annotation", "id": "a1", "target": "c1"}]
    pipeline.typed_into(cast, events, tags, Scrubber())
    assert tags[0]["meta"]["inside"] == "searched for '<IP_1>'"
