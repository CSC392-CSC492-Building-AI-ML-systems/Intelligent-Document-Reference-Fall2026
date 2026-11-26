"""The dashboard's shared page (one stylesheet, one navigation bar) and the HTML for Ask (KAN-114) and
Privacy settings (KAN-115). The Sessions page itself is in pipeline.py (KAN-111, KAN-23, KAN-154).

Pure functions: data in, HTML out (everything escaped), so they're easy to test.
"""

from __future__ import annotations

import datetime as dt
from html import escape
from pathlib import Path
from urllib.parse import quote

from contracts import read_session, validate_session
from contracts.events import apply_corrections, finite


# One stylesheet for every screen (KAN-154). A screen adds only what is its own (the review panes, the
# graphs). One accent colour; green, amber and red are kept for a state that really is one.
CSS = """
:root{--bg:#fafaf9;--fg:#1c1917;--muted:#736b65;--line:#e7e5e4;--card:#fff;--ok:#15803d;--warn:#b45309;--bad:#b91c1c;--accent:#1d4ed8;--ease:cubic-bezier(.23,1,.32,1)}
@media (prefers-color-scheme:dark){:root{--bg:#1c1917;--fg:#f5f5f4;--muted:#a8a29e;--line:#44403c;--card:#292524;--ok:#4ade80;--warn:#fbbf24;--bad:#f87171;--accent:#93c5fd}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif;-webkit-text-size-adjust:100%}
header{display:flex;flex-wrap:wrap;gap:0 24px;align-items:baseline;padding:14px 24px 0;border-bottom:1px solid var(--line)}
header .brand{font-size:16px;font-weight:650;color:var(--fg);text-decoration:none;padding-bottom:12px}
header nav{display:flex;flex-wrap:wrap;gap:0 22px}
header nav a{color:var(--muted);text-decoration:none;padding-bottom:10px;margin-bottom:-1px;border-bottom:2px solid transparent}
header nav a.on{color:var(--fg);font-weight:600;border-bottom-color:var(--fg)}
main{max-width:1100px;margin:0 auto;padding:28px 24px 64px}
@media (max-width:560px){header{padding:12px 16px 0}header .brand{flex-basis:100%;padding-bottom:6px}header nav{gap:0 13px;font-size:14px}main{padding:20px 16px 48px}}
h1{font-size:22px;line-height:1.25;margin:0 0 4px;overflow-wrap:anywhere}h1 code{font-size:.85em}
p.sub{color:var(--muted);margin:0 0 20px;max-width:75ch}p code{overflow-wrap:anywhere}
.headrow{display:flex;flex-wrap:wrap;gap:8px 16px;align-items:center;justify-content:space-between;margin:0 0 4px}.headrow h1{margin:0}
div.sub,span.sub{display:block;color:var(--muted);font-size:13px;overflow-wrap:anywhere}
h2.part{font-size:17px;margin:36px 0 4px}p.lead{color:var(--muted);margin:0 0 12px;max-width:75ch}p.lead code{overflow-wrap:anywhere}
.crumbs{font-size:14px;color:var(--muted);margin:0 0 10px;overflow-wrap:anywhere}.crumbs a{color:var(--muted)}
.tabs{display:flex;flex-wrap:wrap;gap:4px 20px;margin:0 0 20px;border-bottom:1px solid var(--line)}
.tabs a{text-decoration:none;color:var(--muted);padding-bottom:8px;margin-bottom:-1px;border-bottom:2px solid transparent}
.tabs a.on{color:var(--fg);font-weight:600;border-bottom-color:var(--fg)}
.tabs a span{font-variant-numeric:tabular-nums;margin-left:4px;font-weight:400;color:var(--muted)}
@media (hover:hover) and (pointer:fine){header nav a:hover,.tabs a:hover,.crumbs a:hover{color:var(--fg)}}
table{width:100%;border-collapse:collapse}
th,td{text-align:left;padding:10px 16px 10px 0;border-bottom:1px solid var(--line);vertical-align:top}
th{font-size:13px;color:var(--muted);font-weight:500;white-space:nowrap}th:last-child,td:last-child{padding-right:0}
td.num,th.num{font-variant-numeric:tabular-nums;text-align:right}
section table tr:last-child td{border-bottom:0}
tr:target td{background:color-mix(in srgb,var(--accent) 10%,transparent)}
.wrap{overflow-x:auto}
@media (max-width:720px){
table.stack,table.stack tbody,table.stack tr,table.stack td{display:block}
table.stack tr.head{display:none}
table.stack tr{padding:12px 0;border-bottom:1px solid var(--line)}
table.stack td{border:0;padding:3px 0}
table.stack td[data-label]{display:grid;grid-template-columns:88px minmax(0,1fr);gap:10px}
table.stack td[data-label]::before{content:attr(data-label);color:var(--muted);font-size:13px;padding-top:2px}
table.stack td:first-child{padding-bottom:6px}
}
.chip{display:inline-block;font-size:12px;padding:0 7px;border-radius:4px;border:1px solid color-mix(in srgb,currentColor 40%,transparent);margin:0 4px 2px 0;white-space:nowrap}
.ok{color:var(--ok)}.warn{color:var(--warn)}.bad{color:var(--bad)}.muted,.later{color:var(--muted)}a{color:var(--accent)}
.done::before{content:"\\2713\\00a0";color:var(--ok)}
code{font-size:13px}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px;margin:4px 0 0}
section{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:16px 20px;margin-bottom:16px}
section h2{font-size:16px;margin:0 0 8px}label{display:block;margin:6px 0}
input[type=text],input:not([type]),select,textarea,input[type=file]{font:inherit;padding:7px 10px;border-radius:6px;border:1px solid var(--line);background:var(--card);color:var(--fg);min-width:0;max-width:100%}
section input[type=text],section input:not([type]),section select,section textarea{background:var(--bg)}
textarea{width:100%;min-height:90px;font:13px ui-monospace,monospace}
button,a.button{display:inline-block;font:inherit;font-weight:500;padding:8px 16px;border-radius:6px;border:1px solid var(--accent);background:var(--accent);color:var(--bg);cursor:pointer;text-decoration:none;white-space:nowrap;transition:transform .12s var(--ease),background-color .15s ease}
button:active,a.button:active{transform:scale(.97)}
button.secondary{background:transparent;color:var(--accent)}
button.small,a.button.small{padding:4px 12px;font-size:14px}
button.quiet{background:none;border:0;padding:0;font-weight:400;color:var(--accent);text-decoration:underline}button.quiet:active{transform:none}
form.inline{display:inline;margin:0}
@media (hover:hover) and (pointer:fine){button:hover,a.button:hover{filter:brightness(1.1)}button.secondary:hover{filter:none;background:color-mix(in srgb,var(--accent) 10%,transparent)}}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.note,.err{padding:10px 14px;border-radius:6px;border:1px solid;margin:0 0 16px;max-width:75ch;overflow-wrap:anywhere;transition:opacity .2s var(--ease),transform .2s var(--ease)}
@starting-style{.note,.err{opacity:0;transform:translateY(-4px)}}
.note{border-color:color-mix(in srgb,var(--ok) 50%,transparent);background:color-mix(in srgb,var(--ok) 8%,transparent)}
.err{border-color:color-mix(in srgb,var(--bad) 50%,transparent);background:color-mix(in srgb,var(--bad) 8%,transparent)}
@media (prefers-reduced-motion:reduce){button,a.button,.note,.err{transition:none}button:active,a.button:active{transform:none}}
details summary{cursor:pointer;color:var(--muted);font-size:13px}details pre{color:var(--muted)}
form.ask{display:flex;gap:8px;margin:0 0 24px}
form.ask input{flex:1;min-width:0}
.answer{font-size:16px;margin:0 0 24px;max-width:72ch}.answer p{margin:0 0 8px}
ol.sources{list-style:none;margin:0;padding:0}
ol.sources li{display:grid;grid-template-columns:28px minmax(0,1fr);padding:14px 0;border-top:1px solid var(--line)}
ol.sources li:target{background:color-mix(in srgb,var(--accent) 10%,transparent)}
ol.sources .n{color:var(--muted);font-variant-numeric:tabular-nums}
ol.sources .where{color:var(--muted);font-size:13px;margin-top:2px;overflow-wrap:anywhere}
ol.sources .exit{font-size:13px;margin-left:8px;white-space:nowrap}
ol.sources pre,ol.sources .excerpt{color:var(--muted);overflow-wrap:anywhere}
ol.sources .excerpt{margin:4px 0 0;max-width:80ch}
"""

