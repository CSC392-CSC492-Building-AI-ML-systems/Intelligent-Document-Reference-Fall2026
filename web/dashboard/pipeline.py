"""Pipeline screen (KAN-23): every session by the stage it has reached, and the next step as a button.

    Recorded -> Scrubbed -> Tagged -> Reviewed -> Documents

What used to be typed as commands is done from this page:

* **Add a recording**: pick a ``.cast`` from a recordings folder, or upload one. It is scrubbed in
  memory (``capture.live.importer.import_cast``, the code behind ``python -m capture.live import``),
  tagged by the rule tagger, checked against the schema and written to the session folder. The raw
  recording is never written anywhere by this page.
* **Tag steps**: a session with no tags gets them from the rule tagger (``understanding.modelio.rules``,
  the stand-in that needs no model). Annotations are appended; nothing already in the file changes.
* **Checks**: runs ``python -m evals.demo`` (KAN-132) in its own process and shows each step as it
  finishes, with the commands it ran.
* **Services**: whether the model router, the request classifier, the local model server and the
  hints service answer on this machine. Loopback addresses only; nothing is sent to them but a
  connection attempt (the router is asked for its policy, as the Privacy page does).

No JavaScript (the dashboard's CSP forbids it): every action is a form post, and the page reloads
itself every two seconds only while the checks are running.
"""

from __future__ import annotations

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
from contracts.events import apply_corrections

from . import router_policy
from .generator import is_inside, session_files, session_name
from .pages import _date, page

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
SAMPLE_RECORDINGS = REPO / "data" / "samples" / "golden"
# The bundled sample recordings are synthetic, so their provenance is fixed and never typed.
SAMPLE_PROVENANCE = {"source": "samples", "consent": "synthetic", "license": "CC0-1.0"}
MAX_RECORDING = 32 * 1024 * 1024  # bytes: an uploaded or picked .cast larger than this is refused
MAX_LISTED = 200
RULE_TAGGER = "rules-v1"
TAGGERS = ("rules", "model1")
CHECKS_TIMEOUT_S = 900
PROBE_TIMEOUT_S = 0.4
PROBE_CACHE_S = 5.0

PIPE_CSS = """
table.stages td{min-width:136px}table.stages td:first-child{min-width:150px}
main .sub{color:var(--muted);font-size:13px;overflow-wrap:anywhere}
table.checks td:first-child{color:var(--muted);width:1%}table.checks td:last-child{width:1%}
.done::before{content:"\\2713\\00a0";color:var(--ok)}
.later{color:var(--muted)}
form.inline{display:inline;margin:0}
button.small{padding:4px 12px}
button.secondary{background:transparent;color:var(--accent);border:1px solid var(--accent)}
form.add{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:8px 12px;align-items:center;max-width:640px}
@media (max-width:560px){form.add{grid-template-columns:minmax(0,1fr)}}
form.add label{margin:0}
form.add input[type=text],form.add select,form.add input[type=file]{font:inherit;padding:6px 8px;border-radius:6px;border:1px solid var(--line);background:var(--bg);color:var(--fg);min-width:0;max-width:100%;width:100%}
form.add .row{grid-column:1/-1}
.err{padding:10px 14px;border-radius:6px;border:1px solid var(--bad);color:var(--bad);margin-bottom:16px}
h2.part{font-size:17px;margin:32px 0 4px}
p.lead{color:var(--muted);margin:0 0 12px;max-width:75ch}p.lead code{overflow-wrap:anywhere}
details{margin-top:4px}details summary{cursor:pointer;color:var(--muted);font-size:13px}
details pre{color:var(--muted)}
"""


class PipelineError(ValueError):
    """Why an import or a tagging run did not happen, in words for the screen."""


# -- what each session has been through ------------------------------------------------------------


