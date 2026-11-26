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

from .ask import KINDS, Detail, Document, Listing
from .pages import crumbs, page, plural

PAGE = 50
LABEL = {"terminal_event": "Command", "file_edit": "File edit", "document": "Document"}
PLURAL = {"terminal_event": "Commands", "file_edit": "File edits", "document": "Document sections"}

EXPLORE_CSS = """
form.filter{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center;margin:0 0 16px}
form.filter input[type=text]{flex:1 1 220px}
form.filter label{margin:0;white-space:nowrap}
table.records td:first-child{color:var(--muted);white-space:nowrap}
@media (min-width:721px){table.records td:nth-child(2){overflow-wrap:anywhere;min-width:280px}
table.records td:nth-child(3),table.records td:nth-child(4){white-space:nowrap}}
p.pager{display:flex;gap:16px;align-items:baseline;margin:12px 0 0;color:var(--muted)}
dl.fields{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:6px 16px;margin:0 0 20px}
dl.fields dt{color:var(--muted);font:13px ui-monospace,monospace;padding-top:2px}
dl.fields dd{margin:0;overflow-wrap:anywhere}
pre.text{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 14px;max-height:560px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere}
.doc{max-width:76ch}
.doc .part{padding:2px 0 2px 14px;margin:0 0 18px -16px;border-left:2px solid transparent;scroll-margin-top:16px}
.doc .part:target{border-left-color:var(--accent);background:color-mix(in srgb,var(--accent) 7%,transparent)}
.doc h2{font-size:17px;margin:0 0 6px}.doc h3{font-size:15px;margin:12px 0 4px}
.doc p{margin:0 0 10px}.doc ul{margin:0 0 10px;padding-left:22px}
.doc pre{background:var(--card);border:1px solid var(--line);border-radius:6px;padding:10px 12px;margin:0 0 10px;overflow:auto;white-space:pre}
.doc pre.plain{white-space:pre-wrap;overflow-wrap:anywhere}
"""


def _query(kind: str, session: str, mistakes: bool, contains: str, **extra) -> str:
    """The list's address for these filters; empty filters are left out."""
    fields = {"kind": kind, "session": session, "mistakes": "1" if mistakes else "", "q": contains, **extra}
    kept = {k: v for k, v in fields.items() if v not in ("", None, 0)}
    return "/explore" + ("?" + urlencode(kept) if kept else "")


def _outcome(row) -> str:
    bits = []
    if row.exit_code not in (0, None):
        bits.append(f'<span class=bad>exit {row.exit_code}</span>')
    if row.mistake:
        bits.append(f'<span class=bad>{escape(row.mistake.replace("_", " "))}</span>')
    return " · ".join(bits)


