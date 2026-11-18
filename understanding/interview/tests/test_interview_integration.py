"""Integration checks for the spoken interviewer (KAN-60, checks I1-I5 in docs/KAN-10-interviewer.md).

Each check drives the real command line (``python -m understanding.interview``) end to end: a session file,
``questions``, ``run --audio-dir`` with one generated WAV per question, the scrubbed ``explanation`` events,
and the post-mortem that quotes them. Whisper is faked (``fake_whisper``, conftest.py), except in I5, which
skips unless a model is on this machine.
"""

from __future__ import annotations

import json
import os
import stat

import pytest

from artifacts.postmortem import check_wording, postmortems, render_markdown
from capture.scrubbing.planted_set import build_cases
from contracts import dumps_session, loads_session, read_session, validate_session
from understanding.interview import questions
from understanding.interview.__main__ import main as cli
from understanding.interview.fixtures import load_mock_sessions, load_transcript_fixtures
from understanding.interview.mock import from_mock
from understanding.interview.transcribe import MODEL_DIR_ENV

SESSIONS = load_mock_sessions()
FIXTURE_ANSWERS = {e["target"]: e["answer_text"] for _, d in load_transcript_fixtures() for e in d["answers"]}
NGINX, POSTGRES = "s_2026-09-14_nginx", "s_2026-09-28_postgres"
SECRET_EVENT, SECRET_TEXT = "evt_pg_03", "example-password"


def session_file(tmp_path, sid):
    path = tmp_path / f"{sid}.events.jsonl"
    path.write_text(dumps_session(*from_mock(SESSIONS[sid])), encoding="utf-8")
    return path


def load(path):
    return loads_session(path.read_text(encoding="utf-8"))


def record_clips(audio_dir, path, wav, targets=None, max_questions=20):
    """One generated clip per open question, named after its target, as an operator would record them."""
    audio_dir.mkdir(exist_ok=True)
    for q in questions(*load(path), max_questions=max_questions):
        if targets is None or q["target"] in targets:
            wav(f"{audio_dir.name}/{q['target']}.wav")


def run(path, audio_dir, backend, *extra):
    return cli(["run", str(path), "--audio-dir", str(audio_dir), "--author", "author_a", "--max", "20", *extra],
               backend=backend)


@pytest.mark.parametrize("sid", sorted(SESSIONS))
def test_i1_every_question_of_every_mock_session_gets_a_spoken_answer(tmp_path, wav, fake_whisper, capsys, sid):
    path = session_file(tmp_path, sid)
    asked = questions(*load(path), max_questions=20)
    assert asked, sid
    record_clips(tmp_path / "clips", path, wav)
    assert run(path, tmp_path / "clips", fake_whisper(FIXTURE_ANSWERS)) == 0
    assert f"{len(asked)} of {len(asked)} questions answered" in capsys.readouterr().out
    h, evs = load(path)
    assert validate_session(h, evs) == []
    stored = {e["target"]: e for e in evs if e["type"] == "explanation"}
    assert set(stored) == {q["target"] for q in asked}
    assert all(e["source"] == "voice" and 0 < e["confidence"] <= 1 for e in stored.values())
    assert questions(h, evs, max_questions=20) == []  # nothing left to ask


def test_i1_a_second_run_asks_only_what_is_left(tmp_path, wav, fake_whisper, capsys):
    path = session_file(tmp_path, NGINX)
    first = [q["target"] for q in questions(*load(path), max_questions=20)]
    record_clips(tmp_path / "clips", path, wav, targets=set(first[:2]))
    assert run(path, tmp_path / "clips", fake_whisper()) == 0
    out = capsys.readouterr().out
    assert "2 of 6 questions answered" in out and f"no clip for {first[2]}" in out
    assert [q["target"] for q in questions(*load(path), max_questions=20)] == first[2:]


