"""The Sessions, Capture and System pages (KAN-111, KAN-23, KAN-154).

A session comes in one of two ways, and both end on the session's own page:

* **Add a recording** (Sessions): upload a ``.cast``, or pick one from a recordings folder. It is
  scrubbed in memory (``capture.live.importer.import_cast``, the code behind
  ``python -m capture.live import``), tagged, checked against the schema and written to the session
  folder. The raw recording is never written anywhere by this page. It runs in the background
  (``Imports``, KAN-160): one that takes more than a moment lands on a page that shows its stage and
  reloads itself until the session is stored.
* **Capture** (live.py): starts a capture and opens a terminal window that is recorded. Stop and save
  writes the scrubbed session to the folder.

The Sessions list shows how far each session has come (scrubbed, tagged, reviewed) and the next thing
to do with it. The same five stations are drawn in full on the session's page (``pages.session_trail``).

* **Tag steps**: from the rule tagger (``understanding.modelio.rules``, the stand-in that needs no
  model) or the local model behind the router. A session that has tags can be tagged again by the
  other tagger: the new tags are appended, the earlier tags and every correction stay in the file, and
  a step whose tags a person reviewed keeps them.

On the System page:

* **Checks**: runs ``python -m evals.demo`` (KAN-132) in its own process and shows each step as it
  finishes, with the commands it ran.
* **Services**: whether the model router, the request classifier, the local model server and the
  hints service answer on this machine. Loopback addresses only; nothing is sent to them but a
  connection attempt (the router is asked for its policy, as the Privacy page does).

No JavaScript (the dashboard's CSP forbids it): every action is a form post. The System page reloads
itself every two seconds only while the checks are running, and Capture every five while it records.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import ipaddress
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from html import escape
from pathlib import Path
from typing import Callable
from urllib.parse import quote, urlparse

from contracts import dumps_session, every_object, read_session, validate_session
from contracts import store as session_store

from . import router_policy
from .generator import is_inside, session_files, session_name
from .pages import DOCUMENTS, _date, _dur, current_annotations, page, session_summary, settings_tabs, short_path
from .pages import plural as _plural

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
SAMPLE_RECORDINGS = REPO / "data" / "samples" / "golden"
# The bundled sample recordings are synthetic, so their provenance is fixed and never typed.
SAMPLE_PROVENANCE = {"source": "samples", "consent": "synthetic", "license": "CC0-1.0"}
MAX_RECORDING = 32 * 1024 * 1024  # bytes: an uploaded or picked .cast larger than this is refused
MAX_LISTED = 200
RULE_TAGGER = "rules-v1"
MODEL_TAGGER = "model1"  # understanding.modelio.router.MODEL1_NAME, repeated so this page needs no router client
TAGGERS = ("rules", "model1")
TAGGER_NAME = {"rules": RULE_TAGGER, "model1": MODEL_TAGGER}
# The goal tree uses the grouper's two levels (runtime/model0/GROUP_LABEL_RULES.md): a task, a stretch of work with
# one outcome, is a top-level goal; a step group, one immediate purpose inside it, is a sub-goal. GROUP_DETAIL
# shifts both answers: 0 is the level they were labelled at, lower makes fewer and larger goals, higher more.
GROUP_LABELS = ("task", "step")
GROUP_DETAIL = 0.0
# What was typed into a command while it ran (typed_into) is matched to the command by the time of its Enter key.
INSIDE_MATCH_S = 1.0
CHECKS_TIMEOUT_S = 900
PROBE_TIMEOUT_S = 0.4
PROBE_CACHE_S = 5.0

class PipelineError(ValueError):
    """Why an import, a tagging run or a capture did not happen, in words for the screen."""


# -- what each session has been through ------------------------------------------------------------


@dataclass
class Row:
    name: str  # the session's path inside the folder, as a URL uses it
    sid: str = ""
    started: str | None = None
    duration: float = 0.0
    commands: int = 0
    edits: int = 0
    scrubbed: str | None = None  # the redaction version, None when the session was never scrubbed
    replaced: int = 0
    annotations: int = 0  # steps with tags in force: one per step however often the session was tagged
    mistakes: int = 0
    taggers: list[str] = field(default_factory=list)  # who wrote the tags in force
    earlier: list[str] = field(default_factory=list)  # taggers whose tags are in the file but no longer in force
    corrections: int = 0
    incidents: int = 0
    unresolved: int = 0
    damaged: bool = False  # the file doesn't match the schema, or lines in it were skipped
    broken: str | None = None

    @property
    def tagged(self) -> bool:
        return self.annotations > 0

    @property
    def reviewed(self) -> bool:
        return self.corrections > 0


def session_row(path: Path, name: str) -> Row:
    s = session_summary(path)
    if "broken" in s:
        return Row(name, broken=s["broken"])
    return Row(
        name, sid=str(s["id"]), started=s["started"], duration=s["duration"], commands=s["commands"], edits=s["edits"],
        scrubbed=s["redaction"], replaced=s["replaced"], annotations=s["annotations"], mistakes=s["mistakes"],
        taggers=s["taggers"], earlier=[t for t in s["all_taggers"] if t not in s["taggers"]],
        corrections=s["corrections"], incidents=s["incidents"], unresolved=s["unresolved"],
        damaged=bool(not s["valid"] or s["skipped"]))


def rows(sessions_dir: Path) -> list[Row]:
    out = [session_row(p, session_name(sessions_dir, p)) for p in session_files(sessions_dir)]
    out.sort(key=lambda r: (r.broken is not None, -_stamp(r.started), r.name))
    return out


def _stamp(iso) -> float:
    try:
        return dt.datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except (ValueError, OverflowError):
        return 0.0


# -- adding a recording ----------------------------------------------------------------------------


def unwritable(sessions_dir: Path) -> str | None:
    """Why nothing may be imported into this folder, or None. A session folder inside the code
    repository (the sample sessions) must not receive recordings: they could be committed."""
    d = Path(sessions_dir).resolve()
    if d.is_relative_to(REPO) and not d.is_relative_to(REPO / "data" / "private"):
        return ("this dashboard is showing a session folder inside the code repository, and a recording must "
                "never be saved there. Start the dashboard without --sessions (it then uses the session store, "
                "~/.autodocs/sessions) to add recordings")
    return None


def add_target(sessions_dir: Path) -> Path | None:
    """Where Add a recording stores a session: the folder this dashboard shows, or, when that folder is inside
    the code repository (the sample sessions), the session store (``$AUTODOCS_SESSIONS`` or
    ~/.autodocs/sessions), so the Add button is always there and a recording still never lands where it could
    be committed. None when the store is inside the repository too."""
    if not unwritable(sessions_dir):
        return Path(sessions_dir)
    store = session_store.default_dir()
    return None if unwritable(store) else store


def stored_elsewhere(sessions_dir: Path) -> Path | None:
    """The session store, when Add stores into it rather than into the folder this dashboard shows."""
    target = add_target(sessions_dir)
    return target if target is not None and target != Path(sessions_dir) else None


def undeletable(sessions_dir: Path) -> str | None:
    """Why no session may be deleted from this folder, or None (KAN-168). The sample sessions inside the code
    repository are tracked files: deleting one would only change the checkout."""
    if unwritable(sessions_dir):
        return ("this dashboard is showing the sample sessions inside the code repository, which are not deleted "
                "from here. Start the dashboard without --sessions to manage the session store")
    return None


def delete_session(path: Path) -> str:
    """Remove a session file and the scrubbed ``.cast`` the store keeps beside it. Returns the session's id (or
    the file's name when its header can't be read), for the note on the Sessions page."""
    try:
        sid = str(read_session(path)[0].get("id") or path.name)
    except (OSError, ValueError):
        sid = path.name
    cast = path.with_name(path.name.removesuffix(".events.jsonl") + ".cast")
    path.unlink()
    if cast.is_file():
        cast.unlink()
    return sid


def recording_folders(extra: list[Path] | tuple[Path, ...] = ()) -> list[Path]:
    """The folders the picker offers: the bundled synthetic samples, then every ``--recordings`` folder."""
    seen: list[Path] = []
    for folder in [SAMPLE_RECORDINGS, *extra]:
        try:
            real = Path(folder).resolve()
        except (OSError, RuntimeError):
            continue
        if real.is_dir() and real not in seen:
            seen.append(real)
    return seen


def recordings(folders: list[Path]) -> list[tuple[str, Path]]:
    """(key, file) for each ``.cast`` directly in a folder. The key is what the form posts; a path is
    never taken from the form. A file whose real location is outside its folder is left out."""
    out: list[tuple[str, Path]] = []
    for n, folder in enumerate(folders):
        try:
            files = sorted(p for p in folder.glob("*.cast") if p.is_file() and is_inside(folder, p))
        except OSError:
            continue
        out += [(f"{n}:{p.name}", p) for p in files]
    return out[:MAX_LISTED]


def is_sample(path: Path) -> bool:
    return is_inside(SAMPLE_RECORDINGS.resolve(), path)


def _provenance(value: str, what: str) -> str:
    value = (value or "").strip()
    if not value:
        raise PipelineError(f"{what} is required: say where the recording came from before it is stored")
    if len(value) > 80 or not value.isprintable():
        raise PipelineError(f"{what} must be one short line")
    return value


def group_goals(events: list[dict], annotations: list[dict], detail: float = GROUP_DETAIL) -> list[dict]:
    """Set each tag's place in the goal tree from the grouper (``model0.groups``, KAN-153). Changes the tags in place.

    The tagger names each step's goal. Which steps belong together is the grouper's answer, at its two levels:

    * a command that starts a new **task** begins a new top-level goal, so the last tagged step before it closes
      everything that is open;
    * inside a task, a **step group** of two or more steps becomes a sub-goal: its first step opens it (``depth``
      -1) and its last closes it. The task's first step group and any group of one step sit directly under the task,
      because one ``depth`` cannot both open a sub-goal and close it.

    A goal or sub-goal is named by the tag of its first step. The tagger's own ``depth`` is kept under ``meta``,
    with the grouper's version and the detail used, so a reader can tell who placed the step. If the grouper
    cannot be loaded, the tags are returned as the tagger made them."""
    try:
        runtime = str(REPO / "runtime")
        if runtime not in sys.path:
            sys.path.append(runtime)
        from model0 import groups

        tasks, steps = (groups.load(groups.weights_for(label)) for label in GROUP_LABELS)
    except (ImportError, OSError, ValueError, KeyError):
        return annotations
    commands = [e for e in events if e.get("type") == "command"]
    as_commands = groups.from_events(commands)
    place, task, step = {}, 0, 0
    # a stored session is a finished one, so its last exit ends it (rule 5 of the label rules)
    for e, new_task, new_step in zip(commands, tasks.starts(as_commands, detail, ended=True), steps.starts(as_commands, detail, ended=True)):
        task += new_task
        step += new_task or new_step  # a task start is a step-group start too
        place[e.get("id")] = (task, step)
    tagged = [a for a in annotations if a.get("target") in place]
    first_of_task: dict[int, int] = {}
    size: dict[tuple[int, int], int] = {}
    for a in tagged:
        where = place[a["target"]]
        first_of_task.setdefault(where[0], where[1])
        size[where] = size.get(where, 0) + 1
    for k, a in enumerate(tagged):
        where = place[a["target"]]
        before = place[tagged[k - 1]["target"]] if k else None
        after = place[tagged[k + 1]["target"]] if k + 1 < len(tagged) else None
        sub_goal = size[where] > 1 and where[1] != first_of_task[where[0]]
        if sub_goal and before != where:
            depth = -1  # opens the sub-goal
        else:
            depth = (int(sub_goal and after != where)  # closes the sub-goal
                     + int(after is not None and after[0] != where[0]))  # closes the task
        a["meta"] = {**(a.get("meta") or {}), "depth_from": f"{groups.VERSION}/{'+'.join(GROUP_LABELS)}", "group_detail": detail,
                     "tagger_depth": a.get("depth", 0)}
        a["depth"] = depth
    return annotations


def tag(header: dict, events: list[dict], tagger: str = "rules") -> list[dict]:
    """Annotations from the rule tagger or from Model 1, the calls ``capture.live start --annotate`` makes.

    ``model1`` is the local model behind the router (``understanding.modelio.router.model1``: local only,
    temperature 0, the reply held to the annotation schema). Nothing is kept unless it tagged at least one step."""
    from understanding.modelio import Guarded
    from understanding.streaming import annotate_session

    if tagger != "model1":
        from understanding.modelio.rules import RuleAnnotator

        annotations, _ = annotate_session(Guarded(RuleAnnotator()), header, events, model_name=RULE_TAGGER)
        return group_goals(events, annotations)
    from understanding.modelio.router import MODEL1_NAME, model1

    try:
        annotations, _ = annotate_session(Guarded(model1()), header, events, model_name=MODEL1_NAME)
    except Exception as e:  # the router is down, its client is not installed, or the model timed out
        raise PipelineError(f"the local model could not be reached ({type(e).__name__}); check under Services that "
                            "the model router and its model are running, or use the rule tagger") from None
    if not annotations:
        raise PipelineError("the local model tagged no step; check under Services that the model router and its "
                            "model are running, or use the rule tagger")
    return group_goals(events, annotations)


def typed_into(cast: str, events: list[dict], annotations: list[dict], scrubber=None) -> list[dict]:
    """Say on each tag what was typed into its command while it ran (``model0.lines`` and ``model0.screens``,
    KAN-153). Changes the tags in place. ``scrubber``: the recording's own, from the import; each note goes through
    it once more, since a note reads the screen with the editing applied (``importer.scrub_again``).

    A command event holds what was printed, not the keys typed into the program it started. Those are only in the
    recording, and the dashboard has the recording (scrubbed) at import and never after. So the summary is made
    here: answers to the program's questions and passwords, counted (a password's text is never kept), and what was
    done in an editor, a pager or a process list ("saved app.py, searched for 'total'"). It goes under the tag's
    ``meta`` as ``inside``, with ``inside_from`` naming the version that wrote it, next to the grouper's own notes.

    A summary belongs to the command whose Enter key is nearest in time, within ``INSIDE_MATCH_S``. A recording
    without its typed keys has none. If the reader cannot be loaded, or fails on this recording, the tags are
    returned as they were: a summary never stops an import."""
    try:
        runtime = str(REPO / "runtime")
        if runtime not in sys.path:
            sys.path.append(runtime)
        from model0 import lines, screens

        chunks, size, resizes = screens.parse_cast(cast)
        said = [(float(chunks[step["enter"]].timestamp), lines.describe(step)) for step in screens.inside(chunks, size, resizes)]
        version = screens.VERSION
    except Exception:  # noqa: BLE001  (see the docstring: whatever goes wrong here, the session is still imported)
        return annotations
    said = [(t, text) for t, text in said if text]
    if scrubber is not None and said:
        said = list(zip([t for t, _ in said], scrubber.scrub_texts([text for _, text in said])))
    tag_of = {a.get("target"): a for a in annotations}
    for e in events:
        a = tag_of.get(e.get("id")) if e.get("type") == "command" else None
        if a is None or not said or not isinstance(e.get("t"), (int, float)):
            continue
        gap, k = min((abs(t - e["t"]), k) for k, (t, _) in enumerate(said))
        if gap <= INSIDE_MATCH_S:
            a["meta"] = {**(a.get("meta") or {}), "inside": said.pop(k)[1], "inside_from": version}
    return annotations


def keep_typed_into(annotations: list[dict], earlier: dict[str, dict]) -> list[dict]:
    """A session tagged again has no recording to read: each new tag keeps the summary its step's earlier tag had."""
    for a in annotations:
        meta = (earlier.get(a.get("target")) or {}).get("meta") or {}
        if meta.get("inside"):
            a["meta"] = {**(a.get("meta") or {}), "inside": meta["inside"], "inside_from": meta.get("inside_from")}
    return annotations