def render_records(listing: Listing, kind: str = "", session: str = "", mistakes: bool = False, contains: str = "",
                   offset: int = 0, has_docs: bool = False) -> str:
    total_all = sum(listing.counts.values())
    kinds = [("", "All", total_all)] + [(k, PLURAL[k], listing.counts.get(k, 0)) for k in KINDS]
    tabs = "".join(
        f'<a href="{escape(_query(k, session, mistakes, contains), quote=True)}" class="{"on" if k == kind else ""}">'
        f"{label}<span>{count}</span></a>" for k, label, count in kinds)
    options = "".join(f'<option value="{escape(s, quote=True)}"{" selected" if s == session else ""}>{escape(s)}</option>'
                      for s in listing.sessions)
    what = "every command, file edit and document section" if has_docs else "every command and file edit"
    body = (f"<style>{EXPLORE_CSS}</style><h1>Records</h1>"
            f"<p class=sub>What search has to work with: {what}, one record each. "
            "A step marked as showing a secret is never stored.</p>"
            f"<nav class=tabs aria-label=Kind>{tabs}</nav>"
            '<form class=filter method=get action="/explore">'
            + (f'<input type=hidden name=kind value="{escape(kind, quote=True)}">' if kind else "")
            + f'<select name=session aria-label=Session><option value="">Any session</option>{options}</select>'
            f'<input type=text name=q value="{escape(contains, quote=True)}" maxlength=200 placeholder="Contains this text" aria-label="Contains this text">'
            f'<label><input type=checkbox name=mistakes value=1{" checked" if mistakes else ""}> Mistakes only</label>'
            "<button>Filter</button></form>")
    if not total_all:
        return page("Records", "explore", body + "<p class=muted>Nothing is indexed yet. Record a terminal or add a "
                    'recording on the <a href="/#add">Sessions</a> page.</p>')
    if not listing.rows:
        clear = _query("", "", False, "")
        return page("Records", "explore", body + f'<p class=muted>No record matches. <a href="{clear}">Clear the filters</a>.</p>')
    trs = []
    for r in listing.rows:
        open_it = f"/explore?id={quote(r.record_id)}"
        title = escape(r.title) if r.kind == "document" else f"<code>{escape(r.title)}</code>"
        summary = f"<div class=sub>{escape(r.summary)}</div>" if r.summary else ""
        place, _, when = r.where.partition(", ")
        where = f'<a href="{escape(r.href, quote=True)}">{escape(place)}</a>' if r.href else escape(place)
        where += f"<div class=sub>{escape(when)}</div>" if when else ""
        trs.append(f'<tr><td>{LABEL.get(r.kind, "Record")}</td><td><a href="{escape(open_it, quote=True)}">{title}</a>{summary}</td>'
                   f'<td data-label="From"><div>{where}</div></td>'
                   + (f'<td data-label="Outcome"><div>{_outcome(r)}</div></td>' if _outcome(r) else "<td></td>") + "</tr>")
    last = offset + len(listing.rows)
    pager = [f"{offset + 1} to {last} of {listing.total}"]
    if offset > 0:
        pager.append(f'<a href="{escape(_query(kind, session, mistakes, contains, offset=max(0, offset - PAGE)), quote=True)}">Previous</a>')
    if last < listing.total:
        pager.append(f'<a href="{escape(_query(kind, session, mistakes, contains, offset=last), quote=True)}">Next</a>')
    body += ("<div class=wrap><table class='records stack'><tr class=head><th>Kind</th><th>Record</th><th>From</th><th>Outcome</th></tr>"
             + "".join(trs) + "</table></div><p class=pager>" + "".join(f"<span>{p}</span>" for p in pager) + "</p>")
    return page("Records", "explore", body)


def _value(value) -> str:
    """A stored field as text: plain for a simple value, JSON for a list or an object."""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return "" if value is None else str(value)


def render_record(detail: Detail | None) -> str:
    back = crumbs(("Records", "/explore"), ("One record", None))
    if detail is None:
        return page("Not found", "explore", back + "<h1>No such record</h1><p class=muted>It may have been removed "
                    "since the list was loaded: sessions are re-read when their files change.</p>")
    row = detail.row
    fields = [("id", row.record_id), ("source", row.kind)]
    fields += [(key, _value(value)) for key, value in detail.metadata.items() if value not in ("", None, [], {})]
    rows = "".join(f"<dt>{escape(str(k))}</dt><dd>{escape(v)}</dd>" for k, v in fields)
    title = escape(row.title) if row.kind == "document" else f"<code>{escape(row.title)}</code>"
    opens = "Open the whole document" if row.kind == "document" else "Open this step in Session review"
    step = f'<p><a href="{escape(row.href, quote=True)}">{opens}</a></p>' if row.href else ""
    body = (f"<style>{EXPLORE_CSS}</style>{back}<h1>{title}</h1><p class=sub>{LABEL.get(row.kind, 'Record')} from "
            f"{escape(row.where)}.{' ' + _outcome(row) if _outcome(row) else ''}</p>{step}"
            f"<h2 class=part>Stored fields</h2><dl class=fields>{rows}</dl>"
            "<h2 class=part>Indexed text</h2><p class=sub>What keyword search matches against, in full.</p>"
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
    back = crumbs(("Records", "/explore?kind=document"), ("Document", None))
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
    body = (f"<style>{EXPLORE_CSS}</style>{back}<h1>{escape(doc.path)}</h1>"
            f"<p class=sub>The document as search read it: {plural(len(doc.sections), 'section')}, in the file's order. "
            "The section a result came from is marked.</p>"
            f"<div class=doc>{''.join(parts)}</div>")
    return page(doc.path[-60:] or "Document", "explore", body)