# What a result is, in the reader's words. One muted label, not a colour per kind.
KIND = {"terminal_event": "Command", "file_edit": "File edit", "document": "Document"}

BRAND = "AutoDocs"
# (key, address, label). Sessions is the home: every session by stage, and the ways to add one.
NAV = (("home", "/", "Sessions"), ("ask", "/ask", "Ask"), ("explore", "/explore", "Records"),
       ("generate", "/generate", "Generate"), ("privacy", "/privacy", "Privacy"), ("system", "/system", "System"))


def page(title: str, active: str, body: str, refresh: int | None = None) -> str:
    """One page of the dashboard. ``refresh`` reloads it after that many seconds (the System screen,
    while its checks run): the CSP forbids scripts, and a meta refresh needs none."""
    nav = "".join(
        f'<a href="{href}" class="{"on" if key == active else ""}"{" aria-current=page" if key == active else ""}>{label}</a>'
        for key, href, label in NAV)
    reload = f"<meta http-equiv=refresh content={int(refresh)}>" if refresh else ""
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"{reload}<title>{escape(title)} - {BRAND}</title><style>{CSS}</style></head><body>"
            f'<header><a class=brand href="/">{BRAND}</a><nav aria-label=Screens>{nav}</nav></header>'
            f"<main>{body}</main></body></html>")


