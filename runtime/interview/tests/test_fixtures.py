"""KAN-57: the synthetic interview fixtures are usable, and nothing real leaked into them.

These tests run on fake data only and need no model, no audio and no network. Anything that would need a
real consented clip (KAN-101) or Whisper (KAN-59) skips with a reason naming that ticket.

Run from `runtime/`:

    python -m pytest interview/tests -q

They live under `interview/` rather than `runtime/tests/` because KAN-57 owns `runtime/interview/` only;
KAN-58 should point `runtime/pyproject.toml`'s `testpaths` at both, or move this file, once PR #13 is in.
"""

from __future__ import annotations

import copy
import json
import os
import sys
from pathlib import Path

import pytest

RUNTIME_DIR = Path(__file__).resolve().parents[2]
if str(RUNTIME_DIR) not in sys.path:
    sys.path.insert(0, str(RUNTIME_DIR))

from interview.fixtures import (  # noqa: E402
    ALLOWED_CONSENT_TERMS,
    FIXTURES_DIR,
    REPO_ROOT,
    SECRET_TAGS,
    _validate_explanation,
    check_all,
    load_consent_records,
    load_mock_sessions,
    load_transcript_fixtures,
    no_audio_under,
    to_explanation,
    validate_consent_record,
    validate_transcript,
)

SECRET_EVENT = "evt_pg_03"  # data/samples/mock_events/answer_key.json ["secret"]["event"]


@pytest.fixture(scope="module")
def sessions():
    return load_mock_sessions()


@pytest.fixture(scope="module")
def transcripts():
    return load_transcript_fixtures()


# -- the fixtures themselves ------------------------------------------------


def test_check_all_reports_no_problems():
    assert check_all() == []


def test_every_mock_session_has_a_fixture(sessions, transcripts):
    assert {d["session_id"] for _, d in transcripts} == set(sessions)
    assert len(transcripts) == 4


def test_every_target_is_a_command_or_edit_in_its_own_session(sessions, transcripts):
    for path, data in transcripts:
        events = sessions[data["session_id"]]["events_by_id"]
        for entry in data["answers"]:
            event = events.get(entry["target"])
            assert event is not None, f"{path.name}:{entry['id']} targets a missing event"
            assert event["kind"] in ("command", "file_edit")


def test_no_secret_tagged_event_is_ever_a_target(sessions, transcripts):
    secret_ids = {
        e["id"] for s in sessions.values() for e in s["events"] if not SECRET_TAGS.isdisjoint(e.get("tags") or ())
    }
    assert SECRET_EVENT in secret_ids, "the mock data changed; re-check which events are secret-tagged"
    targets = {entry["target"] for _, data in transcripts for entry in data["answers"]}
    assert targets.isdisjoint(secret_ids)


def test_the_secret_value_appears_nowhere_in_the_fixtures():
    # answer_key.json ["secret"]["text"]; the fixtures must not quote it even as an example.
    secret_text = json.loads(
        (REPO_ROOT / "data/samples/mock_events/answer_key.json").read_text(encoding="utf-8")
    )["secret"]["text"]
    for path in FIXTURES_DIR.rglob("*"):
        if path.is_file():
            assert secret_text not in path.read_text(encoding="utf-8"), path


def test_chains_from_the_answer_key_are_covered(sessions, transcripts):
    """Every mistake the answer key lists for a session is answered in that session's fixture (A1 input)."""
    key = json.loads((REPO_ROOT / "data/samples/mock_events/answer_key.json").read_text(encoding="utf-8"))
    by_session = {d["session_id"]: {e["target"] for e in d["answers"]} for _, d in transcripts}
    for chain in key["how_did_i_fix"]:
        sid = next(s for s, data in sessions.items() if chain["mistake"] in data["events_by_id"])
        assert chain["mistake"] in by_session[sid], f"{chain['mistake']} has no fixture answer"


def test_mistake_tagged_events_each_have_an_answer(sessions, transcripts):
    by_session = {d["session_id"]: {e["target"] for e in d["answers"]} for _, d in transcripts}
    for sid, session in sessions.items():
        for event in session["events"]:
            if "mistake" in (event.get("tags") or ()):
                assert event["id"] in by_session[sid], f"{event['id']} is a mistake with no fixture answer"


