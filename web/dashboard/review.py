"""Session review screen (KAN-112): goal tree, terminal output, mistakes and fixes, tag correction.

Pure functions: data in, HTML out (everything escaped). No JavaScript (the dashboard's CSP forbids
it): selecting a step is a link, correcting a tag is a form posted to the server, which appends
``correction`` events through ``understanding.review`` (KAN-39), never editing the model's
annotation in place.

What counts as a mistake and what counts as a fix comes from the post-mortem generator's own step
logic (``artifacts.postmortem``), so this screen and the generated post-mortems always agree.
"""

from __future__ import annotations

from html import escape
from pathlib import Path
from urllib.parse import quote

from contracts import parse_evidence_id, read_session, validate_session
from contracts.annotation_v1 import goal_tree
from contracts.events import MISTAKES, RESULTS

from .pages import _date, crumbs, page, plural, session_tabs

REVIEW_CSS = """
.review{display:grid;grid-template-columns:minmax(0,5fr) minmax(0,7fr);gap:16px;align-items:start}
@media (max-width:820px){.review{grid-template-columns:minmax(0,1fr)}}
ul.tree{list-style:none;margin:0;padding:0}ul.tree ul{list-style:none;margin:4px 0 4px 14px;padding:0 0 0 10px;border-left:1px solid var(--line)}
.goal{font-weight:600;margin:8px 0 2px}.steps{list-style:none;margin:0;padding:0}
.steps a{display:block;padding:4px 8px;border-radius:6px;text-decoration:none;color:var(--fg);border-left:3px solid transparent;overflow-wrap:anywhere}
.steps a:hover{background:var(--bg)}.steps a.sel{background:var(--bg);outline:1px solid var(--line)}
.steps a.mistake{border-left-color:var(--bad)}.steps a.fix{border-left-color:var(--ok)}
.steps li:target a{background:color-mix(in srgb,var(--accent) 12%,transparent)}
.steps code{font-size:12px}.tag{font-size:11px;font-weight:600;margin-left:6px}
dl.tags{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:4px 12px;margin:8px 0}dl.tags dt{color:var(--muted)}dl.tags dd{margin:0;overflow-wrap:anywhere}
pre.term{background:#0c0a09;color:#e7e5e4;padding:10px 12px;border-radius:6px;max-height:420px;overflow:auto;white-space:pre-wrap}
form.fix-tags{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:6px 12px;align-items:center}
form.fix-tags input,form.fix-tags select{padding:4px 8px}
details.earlier{margin:0 0 12px}details.earlier dl.tags{margin-left:12px}
.retag{margin:0 0 16px;max-width:75ch}.retag button.quiet{font-size:inherit}
form.fix-tags .row{grid-column:1/-1;display:flex;gap:8px;flex-wrap:wrap;margin-top:6px}
"""

TEXT_FIELDS = ("goal", "tool", "subtools", "summary", "mistake_note", "secrets", "depth")


def _steps(path: Path):
    """(header, raw events, steps): steps carry corrected annotations, ordered like the post-mortems."""
    from artifacts.postmortem.core import build_steps

    h, evs = read_session(path)  # bad bytes become U+FFFD (KAN-137), as in every reader
    return h, evs, build_steps(h.get("id", path.stem), evs)


def incidents(header: dict, events: list[dict]) -> list[dict]:
    """The post-mortem reports for this session; [] if the generator can't read it."""
    from artifacts.postmortem import postmortems

    try:
        return postmortems(header, events)
    except Exception:  # a damaged session still gets a review screen, just without incidents and fix links
        return []


def highlights(header: dict, events: list[dict], steps, reports: list[dict] | None = None) -> tuple[set[str], set[str]]:
    """(mistake event ids, fix event ids), from the post-mortem generator's incident chains."""
    mistakes = {s.ev["id"] for s in steps if s.failed}
    fixes: set[str] = set()
    for r in incidents(header, events) if reports is None else reports:
        for item in r.get("fix", []):
            for eid in item.get("evidence", []):
                fixes.add(parse_evidence_id(eid)[1])
    return mistakes, fixes - mistakes


