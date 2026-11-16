"""Artifact generator screen (KAN-113, with post-mortems for KAN-79): pick a reviewed session and an
output type, preview it, download it.

Generation uses the existing deterministic backends only: ``artifacts.generate`` (script, Dockerfile,
over ``understanding.procedures.canonical_procedure``) and ``artifacts.postmortem``. No model is
called and nothing generated is ever executed here; the Docker sandbox tests (KAN-76) are the only
place generated code runs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from html import escape
from pathlib import Path
from urllib.parse import quote

from contracts import read_session
from contracts import store as session_store

from .pages import page

KINDS = {
    "script": ("Bash script", "text/x-shellscript; charset=utf-8", ".sh"),
    "dockerfile": ("Dockerfile", "text/plain; charset=utf-8", ".Dockerfile"),
    "postmortem": ("Post-mortem", "text/markdown; charset=utf-8", "-postmortem.md"),
}

GEN_CSS = """
form.pick{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:0 0 16px}
form.pick select{font:inherit;padding:6px 8px;border-radius:6px;border:1px solid var(--line);background:var(--card);color:var(--fg);min-width:0;max-width:100%}
pre.preview{background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:12px;max-height:600px;overflow:auto;white-space:pre}
pre.preview.prose{white-space:pre-wrap;overflow-wrap:anywhere}
a.button{display:inline-block;padding:8px 16px;border-radius:6px;background:var(--accent);color:var(--bg);text-decoration:none}
.err{padding:10px 14px;border-radius:6px;border:1px solid var(--bad);color:var(--bad);margin-bottom:16px}
"""


class NotGenerated(Exception):
    """Why this session can't produce this artifact, in words for the screen."""


@dataclass
class Artifact:
    text: str
    media_type: str
    filename: str
    kind: str


def is_reviewed(events: list[dict]) -> bool:
    """A person has looked at the tags: at least one correction (an accept is a `reviewed` correction)."""
    return any(e.get("type") == "correction" for e in events)


def session_files(sessions_dir: Path) -> list[Path]:
    """Every session file the Review and Generate screens offer: the session store's finished files
    (``contracts.store.finished_files``, KAN-124), so per-capture sub-folders are listed too, live streams
    and spools are not, and the list matches the Sessions home and Ask.

    A file whose real location is outside the folder (a symlinked file, or any file under a symlinked
    sub-folder, pointing elsewhere) is left out: the screens would read it, corrections would be
    appended to it, and it has no name inside the folder."""
    root = Path(sessions_dir).resolve()
    return [p for p in session_store.finished_files(sessions_dir) if is_inside(root, p)]


def is_inside(root: Path, path: Path) -> bool:
    """Whether ``path``'s real location (symlinks followed) is inside the already-resolved ``root``."""
    try:
        return Path(path).resolve().is_relative_to(root)
    except (OSError, RuntimeError):  # a symlink loop
        return False


def session_name(sessions_dir: Path, path: Path) -> str:
    """The name a URL uses for a session: its path inside the folder, ``/``-separated. Never raises:
    a path that isn't inside the folder (``session_files`` never returns one) falls back to its path
    relative to the folder as given, then to its file name."""
    try:
        return Path(path).resolve().relative_to(Path(sessions_dir).resolve()).as_posix()
    except (ValueError, OSError, RuntimeError):
        pass
    try:
        return Path(path).relative_to(Path(sessions_dir)).as_posix()
    except ValueError:
        return Path(path).name


