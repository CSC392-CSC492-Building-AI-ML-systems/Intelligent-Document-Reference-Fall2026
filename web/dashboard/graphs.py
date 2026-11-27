"""Session graphs screen (KAN-152): a session's events as a timeline, a goal map and bar charts.

Pure functions: data in, HTML out (everything escaped). No JavaScript and no chart library (the
dashboard's CSP forbids scripts): every graph is SVG drawn here, and the interaction is what a page
can do without a script. A mark is a link to its step in Session review, its tooltip is an SVG
``<title>``, hover and focus are CSS, and the filters are links that reload the page.

What counts as a mistake, a fix and an incident comes from Session review's own helpers, which use
the post-mortem generator's step logic (``artifacts.postmortem``), so the graphs, the review screen
and the post-mortems always agree. Terminal output and diffs are never drawn: a tooltip holds the
command or the edited path, which Session review's tree shows too.
"""

from __future__ import annotations

from collections import Counter
from html import escape
from pathlib import Path
from urllib.parse import quote, urlencode

from contracts import parse_evidence_id, validate_session
from contracts.annotation_v1 import goal_tree
from contracts.events import finite

from .pages import _dur, crumbs, page, plural, session_head
from .review import _steps, highlights, incidents, is_scrubbed

SHOWS = {"all": "All steps", "mistakes": "Mistakes", "fixes": "Fixes", "edits": "File edits"}
AXES = {"time": "Clock time", "order": "Step order"}
UNTAGGED = "-"  # the tool filter's key for steps with no tool tag; a real tool name never starts with "-"

GRAPH_CSS = """
.filters{display:flex;gap:var(--space-xs) var(--space-lg);flex-wrap:wrap;align-items:baseline;margin-bottom:var(--space-md)}
.filters span.group{display:inline-flex;gap:var(--space-xs);flex-wrap:wrap;align-items:baseline}
.filters a{padding:var(--space-3xs) var(--space-sm);border:1px solid var(--color-rule-2);border-radius:var(--radius-pill);color:var(--color-ink-2);font-size:var(--text-sm);text-decoration:none;white-space:nowrap}
.filters a.on{border-color:var(--color-accent-line);color:var(--color-ink)}
.filters a:hover{border-color:var(--color-edge);color:var(--color-ink)}
svg.graph{display:block;max-width:100%;height:auto;font-family:var(--font-body);font-size:var(--text-xs)}
svg.graph text{fill:var(--color-ink)}svg.graph text.q{fill:var(--color-muted)}svg.graph .grid{stroke:var(--color-rule);stroke-width:1}
svg.graph .m{fill:var(--color-cool);stroke:var(--color-paper-2);stroke-width:2}
svg.graph .m.bad,svg.graph .seg.bad{fill:var(--color-bad)}svg.graph .m.fix{fill:var(--color-ok)}
svg.graph .m.edit{stroke:var(--color-ink);stroke-width:1.5;stroke-dasharray:3 2}
svg.graph .dim{opacity:.18}
svg.graph a:hover .m,svg.graph a:focus-visible .m{stroke:var(--color-ink);stroke-width:2;stroke-dasharray:none;opacity:1}
svg.graph a:focus-visible{outline:none}
svg.graph .seg{fill:var(--color-cool)}svg.graph a:hover .seg,svg.graph a:focus-visible .seg{opacity:.75}
svg.graph .inc{stroke-width:4;stroke-linecap:round;stroke:var(--color-ok)}svg.graph .inc.open{stroke:var(--color-bad);stroke-dasharray:1 7}
svg.graph a:hover .inc,svg.graph a:focus-visible .inc{stroke-width:7}
svg.graph .node{fill:var(--color-paper-3);stroke:var(--color-rule-2);stroke-width:1}
svg.graph a:hover .node,svg.graph a:focus-visible .node{stroke:var(--color-accent-line);stroke-width:2}
svg.graph .edge{fill:none;stroke:var(--color-edge);stroke-width:1.5}svg.graph .flag{fill:var(--color-bad)}
svg.graph .glyph{font-size:var(--text-xs);font-weight:600;text-anchor:middle}svg.graph .glyph.bad{fill:var(--color-bad)}svg.graph .glyph.fix{fill:var(--color-ok)}
.legend{display:flex;gap:var(--space-2xs) var(--space-md);flex-wrap:wrap;margin-top:var(--space-xs);color:var(--color-muted);font-size:var(--text-sm)}
.legend svg{display:inline-block;vertical-align:-2px;margin-right:var(--space-2xs)}
.pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:var(--space-md)}.pair section{margin:0}
.network-layout{display:grid;grid-template-columns:minmax(0,1fr) minmax(260px,340px);gap:16px;align-items:start}
@media(max-width:1050px){.network-layout{grid-template-columns:1fr}}
.network .event-node{stroke:var(--color-rule-2);stroke-width:1.5}
.network a:hover .event-node,.network a:focus-visible .event-node,.network a[aria-current=true] .event-node{stroke:var(--color-ink);stroke-width:3}
.network .command{fill:#203e68}.network .edit{fill:#4d3268}.network .mistake{fill:#742c42}.network .fix{fill:#155647}
.network text.caption{fill:#fff;font-size:12px;text-anchor:middle;pointer-events:none}
.network text.kind{fill:#e3ecfb;font-size:10px;font-weight:700;text-anchor:middle;pointer-events:none}
.network .flow-edge{stroke:var(--color-edge);stroke-width:1.8;fill:none}
.network .repair-edge{stroke:var(--color-ok);stroke-dasharray:5 4;stroke-width:2;fill:none}
.network .arrow{fill:var(--color-edge)}
@media (max-width:900px){.pair{grid-template-columns:minmax(0,1fr)}}
details.data{margin-top:var(--space-md)}details.data table{margin-top:var(--space-xs)}
@media (max-width:720px){.wrap>svg.graph{min-width:560px;max-width:none}}
"""