def test_fixtures_hold_no_audio_and_no_cast_file():
    assert no_audio_under(FIXTURES_DIR) == []
    # data/samples/golden/ holds KAN-109's invented terminal recording and its expected output: synthetic
    # .cast files that the golden test replays. They are not interview clips; audio is still banned there.
    golden = REPO_ROOT / "data" / "samples" / "golden"
    found = [p for p in no_audio_under(REPO_ROOT / "data") if not (p.suffix == ".cast" and golden in p.parents)]
    assert found == []


def test_speaker_handles_are_handles_not_names(transcripts):
    speakers = {entry["speaker"] for _, data in transcripts for entry in data["answers"]}
    assert speakers == {"author_a", "author_b", "author_c", "author_d"}
    assert all(" " not in s for s in speakers)


def test_every_answer_is_typed_because_no_clip_exists(transcripts):
    for _, data in transcripts:
        for entry in data["answers"]:
            assert entry["source"] == "typed", "a voice answer needs a consented clip (KAN-101)"
            assert entry["clip"] is None


# -- the validator rejects what it must ------------------------------------


def test_validator_rejects_a_secret_target(sessions, transcripts):
    _, data = transcripts[0]
    bad = copy.deepcopy(data)
    bad["session_id"] = "s_2026-09-28_postgres"
    bad["session_file"] = "data/samples/mock_events/sessions/postgres.json"
    bad["answers"] = [dict(bad["answers"][0], target=SECRET_EVENT)]
    errs = validate_transcript(bad, sessions)
    assert any("secret-tagged" in e for e in errs), errs


def test_validator_rejects_an_unknown_target(sessions, transcripts):
    _, data = transcripts[0]
    bad = copy.deepcopy(data)
    bad["answers"][0]["target"] = "evt_does_not_exist"
    assert any("is not an event" in e for e in validate_transcript(bad, sessions))


def test_validator_rejects_an_empty_answer(sessions, transcripts):
    _, data = transcripts[0]
    bad = copy.deepcopy(data)
    bad["answers"][0]["answer_text"] = "   "
    assert any("answer_text must be a non-empty string" in e for e in validate_transcript(bad, sessions))


def test_validator_rejects_a_real_looking_speaker(sessions, transcripts):
    _, data = transcripts[0]
    bad = copy.deepcopy(data)
    bad["answers"][0]["speaker"] = "Jack Le"
    assert any("a handle, never a real name" in e for e in validate_transcript(bad, sessions))


def test_validator_rejects_a_voice_answer_without_a_clip(sessions, transcripts):
    _, data = transcripts[0]
    bad = copy.deepcopy(data)
    bad["answers"][0]["source"] = "voice"
    assert any("KAN-101" in e for e in validate_transcript(bad, sessions))


def test_validator_rejects_a_planted_value_that_is_not_in_the_answer(sessions, transcripts):
    _, data = transcripts[0]
    bad = copy.deepcopy(data)
    bad["answers"][0]["expect"]["must_not_survive"] = ["10.0.0.1"]
    assert any("not in answer_text" in e for e in validate_transcript(bad, sessions))


# -- consent records -------------------------------------------------------


def test_consent_records_are_valid_and_describe_no_real_clip():
    records = load_consent_records()
    assert records, "the consent-record shape must be pinned by at least one fixture"
    for path, data in records:
        assert validate_consent_record(data, where=path.name) == []
        assert data["audio_present"] is False
        assert data["storage_path"] is None


def test_consent_vocabulary_is_fail_closed():
    """Until KAN-116/KAN-28 agree the vocabulary, 'synthetic' is the only term that may be written down."""
    assert ALLOWED_CONSENT_TERMS == frozenset({"synthetic"})
    _, data = load_consent_records()[0]
    for term in ("consented", "recorded-by-owner", "public-domain", "ok"):
        bad = copy.deepcopy(data)
        bad["consent"]["term"] = term
        errs = validate_consent_record(bad)
        assert any("not agreed" in e for e in errs), f"{term!r} was accepted; the vocabulary is not agreed"


def test_consent_record_rejects_a_claimed_clip():
    _, data = load_consent_records()[0]
    bad = copy.deepcopy(data)
    bad["audio_present"] = True
    bad["storage_path"] = "/Users/someone/clip.wav"
    errs = validate_consent_record(bad)
    assert any("holds no clips" in e for e in errs)
    assert any("storage_path must be null" in e for e in errs)


