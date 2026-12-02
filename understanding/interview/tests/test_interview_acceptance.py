"""Acceptance tests A1-A8 of the "why?" interviewer (docs/KAN-10-interviewer.md, section "Acceptance tests").

They were written down for KAN-57 against Group 6's mock sessions and the synthetic answers in
`data/samples/interview/`, but nothing ran them: the fixtures lived in `runtime/interview/` and the code in
`understanding/interview/`, and neither imported the other (KAN-141). They now run on the kept
implementation, through `understanding.interview.mock.from_mock`, which turns a mock session into schema v1.

A7 fakes Whisper (KAN-59); the real model is in test_transcribe.py. A8's spoken half on a real session needs
consented clips (KAN-101) and skips naming the ticket.
"""

from __future__ import annotations

import json
import logging

import pytest

from artifacts.postmortem import check_wording, postmortems, render_markdown
from contracts import dumps_session, loads_session, validate_session
from understanding.interview import answer, questions
from understanding.interview.__main__ import main as cli
from understanding.interview.fixtures import REPO_ROOT, load_mock_sessions, load_transcript_fixtures
from understanding.interview.mock import from_mock

KEY = json.loads((REPO_ROOT / "data/samples/mock_events/answer_key.json").read_text(encoding="utf-8"))
SESSIONS = load_mock_sessions()
NGINX = "s_2026-09-14_nginx"
POSTGRES = "s_2026-09-28_postgres"
SECRET_EVENT, SECRET_TEXT = KEY["secret"]["event"], KEY["secret"]["text"]

# Planted values the store's scrubber (capture.scrubbing) does not remove yet, with the ticket that fixes it.
# A5 reports them as expected failures instead of hiding them; an xpass means the gap closed.
SCRUBBER_GAPS = {
    # KAN-145 (PR #67) added the SQL rule, but it counts PASSWORD '...' only inside a CREATE/ALTER USER|ROLE or
    # GRANT statement (capture/scrubbing/detect.py), so the same words in prose are still kept. Strict, so a
    # scrubber change that closes the gap turns this red and the entry is removed.
    "swordfish-fake": "SQL `PASSWORD '...'` said in prose, outside a CREATE/ALTER USER|ROLE or GRANT statement, "
                      "is not detected (KAN-145's rule needs the statement)",
}


def v1(session_id: str, **changes) -> tuple[dict, list[dict]]:
    """A mock session as schema v1. ``changes`` patches mock events by id before conversion."""
    session = json.loads(json.dumps(SESSIONS[session_id]))
    for ev in session["events"]:
        ev.update(changes.get(ev["id"], {}))
    return from_mock(session)


def write(tmp_path, session_id: str, **changes):
    h, evs = v1(session_id, **changes)
    path = tmp_path / f"{session_id}.events.jsonl"
    path.write_text(dumps_session(h, evs), encoding="utf-8")
    return path


def test_every_mock_session_converts_to_a_valid_schema_v1_session():
    for sid in SESSIONS:
        h, evs = v1(sid)
        assert validate_session(h, evs) == [], sid


def test_a1_nginx_questions_in_the_designed_order():
    h, evs = v1(NGINX)
    qs = questions(h, evs, max_questions=5)
    assert [(q["target"], q["kind"]) for q in qs] == [
        ("evt_nginx_04", "mistake"), ("evt_nginx_05", "discovery"), ("evt_nginx_06", "discovery"),
        ("evt_nginx_08", "mistake"), ("evt_nginx_09", "discovery")]
    roots = {c["mistake"] for c in KEY["how_did_i_fix"] if c["mistake"].startswith("evt_nginx")}
    assert {q["target"] for q in qs if q["kind"] == "mistake"} == roots
    # the sixth candidate is the second chain's fix, kept back by --max 5
    assert questions(h, evs, max_questions=6)[-1]["target"] == "evt_nginx_10"


def test_a1_questions_match_the_fixture_templates():
    """The synthetic answers were written to the questions the design promised; the code asks exactly those."""
    asked = {q["target"]: q["question"] for sid in SESSIONS for q in questions(*v1(sid), max_questions=20)}
    for _, data in load_transcript_fixtures():
        for entry in data["answers"]:
            if entry["target"] in asked:
                assert asked[entry["target"]] == entry["question"], entry["target"]


def test_a2_no_failures_no_questions():
    clean = {e["id"]: {"tags": [], "exit_code": 0 if e["kind"] == "command" else None}
             for e in SESSIONS[NGINX]["events"]}
    assert questions(*v1(NGINX, **clean)) == []


def test_a3_never_more_than_max_and_earliest_failure_first():
    for sid in SESSIONS:
        h, evs = v1(sid)
        everything = questions(h, evs, max_questions=50)
        for n in range(len(everything) + 1):
            assert questions(h, evs, max_questions=n) == everything[:n]
        assert len(questions(h, evs)) <= 5
        t = {e["id"]: e["t"] for e in evs if e["type"] in ("command", "file_edit")}
        roots = [t[q["target"]] for q in everything if q["kind"] == "mistake"]
        assert roots == sorted(roots), sid


