"""A session's Steps screen (KAN-112): the session trail, the goal tree, terminal output, mistakes and
fixes, tag correction.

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

from .pages import crumbs, inline_code, page, plural, session_head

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
    """The Sessions list's "scrubbed" rule: the header carries a redaction record with a version."""
    return bool((header.get("redaction") or {}).get("version"))


def _step_line(s) -> str:
    if s.kind == "file_edit":
        return f"<code>{escape(s.ev.get('change', 'edit'))} {escape(str(s.ev.get('path', '')))}</code>"
    return f"<code>{escape(str(s.ev.get('command', '')))}</code>"


def _step_link(file: str, s, selected: str | None, mistakes: set[str], fixes: set[str]) -> str:
    eid = s.ev["id"]
    cls = " ".join(c for c, on in (("mistake", eid in mistakes), ("fix", eid in fixes), ("sel", eid == selected)) if on)
    tag = ('<span class="tag bad">mistake</span>' if eid in mistakes
           else '<span class="tag ok">fix</span>' if eid in fixes else "")
    reviewed = '<span class="tag person">reviewed</span>' if (s.ann or {}).get("reviewed") else ""
    href = f"/session/{quote(file)}?step={quote(eid)}#detail"
    current = " aria-current=true" if eid == selected else ""
    return (f'<li id="{escape(eid, quote=True)}"><a class="{cls}" href="{escape(href, quote=True)}"{current}>'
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
        html += f"<div class='goal muted'>Not annotated</div><ul class=steps>{items}</ul>"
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
        # "warn" reads in the person's amber, like "person"; the end-to-end test names this class
        mark = ' <span class="tag warn">corrected</span>' if f in changed else ""
        if f in ("result", "mistake") and not isinstance(v, list):
            shown = _value(v)
        text = inline_code(shown) if f in ("summary", "mistake_note") else escape(shown)
        rows.append(f"<dt>{escape(_label(f))}</dt><dd{cls}>{text}{mark}</dd>")
    who = escape(str(ann.get("model") or "unknown model"))
    state = '<span class="chip person">reviewed</span>' if ann.get("reviewed") else '<span class="chip muted">not reviewed</span>'
    return f"<p class=muted>Tagged by <span class='m tool'>{who}</span> {state}</p><dl class=tags>{''.join(rows)}</dl>"


# What each tag field is called on screen. The stored names (goal, mistake_note, depth) stay in the file.
LABELS = {"goal": "What you were doing", "tool": "Tool", "subtools": "Other tools", "result": "Did it work?",
          "mistake": "Mistake", "mistake_note": "What went wrong", "summary": "Summary", "secrets": "Secrets shown",
          "depth": "Level in the goal tree"}


def _label(field: str) -> str:
    """A tag's name as the screen shows it."""
    return LABELS.get(field, field.replace("_", " "))


def _value(v) -> str:
    """A stored tag value as words: ``missing_dependency`` reads as "Missing dependency"."""
    text = str(v).replace("_", " ")
    return text[:1].upper() + text[1:]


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


def _correction_form(file: str, ann: dict, csrf: str, author: str, opened: bool = False) -> str:
    """The person's part of a step: say the tags are right, or open the fields and change one.

    One form, so the handle is typed once. The fields sit in a closed ``details`` (their values are
    still posted) so the step reads as tags first; ``opened`` shows them, after a correction was refused."""
    def options(values, current) -> str:
        return "".join(f'<option value="{escape(v, quote=True)}"{" selected" if v == current else ""}>{escape(_value(v))}</option>'
                       for v in values)

    inputs = []
    for f in ("goal", "tool", "subtools", "summary", "mistake_note", "depth"):
        inputs.append(f'<label for="f-{f}">{escape(_label(f))}</label><input id="f-{f}" name="{f}" '
                      f'value="{escape(_form_value(ann, f), quote=True)}" autocomplete=off spellcheck=false>')
    action = escape(f"/session/{quote(file)}/correct", quote=True)
    return (f'<form class="fix-tags stackgap" method=post action="{action}">'
            f'<input type=hidden name=csrf value="{escape(csrf, quote=True)}">'
            f'<input type=hidden name=annotation value="{escape(ann["id"], quote=True)}">'
            '<div class=row><label for=f-author>Your name</label>'
            f'<input id=f-author name=author required pattern="[A-Za-z0-9_.\\-]{{1,40}}" '
            f'value="{escape(author, quote=True)}" placeholder="e.g. jack" autocomplete=off>'
            "<button name=action value=accept>Tags are right</button></div>"
            f"<details{' open' if opened else ''}><summary>Change a tag</summary><div class=grid>"
            f'<label for=f-result>{_label("result")}</label><select id=f-result name=result>{options(sorted(RESULTS), ann.get("result"))}</select>'
            f'<label for=f-mistake>{_label("mistake")}</label><select id=f-mistake name=mistake>{options(MISTAKES, ann.get("mistake"))}</select>'
            + "".join(inputs)
            + '</div><button class=secondary name=action value=correct>Save correction</button></details></form>')


def _explanations(events: list[dict], step_id: str) -> str:
    """What the person said about this step when the "why?" interviewer asked (KAN-58): the question,
    their answer (scrubbed before it was stored), who and how. Read only: the interviewer writes them."""
    said = [e for e in events if e.get("type") == "explanation" and e.get("target") == step_id]
    if not said:
        return ""
    items = "".join(
        f"<li><q>{inline_code(e.get('question') or '')}</q><div>{inline_code(e.get('answer') or '')}</div>"
        f"<div class=sub><span class=person>{escape(str(e.get('author') or 'someone'))}</span>"
        f"{', by voice' if e.get('source') == 'voice' else ''}"
        f"{(' <span class=m>' + escape(str(e['t_created'])[:16].replace('T', ' ')) + '</span>') if e.get('t_created') else ''}</div></li>"
        for e in said)
    return f"<h3 class=gap>In the person&#8217;s words</h3><ul class=explained>{items}</ul>"


def _history(events: list[dict], ann_id: str) -> str:
    rows = [e for e in events if e.get("type") == "correction" and e.get("target") == ann_id]
    if not rows:
        return ""
    items = "".join(
        f"<li><b>{escape(_label(str(e.get('field'))))}</b> changed by <span class=person>{escape(str(e.get('author')))}</span>"
        f" <span class='m muted nw'>{escape(str(e.get('t_created') or '')[:16].replace('T', ' '))}</span>"
        f"<div class=muted>Was: {escape(str(e.get('old')))}</div><div>Now: {escape(str(e.get('new')))}</div></li>"
        for e in rows)
    return f"<h3 class=gap>Correction history</h3><ul class='plain history'>{items}</ul>"


def _diff(text: str) -> str:
    """A diff with its added and removed lines tinted. Every line is its own block, so the tint runs the
    width of the box; the file names at the top (``+++``, ``---``) are not changes and stay plain."""
    out = []
    for line in text.split("\n"):
        cls = (" add" if line.startswith("+") and not line.startswith("+++")
               else " del" if line.startswith("-") and not line.startswith("---") else "")
        out.append(f'<span class="ln{cls}">{escape(line) or " "}</span>')
    return "".join(out)


def _inside(ann: dict | None) -> str:
    """What was typed into the command while it ran: answers, passwords (counted, never shown), and what was done in
    an editor, a pager or a process list. Read from the recording when it was added (``pipeline.typed_into``)."""
    meta = (ann or {}).get("meta")
    said = meta.get("inside") if isinstance(meta, dict) else None
    if not isinstance(said, str) or not said.strip():
        return ""
    by = meta.get("inside_from")
    reader = f" <span class=muted>Read from the recording by <span class='m tool nw'>{escape(str(by))}</span>.</span>" if by else ""
    return f"<p class=inside>While it ran: {escape(said)}.{reader}</p>"


def render_detail(file: str, s, events: list[dict], mistakes: set[str], fixes: set[str], csrf: str, author: str,
                  scrubbed: bool = True, opened: bool = False, position: tuple[int, int] | None = None) -> str:
    """One step. When the session was never scrubbed, its output, diff and correction form are withheld.
    ``position`` is (which step this is, how many there are), for the line under the heading."""
    ev = s.ev
    head = ('<span class="chip bad">mistake</span>' if ev["id"] in mistakes
            else '<span class="chip ok">fix</span>' if ev["id"] in fixes else "")
    at = f"<span class=m>{float(ev.get('t') or 0):.1f}s</span>"
    nth = f"Step {position[0]} of {position[1]}, at" if position else "At"
    if s.kind == "command":
        code = ev.get("exit_code")
        # an imported recording has no exit status: a .cast file holds what was printed, not how a command ended
        ended = ("exit status not recorded" if code is None
                 else f"exit <span class='m {'bad' if code not in (0, 130) else 'ok'}'>{escape(str(code))}</span>")
        took = ev.get("duration")
        if isinstance(took, (int, float)) and not isinstance(took, bool) and took >= 0:
            at += f", took <span class=m>{took:.1f}s</span>"
        meta = f"<p class=muted>{nth} {at} in <code>{escape(str(ev.get('cwd') or '?'))}</code>, {ended}</p>"
        meta += _inside(s.ann) if scrubbed else ""
        out = ev.get("output") or ""
        trunc = "<p class=muted>Output was truncated at capture time.</p>" if ev.get("output_truncated") else ""
        body = (f"<pre class=term>$ {escape(str(ev.get('command', '')))}\n{escape(out)}</pre>{trunc}" if out
                else f"<pre class=term>$ {escape(str(ev.get('command', '')))}</pre><p class=muted>No output was recorded.</p>")
    else:
        config = ", a configuration file" if ev.get("is_config") is True else ""
        meta = (f"<p class=muted>{nth} {at}, {escape(str(ev.get('change', '')))} "
                f"<code>{escape(str(ev.get('path', '')))}</code> with {escape(str(ev.get('tool') or '?'))}{config}</p>")
        body = f"<pre class=term>{_diff(ev.get('diff') or '(binary or too large to diff)')}</pre>"
    if not scrubbed:
        what = "output" if s.kind == "command" else "diff"
        body = (f"<pre class=term>$ {escape(str(ev.get('command', '')))}</pre>" if s.kind == "command" else "")
        body += f"<p class='muted withheld'>The {what} is hidden: this session was not scrubbed.</p>"
    if s.ann is None:
        tags = "<p class=muted>No tags on this step yet: no tagger has labelled it.</p>"
    elif not scrubbed:  # corrections can't be stored in an unscrubbed session (understanding.review refuses)
        tags = _tags(s.ann) + _earlier(events, s.ann) + _history(events, s.ann["id"])
    else:
        tags = (_tags(s.ann) + _earlier(events, s.ann) + _correction_form(file, s.ann, csrf, author, opened)
                + _history(events, s.ann["id"]))
    # the heading closes before the chip: a chip is a state beside the heading, not a word in it
    body += _explanations(events, ev["id"])
    return (f"<section id=detail><h2>Step {escape(ev['id'])} </h2>{head}{meta}{body}"
            f"<h3 class=gap>Tags</h3>{tags}</section>")


def _retag(file: str, events: list[dict], csrf: str, model: str) -> str:
    """A button for each tagger that could tag this session again (KAN-154), or nothing."""
    from .pages import current_annotations
    from .pipeline import retag_choices, tag_form

    current = current_annotations(events)
    # a reviewed step keeps its tags whatever is pressed, so the choice depends on who tagged the others
    open_steps = sorted({a["model"] for a in current if isinstance(a.get("model"), str) and not a.get("reviewed")})
    choices = retag_choices(open_steps, model) if open_steps else []
    if not choices:
        return ""
    buttons = " or ".join(tag_form(file, csrf, tagger, label, "quiet", back="review") for tagger, label in choices)
    # a div, not a p: a form inside a paragraph ends the paragraph
    return f"<div class=retag>{buttons}</div>"


RECEIPT = {
    "stored": "Stored. The recording was scrubbed in memory, then tagged; only this scrubbed session was written.",
    "existed": ("This recording was added before, and this is that session. Nothing was written: the file may hold "
                "tags and corrections added since."),
    "recorded": "Saved. Each command was scrubbed as it ended, and the session was tagged when the recording stopped.",
}


def next_to_review(path: Path, after: str | None) -> str | None:
    """The next step, in recorded order after ``after``, whose tags nobody has checked; then any earlier
    one; None when every tagged step has been checked."""
    from .pages import current_annotations

    try:
        _, events = read_session(path)
    except Exception:
        return None
    open_steps = [a["target"] for a in current_annotations(events) if not a.get("reviewed")]
    order = [e.get("id") for e in events if e.get("type") in ("command", "file_edit")]
    open_steps.sort(key=lambda t: order.index(t) if t in order else len(order))
    if after in order:
        later = [t for t in open_steps if t in order and order.index(t) > order.index(after)]
        if later:
            return later[0]
    return open_steps[0] if open_steps else None


def render_review(path: Path, step: str | None = None, *, csrf: str = "", author: str = "",
                  saved: bool = False, problem: str | None = None, name: str | None = None,
                  tagged: bool = False, model: str = "", added: str | None = None, chat_result=None) -> str:
    """The whole screen. ``step`` is an event id; an unknown one shows the first step and says so.

    ``name`` is the session's name in the URL (its path inside the sessions folder); default: the file name.
    ``tagged`` says the session was just tagged from this screen; ``model`` is the local model's name
    when the router answers, which adds it as a tagger to choose. ``added`` says how the session just
    arrived (``stored``, ``existed`` or ``recorded``), so the page can say what was done to it.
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
    if added in RECEIPT:
        empty = " Nothing was run in the recorded terminal, so it holds no commands." if not steps else ""
        notes += f"<div class=note>{RECEIPT[added]}{empty}</div>"
    if saved:
        notes += "<div class=note>Saved.</div>"
    if tagged:
        notes += ("<div class=note>Tagged. Each step shows its new tags; any tags it had before are under "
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
    requested_step = step
    # A command that edited a file is shown as its edit step (as in the post-mortems), so a link to the command
    # (a Search result, say) opens that edit.
    edit_of = {s.ev.get("command_id"): s.ev["id"] for s in steps if s.kind == "file_edit" and s.ev.get("command_id")}
    step = edit_of.get(step, step)
    if step is not None and step not in by_id:
        notes += f"<div class=err>Step {escape(step)} is not in this session; showing the first step instead.</div>"
        step = None
    if step is None and steps:
        first_mistake = next((s for s in steps if s.ev["id"] in mistakes), None)
        step = (first_mistake or steps[0]).ev["id"]
    order = [s.ev["id"] for s in steps]
    detail = (render_detail(file, by_id[step], evs, mistakes, fixes, csrf, author, scrubbed, opened=bool(problem),
                            position=(order.index(step) + 1, len(order))) if step
              else "<section><p class=muted>Nothing to review yet.</p></section>")
    from .pipeline import tag_buttons
    from .session_chat import panel

    untagged = scrubbed and not any(s.ann is not None for s in steps)
    head = session_head(path, file, "review", tag_buttons(file, csrf, model, back="review") if untagged else "", notes)
    counts = (f"{plural(len(steps), 'step')}, <span class=bad>{plural(len(mistakes), 'mistake')}</span>, "
              f"<span class=ok>{plural(len(fixes), 'fix', 'fixes')}</span>")
    body = (f"{head}{_retag(file, evs, csrf, model) if scrubbed else ''}"
            f"<div class=review><div id=steps><p class=lead>{counts}</p>{render_tree(file, steps, step, mistakes, fixes)}</div>"
            f"{detail}</div>{_incidents(file, reports)}{_file_part(file)}"
            f"{panel(file, csrf, step if edit_of.get(requested_step, requested_step) == step else None, chat_result, enabled=scrubbed)}")
    return page(str(h.get("id", "Session")), "home", body)


def _file_part(file: str) -> str:
    """The session file itself (KAN-168): download it, or delete it after a confirmation page."""
    base = f"/session/{quote(file)}"
    return ("<h2 class=part>Session file</h2><p class=actions>"
            f'<a class="button secondary small" href="{escape(base + "/download", quote=True)}" download>Download</a> '
            f'<a class="button secondary small" href="{escape(base + "/delete", quote=True)}">Delete…</a></p>')


def render_delete(path: Path, file: str, *, csrf: str, problem: str | None = None) -> str:
    """Are you sure? What deleting removes, with the one button that does it and a way back (KAN-168)."""
    try:
        h, evs = read_session(path)
    except (OSError, ValueError):
        h, evs = {}, []
    sid = str(h.get("id") or file)
    commands = sum(e.get("type") == "command" for e in evs)
    corrections = sum(e.get("type") == "correction" for e in evs)
    cast = path.with_name(path.name.removesuffix(".events.jsonl") + ".cast")
    also = " and its scrubbed recording (<code>.cast</code>)" if cast.is_file() else ""
    lost = f", and the {plural(corrections, 'correction')} people made to its tags" if corrections else ""
    back = f"/session/{quote(file)}"
    body = (f"{crumbs(('Sessions', '/'), (sid, back), ('Delete', None))}<h1>Delete {escape(sid)}?</h1>"
            + (f"<div class=err>{escape(problem)}</div>" if problem else "")
            + f"<p>This removes the session file{also} from the session folder: "
            f"{plural(commands, 'command')}, their tags{lost}. It can't be undone. Download it first to keep a copy.</p>"
            f'<form method=post action="{escape(back + "/delete", quote=True)}" class=actions>'
            f'<input type=hidden name=csrf value="{escape(csrf, quote=True)}">'
            f'<button class=danger>Delete session</button> '
            f'<a class="button secondary" href="{escape(back + "/download", quote=True)}" download>Download</a> '
            f'<a class="button secondary" href="{escape(back, quote=True)}">Keep it</a></form>')
    return page(f"Delete {sid}", "home", body)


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
                      f'<div class=muted>{inline_code((r.get("summary") or {}).get("text") or "")}</div></li>')
    pm = escape(f"/generate?session={quote(file)}&kind=postmortem", quote=True)
    return (f"<h2 class=part>Incidents</h2><ul class=plain>{''.join(items)}</ul>"
            f'<p class=gap><a href="{pm}">Full post-mortem</a></p>')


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