def is_scrubbed(header: dict) -> bool:
    """The Sessions home's "scrubbed" chip rule: the header carries a redaction record with a version."""
    return bool((header.get("redaction") or {}).get("version"))


def _step_line(s) -> str:
    if s.kind == "file_edit":
        return f"{escape(s.ev.get('change', 'edit'))} <code>{escape(str(s.ev.get('path', '')))}</code>"
    return f"<code>{escape(str(s.ev.get('command', '')))}</code>"


def _step_link(file: str, s, selected: str | None, mistakes: set[str], fixes: set[str]) -> str:
    eid = s.ev["id"]
    cls = " ".join(c for c, on in (("mistake", eid in mistakes), ("fix", eid in fixes), ("sel", eid == selected)) if on)
    tag = ('<span class="tag bad">mistake</span>' if eid in mistakes
           else '<span class="tag ok">fix</span>' if eid in fixes else "")
    reviewed = '<span class="tag muted">reviewed</span>' if (s.ann or {}).get("reviewed") else ""
    href = f"/session/{quote(file)}?step={quote(eid)}#detail"
    return (f'<li id="{escape(eid, quote=True)}"><a class="{cls}" href="{escape(href, quote=True)}">'
            f"{_step_line(s)}{tag}{reviewed}</a></li>")


def render_tree(file: str, steps, selected: str | None, mistakes: set[str], fixes: set[str]) -> str:
    annotated = [s for s in steps if s.ann is not None]
    nodes, node_of = goal_tree([s.ann for s in annotated])
    steps_of: dict[str, list] = {}
    for s in annotated:
        steps_of.setdefault(node_of[s.ann["id"]], []).append(s)
    children: dict[str | None, list[dict]] = {}
    for n in nodes:
        children.setdefault(n["parent"], []).append(n)

    def branch(parent: str | None) -> str:
        out = []
        for n in children.get(parent, []):
            items = "".join(_step_link(file, s, selected, mistakes, fixes) for s in steps_of.get(n["id"], []))
            out.append(f'<li><div class=goal>{escape(n["goal"] or "(no goal)")}</div><ul class=steps>{items}</ul>'
                       f"{branch(n['id'])}</li>")
        return f"<ul class=tree>{''.join(out)}</ul>" if out else ""

    html = branch(None)
    loose = [s for s in steps if s.ann is None]
    if loose:
        items = "".join(_step_link(file, s, selected, mistakes, fixes) for s in loose)
        html += f"<div class='goal muted' style='margin-top:12px'>Not annotated</div><ul class=steps>{items}</ul>"
    return html or "<p class=muted>This session has no commands or file edits.</p>"


def _tags(ann: dict) -> str:
    changed = set(ann.get("changed_fields") or [])
    rows = []
    for f in ("goal", "tool", "subtools", "result", "mistake", "mistake_note", "summary", "secrets", "depth"):
        v = ann.get(f)
        if v in (None, [], ""):
            continue
        shown = ", ".join(map(str, v)) if isinstance(v, list) else str(v)
        cls = " class=bad" if (f == "mistake" and v not in ("none", False)) or (f == "result" and v == "failure") else ""
        mark = ' <span class="tag warn">corrected</span>' if f in changed else ""
        rows.append(f"<dt>{escape(_label(f))}</dt><dd{cls}>{escape(shown)}{mark}</dd>")
    who = escape(str(ann.get("model") or "unknown model"))
    state = '<span class="chip ok">reviewed</span>' if ann.get("reviewed") else '<span class="chip muted">not reviewed</span>'
    return f"<p class=muted>Tagged by <code>{who}</code> {state}</p><dl class=tags>{''.join(rows)}</dl>"


def _label(field: str) -> str:
    """A tag's name as the screen shows it: the stored name with its underscore read as a space."""
    return field.replace("_", " ")