@dataclass
class Row:
    name: str  # the session's path inside the folder, as a URL uses it
    sid: str = ""
    started: str | None = None
    commands: int = 0
    edits: int = 0
    scrubbed: str | None = None  # the redaction version, None when the session was never scrubbed
    replaced: int = 0
    annotations: int = 0
    mistakes: int = 0
    taggers: list[str] = field(default_factory=list)
    corrections: int = 0
    incidents: int = 0
    broken: str | None = None

    @property
    def tagged(self) -> bool:
        return self.annotations > 0

    @property
    def reviewed(self) -> bool:
        return self.corrections > 0


def session_row(path: Path, name: str) -> Row:
    try:
        h, evs = read_session(path)
    except (OSError, ValueError) as e:
        return Row(name, broken=type(e).__name__)
    redaction = h.get("redaction") if isinstance(h.get("redaction"), dict) else {}
    counts = redaction.get("replaced") if isinstance(redaction.get("replaced"), dict) else {}
    try:
        current = [a for a in apply_corrections(evs) if a.get("type") == "annotation"]
    except Exception:  # a damaged correction must not take the page down
        current = [e for e in evs if e.get("type") == "annotation"]
    from artifacts.postmortem import postmortems

    try:
        incidents = len(postmortems(h, evs))
    except Exception:
        incidents = 0
    version = redaction.get("version")
    return Row(
        name, sid=str(h.get("id", path.stem)), started=h.get("started"),
        commands=sum(e.get("type") == "command" for e in evs), edits=sum(e.get("type") == "file_edit" for e in evs),
        scrubbed=version if isinstance(version, str) and version else None,
        replaced=sum(v for v in counts.values() if isinstance(v, int) and not isinstance(v, bool)),
        annotations=len(current), mistakes=sum(a.get("mistake") not in (None, "none") for a in current),
        taggers=sorted({a["model"] for a in current if isinstance(a.get("model"), str)}),
        corrections=sum(e.get("type") == "correction" for e in evs), incidents=incidents)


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


def tag(header: dict, events: list[dict], tagger: str = "rules") -> list[dict]:
    """Annotations from the rule tagger or from Model 1, the calls ``capture.live start --annotate`` makes.

    ``model1`` is the local model behind the router (``understanding.modelio.router.model1``: local only,
    temperature 0, the reply held to the annotation schema). Nothing is kept unless it tagged at least one step."""
    from understanding.modelio import Guarded
    from understanding.streaming import annotate_session

    if tagger != "model1":
        from understanding.modelio.rules import RuleAnnotator

        annotations, _ = annotate_session(Guarded(RuleAnnotator()), header, events, model_name=RULE_TAGGER)
        return annotations
    from understanding.modelio.router import MODEL1_NAME, model1

    try:
        annotations, _ = annotate_session(Guarded(model1()), header, events, model_name=MODEL1_NAME)
    except Exception as e:  # the router is down, its client is not installed, or the model timed out
        raise PipelineError(f"the local model could not be reached ({type(e).__name__}); check under Services that "
                            "the model router and its model are running, or use the rule tagger") from None
    if not annotations:
        raise PipelineError("the local model tagged no step; check under Services that the model router and its "
                            "model are running, or use the rule tagger")
    return annotations


@dataclass
class Imported:
    name: str
    existed: bool = False


