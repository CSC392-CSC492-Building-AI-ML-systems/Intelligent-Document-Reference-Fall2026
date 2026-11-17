"""The "why?" interviewer (KAN-58), typed or spoken (KAN-59).

  python -m understanding.interview questions SESSION.events.jsonl [--max 5] [--json]
  python -m understanding.interview answer SESSION.events.jsonl --target f5 --question "..." --text "..." --author HANDLE
  python -m understanding.interview answer SESSION.events.jsonl --target f5 --question "..." --audio clip.wav --author HANDLE
  python -m understanding.interview run SESSION.events.jsonl --audio-dir DIR --author HANDLE [--wait 120]
  python -m understanding.interview transcribe clip.wav [--download]

Exit codes: 0 ok, 2 input or usage error (bad target or author, consent record, Whisper or its model missing),
3 nothing transcribed (silence, unreadable audio), 4 the session file could not be written.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from contracts import loads_session

from .core import MAX_QUESTIONS, answer, questions
from .transcribe import DEFAULT_MODEL, Backend, TranscriptionError, transcribe
from .voice import MIN_CONFIDENCE, answer_voice, find_clip


def _voice_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--model", default=DEFAULT_MODEL, help="Whisper model size (tiny, base, small, ...)")
    p.add_argument("--language", default=None, help="e.g. en; detected when left out")
    p.add_argument("--download", action="store_true", help="allow downloading the model (once per machine)")


def _answer_options(p: argparse.ArgumentParser) -> None:
    _voice_options(p)
    p.add_argument("--consent-dir", type=Path, help="refuse a clip without a matching <clip_id>.json here")
    p.add_argument("--keep-transcript", type=Path, metavar="DIR",
                   help="also keep <clip_id>.transcript.json (scrubbed, with segment scores) here")
    p.add_argument("--min-confidence", type=float, default=MIN_CONFIDENCE)


def _saved(ev: dict, min_confidence: float) -> None:
    conf = ev.get("confidence")
    line = f"saved {ev['id']} on {ev['target']}"
    if conf is not None:
        line += f" (voice, confidence {conf:.2f})"
        if conf < min_confidence:
            line += f": below {min_confidence:.2f}, check it or record it again"
    print(line)


def _answer_voice(a, session: Path, target: str, question: str, audio: Path, backend: Backend | None) -> dict:
    ev, _ = answer_voice(session, target, question, audio, a.author, model=a.model, language=a.language,
                         download=a.download, backend=backend, consent_dir=a.consent_dir,
                         keep_dir=a.keep_transcript)
    return ev


def _run(a, backend: Backend | None) -> int:
    h, evs = loads_session(a.session.read_text(encoding="utf-8"), strict=False)
    qs = questions(h, evs, max_questions=a.max)
    if not qs:
        print("Nothing to ask: no mistakes or discoveries found (or all already explained).")
        return 0
    saved = 0
    for q in qs:
        print(f"{q['id']} [{q['kind']}] on {q['target']}: {q['question']}")
        print(f"   record the answer as {a.audio_dir / (q['target'] + '.wav')}")
        deadline = time.monotonic() + a.wait
        while (clip := find_clip(a.audio_dir, q["target"])) is None and time.monotonic() < deadline:
            time.sleep(1)
        if clip is None:
            print(f"   no clip for {q['target']}; it will be asked again next time")
            continue
        try:
            ev = _answer_voice(a, a.session, q["target"], q["question"], clip, backend)
        except TranscriptionError as e:
            print(f"   {q['target']}: {e}", file=sys.stderr)
            if e.exit_code == 2:  # the backend or model is missing: no later clip will do better
                return 2
            continue
        except ValueError as e:
            print(f"   {q['target']}: {e}", file=sys.stderr)
            continue
        _saved(ev, a.min_confidence)
        saved += 1
    print(f"{saved} of {len(qs)} questions answered")
    return 0 if saved else 3


def main(argv: list[str] | None = None, backend: Backend | None = None) -> int:
    """``backend`` replaces faster-whisper (tests); the command line always uses the real one."""
    p = argparse.ArgumentParser(prog="python -m understanding.interview")
    sub = p.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("questions")
    q.add_argument("session", type=Path)
    q.add_argument("--max", type=int, default=MAX_QUESTIONS)
    q.add_argument("--json", action="store_true")
    a_ = sub.add_parser("answer")
    a_.add_argument("session", type=Path)
    a_.add_argument("--target", required=True)
    a_.add_argument("--question", required=True)
    given = a_.add_mutually_exclusive_group(required=True)
    given.add_argument("--text")
    given.add_argument("--audio", type=Path, help="a local recording of the answer; never copied")
    a_.add_argument("--author", required=True)
    _answer_options(a_)
    r = sub.add_parser("run", help="ask each question, transcribe <audio-dir>/<target>.wav as its answer")
    r.add_argument("session", type=Path)
    r.add_argument("--audio-dir", type=Path, required=True)
    r.add_argument("--author", required=True)
    r.add_argument("--max", type=int, default=MAX_QUESTIONS)
    r.add_argument("--wait", type=float, default=0, help="seconds to wait for each clip to appear")
    _answer_options(r)
    t = sub.add_parser("transcribe", help="print the scrubbed transcript of a clip and its confidence")
    t.add_argument("audio", type=Path)
    _voice_options(t)
    a = p.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        if a.cmd == "questions":
            h, evs = loads_session(a.session.read_text(encoding="utf-8"), strict=False)
            qs = questions(h, evs, max_questions=a.max)
            if a.json:
                print(json.dumps(qs, indent=2, ensure_ascii=False))
            else:
                for x in qs:
                    print(f"{x['id']} [{x['kind']}] on {x['target']}: {x['question']}")
                if not qs:
                    print("Nothing to ask: no mistakes or discoveries found (or all already explained).")
            return 0
        if a.cmd == "transcribe":
            from capture.scrubbing import Scrubber

            tr = transcribe(a.audio, model=a.model, language=a.language, download=a.download, backend=backend)
            print(Scrubber().scrub_texts([tr.text])[0])
            print(f"confidence {tr.confidence:.2f} · language {tr.language} · {tr.duration_s or 0:.1f} s "
                  f"· model {tr.model}", file=sys.stderr)
            return 0
        if a.cmd == "run":
            return _run(a, backend)
        if a.audio is not None:
            ev = _answer_voice(a, a.session, a.target, a.question, a.audio, backend)
        else:
            ev = answer(a.session, a.target, a.question, a.text, a.author)
    except TranscriptionError as e:
        print(f"error: {e}", file=sys.stderr)
        return e.exit_code
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except FileNotFoundError as e:
        print(f"error: no such file: {e.filename}", file=sys.stderr)
        return 2
    except OSError as e:
        print(f"error: cannot read or write {e.filename}: {e.strerror}", file=sys.stderr)
        return 4
    _saved(ev, getattr(a, "min_confidence", MIN_CONFIDENCE))
    return 0


if __name__ == "__main__":
    sys.exit(main())