def test_i1_no_clips_means_exit_3_and_nothing_written(tmp_path, fake_whisper):
    path = session_file(tmp_path, NGINX)
    (tmp_path / "clips").mkdir()
    before = path.read_bytes()
    assert run(path, tmp_path / "clips", fake_whisper()) == 3
    assert path.read_bytes() == before


def test_i2_a_planted_token_never_reaches_the_session_stdout_or_kept_transcript(tmp_path, wav, fake_whisper, capsys):
    token = next(p.value for c in build_cases() for p in c.planted if p.kind == "TOKEN")
    path = session_file(tmp_path, NGINX)
    record_clips(tmp_path / "clips", path, wav)
    said = f"I pasted the token {token} from the ticket and the host 10.0.4.12 by mistake."
    keep = tmp_path / "transcripts"
    assert run(path, tmp_path / "clips", fake_whisper(default=said), "--keep-transcript", str(keep)) == 0
    out = capsys.readouterr()
    kept = "".join(p.read_text(encoding="utf-8") for p in keep.glob("*.json"))
    assert kept and "<TOKEN_1>" in path.read_text(encoding="utf-8")
    for where, text in (("session", path.read_text(encoding="utf-8")), ("stdout", out.out), ("stderr", out.err),
                        ("kept transcript", kept)):
        assert token not in text and "10.0.4.12" not in text, where


def test_i2_the_secret_tagged_step_is_never_asked_and_refuses_a_spoken_answer(tmp_path, wav, fake_whisper, capsys):
    path = session_file(tmp_path, POSTGRES)
    record_clips(tmp_path / "clips", path, wav)
    wav(f"clips/{SECRET_EVENT}.wav")  # a clip for the secret step, recorded anyway
    fake = fake_whisper(default=f"I typed {SECRET_TEXT} at the prompt.")
    assert run(path, tmp_path / "clips", fake) == 0
    assert SECRET_EVENT not in {e.get("target") for e in load(path)[1] if e["type"] == "explanation"}
    assert all(c["audio"].stem != SECRET_EVENT for c in fake.calls)
    assert cli(["answer", str(path), "--target", SECRET_EVENT, "--question", "Why?", "--audio",
                str(tmp_path / "clips" / f"{SECRET_EVENT}.wav"), "--author", "author_a"], backend=fake) == 2
    out = capsys.readouterr()
    assert SECRET_TEXT not in out.out + out.err


@pytest.mark.xfail(strict=True, reason="a password said in prose, with no password= or -p syntax, is not "
                                       "detected by the capture scrubber: a documented gap for spoken answers")
def test_i2_known_gap_a_spoken_password_in_prose(tmp_path, wav, fake_whisper):
    path = session_file(tmp_path, POSTGRES)
    record_clips(tmp_path / "clips", path, wav)
    assert run(path, tmp_path / "clips", fake_whisper(default=f"The password was {SECRET_TEXT}, I think.")) == 0
    assert SECRET_TEXT not in path.read_text(encoding="utf-8")


