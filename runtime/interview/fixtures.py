"""Structural checks for the interview fixtures, and the fixture -> `explanation` mapping (KAN-57).

The fixtures in ``data/samples/interview/`` are what KAN-58 builds against and KAN-59/KAN-60 replay, so
their shape is a contract. This module is the executable half of that contract: it is what the tests and
``python -m interview.fixtures`` run, and it is deliberately stdlib-only so it works in any venv.

Three jobs:

1. ``validate_transcript`` / ``validate_consent_record`` — the rules written down in
   ``data/samples/interview/README.md``, including the two that matter for privacy: a question may never
   target a secret-tagged event, and ``consent.term`` may only be ``"synthetic"`` until the consent and
   licence vocabulary exists (KAN-116 / KAN-28). Both fail closed.
2. ``no_audio_under`` — a committed audio file is a bug in the repository, not in a test; this finds one.
3. ``to_explanation`` — a fixture entry becomes an ``explanation`` record with the field set of schema v1
   (``contracts/events.py``, decision D1). ``_validate_explanation`` is a local stand-in for that module's
   ``validate_event`` and must be deleted when KAN-102 is ported into autodocs.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path
from typing import Any, Callable, Iterable

REPO_ROOT = Path(__file__).resolve().parents[2]
MOCK_SESSIONS_DIR = REPO_ROOT / "data" / "samples" / "mock_events" / "sessions"
FIXTURES_DIR = REPO_ROOT / "data" / "samples" / "interview"
TRANSCRIPTS_DIR = FIXTURES_DIR / "transcripts"
CONSENT_DIR = FIXTURES_DIR / "consent"

# Copy of knowledge/search/records.py SECRET_TAGS (Nathan's file; runtime/ stays self-contained).
SECRET_TAGS = frozenset({"password", "passwordPrompt", "passwordAgain", "secret"})

# The reference's author regex: a handle, never a full name.
HANDLE = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")

KINDS = frozenset({"mistake", "discovery"})
ROLES = frozenset({"mistake", "diagnostic", "fix"})
SOURCES = frozenset({"typed", "voice"})
FIXTURE_VERSION = 1

# Fail closed: the consent and licence vocabulary is not agreed (blocker, 2026-11-05). Synthetic data needs
# no consent term, so "synthetic" is the only value a fixture may carry. Do not add words to this set to make
# a test pass; the agreed vocabulary arrives with KAN-116 / KAN-28.
ALLOWED_CONSENT_TERMS = frozenset({"synthetic"})

AUDIO_SUFFIXES = frozenset(
    {".wav", ".mp3", ".flac", ".ogg", ".oga", ".m4a", ".aac", ".opus", ".webm", ".aiff", ".aif", ".wma", ".cast"}
)

_REQUIRED_ENTRY_FIELDS = ("id", "target", "kind", "role", "question", "answer_text", "speaker", "language",
                          "duration_s", "source", "clip", "expect")
_REQUIRED_CONSENT_FIELDS = ("record_version", "clip_id", "session_id", "speaker_handle", "recorded_at",
                            "recorded_by", "consent", "license", "storage_path", "audio_present", "sha256",
                            "duration_s", "language", "redaction_version")


# -- loading ---------------------------------------------------------------


def load_mock_sessions(sessions_dir: Path | None = None) -> dict[str, dict[str, Any]]:
    """Group 6's mock sessions (KAN-89), read-only, indexed by their own ``session_id``.

    Each value gets an ``events_by_id`` index; nothing else is changed.
    """
    sessions_dir = Path(sessions_dir or MOCK_SESSIONS_DIR)
    out: dict[str, dict[str, Any]] = {}
    for path in sorted(sessions_dir.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        data["_path"] = str(path.relative_to(REPO_ROOT))
        data["events_by_id"] = {e["id"]: e for e in data.get("events", [])}
        out[data["session_id"]] = data
    return out


def load_transcript_fixtures(transcripts_dir: Path | None = None) -> list[tuple[Path, dict[str, Any]]]:
    transcripts_dir = Path(transcripts_dir or TRANSCRIPTS_DIR)
    return [(p, json.loads(p.read_text(encoding="utf-8"))) for p in sorted(transcripts_dir.glob("*.json"))]


def load_consent_records(consent_dir: Path | None = None) -> list[tuple[Path, dict[str, Any]]]:
    consent_dir = Path(consent_dir or CONSENT_DIR)
    return [(p, json.loads(p.read_text(encoding="utf-8"))) for p in sorted(consent_dir.glob("*.json"))]


def no_audio_under(root: Path) -> list[Path]:
    """Any file under ``root`` that looks like a recording. Must always be empty inside the repo."""
    return sorted(p for p in Path(root).rglob("*") if p.is_file() and p.suffix.lower() in AUDIO_SUFFIXES)


# -- validation ------------------------------------------------------------


def _is_secret(event: dict[str, Any]) -> bool:
    return not SECRET_TAGS.isdisjoint(event.get("tags") or ())


def validate_transcript(data: Any, sessions: dict[str, dict[str, Any]], where: str = "fixture") -> list[str]:
    """Errors in one transcript fixture. Empty list means it is usable by KAN-58."""
    errs: list[str] = []
    if not isinstance(data, dict):
        return [f"{where}: not a JSON object"]
    if data.get("fixture_version") != FIXTURE_VERSION:
        errs.append(f"{where}: fixture_version must be {FIXTURE_VERSION}, got {data.get('fixture_version')!r}")
    if data.get("synthetic") is not True:
        errs.append(f"{where}: synthetic must be true (nothing real belongs in data/samples/)")
    sid = data.get("session_id")
    if not isinstance(sid, str) or not sid:
        return errs + [f"{where}: session_id missing"]
    session = sessions.get(sid)
    if session is None:
        return errs + [f"{where}: session_id {sid!r} is not one of {sorted(sessions)}"]
    ref = data.get("session_file")
    if ref != session["_path"]:
        errs.append(f"{where}: session_file {ref!r} should be {session['_path']!r}")

    prov = data.get("provenance")
    if not isinstance(prov, dict):
        errs.append(f"{where}: provenance missing")
    else:
        for field in ("source", "consent", "license", "written_by"):
            if not isinstance(prov.get(field), str) or not prov[field]:
                errs.append(f"{where}: provenance.{field} missing")
        if prov.get("source") != "synthetic":
            errs.append(f"{where}: provenance.source must be 'synthetic'")
        if prov.get("consent") not in ALLOWED_CONSENT_TERMS:
            errs.append(f"{where}: provenance.consent {prov.get('consent')!r} not in "
                        f"{sorted(ALLOWED_CONSENT_TERMS)} (consent vocabulary not agreed: KAN-116/KAN-28)")
        if isinstance(prov.get("written_by"), str) and not HANDLE.match(prov["written_by"]):
            errs.append(f"{where}: provenance.written_by must be a handle, not a name")

    answers = data.get("answers")
    if not isinstance(answers, list) or not answers:
        return errs + [f"{where}: answers must be a non-empty list"]

    seen_ids: set[str] = set()
    seen_targets: set[str] = set()
    for entry in answers:
        errs += _validate_entry(entry, session, seen_ids, seen_targets, where)
    return errs


def _validate_entry(entry: Any, session: dict[str, Any], seen_ids: set[str], seen_targets: set[str],
                    where: str) -> list[str]:
    if not isinstance(entry, dict):
        return [f"{where}: answer entry is not an object"]
    eid = entry.get("id")
    at = f"{where}[{eid!r}]"
    errs: list[str] = []
    for field in _REQUIRED_ENTRY_FIELDS:
        if field not in entry:
            errs.append(f"{at}: missing field {field!r}")
    if errs:
        return errs
    if not isinstance(eid, str) or not eid:
        errs.append(f"{at}: id must be a non-empty string")
    elif eid in seen_ids:
        errs.append(f"{at}: duplicate id")
    else:
        seen_ids.add(eid)

    target = entry["target"]
    event = session["events_by_id"].get(target) if isinstance(target, str) else None
    if event is None:
        errs.append(f"{at}: target {target!r} is not an event in {session['_path']}")
    else:
        if _is_secret(event):
            errs.append(f"{at}: target {target!r} is secret-tagged and may never be a question target")
        if event.get("kind") not in ("command", "file_edit"):
            errs.append(f"{at}: target {target!r} is a {event.get('kind')!r}, not a command or file edit")
        if target in seen_targets:
            errs.append(f"{at}: target {target!r} already answered in this fixture")
        seen_targets.add(target)

    if entry["kind"] not in KINDS:
        errs.append(f"{at}: kind {entry['kind']!r} not in {sorted(KINDS)}")
    if entry["role"] not in ROLES:
        errs.append(f"{at}: role {entry['role']!r} not in {sorted(ROLES)}")
    if entry["kind"] == "mistake" and entry["role"] != "mistake":
        errs.append(f"{at}: kind 'mistake' must have role 'mistake'")
    if entry["kind"] == "discovery" and entry["role"] == "mistake":
        errs.append(f"{at}: kind 'discovery' must have role 'diagnostic' or 'fix'")

    for field in ("question", "answer_text"):
        value = entry[field]
        if not isinstance(value, str) or not value.strip():
            errs.append(f"{at}: {field} must be a non-empty string")
    if isinstance(entry["question"], str) and not entry["question"].rstrip().endswith("?"):
        errs.append(f"{at}: question must end with '?'")

    if not isinstance(entry["speaker"], str) or not HANDLE.match(entry["speaker"]):
        errs.append(f"{at}: speaker must match {HANDLE.pattern} (a handle, never a real name)")
    if not isinstance(entry["language"], str) or not entry["language"]:
        errs.append(f"{at}: language missing")
    dur = entry["duration_s"]
    if isinstance(dur, bool) or not isinstance(dur, (int, float)) or dur <= 0:
        errs.append(f"{at}: duration_s must be a positive number")

    if entry["source"] not in SOURCES:
        errs.append(f"{at}: source {entry['source']!r} not in {sorted(SOURCES)}")
    clip = entry["clip"]
    if entry["source"] == "voice" and not isinstance(clip, dict):
        errs.append(f"{at}: a voice answer needs a clip (real clips are KAN-101; none exist yet)")
    if clip is not None:
        if not isinstance(clip, dict):
            errs.append(f"{at}: clip must be null or an object")
        else:
            for field in ("clip_id", "consent_ref"):
                if not isinstance(clip.get(field), str) or not clip[field]:
                    errs.append(f"{at}: clip.{field} missing")

    expect = entry["expect"]
    if not isinstance(expect, dict):
        errs.append(f"{at}: expect must be an object")
    else:
        for field in ("must_not_survive", "known_gap"):
            values = expect.get(field)
            if not isinstance(values, list) or any(not isinstance(v, str) or not v for v in values):
                errs.append(f"{at}: expect.{field} must be a list of non-empty strings")
                continue
            for value in values:
                if isinstance(entry["answer_text"], str) and value not in entry["answer_text"]:
                    errs.append(f"{at}: expect.{field} lists {value!r}, which is not in answer_text")
    return errs


def validate_consent_record(data: Any, where: str = "consent record") -> list[str]:
    """Errors in one consent record. Fails closed on any consent term that is not yet agreed."""
    if not isinstance(data, dict):
        return [f"{where}: not a JSON object"]
    errs = [f"{where}: missing field {f!r}" for f in _REQUIRED_CONSENT_FIELDS if f not in data]
    if errs:
        return errs
    if data["record_version"] != 1:
        errs.append(f"{where}: record_version must be 1")
    for field in ("clip_id", "session_id", "speaker_handle", "recorded_by", "license"):
        if not isinstance(data[field], str) or not data[field]:
            errs.append(f"{where}: {field} must be a non-empty string")
    for field in ("speaker_handle", "recorded_by"):
        if isinstance(data[field], str) and not HANDLE.match(data[field]):
            errs.append(f"{where}: {field} must be a handle, not a real name")

    consent = data["consent"]
    if not isinstance(consent, dict):
        errs.append(f"{where}: consent must be an object")
    else:
        term = consent.get("term")
        if term not in ALLOWED_CONSENT_TERMS:
            errs.append(f"{where}: consent.term {term!r} not in {sorted(ALLOWED_CONSENT_TERMS)}: the consent "
                        f"and licence vocabulary is not agreed (KAN-116 / KAN-28), so no other term may be "
                        f"written down yet")
        for field in ("vocabulary", "vocabulary_version", "scope", "evidence"):
            if field not in consent:
                errs.append(f"{where}: consent.{field} missing (null until the vocabulary is agreed)")
            elif term == "synthetic" and consent[field] is not None:
                errs.append(f"{where}: consent.{field} must be null for a synthetic record")

    if data["audio_present"] is not False:
        errs.append(f"{where}: audio_present must be false; this repository holds no clips (KAN-101)")
    for field in ("storage_path", "sha256", "recorded_at", "duration_s", "redaction_version"):
        if data[field] is not None:
            errs.append(f"{where}: {field} must be null while no clip exists")
    return errs


# -- fixture entry -> schema v1 explanation record -------------------------


def to_explanation(entry: dict[str, Any], *, index: int = 1, scrub: Callable[[str], str] | None = None,
                   now: str | None = None) -> dict[str, Any]:
    """One fixture entry as an ``explanation`` record (schema v1 field set, decision D1).

    ``scrub`` is applied to the question and the answer before they are put in the record, exactly as the
    store will do it (design doc §5). Passing no scrubber is for tests only: real storage always scrubs.
    """
    clean = scrub or (lambda text: text)
    record: dict[str, Any] = {
        "type": "explanation",
        "id": f"e{index}",
        "target": entry["target"],
        "question": clean(entry["question"]),
        "answer": clean(entry["answer_text"].strip()),
        "source": entry["source"],
        "author": entry["speaker"],
        "t_created": now or dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    }
    confidence = entry.get("confidence")
    if confidence is not None:
        record["confidence"] = confidence
    return record


# Stand-in for contracts.events.validate_event until KAN-102 is ported into autodocs (decision D1).
# Delete this and import the real validator then; the field set is already the reference's.
_EXPLANATION_FIELDS: dict[str, tuple[tuple[type, ...], bool]] = {
    "type": ((str,), True),
    "id": ((str,), True),
    "target": ((str,), True),
    "question": ((str,), True),
    "answer": ((str,), True),
    "source": ((str,), True),
    "author": ((str,), True),
    "t_created": ((str, type(None)), False),
    "confidence": ((int, float, type(None)), False),
}


def _validate_explanation(record: Any, where: str = "explanation") -> list[str]:
    if not isinstance(record, dict):
        return [f"{where}: not a JSON object"]
    errs: list[str] = []
    for name, (types, required) in _EXPLANATION_FIELDS.items():
        if name not in record:
            if required:
                errs.append(f"{where}: missing field {name!r}")
            continue
        value = record[name]
        if isinstance(value, bool) and bool not in types:
            errs.append(f"{where}: {name!r} must not be a bool")
        elif not isinstance(value, types):
            errs.append(f"{where}: {name!r} has type {type(value).__name__}")
    if errs:
        return errs
    if record["type"] != "explanation":
        errs.append(f"{where}: type must be 'explanation'")
    if record["source"] not in SOURCES:
        errs.append(f"{where}: source {record['source']!r} not in {sorted(SOURCES)}")
    if not HANDLE.match(record["author"]):
        errs.append(f"{where}: author must be a short handle")
    for name in ("question", "answer"):
        if not record[name].strip():
            errs.append(f"{where}: {name} is empty")
    return errs


# -- one entry point for the tests and the CLI -----------------------------


def check_all(fixtures_dir: Path | None = None, sessions_dir: Path | None = None) -> list[str]:
    """Every check in data/samples/interview/README.md. Empty list means the fixtures are good."""
    fixtures_dir = Path(fixtures_dir or FIXTURES_DIR)
    sessions = load_mock_sessions(sessions_dir)
    errs: list[str] = []
    if not sessions:
        return [f"no mock sessions under {sessions_dir or MOCK_SESSIONS_DIR}"]

    transcripts = load_transcript_fixtures(fixtures_dir / "transcripts")
    if not transcripts:
        errs.append(f"no transcript fixtures under {fixtures_dir / 'transcripts'}")
    covered = set()
    for path, data in transcripts:
        name = path.name
        errs += validate_transcript(data, sessions, where=name)
        if isinstance(data, dict) and isinstance(data.get("session_id"), str):
            covered.add(data["session_id"])
            if path.stem != data["session_id"]:
                errs.append(f"{name}: file should be named after its session_id ({data['session_id']}.json)")
    for sid in sorted(set(sessions) - covered):
        errs.append(f"mock session {sid!r} has no transcript fixture")

    for path, data in load_consent_records(fixtures_dir / "consent"):
        errs += validate_consent_record(data, where=path.name)

    for audio in no_audio_under(fixtures_dir):
        errs.append(f"audio file committed: {audio.relative_to(REPO_ROOT)} (never, under any circumstances)")
    return errs


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m interview.fixtures",
                                     description="Check the synthetic interview fixtures (KAN-57).")
    parser.add_argument("--fixtures-dir", type=Path, default=FIXTURES_DIR)
    parser.add_argument("--sessions-dir", type=Path, default=MOCK_SESSIONS_DIR)
    args = parser.parse_args(list(argv) if argv is not None else None)
    errs = check_all(args.fixtures_dir, args.sessions_dir)
    for err in errs:
        print(f"error: {err}", file=sys.stderr)
    if errs:
        print(f"{len(errs)} problem(s)", file=sys.stderr)
        return 1
    print(f"fixtures ok: {args.fixtures_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
