"""HTML for the Sessions home (KAN-111), Ask (KAN-114) and Privacy settings (KAN-115) screens.

Pure functions: data in, HTML out (everything escaped), so they're easy to test.
"""

from __future__ import annotations

import datetime as dt
from html import escape
from pathlib import Path
from urllib.parse import quote

from contracts import read_session, validate_session
from contracts import store as session_store
from contracts.events import finite


CSS = """
:root{--bg:#fafaf9;--fg:#1c1917;--muted:#78716c;--line:#e7e5e4;--card:#fff;--ok:#15803d;--warn:#b45309;--bad:#b91c1c;--accent:#1d4ed8}
@media (prefers-color-scheme:dark){:root{--bg:#1c1917;--fg:#f5f5f4;--muted:#a8a29e;--line:#44403c;--card:#292524;--ok:#4ade80;--warn:#fbbf24;--bad:#f87171;--accent:#93c5fd}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif}
header{display:flex;flex-wrap:wrap;gap:6px 24px;align-items:baseline;padding:16px 24px;border-bottom:1px solid var(--line)}
header b{font-size:17px}header a{color:var(--muted);text-decoration:none}header a.on{color:var(--fg);font-weight:600}
main{max-width:1100px;margin:0 auto;padding:24px 16px}h1{font-size:22px;margin:0 0 4px}p.sub{color:var(--muted);margin:0 0 20px}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:8px;overflow:hidden}
th,td{text-align:left;padding:10px 12px;border-bottom:1px solid var(--line);vertical-align:top}th{font-size:12px;color:var(--muted);font-weight:600}
td.num{font-variant-numeric:tabular-nums;text-align:right}tr:last-child td{border-bottom:0}
.chip{display:inline-block;font-size:12px;padding:1px 8px;border-radius:999px;border:1px solid currentColor;margin:0 4px 2px 0;white-space:nowrap}
.ok{color:var(--ok)}.warn{color:var(--warn)}.bad{color:var(--bad)}.muted{color:var(--muted)}a{color:var(--accent)}
code{font-size:13px}section{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:16px 20px;margin-bottom:16px}
section h2{font-size:16px;margin:0 0 8px}label{display:block;margin:6px 0}textarea{width:100%;min-height:90px;font:13px ui-monospace,monospace;background:var(--bg);color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:8px}
button{font:inherit;padding:8px 16px;border-radius:6px;border:0;background:var(--accent);color:var(--bg);cursor:pointer;transition:transform .12s ease-out}
button:active{transform:scale(.97)}
@media (hover:hover) and (pointer:fine){button:hover{filter:brightness(1.1)}}
@media (prefers-reduced-motion:reduce){button{transition:none}button:active{transform:none}}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
h1 code{font-size:.85em;overflow-wrap:anywhere}
.note{padding:10px 14px;border-radius:6px;border:1px solid var(--ok);color:var(--ok);margin-bottom:16px}
.wrap{overflow-x:auto}pre{white-space:pre-wrap;font-size:13px;margin:4px 0 0}
form.ask{display:flex;gap:8px;margin:0 0 24px}
form.ask input{flex:1;min-width:0;font:inherit;padding:8px 12px;border-radius:6px;border:1px solid var(--line);background:var(--card);color:var(--fg)}
form.ask input:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
form.ask button{white-space:nowrap}
.answer{font-size:16px;margin:0 0 24px;max-width:72ch}.answer p{margin:0 0 8px}
ol.sources{list-style:none;margin:0;padding:0}
ol.sources li{display:grid;grid-template-columns:28px minmax(0,1fr);padding:14px 0;border-top:1px solid var(--line)}
ol.sources li:target{background:color-mix(in srgb,var(--accent) 10%,transparent)}
ol.sources .n{color:var(--muted);font-variant-numeric:tabular-nums}
ol.sources .where{color:var(--muted);font-size:13px;margin-top:2px;overflow-wrap:anywhere}
ol.sources .exit{font-size:13px;margin-left:8px;white-space:nowrap}
ol.sources pre,ol.sources .excerpt{color:var(--muted);overflow-wrap:anywhere}
ol.sources .excerpt{margin:4px 0 0;max-width:80ch}
tr:target td{background:color-mix(in srgb,var(--accent) 12%,transparent)}
"""

# What a result is, in the reader's words. One muted label, not a colour per kind.
KIND = {"terminal_event": "Command", "file_edit": "File edit", "document": "Document"}


def page(title: str, active: str, body: str, refresh: int | None = None) -> str:
    """One page of the dashboard. ``refresh`` reloads it after that many seconds (the Pipeline screen,
    while its checks run): the CSP forbids scripts, and a meta refresh needs none."""
    nav = "".join(
        f'<a href="{href}" class="{"on" if key == active else ""}">{label}</a>'
        for key, href, label in (("home", "/", "Sessions"), ("pipeline", "/pipeline", "Pipeline"), ("ask", "/ask", "Ask"),
                                ("explore", "/explore", "Records"),
                                ("generate", "/generate", "Generate"), ("privacy", "/privacy", "Privacy"))
    )
    reload = f"<meta http-equiv=refresh content={int(refresh)}>" if refresh else ""
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"{reload}<title>{escape(title)}</title><style>{CSS}</style></head><body><header><b>Session learning</b>{nav}</header>"
            f"<main>{body}</main></body></html>")