def test_a4_an_answered_moment_is_not_asked_again(tmp_path):
    path = write(tmp_path, NGINX)
    first = questions(*loads_session(path.read_text(encoding="utf-8")), max_questions=6)
    answer(path, first[0]["target"], first[0]["question"], "I mistyped the certificate name.", "author_a")
    second = questions(*loads_session(path.read_text(encoding="utf-8")), max_questions=6)
    assert [q["target"] for q in second] == [q["target"] for q in first[1:]]


def _planted():
    for _, data in load_transcript_fixtures():
        for entry in data["answers"]:
            for value in entry["expect"]["must_not_survive"]:
                marks = [pytest.mark.xfail(reason=SCRUBBER_GAPS[value], strict=True)] if value in SCRUBBER_GAPS else []
                yield pytest.param(data["session_id"], entry, value, id=f"{data['session_id']}:{entry['id']}",
                                   marks=marks)


@pytest.mark.parametrize("session_id, entry, value", list(_planted()))
def test_a5_planted_values_never_reach_the_store_stdout_or_logs(tmp_path, capsys, caplog, session_id, entry, value):
    path = write(tmp_path, session_id)
    caplog.set_level(logging.DEBUG)
    assert cli(["answer", str(path), "--target", entry["target"], "--question", entry["question"],
                "--text", entry["answer_text"], "--author", entry["speaker"]]) == 0
    out = capsys.readouterr()
    stored = path.read_text(encoding="utf-8")
    assert value in entry["answer_text"]
    for where, text in (("session file", stored), ("stdout", out.out), ("stderr", out.err), ("logs", caplog.text)):
        assert value not in text, f"{value!r} survived into the {where}"


def test_a5_covers_an_ip_a_host_and_a_quoted_password():
    values = {p.values[2] for p in _planted()}
    assert {"203.0.113.47", "edge-01.internal", "swordfish-fake"} <= values


def test_a6_a_secret_tagged_step_is_never_a_target_and_never_quoted(tmp_path, capsys):
    # As recorded, evt_pg_03 succeeded; also make it the root of a chain, the case that would quote it.
    for changes in ({}, {SECRET_EVENT: {"exit_code": 1, "tags": ["secret", "mistake"]}}):
        h, evs = v1(POSTGRES, **changes)
        qs = questions(h, evs, max_questions=50)
        assert SECRET_EVENT not in {q["target"] for q in qs}
        assert all(SECRET_TEXT not in q["question"] for q in qs)
        path = tmp_path / "pg.events.jsonl"
        path.write_text(dumps_session(h, evs), encoding="utf-8")
        assert cli(["questions", str(path), "--max", "50", "--json"]) == 0
        assert SECRET_TEXT not in capsys.readouterr().out


def test_a6_the_secret_root_still_gets_its_diagnosis_asked_without_quoting_it():
    h, evs = v1(POSTGRES, **{SECRET_EVENT: {"exit_code": 1, "tags": ["secret", "mistake"]},
                            "evt_pg_04": {"command": "ls /var/lib/postgresql", "exit_code": 0, "tags": []}})
    qs = questions(h, evs, max_questions=50)
    diag = [q for q in qs if q["target"] == "evt_pg_04"]
    assert diag and diag[0]["question"].startswith("After the step before it failed")


def test_a7_a_voice_answer_is_stored_with_its_confidence(tmp_path):
    path = write(tmp_path, NGINX)
    ev = answer(path, "evt_nginx_04", "Why?", "I misread the file name.", "author_a", source="voice",
                confidence=0.78)
    assert ev["source"] == "voice" and ev["confidence"] == 0.78
    h, evs = loads_session(path.read_text(encoding="utf-8"))
    assert validate_session(h, evs) == []


def test_a7_a_generated_wav_is_transcribed_and_stored_as_voice(tmp_path, wav, fake_whisper):
    # Whisper itself is faked here; the real model runs in test_transcribe.py when it is on the machine.
    path = write(tmp_path, NGINX)
    assert cli(["answer", str(path), "--target", "evt_nginx_04", "--question", "Why?", "--audio", str(wav()),
                "--author", "author_a"], backend=fake_whisper(default="I misread the file name.")) == 0
    ev = next(e for e in loads_session(path.read_text(encoding="utf-8"))[1] if e["type"] == "explanation")
    assert ev["source"] == "voice" and ev["answer"] == "I misread the file name." and 0 < ev["confidence"] <= 1


def test_a8_typed_round_trip_ends_quoted_in_the_postmortem(tmp_path):
    path = write(tmp_path, NGINX)
    q = questions(*loads_session(path.read_text(encoding="utf-8")))[0]
    answer(path, q["target"], q["question"], "I typed exmaple instead of example in the certificate path.",
           "author_a")
    h, evs = loads_session(path.read_text(encoding="utf-8"))
    report = next(r for r in postmortems(h, evs) if r.get("explanations"))
    assert report["explanations"][0]["text"].startswith("I typed exmaple")
    md = render_markdown(report)
    assert "In the author's words" in md and f"[{NGINX}#e1]" in md
    assert check_wording(md, report) is None


def test_a8_spoken_round_trip_on_a_real_session():
    pytest.skip("needs consented clips of a real session (KAN-101). The spoken round trip on the mock sessions "
                "is test_interview_integration.py (I1, I4); real Whisper on a self-recorded clip is I5")