def _clip(text, n: int) -> str:
    """Any recorded value as one line of at most n characters (SVG text does not wrap)."""
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[: n - 1] + "…"


def _what(s) -> str:
    """The step in words: the command, or the edit and its path. Never output, never a diff."""
    if s.kind == "file_edit":
        return f"{s.ev.get('change', 'edit')} {s.ev.get('path', '')}"
    return str(s.ev.get("command", ""))


def _span(s) -> tuple[float, float]:
    """(start, seconds it took): only real, finite numbers count; a damaged end is a zero-length step."""
    t = s.t if finite(s.t) else 0.0
    end = s.ev.get("t_end")
    return t, (end - t if finite(end) and end >= t else 0.0)


def _tool(s) -> str:
    tool = (s.ann or {}).get("tool")
    return tool if isinstance(tool, str) and tool else UNTAGGED


def _tool_name(key: str) -> str:
    return "untagged" if key == UNTAGGED else key


def _status(eid: str, mistakes: set[str], fixes: set[str]) -> str:
    return "mistake" if eid in mistakes else "fix" if eid in fixes else "ok"


def graph_href(file: str, show: str = "all", axis: str = "time", tool: str | None = None) -> str:
    """This screen's address for one filter state; defaults are left out so the plain link stays plain."""
    q = {k: v for k, v, default in (("show", show, "all"), ("x", axis, "time"), ("tool", tool, None)) if v != default}
    return f"/session/{quote(file)}/graphs?{urlencode({'view': 'timeline', **q})}"


def _step_href(file: str, eid: str) -> str:
    return f"/session/{quote(file)}?step={quote(eid)}#detail"


def _a(href: str, inner: str, label: str) -> str:
    """An SVG link. ``label`` is its accessible name (the tooltip text is inside ``inner``)."""
    return f'<a href="{escape(href, quote=True)}" aria-label="{escape(label, quote=True)}">{inner}</a>'


def _clock(sec: float) -> str:
    sec = int(sec)
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60}:{sec % 60:02d}"


# -- timeline -------------------------------------------------------------------------