# -- Sessions home (KAN-111) ------------------------------------------------------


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
    return {
        "file": path.name, "id": h.get("id", path.stem), "started": h.get("started"), "origin": h.get("origin"),
        "commands": len(cmds), "edits": sum(e.get("type") == "file_edit" for e in evs),
        "annotations": sum(e.get("type") == "annotation" for e in evs),
        "corrections": sum(e.get("type") == "correction" for e in evs),
        "duration": end, "redaction": (h.get("redaction") or {}).get("version"),
        "consent": (h.get("provenance") or {}).get("consent"), "license": (h.get("provenance") or {}).get("license"),
        "incidents": len(incidents), "unresolved": sum(r["status"] == "unresolved" for r in incidents),
        "valid": not validate_session(h, evs), "skipped": h.get("_skipped_lines", 0),
    }


def _date(iso) -> str:
    """A session date for HTML: formatted, or a dash. Never the raw header text (it could be markup)."""
    if not isinstance(iso, str) or not iso:
        return "—"
    try:
        return escape(dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).strftime("%Y-%m-%d %H:%M"))
    except ValueError:
        return "invalid date"


def _dur(sec: float) -> str:
    sec = int(sec or 0)
    return f"{sec // 3600}h {sec % 3600 // 60}m" if sec >= 3600 else f"{sec // 60}m {sec % 60}s"


def status_chips(s: dict) -> str:
    chips = []
    chips.append(f'<span class="chip ok">scrubbed {escape(s["redaction"])}</span>' if s["redaction"]
                 else '<span class="chip bad">not scrubbed</span>')
    if s["annotations"]:
        chips.append(f'<span class="chip ok">annotated</span>')
    else:
        chips.append('<span class="chip muted">not annotated</span>')
    if s["corrections"]:
        chips.append(f'<span class="chip ok">{s["corrections"]} reviewed</span>')
    if s["incidents"]:
        cls = "bad" if s["unresolved"] else "warn"
        label = f'{s["incidents"]} incident{"s" if s["incidents"] > 1 else ""}' + (f', {s["unresolved"]} open' if s["unresolved"] else "")
        chips.append(f'<span class="chip {cls}">{label}</span>')
    if not s["valid"] or s["skipped"]:
        chips.append('<span class="chip bad">format problems</span>')
    return "".join(chips)


def render_home(directory: Path, sort: str = "date") -> str:
    files = session_store.finished_files(directory)
    # the link is the path inside the folder: per-capture folders all hold a session.events.jsonl
    rows = [{**session_summary(p), "file": p.relative_to(directory).as_posix()} for p in files]
    good = [r for r in rows if "broken" not in r]
    key = {"date": lambda r: r["started"] or "", "commands": lambda r: r["commands"], "incidents": lambda r: r["incidents"]}
    good.sort(key=key.get(sort, key["date"]), reverse=True)
    if not rows:
        body = (f"<h1>Sessions</h1><p class=sub>No sessions in <code>{escape(str(directory))}</code> yet.</p>"
                "<section><h2>Record one</h2><pre>eval \"$(python -m capture.live start --source laptop "
                "--consent recorded-by-owner --license CC-BY-SA-4.0)\"\n# ... work ...\npython -m capture.live stop</pre>"
                "<p>Or add a recording you already have on the <a href='/pipeline#add'>Pipeline</a> page.</p></section>")
        return page("Sessions", "home", body)
    sort_links = " · ".join(f'<a href="/?sort={k}">{k}</a>' if k != sort else f"<b>{k}</b>" for k in ("date", "commands", "incidents"))
    trs = []
    for r in good:
        sid = escape(r["id"])
        trs.append(
            f'<tr><td><a href="/session/{quote(r["file"])}">{sid}</a><div class=muted>{escape(r["origin"] or "")}'
            f' · {escape(r["consent"] or "no consent recorded")} · {escape(r["license"] or "no license")}</div></td>'
            f"<td>{_date(r['started'])}</td><td class=num>{_dur(r['duration'])}</td><td class=num>{r['commands']}</td>"
            f"<td class=num>{r['edits']}</td><td>{status_chips(r)}</td></tr>")
    for r in rows:
        if "broken" in r:
            trs.append(f'<tr><td>{escape(r["file"])}</td><td colspan=5><span class="chip bad">unreadable: {escape(r["broken"])}</span></td></tr>')
    body = (f"<h1>Sessions</h1><p class=sub>{len(rows)} recorded session(s) in <code>{escape(str(directory))}</code>. Sort by {sort_links}.</p>"
            "<div class=wrap><table><tr><th>Session</th><th>Date</th><th style='text-align:right'>Length</th>"
            "<th style='text-align:right'>Commands</th><th style='text-align:right'>Edits</th><th>Status</th></tr>"
            + "".join(trs) + "</table></div>")
    return page("Sessions", "home", body)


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
        return page("Unreadable session", "home", f"<p><a href='/'>← Sessions</a></p><h1>{escape(path.name)}</h1>"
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
    body = (f"<p><a href='/'>← Sessions</a></p><h1>{_text(h.get('id', path.name))}</h1>"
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
