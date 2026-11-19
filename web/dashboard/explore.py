"""Records screen (KAN-23): the search index as a table you can page through and filter.

Ask answers a question; this screen shows what Ask has to work with. Every command, file edit and
document section that search can return is one record (``knowledge/search/records.py``). The list
can be narrowed by kind, session, mistakes only, and text the record contains; a record opens to
its full text and every stored field.

Pure functions: data in, HTML out, everything escaped. The data comes from ``Asker.browse`` and
``Asker.record`` in ask.py, so this screen and Ask always read the same index. A step tagged as
showing a secret is never stored in the index, so it is never listed here either.
"""

from __future__ import annotations

import json
from html import escape
from urllib.parse import quote, urlencode

from .ask import KINDS, Detail, Listing
from .pages import page

PAGE = 50
LABEL = {"terminal_event": "Command", "file_edit": "File edit", "document": "Document"}
PLURAL = {"terminal_event": "Commands", "file_edit": "File edits", "document": "Document sections"}

EXPLORE_CSS = """
nav.kinds{display:flex;flex-wrap:wrap;gap:4px 20px;margin:0 0 16px}
nav.kinds a{text-decoration:none;color:var(--muted);padding-bottom:2px;border-bottom:2px solid transparent}
nav.kinds a.on{color:var(--fg);font-weight:600;border-bottom-color:var(--fg)}
nav.kinds a span{font-variant-numeric:tabular-nums;margin-left:4px;font-weight:400;color:var(--muted)}
form.filter{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center;margin:0 0 16px}
form.filter select,form.filter input[type=text]{font:inherit;padding:6px 8px;border-radius:6px;border:1px solid var(--line);background:var(--card);color:var(--fg);min-width:0;max-width:100%}
form.filter input[type=text]{flex:1 1 220px}
form.filter label{margin:0;white-space:nowrap}
table.records td:first-child{color:var(--muted);white-space:nowrap}
table.records{min-width:660px}table.records td:nth-child(2){overflow-wrap:anywhere;min-width:280px}
table.records td:nth-child(3),table.records td:nth-child(4){white-space:nowrap}
table.records .sub{color:var(--muted);font-size:13px}
p.pager{display:flex;gap:16px;align-items:baseline;margin:12px 0 0;color:var(--muted)}
h2.part{font-size:17px;margin:28px 0 8px}
dl.fields{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:6px 16px;margin:0 0 20px}
dl.fields dt{color:var(--muted);font:13px ui-monospace,monospace;padding-top:2px}
dl.fields dd{margin:0;overflow-wrap:anywhere}
pre.text{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 14px;max-height:560px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere}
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
            f"<nav class=kinds aria-label=Kind>{tabs}</nav>"
            '<form class=filter method=get action="/explore">'
            + (f'<input type=hidden name=kind value="{escape(kind, quote=True)}">' if kind else "")
            + f'<select name=session aria-label=Session><option value="">Any session</option>{options}</select>'
            f'<input type=text name=q value="{escape(contains, quote=True)}" maxlength=200 placeholder="Contains this text" aria-label="Contains this text">'
            f'<label><input type=checkbox name=mistakes value=1{" checked" if mistakes else ""}> Mistakes only</label>'
            "<button>Filter</button></form>")
    if not total_all:
        return page("Records", "explore", body + "<p class=muted>Nothing is indexed yet. Add a recording on the "
                    '<a href="/pipeline#add">Pipeline</a> page.</p>')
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
                   f"<td>{where}</td><td>{_outcome(r)}</td></tr>")
    last = offset + len(listing.rows)
    pager = [f"{offset + 1} to {last} of {listing.total}"]
    if offset > 0:
        pager.append(f'<a href="{escape(_query(kind, session, mistakes, contains, offset=max(0, offset - PAGE)), quote=True)}">Previous</a>')
    if last < listing.total:
        pager.append(f'<a href="{escape(_query(kind, session, mistakes, contains, offset=last), quote=True)}">Next</a>')
    body += ("<div class=wrap><table class=records><tr><th>Kind</th><th>Record</th><th>From</th><th>Outcome</th></tr>"
             + "".join(trs) + "</table></div><p class=pager>" + "".join(f"<span>{p}</span>" for p in pager) + "</p>")
    return page("Records", "explore", body)


def _value(value) -> str:
    """A stored field as text: plain for a simple value, JSON for a list or an object."""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return "" if value is None else str(value)


def render_record(detail: Detail | None) -> str:
    back = '<p><a href="/explore">Back to all records</a></p>'
    if detail is None:
        return page("Not found", "explore", back + "<h1>No such record</h1><p class=muted>It may have been removed "
                    "since the list was loaded: sessions are re-read when their files change.</p>")
    row = detail.row
    fields = [("id", row.record_id), ("source", row.kind)]
    fields += [(key, _value(value)) for key, value in detail.metadata.items() if value not in ("", None, [], {})]
    rows = "".join(f"<dt>{escape(str(k))}</dt><dd>{escape(v)}</dd>" for k, v in fields)
    title = escape(row.title) if row.kind == "document" else f"<code>{escape(row.title)}</code>"
    step = (f'<p><a href="{escape(row.href, quote=True)}">Open this step in Session review</a></p>' if row.href else "")
    body = (f"<style>{EXPLORE_CSS}</style>{back}<h1>{title}</h1><p class=sub>{LABEL.get(row.kind, 'Record')} from "
            f"{escape(row.where)}.{' ' + _outcome(row) if _outcome(row) else ''}</p>{step}"
            f"<h2 class=part>Stored fields</h2><dl class=fields>{rows}</dl>"
            "<h2 class=part>Indexed text</h2><p class=sub>What keyword search matches against, in full.</p>"
            f"<pre class=text>{escape(detail.text)}</pre>")
    return page(row.title[:60] or "Record", "explore", body)