def import_recording(text: str, sessions_dir: Path, *, source: str, consent: str, license: str,
                     extra_terms: list[str] | tuple[str, ...] = (), tag_it: bool = True,
                     tagger: str = "rules") -> Imported:
    """Scrub a raw ``.cast`` in memory and write the session to the folder. Only the scrubbed session
    is written. The same recording imported twice is not written again (its id is a hash of the file)."""
    problem = unwritable(sessions_dir)
    if problem:
        raise PipelineError(problem)
    source, consent, license = (_provenance(source, "Source"), _provenance(consent, "Consent"),
                                _provenance(license, "License"))
    from capture.live.importer import import_cast

    try:
        header, events, _cast, _scrubber = import_cast(text, source=source, consent=consent, license=license,
                                                       extra_terms=list(extra_terms))
    except Exception as e:  # never echo the file's contents: they are not scrubbed yet
        raise PipelineError(f"this file can't be read as a terminal recording ({type(e).__name__})") from None
    if not any(e.get("type") == "command" for e in events):
        raise PipelineError("no commands were found in this recording, so there is nothing to store")
    out = session_store.session_path(sessions_dir, header["id"])
    if out.exists():
        return Imported(out.name, existed=True)
    annotations = tag(header, events, tagger) if tag_it else []
    errors = validate_session(header, events + annotations)
    if errors:
        raise PipelineError(f"the scrubbed session does not match the event schema ({len(errors)} problem(s)), "
                            "so it was not stored")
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


def import_from_form(form: dict[str, list[str]], files: dict[str, bytes], sessions_dir: Path, folders: list[Path],
                     extra_terms: list[str] | tuple[str, ...] = ()) -> Imported:
    """The Add a recording form: a recording picked from the list, or an uploaded file, never both."""
    one = lambda k: (form.get(k) or [""])[0]  # noqa: E731
    key, upload = one("recording"), files.get("cast") or b""
    provenance = {"source": one("source"), "consent": one("consent"), "license": one("license")}
    if key and upload:
        raise PipelineError("choose a recording from the list or upload one, not both")
    if key:
        picked = dict(recordings(folders)).get(key)
        if picked is None:
            raise PipelineError("that recording is not in the list any more; reload the page")
        try:
            if picked.stat().st_size > MAX_RECORDING:
                raise PipelineError(f"that recording is larger than {MAX_RECORDING // (1024 * 1024)} MB")
            text = picked.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            raise PipelineError(f"that recording can't be read ({type(e).__name__})") from None
        if is_sample(picked):
            provenance = dict(SAMPLE_PROVENANCE)
    elif upload:
        text = upload.decode("utf-8", "replace")
    else:
        raise PipelineError("choose a recording from the list, or upload a .cast file")
    tagger = one("tagger") if one("tagger") in TAGGERS else "rules"
    return import_recording(text, sessions_dir, extra_terms=extra_terms, tagger=tagger, **provenance)


def tag_session(path: Path, tagger: str = "rules") -> int:
    """Append annotations to a session that has none, from the rule tagger or the local model.
    Returns how many were written."""
    try:
        header, events = read_session(path)
    except (OSError, ValueError) as e:
        raise PipelineError(f"the session file can't be read ({type(e).__name__})") from None
    if "version" not in (header.get("redaction") or {}):
        raise PipelineError("this session was not scrubbed, so it is not tagged")
    if any(e.get("type") == "annotation" for e in events):
        raise PipelineError("this session already has tags; correct them in Session review")
    annotations = tag(header, events, tagger)
    if not annotations:
        raise PipelineError("the tagger found no steps to tag in this session")
    # ids come from every object in the file, not only the events a reader keeps
    used = {o.get("id") for o in every_object(path) if isinstance(o, dict)}
    if any(a["id"] in used for a in annotations):
        raise PipelineError("this session already uses the tagger's ids, so nothing was added")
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


# -- the page --------------------------------------------------------------------------------------


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def local_model(found: list[dict]) -> str:
    """The name of the local model behind the router, or "" when the router is not answering."""
    return next((s.get("model", "") for s in found if s.get("env") == "ROUTER_URL" and s.get("state") == "up"), "")