def crumbs(*parts: tuple[str, str | None]) -> str:
    """Where this page sits: (label, address) pairs, the last one the page itself (no address)."""
    bits = [f'<a href="{escape(href, quote=True)}">{escape(label)}</a>' if href else f"<span>{escape(label)}</span>"
            for label, href in parts]
    return f'<nav class=crumbs aria-label="You are here">{" / ".join(bits)}</nav>'


def session_tabs(file: str, active: str) -> str:
    """The screens that belong to one session, so Review, Graphs and Generate are one step apart."""
    name = quote(file)
    tabs = (("review", f"/session/{name}", "Review"), ("graphs", f"/session/{name}/graphs", "Graphs"),
            ("generate", f"/generate?session={name}", "Generate"))
    return "<nav class=tabs aria-label=Session>" + "".join(
        f'<a href="{escape(href, quote=True)}" class="{"on" if key == active else ""}">{label}</a>'
        for key, href, label in tabs) + "</nav>"


def plural(n: int, word: str, many: str | None = None) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {many or word + 's'}"


# -- what one session file holds (KAN-111) ----------------------------------------


def current_annotations(events: list[dict]) -> list[dict]:
    """The tags in force: one per step, the latest written, with corrections applied. A session tagged
    twice (KAN-154) keeps both sets in its file; every reader takes the later one, as
    ``artifacts.postmortem.core.build_steps`` does."""
    try:
        events = apply_corrections(events)
    except Exception:  # a damaged correction must not take a page down
        pass
    latest: dict[str, dict] = {}
    for e in events:
        if e.get("type") == "annotation" and isinstance(e.get("target"), str):
            latest[e["target"]] = e
    return list(latest.values())