def _earlier(events: list[dict], ann: dict) -> str:
    """The tags other runs wrote for this step (KAN-154): a session tagged again keeps every earlier set."""
    older = [e for e in events if e.get("type") == "annotation" and e.get("target") == ann.get("target")
             and e.get("id") != ann.get("id")]
    out = []
    for e in older:
        rows = "".join(f"<dt>{escape(_label(f))}</dt><dd>{escape(str(e[f]))}</dd>"
                       for f in ("goal", "tool", "result", "mistake", "summary") if e.get(f) not in (None, "", []))
        who = escape(str(e.get("model") or "unknown model"))
        out.append(f"<details class=earlier><summary>Earlier tags by {who}</summary><dl class=tags>{rows}</dl></details>")
    return "".join(out)


def _form_value(ann: dict, f: str) -> str:
    v = ann.get(f)
    if v is None:
        return ""
    return ", ".join(map(str, v)) if isinstance(v, list) else str(v)


def _correction_form(file: str, ann: dict, csrf: str, author: str) -> str:
    def options(values, current) -> str:
        return "".join(f'<option{" selected" if v == current else ""}>{escape(v)}</option>' for v in values)

    inputs = []
    for f in ("goal", "tool", "subtools", "summary", "mistake_note", "depth"):
        inputs.append(f'<label for="f-{f}">{escape(_label(f))}</label><input id="f-{f}" name="{f}" '
                      f'value="{escape(_form_value(ann, f), quote=True)}" autocomplete=off spellcheck=false>')
    action = escape(f"/session/{quote(file)}/correct", quote=True)
    return (f'<form class=fix-tags method=post action="{action}">'
            f'<input type=hidden name=csrf value="{escape(csrf, quote=True)}">'
            f'<input type=hidden name=annotation value="{escape(ann["id"], quote=True)}">'
            f'<label for=f-result>result</label><select id=f-result name=result>{options(sorted(RESULTS), ann.get("result"))}</select>'
            f'<label for=f-mistake>mistake</label><select id=f-mistake name=mistake>{options(MISTAKES, ann.get("mistake"))}</select>'
            + "".join(inputs)
            + f'<label for=f-author>your handle</label><input id=f-author name=author required pattern="[A-Za-z0-9_.\\-]{{1,40}}" '
              f'value="{escape(author, quote=True)}" placeholder="e.g. jack" autocomplete=off>'
            '<div class=row><button name=action value=correct>Save correction</button>'
            '<button class=secondary name=action value=accept>Tags are right</button></div></form>'
            "<p class=muted>Corrections are appended to the session file with your handle and the time; "
            "the model's original tags are kept. Free text is scrubbed before it is stored.</p>")


def _history(events: list[dict], ann_id: str) -> str:
    rows = [e for e in events if e.get("type") == "correction" and e.get("target") == ann_id]
    if not rows:
        return ""
    trs = "".join(f"<tr><td>{escape(str(e.get('field')))}</td><td>{escape(str(e.get('old')))}</td>"
                  f"<td>{escape(str(e.get('new')))}</td><td>{escape(str(e.get('author')))}</td>"
                  f"<td class=muted>{escape(str(e.get('t_created') or ''))}</td></tr>" for e in rows)
    return ("<h2 style='margin-top:16px'>Correction history</h2><div class=wrap><table><tr><th>Field</th><th>Was</th>"
            f"<th>Now</th><th>By</th><th>When</th></tr>{trs}</table></div>")