def test_i3_a_session_file_cut_mid_line_keeps_the_new_answer_readable(tmp_path, wav, fake_whisper):
    path = session_file(tmp_path, NGINX)
    text = path.read_text(encoding="utf-8")
    path.write_text(text[: len(text) // 3], encoding="utf-8")  # cut mid-line, as a crash would
    assert cli(["answer", str(path), "--target", "evt_nginx_04", "--question", "Why?",
                "--audio", str(wav()), "--author", "author_a"], backend=fake_whisper()) == 0
    h, evs = read_session(path)  # the damaged line is skipped; the answer is not glued onto it
    assert [e["target"] for e in evs if e["type"] == "explanation"] == ["evt_nginx_04"]


def test_i3_a_file_that_is_not_a_session_is_a_clean_error(tmp_path, wav, fake_whisper, capsys):
    path = tmp_path / "notes.jsonl"
    path.write_text("not a session\n", encoding="utf-8")
    code = cli(["answer", str(path), "--target", "evt_nginx_04", "--question", "Why?",
                "--audio", str(wav()), "--author", "author_a"], backend=fake_whisper())
    assert code == 2 and capsys.readouterr().err.startswith("error: ")
    assert path.read_text(encoding="utf-8") == "not a session\n"


def test_i3_a_corrupt_clip_is_skipped_and_asked_again(tmp_path, wav, fake_whisper, capsys):
    path = session_file(tmp_path, NGINX)
    record_clips(tmp_path / "clips", path, wav)
    first = questions(*load(path), max_questions=20)[0]["target"]
    (tmp_path / "clips" / f"{first}.wav").write_bytes(b"RIFF\x00\x00not really audio")
    assert run(path, tmp_path / "clips", fake_whisper()) == 0
    assert "could not decode" in capsys.readouterr().err
    assert [q["target"] for q in questions(*load(path), max_questions=20)] == [first]


def test_i3_a_missing_clip_file_and_a_missing_session_are_usage_errors(tmp_path, wav, fake_whisper):
    path = session_file(tmp_path, NGINX)
    args = ["--target", "evt_nginx_04", "--question", "Why?", "--author", "author_a"]
    assert cli(["answer", str(path), "--audio", str(tmp_path / "nope.wav"), *args], backend=fake_whisper()) == 2
    assert cli(["answer", str(tmp_path / "nope.jsonl"), "--audio", str(wav()), *args], backend=fake_whisper()) == 2


@pytest.mark.skipif(os.name != "posix" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                    reason="needs POSIX file modes and a non-root user")
def test_i3_a_session_file_that_cannot_be_written_is_exit_4(tmp_path, wav, fake_whisper):
    path = session_file(tmp_path, NGINX)
    path.chmod(stat.S_IRUSR)
    try:
        assert cli(["answer", str(path), "--target", "evt_nginx_04", "--question", "Why?", "--audio", str(wav()),
                    "--author", "author_a"], backend=fake_whisper()) == 4
    finally:
        path.chmod(stat.S_IRUSR | stat.S_IWUSR)


def test_i4_the_post_mortem_quotes_the_spoken_answer_with_a_citation(tmp_path, wav, fake_whisper):
    path = session_file(tmp_path, NGINX)
    record_clips(tmp_path / "clips", path, wav)
    assert run(path, tmp_path / "clips", fake_whisper(FIXTURE_ANSWERS)) == 0
    h, evs = load(path)
    report = next(r for r in postmortems(h, evs) if r.get("explanations"))
    md = render_markdown(report)
    first = next(e for e in evs if e["type"] == "explanation" and e["id"] == "e1")
    assert "In the author's words" in md and f"[{NGINX}#e1]" in md
    assert first["answer"][:40] in md
    assert check_wording(md, report) is None


def test_i5_real_whisper_end_to_end_on_a_local_clip(tmp_path, capsys):
    pytest.importorskip("faster_whisper", reason="pip install -r understanding/requirements-whisper.txt")
    clip = os.environ.get("AUTODOCS_WHISPER_TEST_CLIP")
    if not os.environ.get(MODEL_DIR_ENV) or not clip:
        pytest.skip(f"set {MODEL_DIR_ENV} and AUTODOCS_WHISPER_TEST_CLIP (a spoken clip outside the repository)")
    path = session_file(tmp_path, NGINX)
    target = questions(*load(path))[0]["target"]
    (tmp_path / "clips").mkdir()
    os.symlink(clip, tmp_path / "clips" / (target + os.path.splitext(clip)[1]))
    model = os.environ.get("AUTODOCS_WHISPER_MODEL", "base")
    assert cli(["run", str(path), "--audio-dir", str(tmp_path / "clips"), "--author", "author_a",
                "--model", model, "--language", "en", "--keep-transcript", str(tmp_path / "kept")]) == 0
    ev = next(e for e in load(path)[1] if e["type"] == "explanation")
    assert ev["target"] == target and ev["source"] == "voice" and ev["answer"].strip()
    assert json.loads((tmp_path / "kept" / f"{target}.transcript.json").read_text(encoding="utf-8"))["model"] == model