def session_summary(path: Path) -> dict:
    try:
        h, evs = read_session(path)
    except (OSError, ValueError) as e:
        return {"file": path.name, "broken": type(e).__name__}
    cmds = [e for e in evs if e.get("type") == "command"]
    # any field can be the wrong type in a damaged file: only real, finite numbers count
    end = max((v for e in cmds for v in (e.get("t_end"), e.get("t")) if finite(v)), default=0)
    from artifacts.postmortem import postmortems

    try:
        incidents = postmortems(h, evs)
    except Exception:  # a malformed session shouldn't take the whole page down
        incidents = []
    redaction = h.get("redaction") if isinstance(h.get("redaction"), dict) else {}
    counts = redaction.get("replaced") if isinstance(redaction.get("replaced"), dict) else {}
    provenance = h.get("provenance") if isinstance(h.get("provenance"), dict) else {}
    version = redaction.get("version")
    current = current_annotations(evs)
    return {
        "file": path.name, "id": h.get("id", path.stem), "started": h.get("started"), "origin": h.get("origin"),
        "commands": len(cmds), "edits": sum(e.get("type") == "file_edit" for e in evs),
        "annotations": len(current), "mistakes": sum(a.get("mistake") not in (None, "none") for a in current),
        "taggers": sorted({a["model"] for a in current if isinstance(a.get("model"), str)}),
        "all_taggers": sorted({e["model"] for e in evs if e.get("type") == "annotation" and isinstance(e.get("model"), str)}),
        "corrections": sum(e.get("type") == "correction" for e in evs),
        "duration": end, "redaction": version if isinstance(version, str) and version else None,
        "replaced": sum(v for v in counts.values() if isinstance(v, int) and not isinstance(v, bool)),
        "consent": provenance.get("consent"), "license": provenance.get("license"),
        "incidents": len(incidents), "unresolved": sum(r["status"] == "unresolved" for r in incidents),
        "valid": not validate_session(h, evs), "skipped": h.get("_skipped_lines", 0),
    }


def _date(iso) -> str:
    """A session date for HTML: formatted, or "no date". Never the raw header text (it could be markup)."""
    if not isinstance(iso, str) or not iso:
        return "no date"
    try:
        return escape(dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).strftime("%Y-%m-%d %H:%M"))
    except ValueError:
        return "invalid date"


def _dur(sec: float) -> str:
    sec = int(sec or 0)
    return f"{sec // 3600}h {sec % 3600 // 60}m" if sec >= 3600 else f"{sec // 60}m {sec % 60}s"


def render_home(directory: Path, sort: str = "date") -> str:
    """The list on the Sessions page for a folder, without the New session form: what other folders' tests
    read to see how the dashboard lists a session. The server renders the whole page through
    ``pipeline.render_sessions``."""
    from .pipeline import render_sessions

    return render_sessions(Path(directory), new_session=False)


def _text(value) -> str:
    """Any recorded value as HTML text: whatever its type, it is escaped."""
    return escape(value if isinstance(value, str) else str(value))


def _secs(t) -> str:
    return f"{t:.1f}s" if finite(t) else ""


def render_session(path: Path) -> str:
    """Minimal read-only view: the full Session review screen is KAN-112."""
    try:
        h, evs = read_session(path)
    except (OSError, ValueError) as e:
        return page("Unreadable session", "home", f"{crumbs(('Sessions', '/'), (path.name, None))}<h1>{escape(path.name)}</h1>"
                    f"<p class=bad>This file can't be read as a session: {escape(str(e))}</p>")
    from artifacts.postmortem import postmortems, render_markdown

    rows = []
    for e in evs:
        if e.get("type") == "command":
            code = e.get("exit_code")
            cls = "bad" if code not in (0, None, 130) else "muted"
            out = f"<pre>{escape(str(e.get('output'))[:600])}</pre>" if e.get("output") else ""
            # a damaged file can hold any type in any field: every value goes through _text
            rows.append(f"<tr id=\"{escape(str(e.get('id', '')), quote=True)}\"><td class=num>{_secs(e.get('t'))}</td><td><code>{_text(e.get('command'))}</code>{out}</td>"
                        f"<td class={cls}>{'' if code is None else _text(code)}</td></tr>")
        elif e.get("type") == "file_edit":
            rows.append(f"<tr id=\"{escape(str(e.get('id', '')), quote=True)}\"><td class=num>{_secs(e.get('t'))}</td><td>{_text(e.get('change'))} <code>{_text(e.get('path'))}</code>"
                        f"<pre>{escape(str(e.get('diff') or '(binary or too large)')[:1500])}</pre></td><td></td></tr>")
    pms = "".join(f"<section><pre>{escape(render_markdown(r))}</pre></section>" for r in postmortems(h, evs))
    body = (f"{crumbs(('Sessions', '/'), (str(h.get('id', path.name)), None))}<h1>{_text(h.get('id', path.name))}</h1>"
            f"<p class=sub>{_date(h.get('started'))} · read-only view. Tag review and correction belong to the Session review screen.</p>"
            + (f"<h2>Incidents</h2>{pms}" if pms else "")
            + "<div class=wrap><table><tr><th>Time</th><th>Event</th><th>Exit</th></tr>" + "".join(rows) + "</table></div>")
    return page(str(h.get("id", "Session")), "home", body)