def _stage_cells(r: Row, csrf: str, model: str = "") -> str:
    link = f"/session/{quote(r.name)}"
    recorded = f'<span class=done>{_plural(r.commands, "command")}</span>' + (
        f'<div class=sub>{_plural(r.edits, "file edit")}</div>' if r.edits else "")
    if r.scrubbed is None:
        blocked = "<td class=later>needs scrubbing first</td>"
        return (f"<td>{recorded}</td><td><span class=bad>not scrubbed</span>"
                "<div class=sub>nothing else runs on it</div></td>" + blocked * 3)
    scrubbed = (f'<span class=done>{_plural(r.replaced, "value")} replaced</span>' if r.replaced
                else "<span class=done>nothing to replace</span>") + f"<div class=sub>{escape(r.scrubbed)}</div>"
    if r.tagged:
        by = f'<div class=sub>by {escape(", ".join(r.taggers))}</div>' if r.taggers else ""
        tagged = f'<span class=done>{_plural(r.annotations, "step")}, {_plural(r.mistakes, "mistake")}</span>{by}'
        reviewed = (f'<span class=done><a href="{escape(link, quote=True)}">{_plural(r.corrections, "correction")}</a></span>'
                    if r.reviewed else f'<a href="{escape(link, quote=True)}">Review the tags</a>')
    else:
        hidden = (f'<input type=hidden name=csrf value="{escape(csrf, quote=True)}">'
                  f'<input type=hidden name=session value="{escape(r.name, quote=True)}">')
        tagged = ('<form class=inline method=post action="/pipeline/tag">' + hidden
                  + "<button class=small>Tag with rules</button></form>")
        if model:
            tagged += (' <form class=inline method=post action="/pipeline/tag">' + hidden
                       + "<input type=hidden name=tagger value=model1>"
                       '<button class="small secondary">Tag with the local model</button></form>')
        reviewed = "<span class=later>after tagging</span>"
    if r.reviewed:
        kinds = (["postmortem"] if r.incidents else []) + ["script", "dockerfile"]
        label = {"postmortem": "Post-mortem", "script": "Script", "dockerfile": "Dockerfile"}
        documents = " · ".join(f'<a href="/generate?session={quote(r.name)}&amp;kind={k}">{label[k]}</a>' for k in kinds)
    else:
        documents = "<span class=later>after review</span>"
    return f"<td>{recorded}</td><td>{scrubbed}</td><td>{tagged}</td><td>{reviewed}</td><td>{documents}</td>"


def _sessions_part(sessions_dir: Path, all_rows: list[Row], csrf: str, model: str = "") -> str:
    if not all_rows:
        return (f"<p class=muted>No sessions in <code>{escape(str(sessions_dir))}</code> yet. "
                "Add a recording below, or record one with <code>python -m capture.live start</code>.</p>")
    trs = []
    for r in all_rows:
        if r.broken:
            trs.append(f'<tr><td>{escape(r.name)}</td><td colspan=5><span class=bad>unreadable: {escape(r.broken)}</span></td></tr>')
            continue
        trs.append(f'<tr id="{escape(_row_id(r.name), quote=True)}"><td><a href="/session/{quote(r.name)}">{escape(r.sid)}</a>'
                   f"<div class=sub>{_date(r.started)}</div></td>{_stage_cells(r, csrf, model)}</tr>")
    return ("<div class=wrap><table class=stages><tr><th>Session</th><th>Recorded</th><th>Scrubbed</th><th>Tagged</th>"
            "<th>Reviewed</th><th>Documents</th></tr>" + "".join(trs) + "</table></div>")


def _row_id(name: str) -> str:
    return "s-" + "".join(c if c.isalnum() else "-" for c in name)