def render_detail(file: str, s, events: list[dict], mistakes: set[str], fixes: set[str], csrf: str, author: str,
                  scrubbed: bool = True) -> str:
    """One step. When the session was never scrubbed, its output, diff and correction form are withheld."""
    ev = s.ev
    head = ('<span class="chip bad">mistake</span>' if ev["id"] in mistakes
            else '<span class="chip ok">fix</span>' if ev["id"] in fixes else "")
    if s.kind == "command":
        code = ev.get("exit_code")
        # an imported recording has no exit status: a .cast file holds what was printed, not how a command ended
        ended = ("exit status not recorded" if code is None
                 else f"exit <span class={'bad' if code not in (0, 130) else 'ok'}>{escape(str(code))}</span>")
        meta = (f"<p class=muted>at {float(ev.get('t') or 0):.1f}s · in <code>{escape(str(ev.get('cwd') or '?'))}</code>"
                f" · {ended}</p>")
        out = ev.get("output") or ""
        trunc = "<p class=muted>Output was truncated at capture time.</p>" if ev.get("output_truncated") else ""
        body = (f"<pre class=term>$ {escape(str(ev.get('command', '')))}\n{escape(out)}</pre>{trunc}" if out
                else f"<pre class=term>$ {escape(str(ev.get('command', '')))}</pre><p class=muted>No output was recorded.</p>")
    else:
        meta = (f"<p class=muted>at {float(ev.get('t') or 0):.1f}s · {escape(str(ev.get('change', '')))} "
                f"<code>{escape(str(ev.get('path', '')))}</code> with {escape(str(ev.get('tool') or '?'))}</p>")
        body = f"<pre class=term>{escape(ev.get('diff') or '(binary or too large to diff)')}</pre>"
    if not scrubbed:
        what = "output" if s.kind == "command" else "diff"
        body = (f"<pre class=term>$ {escape(str(ev.get('command', '')))}</pre>" if s.kind == "command" else "")
        body += f"<p class='muted withheld'>The {what} is hidden: this session was not scrubbed.</p>"
    if s.ann is None:
        tags = "<p class=muted>No tags on this step yet: the annotation model has not labelled it.</p>"
    elif not scrubbed:  # corrections can't be stored in an unscrubbed session (understanding.review refuses)
        tags = _tags(s.ann) + _earlier(events, s.ann) + _history(events, s.ann["id"])
    else:
        tags = (_tags(s.ann) + _earlier(events, s.ann) + _correction_form(file, s.ann, csrf, author)
                + _history(events, s.ann["id"]))
    return f"<section id=detail><h2>Step {escape(ev['id'])} {head}</h2>{meta}{body}<h2 style='margin-top:16px'>Tags</h2>{tags}</section>"


def _retag(file: str, events: list[dict], csrf: str, model: str) -> str:
    """Who tagged this session, and a button for each tagger that could tag it again (KAN-154)."""
    from .pages import current_annotations
    from .pipeline import retag_choices, tag_form

    current = current_annotations(events)
    if not current:
        return ""
    taggers = sorted({a["model"] for a in current if isinstance(a.get("model"), str)})
    # a reviewed step keeps its tags whatever is pressed, so the choice depends on who tagged the others
    open_steps = sorted({a["model"] for a in current if isinstance(a.get("model"), str) and not a.get("reviewed")})
    choices = retag_choices(open_steps, model) if open_steps else []
    buttons = " ".join(tag_form(file, csrf, tagger, label, "quiet", back="review") for tagger, label in choices)
    who = ", ".join(f"<code>{escape(t)}</code>" for t in taggers) or "an unnamed tagger"
    kept = (" A step a person has reviewed keeps its tags, and the earlier tags stay in the file." if buttons else "")
    # a div, not a p: a form inside a paragraph ends the paragraph
    return f"<div class='muted retag'>Tagged by {who}. {buttons}{kept}</div>"