# -- Ask (KAN-114) ------------------------------------------------------------------


def _cited(text: str, numbers) -> str:
    """The answer, escaped, with each [n] that names a listed source linked to it. ``numbers`` are the
    listed sources' own numbers: a model that cites only source 2 leaves a list that starts at 2."""
    import re

    def link(m):
        n = int(m.group(1))
        return f'<a href="#s{n}">[{n}]</a>' if n in numbers else m.group(0)

    marker = re.compile(r"\[(\d+)\]")  # outside the f-string: Python 3.11 allows no backslash inside one
    return "".join(f"<p>{marker.sub(link, p)}</p>" for p in escape(text).split("\n") if p.strip())


def render_ask(reply=None, problem: str | None = None, has_docs: bool = False) -> str:
    """reply is web.dashboard.ask.Reply, or None before a question is asked."""
    question = reply.question if reply else ""
    what = "your recorded sessions and documents" if has_docs else "your recorded sessions"
    body = (f"<h1>Ask</h1><p class=sub>Search {what}. Every result links back to where it came from.</p>"
            f'<form class=ask method=get action="/ask"><input name=q value="{escape(question, quote=True)}" maxlength=500 '
            f'placeholder="An error message, a command, or a question" aria-label="Question"{"" if question else " autofocus"}>'
            "<button>Ask</button></form>")
    if problem:
        body += f'<p class=bad>{escape(problem)}</p>'
    elif reply and question:
        if reply.text:
            body += f"<div class=answer>{_cited(reply.text, {s.number for s in reply.sources})}</div>"
        elif reply.sources and reply.model_tried:
            body += "<p class=muted>The local model did not answer, so these are the closest matches.</p>"
        if not reply.sources:
            body += "<p class=muted>Nothing matched. Try the exact error text or the name of a command.</p>"
        items = []
        for s in reply.sources:
            title = f"<code>{escape(s.title)}</code>" if s.kind != "document" else escape(s.title)
            title = f'<a href="{escape(s.href, quote=True)}">{title}</a>' if s.href else title
            changed = f" - last changed in {escape(s.last_changed)}" if s.last_changed else ""
            failed = f'<span class="exit bad">exit {s.exit_code}</span>' if s.exit_code not in (0, None) else ""
            summary = f"<div>{escape(s.summary)}</div>" if s.summary else ""
            # Terminal output and diffs keep their fixed-width type; a document is prose.
            tag = ("p class=excerpt", "p") if s.kind == "document" else ("pre", "pre")
            excerpt = f"<{tag[0]}>{escape(s.excerpt)}</{tag[1]}>" if s.excerpt else ""
            items.append(f'<li id="s{s.number}"><span class=n>{s.number}</span><div>{title}{failed}{summary}'
                         f'<div class=where>{KIND.get(s.kind, "Result")} - {escape(s.where)}{changed}</div>'
                         f"{excerpt}</div></li>")
        if items:
            body += f"<ol class=sources>{''.join(items)}</ol>"
    return page("Ask", "ask", body)


# -- Privacy settings (KAN-115) ------------------------------------------------------

SCRUB_RULES = [
    ("Typed passwords", "anything typed after a password, passphrase, PIN or token prompt"),
    ("Tokens and API keys", "GitHub, GitLab, AWS, Slack, Google, Stripe, OpenAI-style, npm, Hugging Face, JWTs, Bearer headers"),
    ("Secrets in assignments", "values of password=, token:, --api-key and similar"),
    ("Private keys", "the body of any PEM private key"),
    ("Connection strings", "user, password and host in scheme://user:pass@host"),
    ("High-randomness strings", "20+ mixed-case alphanumeric strings that look random"),
    ("IP addresses and hostnames", "except localhost, 0.0.0.0, netmasks and public infrastructure domains"),
    ("Usernames", "in prompts, e-mail addresses and home directories"),
    ("Your extra terms", "the names listed below, wherever they appear"),
]


