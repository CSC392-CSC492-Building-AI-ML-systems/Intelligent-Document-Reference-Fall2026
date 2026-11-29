"""Records screen (KAN-23) and the document page (KAN-154): the search index as a table you can page
through and filter, and one document shown whole.

Ask answers a question; this screen shows what Ask has to work with. Every command, file edit and
document section that search can return is one record (``knowledge/search/records.py``). The list
can be narrowed by kind, session, mistakes only, and text the record contains; a record opens to
its full text and every stored field.

Pure functions: data in, HTML out, everything escaped. The data comes from ``Asker.browse`` and
``Asker.record`` in ask.py, so this screen and Ask always read the same index. A step tagged as
showing a secret is never stored in the index, so it is never listed here either.

A document result on Ask or Records opens the document page: every indexed section of that file, in
order, with the section the result came from marked. The text is the index's own, so the page shows
what search read; Markdown is shown as headings, paragraphs, lists and code, and nothing in it runs.
"""

from __future__ import annotations

import json
import re
from html import escape
from urllib.parse import quote, urlencode

from .ask import KINDS, SORTS, Detail, Document, Listing
from .pages import crumbs, inline_code, page, plural, search_form

PAGE = 50
LABEL = {"terminal_event": "Command", "file_edit": "File edit", "document": "Document"}
PLURAL = {"terminal_event": "Commands", "file_edit": "File edits", "document": "Documents"}



COLUMNS = (("kind", "Kind"), ("record", "Record"), ("from", "From"), ("outcome", "Outcome"))
DIRECTION = {"kind": ("A to Z", "Z to A"), "record": ("A to Z", "Z to A"), "from": ("A to Z", "Z to A"),
             "outcome": ("problems first", "problems last")}


def sort_text(sort: list[tuple[str, bool]]) -> str:
    return ",".join(("-" if desc else "") + key for key, desc in sort)


def _clicked(sort: list[tuple[str, bool]], key: str) -> list[tuple[str, bool]]:
    """A header click: the sorted column flips; a new one sorts first if nothing is sorted, else becomes
    "then by" (two levels at most)."""
    for i, (k, desc) in enumerate(sort):
        if k == key:
            return [(kk, (not d) if j == i else d) for j, (kk, d) in enumerate(sort)]
    return [(key, False)] if not sort else [sort[0], (key, False)]


def _query(kind: str, session: str, mistakes: bool, contains: str, **extra) -> str:
    """The list's address for these filters; empty filters are left out. The list is the Search screen with an
    empty box, so the address is /ask; ``contains`` only comes from an old Records link."""
    fields = {"kind": kind, "session": session, "mistakes": "1" if mistakes else "", "contains": contains, **extra}
    kept = {k: v for k, v in fields.items() if v not in ("", None, 0)}
    return "/ask" + ("?" + urlencode(kept) if kept else "")


def _outcome(row) -> str:
    bits = []
    if row.exit_code not in (0, None):
        bits.append(f'<span class=bad>exit {row.exit_code}</span>')
    if row.mistake:
        bits.append(f'<span class=bad>{escape(row.mistake.replace("_", " "))}</span>')
    return ", ".join(bits)