@dataclass
class Imported:
    name: str
    existed: bool = False


# The stages of adding a recording (KAN-160), in order: (key, what the progress page calls it).
IMPORT_STAGES = (("read", "Reading the file"), ("scrub", "Scrubbing"), ("segment", "Finding the commands"),
                 ("tag", "Tagging the steps"), ("check", "Checking it against the event schema"),
                 ("save", "Saving the session"))
STAGE_LABEL = dict(IMPORT_STAGES)
Progress = Callable[..., None]  # progress(stage, fraction=None)
# The fraction while the full-screen pass puts together what it found on every screen: on a screen full of
# addresses and host names that takes longer than the check itself, and a percentage would sit near 100.
MERGING = -1.0


def _quiet(stage: str, fraction: float | None = None) -> None:
    pass


def import_recording(text: str, sessions_dir: Path, *, source: str, consent: str, license: str,
                     extra_terms: list[str] | tuple[str, ...] = (), tag_it: bool = True,
                     tagger: str = "rules", progress: Progress | None = None,
                     lock: threading.Lock | None = None) -> Imported:
    """Scrub a raw ``.cast`` in memory and write the session to the folder. Only the scrubbed session
    is written. The same recording imported twice is not written again (its id is a hash of the file).

    ``progress(stage, fraction)`` hears each stage of ``IMPORT_STAGES`` as it starts, and while scrubbing,
    the fraction of the full-screen programs checked so far (``capture.scrubbing.progress``). ``lock`` is
    held only while the file is checked for and written, so a long import never holds up other writers."""
    step = progress or _quiet
    problem = unwritable(sessions_dir)
    if problem:
        raise PipelineError(problem)
    source, consent, license = (_provenance(source, "Source"), _provenance(consent, "Consent"),
                                _provenance(license, "License"))
    from capture.live.importer import Refused, import_cast
    from capture.scrubbing import progress as scrubbing

    def heard(stage: str, done: int | None, total: int | None) -> None:
        if stage == "scrubbing":
            step("scrub")
        elif stage == "screens" and done is not None and total:
            step("scrub", min(done / total, 1.0))
        elif stage == "merging":
            step("scrub", MERGING)
        elif stage == "scrubbed":
            step("segment")  # what import_cast does next: find the commands in the scrubbed text

    step("read")
    try:
        with scrubbing.reporting(heard):
            header, events, cast, scrubber = import_cast(text, source=source, consent=consent, license=license,
                                                         extra_terms=list(extra_terms))
    except Refused as e:  # its reason is fixed text, never the file's
        raise PipelineError(f"this file can't be read as a terminal recording: {e}") from None
    except Exception as e:  # never echo the file's contents: they are not scrubbed yet
        raise PipelineError(f"this file can't be read as a terminal recording ({type(e).__name__})") from None
    if not any(e.get("type") == "command" for e in events):
        raise PipelineError("no commands were found in this recording, so there is nothing to store")
    out = session_store.session_path(sessions_dir, header["id"])
    if out.exists():
        return Imported(out.name, existed=True)
    annotations = []
    if tag_it:
        step("tag")
        annotations = typed_into(cast, events, tag(header, events, tagger), scrubber)  # cast: the scrubbed recording
        header = {**header, "redaction": {**header["redaction"], "replaced": scrubber.map.counts()}}  # a note may add one
    step("check")
    errors = validate_session(header, events + annotations)
    if errors:
        raise PipelineError(f"the scrubbed session does not match the event schema ({len(errors)} problem(s)), "
                            "so it was not stored")
    step("save")
    with lock or contextlib.nullcontext():
        if out.exists():  # the same recording was added while this one was being scrubbed
            return Imported(out.name, existed=True)
        session_store.make_private_dir(sessions_dir)
        session_store.write_atomic(out, dumps_session(header, events + annotations))
    return Imported(out.name)