def _cloud_section(policy: dict | None, problem: str | None) -> str:
    head = "<section><h2>What may leave this machine</h2>"
    if policy is None:
        return (head + "<p class=muted>The model router decides this (<code>runtime/model_router</code>). "
                f"It isn't reachable right now: {escape(problem or 'not running')}. Start it, then reload this page. "
                "Until then, nothing goes to a cloud model through it.</p></section>")
    allowed = bool(policy.get("cloud_allowed"))
    tasks = str(policy.get("cloud_tasks") or "*")
    configured = bool(policy.get("cloud_configured"))
    state = ("Cloud models <b>allowed</b> for tasks <code>" + escape(tasks) + "</code>" if allowed
             else "Cloud models <b>not allowed</b>: everything runs locally")
    return (head + "<p class=muted>Set in the model router, which every model call goes through; "
            "this page changes it through the router and shows the router's answer.</p>"
            f"<p>Now: {state}. Local model: <code>{escape(str(policy.get('local_model') or '?'))}</code>"
            + (f", cloud model: <code>{escape(str(policy.get('cloud_model')))}</code>" if configured else ", no cloud model configured")
            + ".</p>"
            "<input type=hidden name=cloud_form value=1>"
            f"<label><input type=checkbox name=cloud_allowed value=1{' checked' if allowed else ''}> "
            "Allow scrubbed events to be sent to a cloud model</label>"
            "<p class=muted style='margin-top:8px'>Only for these tasks (comma-separated, <code>*</code> = all):</p>"
            f"<input name=cloud_tasks value=\"{escape(tasks)}\" autocomplete=off spellcheck=false>"
            "</section>")


def render_privacy(settings: dict, settings_path: Path, saved: bool = False, *, csrf: str = "",
                   policy: dict | None = None, problem: str | None = None) -> str:
    from capture.scrubbing import REDACTION_VERSION

    rules = "".join(f"<tr><td>{escape(a)}</td><td class=muted>{escape(b)}</td></tr>" for a, b in SCRUB_RULES)
    body = (
        ("<div class=note>Saved.</div>" if saved else "")
        + f"<h1>Privacy</h1><p class=sub>Stored only on this machine in <code>{escape(str(settings_path))}</code>.</p>"
        + (f"<div class=note>Model router: {escape(problem)}</div>" if saved and problem else "")
        + "<form method=post action=/privacy>"
        + f"<input type=hidden name=csrf value=\"{escape(csrf)}\">"
        + f"<section><h2>Scrubbing</h2><p class=muted>Runs at capture time, before anything is stored or sent to a model. Version <code>{escape(REDACTION_VERSION)}</code>.</p>"
        + f"<div class=wrap><table>{rules}</table></div>"
        + "<h2 style='margin-top:16px'>Extra terms to always scrub</h2><p class=muted>Customer or project names, one per line. They're replaced with &lt;NAME_n&gt; in every new recording.</p>"
        + f"<textarea name=extra_terms autocomplete=off spellcheck=false>{escape(chr(10).join(settings['extra_terms']))}</textarea>"
        + "</section>"
        + _cloud_section(policy, problem)
        + "<button type=submit>Save</button></form>"
    )
    return page("Privacy", "privacy", body)


def settings_from_form(form: dict[str, list[str]]) -> dict:
    terms = [t for line in form.get("extra_terms", [""]) for t in line.splitlines()]
    return {"extra_terms": terms}


def cloud_from_form(form: dict[str, list[str]]) -> tuple[bool, str] | None:
    """(cloud_allowed, cloud_tasks) when the form had the router section, else None."""
    if not form.get("cloud_form"):
        return None
    return bool(form.get("cloud_allowed")), (form.get("cloud_tasks") or ["*"])[0]