def render_records(listing: Listing, kind: str = "", session: str = "", mistakes: bool = False, contains: str = "",
                   offset: int = 0, has_docs: bool = False, sort: list[tuple[str, bool]] | None = None) -> str:
    sort = [(k, d) for k, d in (sort or []) if k in SORTS]
    order = sort_text(sort)
    q = lambda **kw: _query(kind, session, mistakes, contains, **{"sort": order, **kw})  # noqa: E731
    total_all = sum(listing.counts.values())
    kinds = [("", "All", total_all)] + [(k, PLURAL[k], listing.counts.get(k, 0)) for k in KINDS]
    tabs = "".join(
        f'<a href="{escape(_query(k, session, mistakes, contains, sort=order), quote=True)}" class="{"on" if k == kind else ""}"'
        f'{" aria-current=true" if k == kind else ""}>{label}<span>{count}</span></a>' for k, label, count in kinds)
    tabs += (f'<a class="only{" on" if mistakes else ""}"{" aria-current=true" if mistakes else ""} '
             f'href="{escape(_query(kind, session, not mistakes, contains, sort=order), quote=True)}">Only mistakes</a>')
    options = "".join(f'<option value="{escape(s, quote=True)}"{" selected" if s == session else ""}>{escape(s)}</option>'
                      for s in listing.sessions)
    keep = ((f'<input type=hidden name=kind value="{escape(kind, quote=True)}">' if kind else "")
            + ('<input type=hidden name=mistakes value=1>' if mistakes else "")
            + (f'<input type=hidden name=sort value="{escape(order, quote=True)}">' if order else "")
            + (f'<input type=hidden name=contains value="{escape(contains, quote=True)}">' if contains else ""))
    picker = f'<select name=session aria-label=Session><option value="">Any session</option>{options}</select>'
    body = ("<h1>Search</h1>" + search_form(extra=picker + keep)
            + f"<nav class=kinds aria-label=Show>{tabs}</nav>")
    if not total_all:
        return page("Search", "ask", body + "<p class=muted>Nothing is recorded yet. Record a terminal or add a "
                    'recording on the <a href="/#add">Sessions</a> page.</p>')
    if not listing.rows:
        clear = _query("", "", False, "")
        return page("Search", "ask", body + f'<p class=muted>Nothing matches these filters. <a href="{clear}">Clear the filters</a>.</p>')
    trs = []
    for r in listing.rows:
        open_it = f"/explore?id={quote(r.record_id)}"
        title = escape(r.title) if r.kind == "document" else f"<code>{escape(r.title)}</code>"
        # a rule tagger's summary can be nothing but the command again: the title already says it
        repeats = r.summary and r.summary.strip() in (f"Ran `{r.title}`.", f"`{r.title}`")
        summary = f"<div class=sub>{inline_code(r.summary)}</div>" if r.summary and not repeats else ""
        place, _, when = r.where.partition(", ")
        where = f'<a href="{escape(r.href, quote=True)}">{escape(place)}</a>' if r.href else escape(place)
        where += f"<div class=sub>{escape(when)}</div>" if when else ""
        trs.append(f'<tr><td>{LABEL.get(r.kind, "Record")}</td><td><a href="{escape(open_it, quote=True)}">{title}</a>{summary}</td>'
                   f'<td data-label="From"><div>{where}</div></td>'
                   + (f'<td data-label="Outcome"><div>{_outcome(r)}</div></td>' if _outcome(r) else '<td class="muted none">—</td>') + "</tr>")
    last = offset + len(listing.rows)
    pager = [f"{offset + 1} to {last} of {listing.total}"]
    if offset > 0:
        pager.append(f'<a href="{escape(q(offset=max(0, offset - PAGE)), quote=True)}">Previous</a>')
    if last < listing.total:
        pager.append(f'<a href="{escape(q(offset=last), quote=True)}">Next</a>')
    names = dict(COLUMNS)
    parts = [f'<span class=pill>{"then " if i else ""}<b>{names[k]}</b> {DIRECTION[k][d]}'
             f'<a href="{escape(q(sort=sort_text([s for s in sort if s[0] != k])), quote=True)}" '
             f'aria-label="Stop sorting by {names[k]}">×</a></span>' for i, (k, d) in enumerate(sort)]
    line = ("<p class=sorted>Sorted by " + " ".join(parts)
            + f' <a href="{escape(q(sort=""), quote=True)}">Reset to default</a></p>' if sort
            else "<p class=sorted>Sorted by default</p>")

    def th(key: str, label: str) -> str:
        now = dict(sort).get(key)
        arrow = "" if now is None else (" ↓" if now else " ↑")
        level = "" if now is None or len(sort) < 2 else f"<sup>{[k for k, _ in sort].index(key) + 1}</sup>"
        state = "" if now is None else f' aria-sort="{"descending" if now else "ascending"}"'
        return (f'<th{state}><a class=sort href="{escape(q(sort=sort_text(_clicked(sort, key))), quote=True)}">'
                f"{label}{arrow}{level}</a></th>")

    body += (line + "<div class=wrap><table class='records stack'><tr class=head>"
             + "".join(th(k, label) for k, label in COLUMNS) + "</tr>"
             + "".join(trs) + "</table></div><p class=pager>" + "".join(f"<span>{p}</span>" for p in pager) + "</p>")
    return page("Search", "ask", body)


def _value(value) -> str:
    """A stored field as text: plain for a simple value, JSON for a list or an object."""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return "" if value is None else str(value)


