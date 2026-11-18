"""Spoken answers through local Whisper (KAN-59).

Whisper is faked (``fake_whisper`` in conftest.py) everywhere except the last two tests, which need
faster-whisper and a model already on this machine (``AUTODOCS_WHISPER_MODEL_DIR``) and skip otherwise.
Every clip is generated in ``tmp_path``; no audio is read from or written to the repository.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import stat
import subprocess
import sys

import pytest

from contracts import dumps_session, loads_session, validate_session
from understanding.interview import answer, questions
from understanding.interview.__main__ import main as cli
from understanding.interview.fixtures import AUDIO_SUFFIXES, CONSENT_DIR, REPO_ROOT, load_mock_sessions
from understanding.interview.mock import from_mock
from understanding.interview.transcribe import (MODEL_DIR_ENV, BackendMissing, NoSpeech, Segment, Transcript,
                                                TranscriptionError,
                                                confidence_of, transcribe)

NGINX = "s_2026-09-14_nginx"
TARGET = "evt_nginx_04"
Q = "When you ran `sudo nginx -t`, what did you expect to happen, and why do you think it failed?"


@pytest.fixture
def session(tmp_path):
    def make(sid=NGINX):
        path = tmp_path / f"{sid}.events.jsonl"
        path.write_text(dumps_session(*from_mock(load_mock_sessions()[sid])), encoding="utf-8")
        return path
    return make


def say(session_path, audio, backend, *extra, target=TARGET, author="author_a"):
    return cli(["answer", str(session_path), "--target", target, "--question", Q, "--audio", str(audio),
                "--author", author, *extra], backend=backend)


# -- transcribe() ------------------------------------------------------------


def test_confidence_is_the_mean_of_exp_avg_logprob():
    segs = [Segment(0, 1, "a", -0.1), Segment(1, 2, "b", -0.3)]
    assert confidence_of(segs) == pytest.approx((math.exp(-0.1) + math.exp(-0.3)) / 2, abs=1e-4)
    assert confidence_of(segs) == pytest.approx(0.8228, abs=1e-4)
    assert confidence_of([Segment(0, 1, "a", 0.5)]) == 1.0  # clipped
    assert confidence_of([]) == 0.0


def test_transcribe_joins_speech_and_drops_no_speech_segments(wav):
    def backend(path, **kw):
        return [Segment(0, 1, " I misread ", -0.1, 0.01), Segment(1, 2, "[music]", -2.0, 0.95),
                Segment(2, 3, "the path.", -0.3, 0.1)], "en", 3.0
    t = transcribe(wav(), backend=backend)
    assert isinstance(t, Transcript)
    assert t.text == "I misread the path." and t.language == "en" and t.duration_s == 3.0
    assert t.confidence == pytest.approx(0.8228, abs=1e-4)  # the dropped segment does not count
    assert len(t.segments) == 2


def test_silence_is_no_speech(wav, fake_whisper):
    with pytest.raises(NoSpeech):
        transcribe(wav(), backend=fake_whisper(no_speech_prob=0.95))
    with pytest.raises(NoSpeech):
        transcribe(wav(), backend=fake_whisper(default="   "))


def test_a_missing_or_empty_file_never_reaches_the_model(tmp_path, fake_whisper):
    fake = fake_whisper()
    (tmp_path / "empty.wav").write_bytes(b"")
    with pytest.raises(TranscriptionError, match="no such audio file") as missing:
        transcribe(tmp_path / "missing.wav", backend=fake)
    with pytest.raises(NoSpeech):
        transcribe(tmp_path / "empty.wav", backend=fake)
    assert missing.value.exit_code == 2
    assert fake.calls == []


def test_without_faster_whisper_the_error_says_what_to_install(wav, monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "faster_whisper", None)
    with pytest.raises(BackendMissing, match="requirements-whisper.txt"):
        transcribe(wav())
    assert cli(["transcribe", str(wav())]) == 2


def test_the_model_is_loaded_offline_unless_download_is_asked(wav, fake_whisper):
    fake = fake_whisper()
    transcribe(wav(), backend=fake, model="base", language="en")
    transcribe(wav(), backend=fake, download=True)
    assert [c["download"] for c in fake.calls] == [False, True]
    assert fake.calls[0]["model"] == "base" and fake.calls[0]["language"] == "en"


def test_transcribe_command_prints_scrubbed_text_only(wav, fake_whisper, capsys):
    fake = fake_whisper(default="The box at 10.0.4.12 refused me.")
    assert cli(["transcribe", str(wav())], backend=fake) == 0
    out = capsys.readouterr()
    assert "10.0.4.12" not in out.out + out.err and "<IP_1>" in out.out
    assert "confidence 0.82" in out.err


# -- answer --audio ----------------------------------------------------------


def test_a_spoken_answer_is_stored_on_its_event_as_voice(session, wav, fake_whisper, capsys):
    path = session()
    fake = fake_whisper(default="I typed exmaple instead of example in the certificate path.")
    assert say(path, wav(), fake) == 0
    assert "saved e1 on evt_nginx_04 (voice, confidence 0.82)" in capsys.readouterr().out
    h, evs = loads_session(path.read_text(encoding="utf-8"))
    assert validate_session(h, evs) == []
    ev = next(e for e in evs if e["type"] == "explanation")
    assert ev["target"] == TARGET and ev["source"] == "voice" and ev["author"] == "author_a"
    assert ev["confidence"] == pytest.approx(0.8187, abs=1e-4)
    assert ev["answer"].startswith("I typed exmaple")
    assert TARGET not in {q["target"] for q in questions(h, evs)}  # answered, not asked again


def test_a_spoken_answer_is_scrubbed_before_it_is_stored_or_printed(session, wav, fake_whisper, capsys):
    path = session()
    fake = fake_whisper(default="I checked 10.0.4.12 and mailed ops@db-1.internal about it.")
    assert say(path, wav(), fake) == 0
    out = capsys.readouterr()
    for text in (path.read_text(encoding="utf-8"), out.out, out.err):
        assert "10.0.4.12" not in text and "db-1.internal" not in text


def test_nothing_heard_nothing_written(session, wav, fake_whisper, capsys):
    path = session()
    before = path.read_bytes()
    assert say(path, wav(), fake_whisper(no_speech_prob=0.99)) == 3
    assert path.read_bytes() == before
    assert "no speech" in capsys.readouterr().err


def test_low_confidence_is_stored_but_flagged(session, wav, fake_whisper, capsys):
    path = session()
    assert say(path, wav(), fake_whisper(avg_logprob=-1.5)) == 0  # exp(-1.5) = 0.22
    assert "below 0.40, check it or record it again" in capsys.readouterr().out
    assert say(session(), wav(), fake_whisper(avg_logprob=-1.5), "--min-confidence", "0.1") == 0
    assert "below" not in capsys.readouterr().out


def test_a_secret_tagged_target_takes_no_spoken_answer(session, wav, fake_whisper, capsys):
    path = session("s_2026-09-28_postgres")
    before, fake = path.read_bytes(), fake_whisper(default="the password was example-password")
    assert say(path, wav(), fake, target="evt_pg_03") == 2
    assert fake.calls == [] and path.read_bytes() == before  # refused before the model ran
    assert "example-password" not in capsys.readouterr().err


def test_confidence_outside_zero_to_one_is_refused(session):
    with pytest.raises(ValueError, match="between 0 and 1"):
        answer(session(), TARGET, Q, "text", "author_a", source="voice", confidence=1.5)


# -- consent records -----------------------------------------------------------


def test_a_clip_with_a_matching_consent_record_is_used(session, wav, fake_whisper):
    # The fixture record clip_fake_nginx_01 is for the nginx session, spoken by author_a.
    assert say(session(), wav("clip_fake_nginx_01.wav"), fake_whisper(), "--consent-dir", str(CONSENT_DIR)) == 0


@pytest.mark.parametrize("clip, author, why", [
    ("clip_unknown_01.wav", "author_a", "no readable consent record"),
    ("clip_fake_nginx_01.wav", "author_b", "speaker_handle does not match"),
    ("clip_fake_postgres_01.wav", "author_a", "is for session"),
])
def test_a_clip_without_a_matching_consent_record_is_refused(session, wav, fake_whisper, capsys, clip, author, why):
    path = session()
    before, fake = path.read_bytes(), fake_whisper()
    assert say(path, wav(clip), fake, "--consent-dir", str(CONSENT_DIR), author=author) == 2
    assert why in capsys.readouterr().err
    assert fake.calls == [] and path.read_bytes() == before


def test_the_consent_sha256_ties_the_record_to_one_audio_file(tmp_path, session, wav, fake_whisper, capsys):
    consent = tmp_path / "consent"
    consent.mkdir()
    clip = wav("clip_self_01.wav")
    rec = json.loads((CONSENT_DIR / "clip_fake_nginx_01.json").read_text(encoding="utf-8"))
    rec.update(clip_id="clip_self_01", sha256=hashlib.sha256(clip.read_bytes()).hexdigest())
    (consent / "clip_self_01.json").write_text(json.dumps(rec), encoding="utf-8")
    assert say(session(), clip, fake_whisper(), "--consent-dir", str(consent)) == 0
    wav("clip_self_01.wav", freq=220.0)  # a different recording under the same name
    assert say(session(), clip, fake_whisper(), "--consent-dir", str(consent)) == 2
    assert "does not match the consent record's sha256" in capsys.readouterr().err


# -- what is kept, and where ---------------------------------------------------


def test_the_kept_transcript_is_scrubbed_private_and_outside_the_repo(tmp_path, session, wav, fake_whisper):
    keep = tmp_path / "transcripts"
    fake = fake_whisper(default="I checked 10.0.4.12 first.")
    assert say(session(), wav("clip_self_02.wav"), fake, "--keep-transcript", str(keep)) == 0
    out = keep / "clip_self_02.transcript.json"
    data = json.loads(out.read_text(encoding="utf-8"))
    assert "10.0.4.12" not in out.read_text(encoding="utf-8") and data["answer"] == "I checked <IP_1> first."
    assert data["explanation"] == "e1" and data["segments"][0]["avg_logprob"] == -0.2
    assert "text" not in data["segments"][0]  # segment text would be unscrubbed: only timings and scores
    if os.name == "posix":
        assert stat.S_IMODE(out.stat().st_mode) == 0o600 and stat.S_IMODE(keep.stat().st_mode) == 0o700


def test_a_transcript_folder_git_could_commit_is_refused(session, wav, fake_whisper, capsys):
    path = session()
    before, fake = path.read_bytes(), fake_whisper()
    assert say(path, wav(), fake, "--keep-transcript", str(REPO_ROOT / "docs" / "transcripts")) == 2
    assert "inside the repository" in capsys.readouterr().err
    assert fake.calls == [] and path.read_bytes() == before
    assert not (REPO_ROOT / "docs" / "transcripts").exists()


def test_git_tracks_no_audio_and_ignores_the_private_transcript_folder():
    if shutil.which("git") is None or not (REPO_ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    tracked = subprocess.run(["git", "ls-files"], cwd=REPO_ROOT, capture_output=True, text=True, check=True)
    audio = [f for f in tracked.stdout.splitlines() if os.path.splitext(f)[1].lower() in AUDIO_SUFFIXES]
    assert audio == []
    for path in ("data/private/interview/clip_self_01.transcript.json", "data/private/interview/clip_self_01.wav",
                 "clip.wav", "clip.m4a"):
        assert subprocess.run(["git", "check-ignore", "-q", path], cwd=REPO_ROOT).returncode == 0, path


# -- the real model (skipped unless it is on this machine) ---------------------


def _real_whisper():
    pytest.importorskip("faster_whisper", reason="pip install -r understanding/requirements-whisper.txt")
    if not os.environ.get(MODEL_DIR_ENV):
        pytest.skip(f"set {MODEL_DIR_ENV} to a folder holding a downloaded Whisper model")
    return os.environ.get("AUTODOCS_WHISPER_MODEL", "base")


def test_real_whisper_on_a_generated_tone_runs_offline(wav):
    model = _real_whisper()
    try:
        t = transcribe(wav(seconds=2.0), model=model)  # local_files_only; the network guard is on
    except NoSpeech:
        return  # a tone has no words: the expected answer
    assert isinstance(t, Transcript) and 0.0 <= t.confidence <= 1.0


def test_real_whisper_on_a_self_recorded_clip(session, capsys):
    model = _real_whisper()
    clip = os.environ.get("AUTODOCS_WHISPER_TEST_CLIP")
    if not clip:
        pytest.skip("set AUTODOCS_WHISPER_TEST_CLIP to a short spoken clip kept outside the repository")
    path = session()
    assert cli(["answer", str(path), "--target", TARGET, "--question", Q, "--audio", clip, "--author", "author_a",
                "--model", model, "--language", "en"]) == 0
    ev = next(e for e in loads_session(path.read_text(encoding="utf-8"))[1] if e["type"] == "explanation")
    assert ev["source"] == "voice" and ev["answer"].strip() and 0.0 < ev["confidence"] <= 1.0