# -- fixture entry -> explanation record (schema v1, decision D1) ----------


def test_to_explanation_has_the_schema_v1_field_set(transcripts):
    _, data = transcripts[0]
    record = to_explanation(data["answers"][0], index=1, now="2026-11-05T00:00:00+00:00")
    assert set(record) == {"type", "id", "target", "question", "answer", "source", "author", "t_created"}
    assert record["type"] == "explanation"
    assert record["target"] == data["answers"][0]["target"]
    assert record["author"] == data["answers"][0]["speaker"]
    assert _validate_explanation(record) == []


def test_to_explanation_keeps_confidence_when_a_voice_answer_has_one(transcripts):
    _, data = transcripts[0]
    entry = dict(data["answers"][0], source="voice", confidence=0.78)
    record = to_explanation(entry, index=3)
    assert record["id"] == "e3" and record["confidence"] == 0.78
    assert _validate_explanation(record) == []


def test_to_explanation_applies_the_scrubber(transcripts):
    _, data = transcripts[0]
    entry = next(e for e in data["answers"] if e["expect"]["must_not_survive"])
    planted = entry["expect"]["must_not_survive"][0]
    record = to_explanation(entry, scrub=lambda text: text.replace(planted, "<HOST_1>"))
    assert planted not in record["answer"]
    assert "<HOST_1>" in record["answer"]


def test_explanation_validates_against_the_ported_schema(transcripts):
    """Flips from skip to a real check when KAN-102 ports contracts/events.py into autodocs (decision D1)."""
    sys.path.insert(0, str(REPO_ROOT))
    try:
        from contracts.events import validate_event  # type: ignore
    except Exception:
        pytest.skip("schema v1 is not in autodocs yet: KAN-102 ports contracts/events.py (decision D1)")
    finally:
        sys.path.remove(str(REPO_ROOT))
    _, data = transcripts[0]
    assert validate_event(to_explanation(data["answers"][0])) == []


# -- scrubbing, which needs Danny's router on this branch ------------------


def _router_scrubber():
    try:
        from model_router.scrub import RegexScrubber  # type: ignore
    except Exception:
        pytest.skip("runtime/model_router is not on this branch: it arrives with KAN-9 / PR #13 (Danny)")
    return RegexScrubber()


def test_planted_values_do_not_survive_the_designated_scrubber(transcripts):
    scrubber = _router_scrubber()
    checked = 0
    for path, data in transcripts:
        for entry in data["answers"]:
            for value in entry["expect"]["must_not_survive"]:
                out = scrubber.scrub(entry["answer_text"])
                assert value not in out, f"{path.name}:{entry['id']} leaked {value!r}"
                checked += 1
    assert checked >= 2, "at least one planted host/IP and one planted secret must be exercised"


def test_the_known_scrubber_gaps_are_still_the_documented_ones(transcripts):
    """If this fails because a gap value is now removed, the gap closed: update the README and the fixture."""
    scrubber = _router_scrubber()
    for path, data in transcripts:
        for entry in data["answers"]:
            for value in entry["expect"]["known_gap"]:
                assert value in scrubber.scrub(entry["answer_text"]), (
                    f"{path.name}:{entry['id']}: {value!r} is now scrubbed. Move it out of expect.known_gap "
                    f"into expect.must_not_survive and update data/samples/interview/README.md"
                )


# -- things that need resources this repository does not have -------------


def test_voice_answers_round_trip():
    pytest.importorskip(
        "faster_whisper",
        reason="voice answers need local Whisper transcription, implemented in KAN-59 "
               "(runtime/requirements-whisper.txt); KAN-57 ships text fixtures only",
    )
    pytest.skip("KAN-59 implements transcribe(); KAN-57 has no voice path to exercise")


def test_real_consented_clips_match_their_consent_records():
    clips_dir = os.environ.get("AUTODOCS_INTERVIEW_CLIPS_DIR")
    if not clips_dir:
        pytest.skip(
            "no real consented clips exist: access to the mentors' labelling-session audio and the consent "
            "and licence vocabulary are KAN-101 (Nathan). Set AUTODOCS_INTERVIEW_CLIPS_DIR once they do."
        )
    pytest.skip(f"KAN-101 delivered clips in {clips_dir}; KAN-59/KAN-60 implement the checks over them")