def lanes(steps) -> list[tuple[str, list]]:
    """(label, steps) per top-level goal, in the order the goals were started; untagged steps last."""
    nodes, _ = goal_tree([s.ann for s in steps if s.ann is not None])
    goal_of = {n["id"]: n["goal"] for n in nodes if n["parent"] is None}
    out: dict[str | None, list] = {}
    for s in steps:
        out.setdefault(s.root if s.ann is not None else None, []).append(s)
    loose = out.pop(None, None)
    rows = [(str(goal_of.get(root) or "(no goal)"), ss) for root, ss in out.items()]
    return rows + ([("Not annotated", loose)] if loose else [])


def render_timeline(file: str, steps, reports: list[dict], mistakes: set[str], fixes: set[str],
                    show: str = "all", axis: str = "time", tool: str | None = None) -> str:
    if not steps:
        return "<p class=muted>This session has no commands or file edits.</p>"
    W, LEFT, RIGHT, LANE, TOP = 1000, 200, 16, 40, 8
    plot = W - LEFT - RIGHT
    rows = lanes(steps)
    index = {s.ev["id"]: i for i, s in enumerate(steps)}
    spans = {s.ev["id"]: _span(s) for s in steps}
    t0 = min(t for t, _ in spans.values())
    total = max(max(t + d for t, d in spans.values()) - t0, 1.0)
    slot = plot / len(steps)

    def place(eid: str) -> tuple[float, float]:
        """(x, width) of a step's mark."""
        if axis == "order":
            return LEFT + index[eid] * slot + 1, max(min(slot - 2, 48), 4)
        t, d = spans[eid]
        return LEFT + (t - t0) / total * plot, max(d / total * plot, 8)

    shown = {"mistakes": mistakes, "fixes": fixes, "edits": {s.ev["id"] for s in steps if s.kind == "file_edit"}}.get(show)
    inc_h = 22 if reports else 0
    height = TOP + inc_h + LANE * len(rows) + 26
    out = [f'<svg class=graph viewBox="0 0 {W} {height}" width="{W}" role=img '
           f'aria-label="Timeline of {len(steps)} steps in {len(rows)} goal(s); each mark links to its step">']

    # axis: recessive grid lines, labels in muted ink
    base = height - 22
    ticks = ([(LEFT + plot * k / 5, _clock(total * k / 5)) for k in range(6)] if axis == "time" else
             [(LEFT + (i + .5) * slot, str(i + 1)) for i in range(0, len(steps), max(len(steps) // 10, 1))])
    for x, label in ticks:
        out.append(f'<line class=grid x1="{x:.1f}" y1="{TOP}" x2="{x:.1f}" y2="{base}"/>'
                   f'<text class=q x="{x:.1f}" y="{base + 15}" text-anchor="middle">{escape(label)}</text>')

    if reports:  # one line per incident, from the step that failed to the last step of its chain
        out.append(f'<text class=q x="{LEFT - 10}" y="{TOP + 13}" text-anchor="end">Incidents</text>')
        for r in reports:
            ids = [parse_evidence_id(e)[1] for item in r.get("timeline", []) for e in item.get("evidence", [])]
            ids = [i for i in ids if i in index]
            if not ids:
                continue
            x1, (x2, w2) = place(ids[0])[0], place(ids[-1])
            is_open = r.get("status") == "unresolved"
            label = (f"{r.get('title') or 'Incident'}: {r.get('status')}, {len(ids)} step(s), "
                     f"{_dur(r.get('duration') if finite(r.get('duration')) else 0)}")
            line = (f'<line class="inc{" open" if is_open else ""}" x1="{x1 + 2:.1f}" y1="{TOP + 9}" x2="{x2 + w2 - 2:.1f}" '
                    f'y2="{TOP + 9}"><title>{escape(label)}</title></line>')
            out.append(_a(_step_href(file, ids[0]), line, label))

    for n, (goal, lane_steps) in enumerate(rows):
        y = TOP + inc_h + n * LANE
        out.append(f'<line class=grid x1="{LEFT}" y1="{y + LANE}" x2="{W - RIGHT}" y2="{y + LANE}"/>'
                   f'<text x="{LEFT - 10}" y="{y + 27}" text-anchor="end"><title>{escape(goal)}</title>{escape(_clip(goal, 30))}</text>')
        for s in lane_steps:
            eid = s.ev["id"]
            x, w = place(eid)
            status = _status(eid, mistakes, fixes)
            dim = (shown is not None and eid not in shown) or (tool is not None and _tool(s) != tool)
            cls = " ".join(c for c, on in (("m", True), ("bad", status == "mistake"), ("fix", status == "fix"),
                                           ("edit", s.kind == "file_edit"), ("dim", dim)) if on)
            t, d = spans[eid]
            code = s.ev.get("exit_code")
            tip = "\n".join(p for p in (
                _clip(_what(s), 200),
                f"step {index[eid] + 1} of {len(steps)}, at {_clock(t - t0)}, took {d:.1f}s"
                + (f", exit {code}" if s.kind == "command" and code is not None else ""),
                f"tool: {_tool_name(_tool(s))}, result: {(s.ann or {}).get('result') or 'not tagged'}",
                {"mistake": f"mistake: {(s.ann or {}).get('mistake_note') or (s.ann or {}).get('mistake') or 'failed'}",
                 "fix": "fixed an earlier mistake"}.get(status)) if p)
            glyph = {"mistake": ("!", "bad"), "fix": ("✓", "fix")}.get(status)
            mark = f'<rect class="{cls}" x="{x:.1f}" y="{y + 16}" width="{w:.1f}" height="16" rx="4"><title>{escape(tip)}</title></rect>'
            if glyph and not dim:  # status is never colour alone: mistakes and fixes also carry a sign
                mark += f'<text class="glyph {glyph[1]}" x="{x + w / 2:.1f}" y="{y + 13}" aria-hidden="true">{glyph[0]}</text>'
            out.append(_a(_step_href(file, eid), mark, f"{status if status != 'ok' else 'step'}: {_clip(_what(s), 80)}"))
    out.append("</svg>")
    legend = ('<div class=legend>'
              '<span><svg class=graph width=18 height=12 aria-hidden=true><rect class=m x=1 y=1 width=16 height=10 rx=3 /></svg>step</span>'
              '<span><svg class=graph width=18 height=12 aria-hidden=true><rect class="m bad" x=1 y=1 width=16 height=10 rx=3 /></svg>! mistake</span>'
              '<span><svg class=graph width=18 height=12 aria-hidden=true><rect class="m fix" x=1 y=1 width=16 height=10 rx=3 /></svg>✓ fix</span>'
              '<span><svg class=graph width=18 height=12 aria-hidden=true><rect class="m edit" x=1 y=1 width=16 height=10 rx=3 /></svg>file edit (dashed)</span>'
              + ('<span><svg class=graph width=22 height=12 aria-hidden=true><line class=inc x1=3 y1=6 x2=19 y2=6 /></svg>incident, resolved</span>'
                 '<span><svg class=graph width=22 height=12 aria-hidden=true><line class="inc open" x1=3 y1=6 x2=19 y2=6 /></svg>incident, open</span>'
                 if reports else "")
              + "</div>")
    return f"<div class=wrap>{''.join(out)}</div>{legend}"


# -- goal map -------------------------------------------------------------------------


def render_goal_map(file: str, steps, mistakes: set[str]) -> str:
    """The goal/subgoal tree as boxes joined by lines: subgoals to the right of the goal they belong to."""
    annotated = [s for s in steps if s.ann is not None]
    nodes, node_of = goal_tree([s.ann for s in annotated])
    if not nodes:
        return "<p class=muted>No goals yet: the annotation model has not labelled this session.</p>"
    steps_of: dict[str, list] = {}
    for s in annotated:
        steps_of.setdefault(node_of[s.ann["id"]], []).append(s)
    children: dict[str | None, list[dict]] = {}
    for n in nodes:
        children.setdefault(n["parent"], []).append(n)
    BOX_W, BOX_H, GAP_X, GAP_Y = 250, 46, 44, 12
    pos: dict[str, tuple[int, float]] = {}  # node id -> (column, row); a leaf takes the next free row
    rows = 0
    # explicit stack, children pushed in reverse: a damaged file can nest goals deeper than Python recurses
    stack: list[tuple[dict, int, bool]] = [(n, 0, False) for n in reversed(children.get(None, []))]
    while stack:
        n, col, seen = stack.pop()
        kids = children.get(n["id"], [])
        if not kids:
            pos[n["id"]] = (col, float(rows))
            rows += 1
        elif seen:  # all children are placed: a parent sits midway between its first and last child
            pos[n["id"]] = (col, (pos[kids[0]["id"]][1] + pos[kids[-1]["id"]][1]) / 2)
        else:
            stack.append((n, col, True))
            stack.extend((k, col + 1, False) for k in reversed(kids))
    cols = max(c for c, _ in pos.values()) + 1
    W, H = cols * (BOX_W + GAP_X) - GAP_X + 2, rows * (BOX_H + GAP_Y) - GAP_Y + 2

    def xy(node_id: str) -> tuple[float, float]:
        c, r = pos[node_id]
        return 1 + c * (BOX_W + GAP_X), 1 + r * (BOX_H + GAP_Y)

    edges, boxes = [], []
    for n in nodes:
        x, y = xy(n["id"])
        if n["parent"] is not None:
            px, py = xy(n["parent"])
            x1, y1, y2, mid = px + BOX_W, py + BOX_H / 2, y + BOX_H / 2, px + BOX_W + GAP_X / 2
            edges.append(f'<path class=edge d="M{x1:.1f} {y1:.1f} C{mid:.1f} {y1:.1f} {mid:.1f} {y2:.1f} {x:.1f} {y2:.1f}"/>')
        own = steps_of.get(n["id"], [])
        bad = sum(s.ev["id"] in mistakes for s in own)
        took = sum(_span(s)[1] for s in own)
        goal = str(n["goal"] or "(no goal)")
        facts = (f"{len(own)} step{'' if len(own) == 1 else 's'}, {_dur(took)}"
                 + (f", {bad} mistake{'' if bad == 1 else 's'}" if bad else ""))
        tip = "\n".join([goal, facts] + [f"  {_clip(_what(s), 90)}" for s in own[:8]]
                        + ([f"  … and {len(own) - 8} more"] if len(own) > 8 else []))
        box = (f'<rect class=node x="{x:.1f}" y="{y:.1f}" width="{BOX_W}" height="{BOX_H}" rx="6"><title>{escape(tip)}</title></rect>'
               + (f'<rect class=flag x="{x:.1f}" y="{y + 6:.1f}" width="4" height="{BOX_H - 12}" rx="2"/>' if bad else "")
               + f'<text x="{x + 14:.1f}" y="{y + 19:.1f}" font-weight="600">{escape(_clip(goal, 34))}</text>'
               f'<text class=q x="{x + 14:.1f}" y="{y + 36:.1f}">{escape(facts)}</text>')
        first = next((s for s in own if s.ev["id"] in mistakes), own[0] if own else None)
        boxes.append(_a(_step_href(file, first.ev["id"]), box, f"{goal}: {facts}") if first else box)
    return (f'<div class=wrap><svg class=graph viewBox="0 0 {W} {H:.0f}" width="{W}" role=img '
            f'aria-label="Goal map: {len(nodes)} goal(s); each box links to its first step">'
            f'{"".join(edges)}{"".join(boxes)}</svg></div>')


# -- bars -----------------------------------------------------------------------------


def render_bars(rows: list[tuple[str, int, int, str, str | None]], what: str) -> str:
    """Horizontal bars. rows: (label, count, of which failed, tooltip, link or None), longest first."""
    if not rows:
        return f"<p class=muted>No {escape(what)} in this session.</p>"
    W, LEFT, ROW, RIGHT = 500, 150, 26, 40
    unit = (W - LEFT - RIGHT) / max(n for _, n, _, _, _ in rows)
    out = [f'<svg class=graph viewBox="0 0 {W} {ROW * len(rows)}" width="{W}" role=img aria-label="{escape(what, quote=True)}">']
    for i, (label, n, failed, tip, href) in enumerate(rows):
        y = i * ROW
        good = (n - failed) * unit
        gap = 2 if failed and n > failed else 0  # a surface gap between the two segments, not a stroke
        bar = (f"<g><title>{escape(tip)}</title>"
               + (f'<rect class=seg x="{LEFT}" y="{y + 6}" width="{max(good - gap, 0):.1f}" height="14" rx="3"/>' if n > failed else "")
               + (f'<rect class="seg bad" x="{LEFT + good:.1f}" y="{y + 6}" width="{failed * unit:.1f}" height="14" rx="3"/>' if failed else "")
               + f'<text x="{LEFT - 10}" y="{y + 18}" text-anchor="end">{escape(_clip(label, 20))}</text>'
               f'<text class=q x="{LEFT + n * unit + 8:.1f}" y="{y + 18}">{n}</text></g>')
        out.append(_a(href, bar, tip) if href else bar)
    return f"<div class=wrap>{''.join(out)}</svg></div>"


def tool_rows(file: str, steps, mistakes: set[str], show: str, axis: str, tool: str | None):
    count, failed, took = Counter(), Counter(), Counter()
    for s in steps:
        k = _tool(s)
        count[k] += 1
        failed[k] += s.ev["id"] in mistakes
        took[k] += _span(s)[1]
    rows = []
    for k, n in sorted(count.items(), key=lambda kv: (-kv[1], kv[0])):
        tip = (f"{_tool_name(k)}: {n} step{'' if n == 1 else 's'}, {failed[k]} mistake{'' if failed[k] == 1 else 's'}, "
               f"{_dur(took[k])}. Click to " + ("show every tool again" if k == tool else "highlight on the timeline"))
        rows.append((_tool_name(k), n, failed[k], tip, graph_href(file, show, axis, None if k == tool else k)))
    return rows


def mistake_rows(steps, mistakes: set[str]):
    kinds = Counter()
    for s in steps:
        if s.ev["id"] in mistakes:
            kind = (s.ann or {}).get("mistake")
            kinds[kind if isinstance(kind, str) and kind != "none" else "failed, no category"] += 1
    return [(k.replace("_", " "), n, n, f"{k.replace('_', ' ')}: {n} step{'' if n == 1 else 's'}", None)
            for k, n in sorted(kinds.items(), key=lambda kv: (-kv[1], kv[0]))]


# -- the screen -----------------------------------------------------------------------


def _filters(file: str, show: str, axis: str, tool: str | None) -> str:
    def group(label: str, links: list[tuple[str, str, bool]]) -> str:
        return (f"<span class=group><span class=muted>{label}</span>"
                + "".join(f'<a href="{escape(h, quote=True)}"{" class=on aria-current=true" if on else ""}>{escape(t)}</a>'
                          for t, h, on in links) + "</span>")

    html = group("Highlight", [(t, graph_href(file, k, axis, tool), k == show) for k, t in SHOWS.items()])
    html += group("Across", [(t, graph_href(file, show, k, tool), k == axis) for k, t in AXES.items()])
    if tool is not None:
        html += group("Tool", [(f"{_tool_name(tool)} ✕", graph_href(file, show, axis, None), True)])
    return f"<nav class=filters aria-label='Timeline filters'>{html}</nav>"


def _table(file: str, steps, mistakes: set[str], fixes: set[str]) -> str:
    """The same data without the drawing, for a screen reader or a search in the page."""
    t0 = min((_span(s)[0] for s in steps), default=0.0)
    trs = []
    for i, s in enumerate(steps, 1):
        t, d = _span(s)
        status = _status(s.ev["id"], mistakes, fixes)
        cls = {"mistake": " class=bad", "fix": " class=ok"}.get(status, "")
        trs.append(f'<tr><td class=num>{i}</td><td class=num>{_clock(t - t0)}</td><td class=num>{d:.1f}s</td>'
                   f'<td><a href="{escape(_step_href(file, s.ev["id"]), quote=True)}"><code>{escape(_clip(_what(s), 120))}</code></a></td>'
                   f"<td>{escape(_clip(s.goal or '', 60))}</td><td>{escape(_tool_name(_tool(s)))}</td>"
                   f"<td{cls}>{status if status != 'ok' else escape(str((s.ann or {}).get('result') or ''))}</td></tr>")
    return ("<details class=data><summary>Show the steps as a table</summary><div class=wrap><table><tr><th>#</th><th>At</th>"
            f"<th>Took</th><th>Step</th><th>Goal</th><th>Tool</th><th>Status</th></tr>{''.join(trs)}</table></div></details>")


def render_network(file, steps, mistakes, fixes, selected, reports, scrubbed):
    if not steps:
        return "<p class=muted>No events to graph.</p>"
    width, row_height, column_width = 820, 116, 200
    points = {}
    for i, step in enumerate(steps):
        row, column = divmod(i, 4)
        points[step.ev["id"]] = (110 + (3 - column if row % 2 else column) * column_width, 54 + row * row_height)
    edges, nodes = [], []
    for first, second in zip(steps, steps[1:]):
        x, y = points[first.ev["id"]]
        a, b = points[second.ev["id"]]
        sign = 1 if a > x else -1
        start, end = ((x + 80 * sign, y), (a - 83 * sign, b)) if y == b else ((x, y + 29), (a, b - 32))
        edges.append(f'<path class=flow-edge d="M{start[0]} {start[1]} L{end[0]} {end[1]}" marker-end="url(#flow-arrow)"/>')
    for report in reports:
        ids = [parse_evidence_id(e)[1] for item in report.get("timeline", []) for e in item.get("evidence", [])]
        ids = [i for i in ids if i in points]
        if not ids or ids[0] == ids[-1] or ids[-1] not in fixes:
            continue
        x, y = points[ids[0]]
        a, b = points[ids[-1]]
        bend = max(y, b) + 54
        edges.append(f'<path class=repair-edge d="M{x} {y+28} C{x} {bend} {a} {bend} {a} {b+28}">'
                     '<title>Linked repair</title></path>')
    shapes = {
        "command": "-80,-28 80,-28 80,28 -80,28",
        "edit": "-64,-28 64,-28 80,0 64,28 -64,28 -80,0",
        "mistake": "-62,-28 62,-28 80,-11 80,11 62,28 -62,28 -80,11 -80,-11",
        "fix": "-80,-28 61,-28 80,0 61,28 -80,28 -66,0",
    }
    labels = {"command": "Command", "edit": "File edit", "mistake": "Mistake", "fix": "Fix"}
    for step in steps:
        event = step.ev["id"]
        x, y = points[event]
        kind = _status(event, mistakes, fixes)
        if kind == "ok":
            kind = "edit" if step.kind == "file_edit" else "command"
        title = _clip(_what(step), 23) if scrubbed else event
        link = f"/session/{quote(file)}/graphs?step={quote(event)}#graph-detail"
        nodes.append(f'<a href="{escape(link, quote=True)}" aria-current="{str(event == selected).lower()}" '
                     f'aria-label="{escape(labels[kind] + ": " + title, quote=True)}"><g transform="translate({x},{y})">'
                     f'<title>{escape(_what(step) if scrubbed else event)}</title>'
                     f'<polygon class="event-node {kind}" points="{shapes[kind]}"/>'
                     f'<text class=kind y="-6">{labels[kind]} · {escape(event)}</text>'
                     f'<text class=caption y="13">{escape(title)}</text></g></a>')
    height = ((len(steps) - 1) // 4) * row_height + 114
    return (f'<div class=wrap><svg class="graph network" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" aria-label="Linked session events">'
            '<defs><marker id=flow-arrow markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">'
            '<path class=arrow d="M0 0 L8 4 L0 8 Z"/></marker></defs>'
            + "".join(edges + nodes) + '</svg></div>')


def render_graphs(path: Path, show: str | None = None, axis: str | None = None, tool: str | None = None, *,
                  name: str | None = None, view: str | None = None, selected: str | None = None,
                  csrf: str = "", chat_result=None) -> str:
    """The whole screen. Unknown filter values fall back to the defaults: a link can't break the page.

    ``name`` is the session's name in the URL (its path inside the sessions folder); default: the file name.
    """
    file = name or path.name
    try:
        h, evs, steps = _steps(path)
        reports = incidents(h, evs)
        mistakes, fixes = highlights(h, evs, steps, reports)
    except (OSError, ValueError, KeyError, TypeError) as e:
        body = (f"<style>{GRAPH_CSS}</style>{crumbs(('Sessions', '/'), (file, None))}<h1>{escape(file)}</h1>"
                f"<div class=err>This session file can't be drawn ({escape(type(e).__name__)}).</div>")
        return page("Unreadable session", "home", body)
    show = show if show in SHOWS else "all"
    axis = axis if axis in AXES else "time"
    tool = tool if tool in {_tool(s) for s in steps} else None
    notes = ""
    if not is_scrubbed(h):
        notes += ("<div class='err unscrubbed'><strong>Not scrubbed.</strong> This session has no redaction record. "
                  "The graphs show commands and paths only, never terminal output or diffs.</div>")
    if validate_session(h, evs) or h.get("_skipped_lines"):
        notes += ("<div class=err>This session has format problems (schema events-v1); some events may be "
                  "missing from the graphs.</div>")
    spans = [_span(s) for s in steps]
    length = max((t + d for t, d in spans), default=0.0) - min((t for t, _ in spans), default=0.0)
    n_open = sum(r.get("status") == "unresolved" for r in reports)
    sub = (f"{plural(len(steps), 'step')} over {_dur(length)}, "
           f"<span class=bad>{plural(len(mistakes), 'mistake')}</span>, "
           f"<span class=ok>{plural(len(fixes), 'fix', 'fixes')}</span>, "
           f"{plural(len(reports), 'incident')}{f', {n_open} not fixed' if n_open else ''}")
    timeline = view == "timeline" or show != "all" or axis != "time" or tool is not None
    controls = ('<nav class=filters aria-label="Graph view">'
                f'<a href="/session/{quote(file)}/graphs" class="{"on" if not timeline else ""}">Event graph</a>'
                f'<a href="{graph_href(file)}" class="{"on" if timeline else ""}">Timeline</a></nav>')
    from .session_chat import panel

    if not timeline:
        from .review import render_detail

        scrubbed = is_scrubbed(h)
        picked = next((s for s in steps if s.ev["id"] == selected), None)
        detail = (render_detail(file, picked, evs, mistakes, fixes, csrf, "", scrubbed)
                  if picked else "<p class=muted>Select a node to see its command, output and tags.</p>")
        body = (f"<style>{GRAPH_CSS}</style>{session_head(path, file, 'graphs')}{notes}{controls}"
                f"<div class=network-layout><div><section><h2>Event graph</h2><p class=lead>{sub}</p>"
                f"{render_network(file, steps, mistakes, fixes, selected, reports, scrubbed)}"
                "<p class=muted>Arrows show execution order. Dashed links connect mistakes to their fixes.</p></section></div>"
                f"<div id=graph-detail>{detail}{panel(file, csrf, selected if picked else None, chat_result, enabled=scrubbed, graph=True)}</div></div>")
        return page(f"{h.get('id', 'Session')}: event graph", "home", body)
    body = (f"<style>{GRAPH_CSS}</style>{session_head(path, file, 'graphs')}{notes}<p class=lead>{sub}</p>"
            f"{controls}{_filters(file, show, axis, tool)}"
            "<section><h2>Timeline</h2><p class=muted>One row per goal. Hover a mark to see the step; click it to open "
            "the step.</p>"
            f"{render_timeline(file, steps, reports, mistakes, fixes, show, axis, tool)}"
            f"{_table(file, steps, mistakes, fixes) if steps else ''}</section>"
            "<section><h2>Goal map</h2><p class=muted>Each box is a goal; a subgoal sits to the right of the goal it "
            "belongs to. A red bar marks a goal with a mistake in it.</p>"
            f"{render_goal_map(file, steps, mistakes)}</section>"
            "<div class=pair><section><h2>Steps per tool</h2><p class=muted>Red is the part that were mistakes. "
            "Click a tool to highlight it on the timeline.</p>"
            f"{render_bars(tool_rows(file, steps, mistakes, show, axis, tool), 'steps per tool')}</section>"
            "<section><h2>Mistakes by category</h2><p class=muted>As tagged, after corrections.</p>"
            f"{render_bars(mistake_rows(steps, mistakes), 'mistakes')}</section></div>"
            f"{panel(file, csrf, result=chat_result, enabled=is_scrubbed(h), graph=True, timeline=True)}")
    return page(f"{h.get('id', 'Session')}: graphs", "home", body)