def render_record(detail: Detail | None) -> str:
    back = crumbs(("Search", "/ask"), ("One record", None))
    if detail is None:
        return page("Not found", "explore", back + "<h1>No such record</h1><p class=muted>It may have been removed "
                    "since the list was loaded: sessions are re-read when their files change.</p>")
    row = detail.row
    fields = [("id", row.record_id), ("source", row.kind)]
    fields += [(key, _value(value)) for key, value in detail.metadata.items() if value not in ("", None, [], {})]
    rows = "".join(f"<dt>{escape(str(k))}</dt><dd>{escape(v)}</dd>" for k, v in fields)
    title = escape(row.title) if row.kind == "document" else f"<code>{escape(row.title)}</code>"
    opens = "Open the whole document" if row.kind == "document" else "Open this step in its session"
    step = f'<p><a href="{escape(row.href, quote=True)}">{opens}</a></p>' if row.href else ""
    body = (f"{back}<h1>{title}</h1><p class=sub>{LABEL.get(row.kind, 'Record')} from "
            f"{escape(row.where)}.{' ' + _outcome(row) if _outcome(row) else ''}</p>{step}"
            f"<h2 class=part>Stored fields</h2><dl class=fields>{rows}</dl>"
            "<h2 class=part>Indexed text</h2>"
            f"<pre class=text>{escape(detail.text)}</pre>")
    return page(row.title[:60] or "Record", "explore", body)


# -- the document page (KAN-154) -------------------------------------------------------------------

_INLINE_CODE = re.compile(r"`([^`]+)`")
_BOLD = re.compile(r"\*\*([^*]+)\*\*")
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*)$")


def _inline(text: str) -> str:
    """One line of Markdown as HTML: escaped first, then `code` and **bold** marked."""
    return _BOLD.sub(r"<b>\1</b>", _INLINE_CODE.sub(r"<code>\1</code>", escape(text)))


def _block(lines: list[str]) -> str:
    return "<pre>" + escape("\n".join(lines)) + "</pre>"


def prose(text: str) -> str:
    """A Markdown section as headings, paragraphs, lists and code blocks. Everything is escaped before a
    tag is added, links stay text, and a table or anything else unrecognised is shown as typed."""
    out: list[str] = []
    para: list[str] = []
    items: list[str] = []
    code: list[str] | None = None

    def flush() -> None:
        if para:
            if para[0].lstrip().startswith("|"):  # a table: keep its columns as typed
                out.append(_block(para))
            else:
                out.append("<p>" + _inline(" ".join(line.strip() for line in para)) + "</p>")
            para.clear()
        if items:
            out.append("<ul>" + "".join(f"<li>{_inline(i)}</li>" for i in items) + "</ul>")
            items.clear()

    for line in text.splitlines():
        if code is not None:
            if line.strip().startswith("```"):
                out.append(_block(code))
                code = None
            else:
                code.append(line)
            continue
        if line.strip().startswith("```"):
            flush()
            code = []
            continue
        heading, item = _HEADING.match(line), _ITEM.match(line)
        if not line.strip():
            flush()
        elif heading:
            flush()
            out.append(f"<h3>{_inline(heading.group(2))}</h3>")
        elif item:
            if para:
                flush()
            items.append(item.group(1))
        elif items and line.startswith((" ", "\t")):  # an item that runs on to the next line
            items[-1] += " " + line.strip()
        else:
            if items:
                flush()
            para.append(line)
    if code is not None:  # a fence that never closed
        out.append(_block(code))
    flush()
    return "".join(out)


def render_document(doc: Document | None) -> str:
    """Every indexed section of one document. A link from a result ends in ``#c<n>``, which marks that section."""
    back = crumbs(("Search", "/ask"), ("Document", None))
    if doc is None:
        return page("Not found", "explore", back + "<h1>No such document</h1><p class=muted>It may have been removed "
                    "from the documents folder since the list was loaded.</p>")
    markdown = doc.file_type in ("md", "markdown")
    parts = []
    for number, _heading, text in doc.sections:
        if markdown:
            first, _, rest = text.partition("\n")
            named = _HEADING.match(first)
            # a section's first indexed line is its heading; the later pieces of a long section have none
            inner = (f"<h2>{_inline(named.group(2))}</h2>" + prose(rest)) if named else prose(text)
        else:
            inner = f"<pre class=plain>{escape(text)}</pre>"
        parts.append(f'<div class=part id="c{int(number)}">{inner}</div>')
    body = (f"{back}<h1>{escape(doc.path)}</h1>"
            f"<div class=doc>{''.join(parts)}</div>")
    return page(doc.path[-60:] or "Document", "explore", body)