def _add_part(sessions_dir: Path, folders: list[Path], csrf: str, form: dict | None = None, model: str = "") -> str:
    problem = unwritable(sessions_dir)
    head = "<h2 class=part id=add>Add a recording</h2>"
    if problem:
        return head + f"<p class=lead>Not available here: {escape(problem)}.</p>"
    form = form or {}
    options = "".join(
        f'<option value="{escape(key, quote=True)}"{" selected" if key == form.get("recording") else ""}>'
        f'{escape(p.name)}{" (sample, synthetic)" if is_sample(p) else ""}</option>' for key, p in recordings(folders))
    value = lambda k, default: escape(form.get(k, default), quote=True)  # noqa: E731
    return (head + "<p class=lead>A terminal recording (<code>.cast</code>) is scrubbed in memory, tagged and stored as a "
            f"session in <code>{escape(str(sessions_dir))}</code>. Only the scrubbed session is written. Names listed on the "
            "Privacy page are scrubbed too.</p>"
            '<form class=add method=post action="/pipeline/import" enctype="multipart/form-data">'
            f'<input type=hidden name=csrf value="{escape(csrf, quote=True)}">'
            '<label for=recording>Recording</label><select id=recording name=recording><option value="">Choose one</option>'
            f"{options}</select>"
            '<label for=cast>or upload one</label><input type=file id=cast name=cast accept=".cast">'
            f'<label for=source>Source</label><input type=text id=source name=source maxlength=80 value="{value("source", "laptop")}" autocomplete=off>'
            f'<label for=consent>Consent</label><input type=text id=consent name=consent maxlength=80 value="{value("consent", "recorded-by-owner")}" autocomplete=off>'
            f'<label for=license>License</label><input type=text id=license name=license maxlength=80 value="{value("license", "CC-BY-SA-4.0")}" autocomplete=off>'
            + (("<label for=tagger>Tagged by</label><select id=tagger name=tagger>"
                "<option value=rules>Rules, no model</option>"
                f'<option value=model1{" selected" if form.get("tagger") == "model1" else ""}>'
                f"Local model {escape(model)}, a few seconds per step</option></select>") if model else "")
            + "<p class='row muted' style='margin:0'>The bundled samples are synthetic and are always stored as "
            "<code>synthetic</code>, <code>CC0-1.0</code>.</p>"
            "<div class=row><button>Scrub, tag and store</button></div></form>")


CHIP = {"passed": "ok", "failed": "bad", "skipped": "warn", "running": "", "waiting": "muted", "not run": "muted"}


def _clock(stamp: float | None) -> str:
    return dt.datetime.fromtimestamp(stamp).strftime("%H:%M") if stamp else ""


def _checks_part(snap: dict, csrf: str) -> str:
    head = "<h2 class=part id=checks>Checks</h2>"
    steps = snap.get("steps") or []
    button = ('<form class=inline method=post action="/pipeline/checks">'
              f'<input type=hidden name=csrf value="{escape(csrf, quote=True)}">'
              f'<button class="small{" secondary" if snap["state"] == "finished" else ""}">'
              f'{"Run them again" if snap["state"] == "finished" else "Run the checks"}</button></form>')
    if not steps and snap["state"] == "never":
        return head + "<p class=lead>The demo checks (<code>evals/demo</code>) are not part of this install.</p>"
    count = {s: sum(x["status"] == s for x in steps) for s in ("passed", "skipped", "failed")}
    if snap["state"] == "never":
        lead = (f"Runs all {len(steps)} demo steps on synthetic recordings, in their own process, and shows what each one "
                f"did. It takes under a minute.")
    elif snap["state"] == "running":
        lead = (f"Running since {_clock(snap.get('started'))}: {count['passed']} passed so far, "
                f"{sum(x['status'] in ('running', 'not run') for x in steps)} to go. This page reloads by itself.")
    else:
        took = int((snap.get("finished") or 0) - (snap.get("started") or 0))
        lead = (f"Last run finished at {_clock(snap.get('finished'))} and took {took} s: <b>{count['passed']} passed</b>, "
                f"{count['skipped']} skipped, {count['failed']} failed.")
    out = head + f"<p class=lead>{lead}</p>" + ("" if snap["state"] == "running" else f"<p>{button}</p>")
    if snap.get("problem"):
        out += f"<div class=err>{escape(snap['problem'])}</div>"
    trs = []
    for s in steps:
        status = "waiting" if snap["state"] == "never" else s["status"]
        detail = escape(s.get("detail") or "")
        seconds = f'<div class=sub>{s["seconds"]} s</div>' if isinstance(s.get("seconds"), (int, float)) else ""
        commands = ("<details><summary>" + _plural(len(s["commands"]), "command") + "</summary><pre>"
                    + escape("\n".join(s["commands"])) + "</pre></details>") if s.get("commands") else ""
        cls = CHIP.get(status, "muted")
        chip = f'<span class="chip {cls}">{escape(status)}</span>' if status != "running" else "<span class=chip>running</span>"
        if snap["state"] == "never":
            chip = ""  # nothing has run: thirteen identical chips would say nothing
        trs.append(f"<tr><td>{escape(s['step'])}</td><td>{escape(s['title'])}"
                   f"<div class=sub>{detail}</div>{commands}</td><td>{chip}{seconds}</td></tr>")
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
        trs.append(f"<tr><td>{escape(s['name'])}<div class=sub>{escape(s['does'])}</div></td>"
                   f"<td><code>{escape(s['url'])}</code><div class=sub>{escape(s['env'])}</div></td>"
                   f"<td>{state}<div class=sub>{note}</div></td></tr>")
    return ("<h2 class=part id=services>Services</h2><p class=lead>The stages above need none of these: scrubbing, the rule "
            "tagger, document generation and keyword search run inside this process. These add model answers, model "
            "tagging and live hints.</p><div class=wrap><table><tr><th>Service</th><th>Address</th>"
            "<th>State</th></tr>" + "".join(trs) + "</table></div>")