def _safe_name(stem: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", stem)[:80].strip("._") or "session"


def generate(path: Path, kind: str, name: str | None = None) -> Artifact:
    """``name`` is the session's name in its folder (see ``session_name``); it sets the download filename."""
    if kind not in KINDS:
        raise NotGenerated(f"unknown output type {kind!r}")
    try:
        h, evs = read_session(path)
    except (OSError, ValueError) as e:
        raise NotGenerated(f"the session file can't be read ({type(e).__name__})") from None
    if "version" not in (h.get("redaction") or {}):
        raise NotGenerated("this session was not scrubbed, so nothing is generated from it")
    if not is_reviewed(evs):
        raise NotGenerated("nobody has reviewed this session's tags yet: open it in Session review, check the "
                           "tags and correct them or press “Tags are right” first")
    stem = _safe_name((name or path.name).removesuffix(".events.jsonl").replace("/", "-"))
    _, media, suffix = KINDS[kind]
    title = f"Procedure from {h.get('id', stem)}"
    if kind == "postmortem":
        from artifacts.postmortem import postmortems, render_markdown

        reports = postmortems(h, evs)
        if not reports:
            raise NotGenerated("no incidents in this session (no failed step followed by a fix or a stop), "
                               "so there is no post-mortem to write")
        text = "\n\n---\n\n".join(render_markdown(r) for r in reports)
    else:
        from artifacts.generate import to_dockerfile, to_script
        from understanding.procedures import canonical_procedure, make_run

        proc = canonical_procedure([make_run(h, evs)])
        if not proc:
            raise NotGenerated("no successful steps to automate in this session")
        text = to_script(proc, title) if kind == "script" else to_dockerfile(proc, title=title)
    return Artifact(text if text.endswith("\n") else text + "\n", media, stem + suffix, kind)


def _session_options(sessions_dir: Path, selected: str | None) -> tuple[str, dict[str, bool]]:
    opts, reviewed = [], {}
    for p in session_files(sessions_dir):
        name = session_name(sessions_dir, p)
        try:
            _, evs = read_session(p)
            reviewed[name] = is_reviewed(evs)
        except (OSError, ValueError):
            continue
        label = name.removesuffix(".events.jsonl") + ("" if reviewed[name] else " (not reviewed)")
        opts.append(f'<option value="{escape(name, quote=True)}"{" selected" if name == selected else ""}>'
                    f"{escape(label)}</option>")
    return "".join(opts), reviewed


def render_generator(sessions_dir: Path, session: str | None, kind: str | None) -> str:
    options, reviewed = _session_options(sessions_dir, session)
    if not reviewed:
        body = ("<h1>Generate</h1><p class=sub>No readable sessions in "
                f"<code>{escape(str(sessions_dir))}</code>.</p>")
        return page("Generate", "generate", f"<style>{GEN_CSS}</style>{body}")
    kind = kind if kind in KINDS else "script"
    kinds = "".join(f'<option value="{k}"{" selected" if k == kind else ""}>{escape(v[0])}</option>' for k, v in KINDS.items())
    body = (f"<style>{GEN_CSS}</style><h1>Generate</h1><p class=sub>Turn a reviewed session into an automation script, "
            "a Dockerfile or an incident post-mortem. Generated from the recorded, scrubbed steps only; nothing runs here.</p>"
            f'<form class=pick method=get action="/generate"><select name=session aria-label=Session>{options}</select>'
            f'<select name=kind aria-label="Output type">{kinds}</select><button>Preview</button></form>')
    if session is None:
        return page("Generate", "generate", body + "<p class=muted>Pick a session and an output type.</p>")
    if session not in reviewed:
        return page("Generate", "generate", body + "<div class=err>That session is not in this folder.</div>")
    review = f"/session/{quote(session)}"
    try:
        art = generate(Path(sessions_dir) / session, kind, session)
    except NotGenerated as e:
        body += (f"<div class=err>Can't generate: {escape(str(e))}.</div>"
                 f'<p><a href="{escape(review, quote=True)}">Open it in Session review</a></p>')
        return page("Generate", "generate", body)
    dl = f"/generate/download?session={quote(session)}&kind={quote(kind)}"
    body += (f"<section><h2>{escape(KINDS[kind][0])} · <code>{escape(art.filename)}</code></h2>"
             "<p class=muted>Review it before you run it. Scrubbed values such as <code>&lt;HOST_1&gt;</code> became "
             "required variables; every line cites the recorded step it came from.</p>"
             f'<p><a class=button href="{escape(dl, quote=True)}">Download</a> '
             f'<a href="{escape(review, quote=True)}" style="margin-left:12px">Back to review</a></p>'
             f"<pre class='preview{' prose' if kind == 'postmortem' else ''}'>{escape(art.text)}</pre></section>")
    return page("Generate", "generate", body)