def render_review(path: Path, step: str | None = None, *, csrf: str = "", author: str = "",
                  saved: bool = False, problem: str | None = None, name: str | None = None,
                  tagged: bool = False, model: str = "") -> str:
    """The whole screen. ``step`` is an event id; an unknown one shows the first step and says so.

    ``name`` is the session's name in the URL (its path inside the sessions folder); default: the file name.
    ``tagged`` says the session was just tagged again from this screen; ``model`` is the local model's name
    when the router answers, which adds it as a tagger to choose.
    """
    file = name or path.name
    try:
        h, evs, steps = _steps(path)
    except (OSError, ValueError) as e:
        body = (f"{crumbs(('Sessions', '/'), (file, None))}<h1>{escape(file)}</h1>"
                f"<div class=err>This session file can't be read ({escape(type(e).__name__)}). Nothing was changed.</div>")
        return page("Unreadable session", "home", body)
    reports = incidents(h, evs)
    mistakes, fixes = highlights(h, evs, steps, reports)
    notes = ""
    if saved:
        notes += "<div class=note>Saved.</div>"
    if tagged:
        notes += ("<div class=note>Tagged again. Each step shows its new tags; the tags it had before are under "
                  "“Earlier tags” on the step.</div>")
    if problem:
        notes += f"<div class=err>{escape(problem)}</div>"
    scrubbed = is_scrubbed(h)
    if not scrubbed:
        notes += ("<div class='err unscrubbed'><strong>Not scrubbed.</strong> This session has no redaction record, "
                  "so it may hold secrets: terminal output and file diffs are hidden, and it can't be corrected or "
                  "used to generate artifacts until it is scrubbed.</div>")
    if validate_session(h, evs) or h.get("_skipped_lines"):
        notes += ("<div class=err>This session has format problems (schema events-v1); some events may be "
                  "missing from the review.</div>")
    by_id = {s.ev["id"]: s for s in steps}
    # A command that edited a file is shown as its edit step (as in the post-mortems), so a link to the command
    # (an Ask result, say) opens that edit.
    edit_of = {s.ev.get("command_id"): s.ev["id"] for s in steps if s.kind == "file_edit" and s.ev.get("command_id")}
    step = edit_of.get(step, step)
    if step is not None and step not in by_id:
        notes += f"<div class=err>Step {escape(step)} is not in this session; showing the first step instead.</div>"
        step = None
    if step is None and steps:
        first_mistake = next((s for s in steps if s.ev["id"] in mistakes), None)
        step = (first_mistake or steps[0]).ev["id"]
    detail = (render_detail(file, by_id[step], evs, mistakes, fixes, csrf, author, scrubbed) if step
              else "<section><p class=muted>Nothing to review yet.</p></section>")
    n_ann = sum(1 for s in steps if s.ann is not None)
    n_rev = sum(1 for s in steps if (s.ann or {}).get("reviewed"))
    sid = str(h.get("id", file))
    body = (f"<style>{REVIEW_CSS}</style>{crumbs(('Sessions', '/'), (sid, None))}<h1>{escape(sid)}</h1>"
            f"<p class=sub>{_date(h.get('started'))} · {plural(len(steps), 'step')} · {n_ann} tagged · {n_rev} reviewed · "
            f"<span class=bad>{plural(len(mistakes), 'mistake')}</span> · "
            f"<span class=ok>{plural(len(fixes), 'fix', 'fixes')}</span></p>{session_tabs(file, 'review')}{notes}"
            f"{_retag(file, evs, csrf, model) if scrubbed else ''}"
            f"<div class=review><section><h2>Goals</h2>{render_tree(file, steps, step, mistakes, fixes)}</section>"
            f"{detail}</div>{_incidents(file, reports)}")
    return page(str(h.get("id", "Session")), "home", body)


def _incidents(file: str, reports: list[dict]) -> str:
    """Each incident (a failure and what fixed it), linking to its step and to the full post-mortem."""
    if not reports:
        return ""
    items = []
    for r in reports:
        cls = "bad" if r.get("status") == "unresolved" else "ok"
        first = (r.get("summary") or {}).get("evidence") or []
        step = parse_evidence_id(first[0])[1] if first else None
        href = f"/session/{quote(file)}?step={quote(step)}#detail" if step else None
        title = escape(str(r.get("title") or "Incident"))
        items.append(f'<li><a href="{escape(href, quote=True)}">{title}</a>' if href else f"<li>{title}")
        items[-1] += (f' <span class="chip {cls}">{escape(str(r.get("status")))}</span>'
                      f'<div class=muted>{escape(str((r.get("summary") or {}).get("text") or ""))}</div></li>')
    pm = escape(f"/generate?session={quote(file)}&kind=postmortem", quote=True)
    return (f"<section style='margin-top:16px'><h2>Incidents</h2><ul>{''.join(items)}</ul>"
            f'<p><a href="{pm}">Full post-mortem</a></p></section>')


def changes_from_form(form: dict[str, list[str]], current: dict) -> dict[str, str]:
    """Only the fields the reviewer actually changed, as text for ``understanding.review.coerce``."""
    changes = {}
    for f in ("result", "mistake") + TEXT_FIELDS:
        if f not in form:
            continue
        new = (form[f] or [""])[0].strip()
        if new != _form_value(current, f).strip():
            changes[f] = new
    return changes
