"""Spoken answers: transcribe a clip, check its consent record, store it as a voice explanation (KAN-59).

The audio is read from the path the person gives and never copied. What is kept:

* the ``explanation`` event in the session file (``source: "voice"``, ``confidence``), scrubbed by
  ``core.answer`` like a typed answer;
* only with ``keep_dir``: ``<keep_dir>/<clip_id>.transcript.json``, the stored (scrubbed) answer plus the
  per-segment timings and scores. Never inside the repository, except under the gitignored ``data/private/``.
"""

from __future__ import annotations

import glob
import hashlib
import json
import os
from pathlib import Path

from contracts import loads_session

from .core import answer, secret_targets
from .fixtures import AUDIO_SUFFIXES, HANDLE, REPO_ROOT
from .transcribe import DEFAULT_MODEL, Backend, Transcript, transcribe

MIN_CONFIDENCE = 0.4
PRIVATE_DIR = REPO_ROOT / "data" / "private"


def check_consent(consent_dir: Path, clip_id: str, session_id: str, author: str, audio: Path) -> list[str]:
    """Problems with ``<consent_dir>/<clip_id>.json`` for this clip, session and speaker; [] if it fits."""
    path = Path(consent_dir) / f"{clip_id}.json"
    if not HANDLE.match(clip_id):
        return [f"clip id {clip_id!r} is not a plain id (letters, digits, _ . -)"]
    try:
        rec = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [f"no readable consent record for clip {clip_id!r} in {consent_dir}"]
    errs = []
    if rec.get("clip_id") != clip_id:
        errs.append(f"consent record clip_id is {rec.get('clip_id')!r}, not {clip_id!r}")
    if rec.get("session_id") != session_id:
        errs.append(f"consent record is for session {rec.get('session_id')!r}, not {session_id!r}")
    if rec.get("speaker_handle") != author:
        errs.append("consent record speaker_handle does not match --author")
    if rec.get("sha256") and rec["sha256"] != hashlib.sha256(audio.read_bytes()).hexdigest():
        errs.append("audio file does not match the consent record's sha256")
    return errs


def _inside_repo_but_tracked(path: Path) -> bool:
    p = path.resolve()
    return p.is_relative_to(REPO_ROOT) and not p.is_relative_to(PRIVATE_DIR.resolve())


def keep_transcript(keep_dir: Path, clip_id: str, ev: dict, t: Transcript) -> Path:
    """Write the local transcript file (mode 0600 in a 0700 folder). Refuses a folder git could commit."""
    keep_dir = Path(keep_dir).expanduser()
    if _inside_repo_but_tracked(keep_dir):
        raise ValueError(f"{keep_dir} is inside the repository; keep transcripts outside it or under data/private/")
    keep_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    out = keep_dir / f"{clip_id}.transcript.json"
    data = {"clip_id": clip_id, "explanation": ev["id"], "target": ev["target"], "answer": ev["answer"],
            "confidence": t.confidence, "language": t.language, "duration_s": t.duration_s, "model": t.model,
            "segments": [{"start": s.start, "end": s.end, "avg_logprob": s.avg_logprob,
                          "no_speech_prob": s.no_speech_prob} for s in t.segments]}
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    return out


def answer_voice(session: Path, target: str, question: str, audio: Path, author: str, *,
                 model: str = DEFAULT_MODEL, language: str | None = None, download: bool = False,
                 backend: Backend | None = None, consent_dir: Path | None = None,
                 keep_dir: Path | None = None) -> tuple[dict, Transcript]:
    """Transcribe ``audio`` and append it as a voice explanation of ``target``. Checks run before the model."""
    audio = Path(audio)
    header, events = loads_session(Path(session).read_text(encoding="utf-8"), strict=False)
    if target in secret_targets(header, events):
        raise ValueError(f"{target!r} is secret-tagged; it is never asked about, so it takes no spoken answer")
    clip_id = audio.stem
    if keep_dir is not None and _inside_repo_but_tracked(Path(keep_dir).expanduser()):
        raise ValueError(f"{keep_dir} is inside the repository; keep transcripts outside it or under data/private/")
    if consent_dir is not None:
        errs = check_consent(consent_dir, clip_id, header["id"], author, audio)
        if errs:
            raise ValueError("; ".join(errs))
    t = transcribe(audio, model=model, language=language, download=download, backend=backend)
    ev = answer(session, target, question, t.text, author, source="voice", confidence=t.confidence)
    if keep_dir is not None:
        keep_transcript(keep_dir, clip_id, ev, t)
    return ev, t


def find_clip(audio_dir: Path, target: str) -> Path | None:
    """``<audio_dir>/<target>.<audio suffix>``, the clip recorded for one question."""
    for p in sorted(Path(audio_dir).glob(f"{glob.escape(target)}.*")):
        if p.suffix.lower() in AUDIO_SUFFIXES and p.is_file():
            return p
    return None