def _note(all_rows: list[Row], imported: str | None, existed: bool, tagged: str | None) -> str:
    by_name = {r.name: r for r in all_rows if not r.broken}
    if imported in by_name:
        r = by_name[imported]
        link = f'<a href="/session/{quote(r.name)}">{escape(r.sid)}</a>'
        if existed:
            return (f"<div class=note>This recording was imported before, as {link}. Nothing was written: the file "
                    "there may hold tags and corrections added since.</div>")
        return (f"<div class=note>Stored as {link}: {_plural(r.commands, 'command')}, {_plural(r.replaced, 'value')} replaced "
                f"by the scrubber, {_plural(r.annotations, 'step')} tagged, {_plural(r.mistakes, 'mistake')} found. "
                "Next: review the tags.</div>")
    if tagged in by_name:
        r = by_name[tagged]
        return (f'<div class=note>Tagged <a href="/session/{quote(r.name)}">{escape(r.sid)}</a>: '
                f"{_plural(r.annotations, 'step')}, {_plural(r.mistakes, 'mistake')} found. Next: review the tags.</div>")
    return ""


def render_pipeline(sessions_dir: Path, folders: list[Path], checks: dict, found: list[dict], *, csrf: str = "",
                    imported: str | None = None, existed: bool = False, tagged: str | None = None,
                    problem: str | None = None, form: dict | None = None) -> str:
    all_rows = rows(sessions_dir)
    model = local_model(found)
    good = [r for r in all_rows if not r.broken]
    counts = (f"{_plural(len(good), 'session')}: {sum(r.scrubbed is not None for r in good)} scrubbed, "
              f"{sum(r.tagged for r in good)} tagged, {sum(r.reviewed for r in good)} reviewed."
              if good else "Nothing recorded yet.")
    body = (f"<style>{PIPE_CSS}</style>"
            + (f"<div class=err>{escape(problem)}</div>" if problem else _note(all_rows, imported, existed, tagged))
            + f"<h1>Pipeline</h1><p class=sub>Each session by the stage it has reached. {counts} "
            'A reviewed session can be turned into documents; every scrubbed session can be searched on <a href="/ask">Ask</a>.</p>'
            + _sessions_part(sessions_dir, all_rows, csrf, model) + _add_part(sessions_dir, folders, csrf, form, model)
            + _checks_part(checks, csrf) + _services_part(found))
    return page("Pipeline", "pipeline", body, refresh=2 if checks.get("state") == "running" else None)