def parse_form(content_type: str, body: bytes) -> tuple[dict[str, list[str]], dict[str, bytes]]:
    """(fields, uploaded files) from a posted form, urlencoded or multipart. A file input left empty is
    not in the files. Standard library only: the multipart body is read with the ``email`` parser."""
    from urllib.parse import parse_qs

    if not content_type.lower().startswith("multipart/form-data"):
        return parse_qs(body.decode("utf-8", "replace"), keep_blank_values=True), {}
    from email.parser import BytesParser

    head = b"MIME-Version: 1.0\r\nContent-Type: " + content_type.encode("latin-1", "replace") + b"\r\n\r\n"
    message = BytesParser().parsebytes(head + body)
    fields: dict[str, list[str]] = {}
    files: dict[str, bytes] = {}
    for part in message.get_payload() if message.is_multipart() else []:
        name = part.get_param("name", header="content-disposition")
        if not isinstance(name, str):
            continue
        data = part.get_payload(decode=True) or b""
        if part.get_param("filename", header="content-disposition") is None:
            fields.setdefault(name, []).append(data.decode("utf-8", "replace"))
        elif data:
            files[name] = data
    return fields, files


@dataclass
class ImportRequest:
    """What the Add a recording form asked for, checked. ``text`` is the raw recording: it is handed to
    the thread that imports it and dropped from here (``Imports.start``)."""

    text: str | None
    size: int  # bytes
    label: str  # how the progress page names the file: a listed file's name, or "the uploaded file"
    provenance: dict[str, str]
    tagger: str
    kept: dict[str, str]  # the form's own fields, to fill it again if the import fails (never the file)


def import_request(form: dict[str, list[str]], files: dict[str, bytes], sessions_dir: Path,
                   folders: list[Path]) -> ImportRequest:
    """The Add a recording form: a recording picked from the list, or an uploaded file, never both.
    Everything that can be checked before the recording is read is checked here."""
    one = lambda k: (form.get(k) or [""])[0]  # noqa: E731
    if add_target(sessions_dir) is None:  # the store is inside the repository as well
        raise PipelineError(unwritable(sessions_dir))
    key, upload = one("recording"), files.get("cast") or b""
    provenance = {"source": one("source"), "consent": one("consent"), "license": one("license")}
    if key and upload:
        raise PipelineError("choose a recording from the list or upload one, not both")
    if key:
        picked = dict(recordings(folders)).get(key)
        if picked is None:
            raise PipelineError("that recording is not in the list any more; reload the page")
        try:
            size = picked.stat().st_size
            if size > MAX_RECORDING:
                raise PipelineError(f"that recording is larger than {MAX_RECORDING // (1024 * 1024)} MB")
            text = picked.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            raise PipelineError(f"that recording can't be read ({type(e).__name__})") from None
        if is_sample(picked):
            provenance = dict(SAMPLE_PROVENANCE)
        label = picked.name
    elif upload:
        size, text, label = len(upload), upload.decode("utf-8", "replace"), "the uploaded file"
    else:
        raise PipelineError("choose a recording from the list, or upload a .cast file")
    for k, what in (("source", "Source"), ("consent", "Consent"), ("license", "License")):
        provenance[k] = _provenance(provenance[k], what)
    tagger = one("tagger") if one("tagger") in TAGGERS else "rules"
    kept = {k: one(k) for k in ("recording", "source", "consent", "license", "tagger")}
    return ImportRequest(text, size, label, provenance, tagger, kept)


def import_from_form(form: dict[str, list[str]], files: dict[str, bytes], sessions_dir: Path, folders: list[Path],
                     extra_terms: list[str] | tuple[str, ...] = ()) -> Imported:
    """The Add a recording form, imported here and now (the dashboard runs it in the background: ``Imports``)."""
    req = import_request(form, files, sessions_dir, folders)
    return import_recording(req.text or "", add_target(sessions_dir) or sessions_dir, extra_terms=extra_terms,
                            tagger=req.tagger, **req.provenance)


# -- adding a recording in the background (KAN-160) ------------------------------------------------

# (Not named IMPORT_*: evals/integration/test_settings_and_ports.py reads an integer constant whose name
# holds "PORT" as a port number.)
ADD_WAIT_S = 2.0  # a recording stored this soon after the form is posted goes straight to its session
ADDING_RELOAD_S = 1  # the progress page reloads itself this often
ADDS_KEPT = 20  # finished additions remembered, so their progress address still answers


@dataclass
class ImportJob:
    id: str
    label: str
    size: int
    started: float
    kept: dict[str, str]
    stage: str = "read"
    fraction: float | None = None  # of the full-screen programs checked, while scrubbing
    took: dict[str, float] = field(default_factory=dict)  # seconds each finished stage took
    stage_started: float = 0.0
    finished: float | None = None
    name: str | None = None  # the stored session's name, when it is done
    existed: bool = False
    problem: str | None = None
    done: threading.Event = field(default_factory=threading.Event, repr=False)

    def snapshot(self, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        return {"id": self.id, "label": self.label, "size": self.size, "started": self.started,
                "elapsed": (self.finished or now) - self.started, "stage": self.stage, "fraction": self.fraction,
                "took": dict(self.took), "finished": self.finished, "name": self.name, "existed": self.existed,
                "problem": self.problem, "kept": dict(self.kept)}


class ImportBusy(PipelineError):
    """Another recording is still being added."""

    def __init__(self, job: ImportJob) -> None:
        super().__init__(f"another recording ({job.label}) is still being added; add this one when it is stored")
        self.job_id = job.id


class Imports:
    """Recordings being added from the Sessions page (KAN-160): each in a thread of its own, one at a time,
    so a long recording no longer holds the page until it is stored. The page that follows one reloads
    itself and shows the stage it is at.

    The raw recording lives only in the thread that imports it, in memory, and goes when the thread ends,
    together with the full-screen pass's cache of what it rendered. A job keeps counts, the stage, the file's
    name or "the uploaded file", and the stored session's name. A tagger that never returns keeps its job
    running: one upload at a time means the next waits for it."""

    def __init__(self, run: Callable[..., Imported] | None = None) -> None:
        self._run = run  # None: import_recording, looked up when a job runs
        self._lock = threading.Lock()
        self._jobs: dict[str, ImportJob] = {}

    def start(self, req: ImportRequest, sessions_dir: Path, extra_terms: list[str] | tuple[str, ...] = (),
              lock: threading.Lock | None = None) -> str:
        """Start importing ``req`` and return the job's id. Raises ``ImportBusy`` while another one runs."""
        import secrets

        with self._lock:
            busy = next((j for j in self._jobs.values() if j.finished is None), None)
            if busy is not None:
                raise ImportBusy(busy)
            now = time.time()
            job = ImportJob(secrets.token_urlsafe(12), req.label, req.size, now, req.kept, stage_started=now)
            self._jobs[job.id] = job
            for old in [j for j in self._jobs.values() if j.finished is not None][:-ADDS_KEPT]:
                del self._jobs[old.id]
        text, req.text = req.text or "", None  # from here on only the thread holds the recording
        try:
            threading.Thread(target=self._work, args=(job, text, req, Path(sessions_dir), tuple(extra_terms), lock),
                             daemon=True).start()
        except RuntimeError:  # no thread could be started: the job must not stay "running" and block every upload
            self._finish(job, None, False, "the dashboard couldn't start adding it (no thread); try again")
        return job.id

    def _finish(self, job: ImportJob, name: str | None, existed: bool, problem: str | None) -> None:
        with self._lock:
            if job.finished is not None:
                return
            now = time.time()
            if problem is None:
                job.took[job.stage] = now - job.stage_started
            job.finished, job.name, job.existed, job.problem, job.fraction = now, name, existed, problem, None
        job.done.set()

    def _work(self, job: ImportJob, text: str, req: ImportRequest, sessions_dir: Path, extra_terms: tuple,
              lock: threading.Lock | None) -> None:
        def progress(stage: str, fraction: float | None = None) -> None:
            with self._lock:
                if stage != job.stage:
                    now = time.time()
                    job.took[job.stage] = now - job.stage_started
                    job.stage, job.stage_started = stage, now
                job.fraction = fraction

        run = self._run or import_recording
        name, existed, problem = None, False, "adding it stopped, so nothing was stored"
        try:
            done = run(text, sessions_dir, extra_terms=extra_terms, tagger=req.tagger, progress=progress, lock=lock,
                       **req.provenance)
            name, existed, problem = done.name, done.existed, None
        except PipelineError as e:
            problem = str(e)
        except BaseException as e:  # noqa: BLE001 - in this thread, anything: the page must say it stopped
            problem = f"adding it stopped with an error ({type(e).__name__}), so nothing was stored"
        finally:
            del text
            # The full-screen pass remembers the segments it rendered (screen._scan_segment_cached, for the live
            # daemon's repeated scrubs). Here that is raw text from this upload: forget it with the upload.
            from capture.scrubbing import screen

            screen._scan_segment_cached.cache_clear()
            # in `finally`, so that even an error that isn't an Exception ends the job and frees the next upload
            self._finish(job, name, existed, problem)

    def get(self, job_id: str) -> dict | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return job.snapshot() if job else None

    def wait(self, job_id: str, seconds: float) -> dict | None:
        """The job's snapshot once it has finished, or after ``seconds`` if it is still running."""
        with self._lock:
            job = self._jobs.get(job_id)
        if job is None:
            return None
        job.done.wait(seconds)
        return self.get(job_id)

    def running(self) -> dict | None:
        with self._lock:
            job = next((j for j in self._jobs.values() if j.finished is None), None)
            return job.snapshot() if job else None


def _size(n: int) -> str:
    if n < 1024:
        return _plural(n, "byte")
    if n < 1024 * 1024:
        return f"{n / 1024:.0f}&nbsp;KB"
    return f"{n / (1024 * 1024):.1f}&nbsp;MB"


def _seconds(s: float) -> str:
    return f"{s:.1f}&nbsp;s" if s < 10 else f"{s:.0f}&nbsp;s"


def render_import(snap: dict) -> str:
    """The page an import that takes a while lands on (KAN-160): which stage it is at, what each finished
    stage took, and how long it has been going. It reloads itself until the session is stored, then the
    server sends it on to the session's page."""
    keys = [k for k, _ in IMPORT_STAGES]
    now = keys.index(snap["stage"]) if snap["stage"] in keys else 0
    trs = []
    for n, (key, label) in enumerate(IMPORT_STAGES):
        detail = ""
        if n < now:
            took = snap["took"].get(key)
            state = '<span class="chip ok">done</span>' + (f"<div class=sub>{_seconds(took)}</div>" if took is not None else "")
        elif n == now:
            state = '<span class="chip tool">running</span>'
            if key == "scrub" and snap.get("fraction") == MERGING:
                detail = ("<div class=sub>Full-screen programs such as vim, less and top: checked; putting together "
                          "what was found on each screen</div>")
            elif key == "scrub" and snap.get("fraction") is not None:
                detail = (f"<div class=sub>Full-screen programs such as vim, less and top: "
                          f"{int(snap['fraction'] * 100)}% checked</div>")
        else:
            state = "<span class=muted>waiting</span>"
        trs.append(f"<tr><td>{n + 1}</td><td>{escape(label)}{detail}</td><td class=nw>{state}</td></tr>")
    elapsed = int(snap["elapsed"])
    body = (f"<nav class=crumbs aria-label=\"You are here\"><a href=\"/\">Sessions</a> / <span>Adding a recording</span></nav>"
            "<h1>Adding a recording</h1>"
            f"<p class=sub>{escape(snap['label'])}, {_size(snap['size'])}, since {_clock(snap['started'], seconds=True)}. "
            "It is scrubbed in memory before anything is written. This page reloads by itself and opens the "
            "session when it is stored.</p>"
            f"<div class=stackgap><p class='reading gap'>{elapsed} <small>{'second' if elapsed == 1 else 'seconds'} so far"
            "</small></p><div class=wrap><table class=checks><tr><th>Stage</th><th>What happens</th><th>State</th></tr>"
            + "".join(trs) + "</table></div></div>")
    return page("Adding a recording", "home", body, refresh=ADDING_RELOAD_S,
                refresh_to=f"/sessions/import/{quote(snap['id'])}" if snap.get("id") else None)


def _free_id(wanted: str, used: set) -> str:
    """``wanted``, or ``wanted-2``, ``wanted-3``... when a tag from an earlier run already has that id."""
    if wanted not in used:
        return wanted
    n = 2
    while f"{wanted}-{n}" in used:
        n += 1
    return f"{wanted}-{n}"


def tag_session(path: Path, tagger: str = "rules") -> int:
    """Append tags for a session's steps, from the rule tagger or the local model. Returns how many were written.

    A session that already has tags can be tagged again by a different tagger (KAN-154). Nothing in the
    file changes: the new tags are appended, and readers take the latest tag of each step
    (``pages.current_annotations``). A step whose tags a person corrected or accepted keeps them: no new
    tag is written for it, so a review is never undone by a later run. The earlier tags and every
    correction stay in the file."""
    try:
        header, events = read_session(path)
    except (OSError, ValueError) as e:
        raise PipelineError(f"the session file can't be read ({type(e).__name__})") from None
    if "version" not in (header.get("redaction") or {}):
        raise PipelineError("this session was not scrubbed, so it is not tagged")
    in_force = {a["target"]: a for a in current_annotations(events)}
    name = TAGGER_NAME.get(tagger, RULE_TAGGER)
    open_steps = [a for a in in_force.values() if not a.get("reviewed")]
    if in_force and not open_steps:
        raise PipelineError("a person has reviewed every step's tags in this session, so they are kept")
    if in_force and all(a.get("model") == name for a in open_steps):
        raise PipelineError(f"these steps are already tagged by {name}; choose the other tagger to tag them again")
    annotations = [a for a in tag(header, events, tagger) if not in_force.get(a["target"], {}).get("reviewed")]
    annotations = keep_typed_into(annotations, in_force)
    if not annotations:
        raise PipelineError("the tagger found no steps to tag in this session")
    # ids come from every object in the file, not only the events a reader keeps
    used = {o.get("id") for o in every_object(path) if isinstance(o, dict)}
    for a in annotations:
        a["id"] = _free_id(a["id"], used)
        used.add(a["id"])
    errors = validate_session(header, events + annotations)
    if errors:
        raise PipelineError(f"the tags do not match the event schema ({len(errors)} problem(s)), so nothing was added")
    with Path(path).open("a", encoding="utf-8", newline="\n") as fh:
        for a in annotations:
            fh.write(json.dumps(a, ensure_ascii=False) + "\n")
    return len(annotations)


# -- checks: python -m evals.demo, in its own process ----------------------------------------------


def demo_steps() -> list[tuple[str, str]]:
    """(step, what it shows) for every step of the demo smoke test, or [] when evals/ is not importable."""
    try:
        from evals.demo.smoke import STEPS
    except Exception:
        return []
    return [(name, (fn.__doc__ or name).split("·", 1)[-1].strip()) for name, fn in STEPS]


def _launch_demo(out: Path) -> None:
    subprocess.run([sys.executable, "-m", "evals.demo", "--out", str(out)], cwd=REPO, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=CHECKS_TIMEOUT_S,
                   env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"})


class Checks:
    """One run of the demo smoke test at a time, in a background thread. ``snapshot`` is what the page shows."""

    def __init__(self, launch: Callable[[Path], None] = _launch_demo, steps: Callable[[], list[tuple[str, str]]] = demo_steps):
        self._launch, self._steps = launch, steps
        self._lock = threading.Lock()
        self._out: Path | None = None
        self._running = False
        self._started = 0.0
        self._finished: float | None = None
        self._problem: str | None = None

    def start(self) -> bool:
        with self._lock:
            if self._running:
                return False
            if self._out is not None:
                shutil.rmtree(self._out, ignore_errors=True)
            self._out = Path(tempfile.mkdtemp(prefix="autodocs-checks-"))
            self._running, self._started, self._finished, self._problem = True, time.time(), None, None
            out = self._out
        threading.Thread(target=self._run, args=(out,), daemon=True).start()
        return True

    def _run(self, out: Path) -> None:
        problem = None
        try:
            self._launch(out)
        except subprocess.TimeoutExpired:
            problem = f"stopped after {CHECKS_TIMEOUT_S // 60} minutes without finishing"
        except Exception as e:
            problem = f"could not run the checks ({type(e).__name__})"
        with self._lock:
            self._running, self._finished, self._problem = False, time.time(), problem

    def snapshot(self) -> dict:
        with self._lock:
            out, running, started, finished, problem = self._out, self._running, self._started, self._finished, self._problem
        known = self._steps()
        if out is None:
            return {"state": "never", "steps": [{"step": s, "title": t, "status": "waiting"} for s, t in known]}
        summary: dict[str, dict] = {}
        try:
            for s in json.loads((out / "summary.json").read_text(encoding="utf-8"))["steps"]:
                summary[str(s["step"])] = s
        except (OSError, ValueError, KeyError, TypeError):
            pass
        steps, live = [], running
        for name, title in known or [(k, str(v.get("title", ""))) for k, v in summary.items()]:
            done = summary.get(name) or _step_file(out / f"{name}.txt")
            if done:
                steps.append({"step": name, "title": title, "status": str(done.get("status", "failed")),
                              "detail": str(done.get("detail", "")), "seconds": done.get("seconds"),
                              "commands": [str(c) for c in done.get("commands") or []]})
            else:
                steps.append({"step": name, "title": title, "status": "running" if live else "not run"})
                live = False  # only the first unfinished step is the one running
        if not running and problem is None and not summary:
            problem = "the checks stopped before writing their results"
        return {"state": "running" if running else "finished", "steps": steps, "started": started,
                "finished": finished, "problem": problem}


def _step_file(path: Path) -> dict | None:
    """A finished step's status from the file the smoke test writes after it (line 2: ``status: detail``)."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    if len(lines) < 2 or ": " not in lines[1]:
        return None
    status, detail = lines[1].split(": ", 1)
    return {"status": status, "detail": detail} if status in ("passed", "failed", "skipped") else None


# -- services: is each one answering on this machine ------------------------------------------------

# (name, environment variable, default address, what it does, how to start it)
SERVICES = (
    ("Model router", "ROUTER_URL", router_policy.DEFAULT_URL,
     "Every model call goes through it. It decides whether a request stays on the local model.",
     "uvicorn --factory model_router.app:create_app --port 8000   (from runtime/)"),
    ("Request classifier", "JEV_BASE_URL", "http://localhost:11436",  # router-exempt: a port check for the status table, nothing is sent
     "Laya grades each request so the router can choose a model.",
     "laya-serve on port 11436   (runtime/README.md, Routing demo)"),
    ("Local model server", "LOCAL_BASE_URL", "http://localhost:8080/v1",  # router-exempt: a port check for the status table, nothing is sent
     "Serves the local model the router sends requests to.",
     "an OpenAI-compatible server on port 8080   (runtime/README.md)"),
    ("Model 0 service", "MODEL0_URL", "http://127.0.0.1:8081",
     "Decides where one event ends and the next begins. Live capture does not use it: shell hooks mark the boundaries.",
     "python -m model0   (from runtime/, with its llama.cpp server on 8082)"),
    ("Terminal hints", "AUTODOCS_HINTS_URL", "http://127.0.0.1:8768",
     "Answers the shell hook with a one-line hint after a failed command.",
     "python -m copilot serve   (from knowledge/)"),
)

_probe_lock = threading.Lock()
_probe_cache: tuple[float, list[dict]] = (0.0, [])


def _loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def probe(url: str) -> str:
    """``up``, ``down`` or ``remote``: a TCP connection to a loopback address, never anywhere else."""
    u = urlparse(url)
    host = (u.hostname or "").lower()
    if not _loopback(host):
        return "remote"
    try:
        port = u.port or (443 if u.scheme == "https" else 80)
    except ValueError:
        return "down"
    for address in (("127.0.0.1", "::1") if host == "localhost" else (host,)):
        try:
            socket.create_connection((address, port), timeout=PROBE_TIMEOUT_S).close()
            return "up"
        except OSError:
            continue
    return "down"


def services(now: float | None = None) -> list[dict]:
    """Each service with its address and state. Cached for a few seconds: the page reloads while checks run."""
    global _probe_cache
    now = time.monotonic() if now is None else now
    with _probe_lock:
        at, cached = _probe_cache
        if cached and now - at < PROBE_CACHE_S:
            return cached
    found = [{"name": name, "env": env, "url": (os.environ.get(env) or default).rstrip("/"), "does": does, "start": start}
             for name, env, default, does, start in SERVICES]
    with ThreadPoolExecutor(max_workers=len(found)) as pool:
        for item, state in zip(found, pool.map(lambda s: probe(s["url"]), found)):
            item["state"] = state
    router = found[0]
    if router["state"] == "up":
        try:
            policy = router_policy.get_policy()
            cloud = "cloud models allowed" if policy.get("cloud_allowed") else "everything stays local"
            router["detail"] = f"local model {policy.get('local_model') or '?'}, {cloud}"
            router["model"] = str(policy.get("local_model") or "")
        except router_policy.RouterUnavailable:
            router["state"] = "down"  # something else is listening on that port
    with _probe_lock:
        _probe_cache = (now, found)
    return found


# -- the Sessions page -----------------------------------------------------------------------------


def local_model(found: list[dict]) -> str:
    """The name of the local model behind the router, or "" when the router is not answering."""
    return next((s.get("model", "") for s in found if s.get("env") == "ROUTER_URL" and s.get("state") == "up"), "")


_short = short_path  # a folder as the page shows it: ``~/...`` when it is under the home folder


def _cell(label: str, inner: str, cls: str = "") -> str:
    # the label is what a phone-width layout prints beside the value, where the header row is gone
    return f'<td{f" class={cls}" if cls else ""} data-label="{label}"><div>{inner}</div></td>' if inner else "<td></td>"


def tag_form(name: str, csrf: str, tagger: str, label: str, cls: str, back: str = "") -> str:
    """A button that tags one session. ``back`` is ``review`` when the answer should return to the session."""
    return ('<form class=inline method=post action="/sessions/tag">'
            f'<input type=hidden name=csrf value="{escape(csrf, quote=True)}">'
            f'<input type=hidden name=session value="{escape(name, quote=True)}">'
            f"<input type=hidden name=tagger value={tagger}>"
            + (f"<input type=hidden name=back value={back}>" if back else "")
            + f'<button class="{cls}">{label}</button></form>')


def tag_buttons(name: str, csrf: str, model: str = "", back: str = "") -> str:
    """The buttons that tag a session nobody has tagged: the rule tagger, and the local model when it answers."""
    out = tag_form(name, csrf, "rules", "Tag with rules", "small secondary", back)
    if model:
        out += " " + tag_form(name, csrf, "model1", "Tag with the local model", "small secondary", back)
    return out


def retag_choices(taggers: list[str], model: str) -> list[tuple[str, str]]:
    """(tagger, button label) for each tagger that could tag this session again: any but the one whose tags are in force."""
    out = []
    if taggers != [RULE_TAGGER]:
        out.append(("rules", "Tag again with rules"))
    if model and taggers != [MODEL_TAGGER]:
        out.append(("model1", "Tag again with the local model"))
    return out


def _stage(r: Row, csrf: str, model: str = "") -> tuple[str, str]:
    """(how far this session has come, the next thing to do with it) for its row in the list."""
    link = escape(f"/session/{quote(r.name)}", quote=True)
    if r.scrubbed is None:
        return '<span class="chip bad">Not scrubbed</span>', "<span class=later>Nothing else runs on it</span>"
    if not r.tagged:
        return "<span class=chip>Scrubbed</span>", tag_buttons(r.name, csrf, model)
    by = "by " + (", ".join(f"<span class='m tool'>{escape(t)}</span>" for t in r.taggers) or "an unnamed tagger")
    if r.earlier:
        by += ", after " + escape(", ".join(r.earlier))
    if not r.reviewed:
        return (f'<span class="chip tool">Tagged</span><div class=sub>{by}</div>',
                f'<a class=next href="{link}">Review the tags</a>')
    kinds = (["postmortem"] if r.incidents else []) + ["script", "dockerfile"]
    documents = ", ".join(f'<a href="/generate?session={quote(r.name)}&amp;kind={k}">{DOCUMENTS[k]}</a>' for k in kinds)
    incidents = f'<div class=sub>{_plural(r.incidents, "incident")}</div>' if r.incidents else ""
    return (f'<span class="chip person">Reviewed</span><div class="sub person">{_plural(r.corrections, "correction")}</div>{incidents}',
            documents)


def _sessions_part(sessions_dir: Path, all_rows: list[Row], csrf: str, model: str = "") -> str:
    if not all_rows:
        return ""
    trs = []
    for r in all_rows:
        if r.broken:
            trs.append(f'<tr><td class=name>{escape(r.name)}</td><td colspan=4 data-label="Problem"><div><span class=bad>unreadable: '
                       f"{escape(r.broken)}</span></div></td></tr>")
            continue
        damaged = ", <span class=bad>format problems</span>" if r.damaged else ""
        stage, then = _stage(r, csrf, model)
        mistakes = (f'<span class="{"bad" if r.mistakes else "muted"}">{r.mistakes}</span>' if r.tagged else "")
        trs.append(f'<tr id="{escape(_row_id(r.name), quote=True)}"><td class=name><a href="/session/{quote(r.name)}">{escape(r.sid)}</a>'
                   f"<div class=sub>{_date(r.started)}, {_dur(r.duration)}{damaged}</div></td>"
                   + _cell("Commands", str(r.commands), "num") + _cell("Mistakes", mistakes, "num")
                   + _cell("Stage", stage) + _cell("Next", then) + "</tr>")
    return ("<div class=wrap><table class='sessions stack'><tr class=head><th>Session</th><th class=num>Commands</th>"
            "<th class=num>Mistakes</th><th>Stage</th><th>Next</th></tr>" + "".join(trs) + "</table></div>")


def _row_id(name: str) -> str:
    return "s-" + "".join(c if c.isalnum() else "-" for c in name)


def _provenance_fields(form: dict, model: str = "", samples: bool = True) -> str:
    """Where a recording came from: stored with the session, and the same for an upload and a capture."""
    value = lambda k, default: escape(form.get(k, default), quote=True)  # noqa: E731
    tagger = (("<label>Tagged by<select name=tagger><option value=rules>Rules, no model</option>"
               f'<option value=model1{" selected" if form.get("tagger") == "model1" else ""}>'
               f"Local model {escape(model)}, a few seconds per step</option></select></label>") if model else "")
    return (f"<details{' open' if form else ''}><summary>Where it came from: source, consent and license</summary>"
            "<div class=fields>"
            f'<label>Source<input type=text name=source maxlength=80 value="{value("source", "laptop")}" autocomplete=off></label>'
            f'<label>Consent<input type=text name=consent maxlength=80 value="{value("consent", "recorded-by-owner")}" autocomplete=off></label>'
            f'<label>License<input type=text name=license maxlength=80 value="{value("license", "CC-BY-SA-4.0")}" autocomplete=off></label>'
            + tagger + "</div></details>")


def _record_panel(csrf: str, captures, model: str, form: dict, opened: bool = True, attach: bool = False) -> str:
    """The left of the top card: start recording this machine's terminal, or, while it records, watch the
    count and stop and save it. ``opened`` False says no terminal window could be opened; ``attach`` shows the
    lines that record a terminal that is already open."""
    if not captures:
        return ('<form class=stackgap method=post action="/sessions/record">'
                f'<input type=hidden name=csrf value="{escape(csrf, quote=True)}">'
                "<h2>Record your terminal</h2>"
                # Enter in a text field presses a form's first button: Start recording, which is what this form does
                "<p><button>Start recording</button></p>"
                + _provenance_fields(form, model, samples=False) + "</form>")
    c = captures[0]
    show_lines = attach or not opened
    since = f" since {_clock(c.started)}" if c.started else ""
    if c.commands is None:
        reading = "<p>Commands are counted when the recording stops.</p>"
    else:
        words = _plural(c.commands, "command").split(" ", 1)[1]
        reading = f"<p class=reading>{c.commands} <small>{words} so far</small></p>"
    stop = ('<form method=post action="/sessions/stop">'
            f'<input type=hidden name=csrf value="{escape(csrf, quote=True)}">'
            f'<input type=hidden name=capture value="{escape(c.key, quote=True)}">'
            "<button>Stop and save</button></form>")
    if not opened:
        lines = ("<p>No terminal window could be opened here. Paste these lines into a terminal you have open:</p>"
                 f"<pre class=term>{escape(c.attach)}</pre>")
    elif show_lines:
        lines = (f"<p>Paste these lines into another terminal to record it too:</p><pre class=term>{escape(c.attach)}</pre>"
                 '<p><a href="/#add">Hide these lines</a></p>')
    else:
        lines = '<p><a href="/?attach=1#add">Record another open terminal too</a></p>'
    return f"<div class=stackgap><h2>Recording{since}</h2>{reading}{stop}{lines}</div>"


def _add_part(sessions_dir: Path, folders: list[Path], csrf: str, form: dict | None = None, model: str = "",
              captures=(), opened: bool = True, attach: bool = False) -> str:
    """The top of Sessions: record this terminal (the main action), or add a recording you already have."""
    problem = unwritable(sessions_dir)
    store = stored_elsewhere(sessions_dir)
    if problem and store is None:
        return (f"<div class='panels adds' id=add><div><h2>Record your terminal</h2><p>Not available here: {escape(problem)}.</p>"
                "</div></div>")
    form = form or {}
    listed = recordings(folders)
    options = "".join(
        f'<option value="{escape(key, quote=True)}"{" selected" if key == form.get("recording") else ""}>'
        f'{escape(p.name)}{" (sample, synthetic)" if is_sample(p) else ""}</option>' for key, p in listed)
    only_samples = all(is_sample(p) for _, p in listed)
    samples = (f'<label>{"Or a bundled sample" if only_samples else "Or one from the list"}'
               f'<div><select name=recording><option value="">No recording chosen</option>'
               f"{options}</select></div></label>" if listed else "")
    if problem:  # this folder is inside the repository: Record stays off, Add stores into the session store
        record = ("<div><h2>Record your terminal</h2><p>Not available here: this dashboard is showing a session "
                  "folder inside the code repository. Start it without <code>--sessions</code> to record.</p></div>")
        where = (f"<p>It is stored in the session store, <code>{escape(short_path(store))}</code>, not in this "
                 "folder, which is inside the code repository.</p>")
    else:
        record = _record_panel(csrf, captures, model, form if form.get("_from") == "record" else {}, opened, attach)
        where = ""
    return ("<div class='panels adds' id=add>"
            + record
            + '<form class=stackgap method=post action="/sessions/import" enctype="multipart/form-data">'
            f'<input type=hidden name=csrf value="{escape(csrf, quote=True)}">'
            "<div><h2>Add a recording</h2>"
            f"<p>A <code>.cast</code> file, up to {MAX_RECORDING // (1024 * 1024)}&nbsp;MB.</p>{where}</div>"
            '<input type=file name=cast accept=".cast" aria-label="A recording to upload, or drop one here">'
            # the button comes last: after the file, the list and where it came from, whichever were used
            + samples + _provenance_fields(form if form.get("_from") != "record" else {}, model)
            + '<p><button class=secondary>Add recording</button></p></form></div>')


def _clock(stamp: float | None, seconds: bool = False) -> str:
    return dt.datetime.fromtimestamp(stamp).strftime("%H:%M:%S" if seconds else "%H:%M") if stamp else ""


def _note(all_rows: list[Row], tagged: str | None) -> str:
    by_name = {r.name: r for r in all_rows if not r.broken}
    if tagged in by_name:
        r = by_name[tagged]
        kept = f" The earlier tags by {escape(', '.join(r.earlier))} are still in the file." if r.earlier else ""
        return (f'<div class=note>Tagged <a href="/session/{quote(r.name)}">{escape(r.sid)}</a> with '
                f"{escape(', '.join(r.taggers))}: {_plural(r.annotations, 'step')}, {_plural(r.mistakes, 'mistake')} found."
                f"{kept} Next: review the tags.</div>")
    return ""


def render_sessions(sessions_dir: Path, folders: list[Path] | tuple = (), found: list[dict] | tuple = (), *,
                    csrf: str = "", captures=(), tagged: str | None = None, problem: str | None = None,
                    form: dict | None = None, new_session: bool = True, opened: bool = True,
                    attach: bool = False, adding: dict | None = None, deleted: str | None = None,
                    stored: str | None = None) -> str:
    """The Sessions page: the two ways a session comes in, then every session with how far it has come
    and the next thing to do with it. ``captures`` are the captures running now (``live.discover``).
    ``adding`` is a recording being added in the background (``Imports.running``), with a link to its page.
    ``new_session`` False leaves out the Add a recording form: the list alone, as ``pages.render_home`` gives it."""
    all_rows = rows(sessions_dir)
    model = local_model(list(found))
    good = [r for r in all_rows if not r.broken]
    if good:
        sub = ""
    elif new_session:
        sub = "No sessions yet. Record your terminal, or add a recording, to make the first one."
    else:
        sub = "No sessions yet."
    busy = ""
    if adding:
        busy = (f'<div class="note live">Adding {escape(adding["label"])}: '
                f'{escape(STAGE_LABEL.get(adding["stage"], adding["stage"]).lower())}. '
                f'<a href="/sessions/import/{quote(adding["id"])}">See how far it has got</a></div>')
    # only for a session that really is gone: a link can't make the page claim one it still lists was deleted
    gone = (f"<div class=note>Deleted {escape(deleted[:200])}.</div>"
            if deleted and not problem and deleted not in {r.sid for r in good} else "")
    # a recording added into the session store while this dashboard shows a repository folder: only for a file
    # that really is there, so a link can't make the page claim one was stored
    store = stored_elsewhere(sessions_dir) if stored and not problem else None
    kept = (f"<div class=note>Stored {escape(stored)} in the session store, <code>{escape(short_path(store))}</code>. "
            "This dashboard shows a folder inside the code repository: start it without <code>--sessions</code> "
            "to open the session.</div>"
            if store is not None and Path(stored).name == stored and (store / stored).is_file() else "")
    body = ((f"<div class=err>{escape(problem)}</div>" if problem else _note(all_rows, tagged)) + gone + kept + busy
            + "<h1>Sessions</h1>" + (f"<p class=sub>{sub}</p>" if sub else "")
            + (_add_part(sessions_dir, list(folders), csrf, form, model, captures, opened, attach) if new_session else "")
            + _sessions_part(sessions_dir, all_rows, csrf, model))
    # while it records, the page reloads so the count stays current (a meta refresh: the CSP allows no script);
    # not while the lines to paste are shown, so they can be copied
    watching = new_session and captures and opened and not attach
    # to / itself: the page is reached at /#add, and only when the address has no noterm or attach does it reload
    return page("Sessions", "home", body, refresh=CAPTURE_RELOAD_S if watching else None, refresh_to="/")


CAPTURE_RELOAD_S = 5  # Sessions reloads this often while a recording runs


# -- the System page -------------------------------------------------------------------------------

CHIP = {"passed": "ok", "failed": "bad", "skipped": "warn", "running": "tool", "waiting": "muted", "not run": "muted"}


def _checks_part(snap: dict, csrf: str) -> str:
    head = "<h2 class=part id=checks>Checks</h2>"
    steps = snap.get("steps") or []
    button = ('<form class=inline method=post action="/system/checks">'
              f'<input type=hidden name=csrf value="{escape(csrf, quote=True)}">'
              "<button>"
              f'{"Run them again" if snap["state"] == "finished" else "Run the checks"}</button></form>')
    if not steps and snap["state"] == "never":
        return head + "<p class=lead>The demo checks (<code>evals/demo</code>) are not part of this install.</p>"
    count = {s: sum(x["status"] == s for x in steps) for s in ("passed", "skipped", "failed")}
    if snap["state"] == "never":
        lead = ""
    elif snap["state"] == "running":
        lead = (f"Running since {_clock(snap.get('started'))}: {count['passed']} passed so far, "
                f"{sum(x['status'] in ('running', 'not run') for x in steps)} to go.")
    else:
        took = int((snap.get("finished") or 0) - (snap.get("started") or 0))
        lead = (f"Last run finished at {_clock(snap.get('finished'))} and took {took} s: <b>{count['passed']} passed</b>, "
                f"{count['skipped']} skipped, {count['failed']} failed.")
    out = head + (f"<p class=lead>{lead}</p>" if lead else "") + ("" if snap["state"] == "running" else f"<p class=lead>{button}</p>")
    if snap.get("problem"):
        out += f"<div class=err>{escape(snap['problem'])}</div>"
    trs = []
    for s in steps:
        status = "waiting" if snap["state"] == "never" else s["status"]
        detail = f'<div class=sub>{escape(s["detail"])}</div>' if s.get("detail") else ""
        seconds = f'<div class=sub>{s["seconds"]} s</div>' if isinstance(s.get("seconds"), (int, float)) else ""
        commands = ("<details><summary>" + _plural(len(s["commands"]), "command") + "</summary><pre>"
                    + escape("\n".join(s["commands"])) + "</pre></details>") if s.get("commands") else ""
        chip = f'<span class="chip {CHIP.get(status, "muted")}">{escape(status)}</span>'
        if snap["state"] == "never":
            chip = "<span class=muted>not run</span>"  # plain words: thirteen identical chips would shout
        trs.append(f"<tr><td>{escape(s['step'])}</td><td>{escape(s['title'])}"
                   f"{detail}{commands}</td><td class=nw>{chip}{seconds}</td></tr>")
    return out + ("<div class=wrap><table class=checks><tr><th>Step</th><th>What it shows</th><th>Result</th></tr>"
                  + "".join(trs) + "</table></div>")


def _services_part(found: list[dict]) -> str:
    trs = []
    for s in found:
        if s["state"] == "up":
            state = '<span class="chip ok">running</span>'
            note = escape(s.get("detail", ""))
        elif s["state"] == "remote":
            state = '<span class="chip muted">not checked</span>'
            note = "not an address on this machine, so this page does not contact it"
        else:
            state = '<span class="chip muted">not running</span>'
            note = f"Start it with <code>{escape(s['start'])}</code>"
        trs.append(f"<tr><td title='{escape(s['does'], quote=True)}'>{escape(s['name'])}</td>"
                   + _cell("Address", f"<code>{escape(s['url'])}</code><div class=sub>{escape(s['env'])}</div>")
                   + _cell("State", f"{state}<div class=sub>{note}</div>") + "</tr>")
    return ("<h2 class=part id=services>Services</h2><div class=wrap><table class=stack><tr class=head><th>Service</th><th>Address</th>"
            "<th>State</th></tr>" + "".join(trs) + "</table></div>")


def render_system(checks: dict, found: list[dict], *, csrf: str = "") -> str:
    """The System page: is this install working (the demo checks), and which optional services answer."""
    body = ("<h1>Settings</h1>" + settings_tabs("system") + _checks_part(checks, csrf) + _services_part(found))
    return page("System", "system", body, refresh=2 if checks.get("state") == "running" else None,
                refresh_to="/system")  # reached at /system#checks
