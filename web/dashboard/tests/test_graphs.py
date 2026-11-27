"""Session graphs (KAN-152): timeline, goal map and bar charts drawn from a session's events."""

from __future__ import annotations

import json
import re
import shutil
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

import pytest

from web.dashboard.graphs import graph_href, lanes, render_graphs as render_graph_page
from web.dashboard.review import _steps, highlights, render_review
from web.dashboard.server import make_handler

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
FIX = REPO / "data/samples/schema_v1_sessions"
NGINX = "mock-nginx-port.events.jsonl"  # two mistakes, two fixes, one resolved incident
HTOP = "mock-resize-htop.events.jsonl"  # no mistakes

def render_graphs(*args, **kwargs):
    return render_graph_page(*args, view="timeline", **kwargs)


MARK = re.compile(r'<a href="([^"]+)" aria-label="[^"]*"><rect class="(m[^"]*)"')


def _get(url):
    try:
        # ProxyHandler({}): an http_proxy in the environment must not intercept requests to the test server
        r = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url)
        return r.status, r.read().decode(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), dict(e.headers)


@pytest.fixture
def sessions(tmp_path):
    d = tmp_path / "sessions"
    d.mkdir()
    for f in FIX.glob("*.events.jsonl"):
        shutil.copy(f, d / f.name)
    return d


@pytest.fixture
def server(sessions, tmp_path, monkeypatch):
    monkeypatch.setenv("ROUTER_URL", "http://127.0.0.1:9")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(sessions, tmp_path / "privacy.json"))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", sessions
    srv.shutdown()


def _rewrite(path: Path, change) -> None:
    """Rewrite a session file line by line: ``change(obj)`` edits one parsed line in place."""
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    for obj in lines:
        change(obj)
    path.write_text("\n".join(json.dumps(obj) for obj in lines) + "\n", encoding="utf-8", newline="\n")


def _nested(path: Path) -> None:
    """Give the nginx session subgoals: its 2nd, 4th and 7th annotations open one, the 5th and 6th close one."""
    depth = iter([0, -1, 0, -1, 1, 1, -1])
    _rewrite(path, lambda o: o.update(depth=next(depth)) if o["type"] == "annotation" else None)


def _marks(html: str) -> dict[str, list[str]]:
    """event id -> the CSS classes of its timeline mark."""
    return {href.split("step=")[1].split("#")[0]: cls.split() for href, cls in MARK.findall(html)}


# -- the timeline ---------------------------------------------------------------------


def test_every_step_is_one_mark_that_links_to_its_step_in_session_review(sessions):
    _, _, steps = _steps(sessions / NGINX)
    hrefs = [href for href, _ in MARK.findall(render_graphs(sessions / NGINX))]
    assert hrefs == [f"/session/{NGINX}?step={s.ev['id']}#detail" for _, lane in lanes(steps) for s in lane]
    assert len(hrefs) == len(steps)


def test_mistakes_and_fixes_are_the_ones_session_review_shows(sessions):
    h, evs, steps = _steps(sessions / NGINX)
    mistakes, fixes = highlights(h, evs, steps)
    assert mistakes and fixes
    html = render_graphs(sessions / NGINX)
    assert {eid for eid, cls in _marks(html).items() if "bad" in cls} == mistakes
    assert {eid for eid, cls in _marks(html).items() if "fix" in cls} == fixes
    count = f"{len(mistakes)} mistakes"
    assert count in render_review(sessions / NGINX) and count in html


def test_status_is_never_colour_alone(sessions):
    """A mistake carries "!" and a fix a tick, and the legend names both."""
    html = render_graphs(sessions / NGINX)
    assert html.count('<text class="glyph bad"') == 2 and html.count('<text class="glyph fix"') == 2
    assert "! mistake" in html and "✓ fix" in html and "file edit (dashed)" in html


def test_a_tooltip_says_what_the_step_was_and_never_holds_output(sessions):
    html = render_graphs(sessions / NGINX)
    assert "<title>sudo nginx -t\n" in html and "exit 1" in html
    assert "mistake: Dropped the semicolon after listen 8080." in html
    _, evs, _ = _steps(sessions / NGINX)
    checked = 0
    for e in evs:  # no recorded output and no diff anywhere on the page, the table included
        for text in (e.get("output"), e.get("diff")):
            if text and len(text) > 20:
                assert text not in html and text.splitlines()[0] not in html
                checked += 1
    assert checked >= 3


def test_an_incident_is_a_line_from_the_failure_to_the_end_of_its_chain(sessions):
    html = render_graphs(sessions / NGINX)
    assert html.count('<line class="inc"') == 1 and "incident, resolved" in html
    assert re.search(r'<a href="/session/[^"]+\?step=f5#detail" aria-label="Incident: [^"]*resolved', html)
    assert "Incidents</text>" in html
    calm = render_graphs(sessions / HTOP)
    assert "Incidents</text>" not in calm and "incident, resolved" not in calm


def test_highlight_filter_dims_every_other_mark(sessions):
    h, evs, steps = _steps(sessions / NGINX)
    mistakes, _ = highlights(h, evs, steps)
    lit = {eid for eid, cls in _marks(render_graphs(sessions / NGINX, show="mistakes")).items() if "dim" not in cls}
    assert lit == mistakes
    assert not any("dim" in cls for cls in _marks(render_graphs(sessions / NGINX)).values())
    edits = _marks(render_graphs(sessions / NGINX, show="edits")).values()
    assert all(("edit" in cls) != ("dim" in cls) for cls in edits)


def test_clicking_a_tool_bar_highlights_that_tool_and_clicking_it_again_clears_it(sessions):
    html = render_graphs(sessions / NGINX)
    assert f'href="/session/{NGINX}/graphs?view=timeline&amp;tool=vim"' in html
    picked = render_graphs(sessions / NGINX, tool="vim")
    assert sorted(eid for eid, cls in _marks(picked).items() if "dim" not in cls) == ["f10", "f5"]  # the two vim edits
    assert f'<a href="/session/{NGINX}/graphs?view=timeline" aria-label="vim: 2 steps' in picked  # the bar now clears the filter
    assert "vim ✕" in picked


def test_step_order_spaces_the_marks_evenly_and_keeps_the_filters(sessions):
    by_time = render_graphs(sessions / NGINX)
    by_order = render_graphs(sessions / NGINX, show="mistakes", axis="order")
    xs = sorted(float(x) for x in re.findall(r'<rect class="m[^"]*" x="([\d.]+)" y="\d+" width="[\d.]+" height="16"', by_order))
    assert len(xs) == len(_marks(by_order)) and len({round(b - a, 1) for a, b in zip(xs, xs[1:])}) == 1
    assert ">0:00</text>" in by_time and ">0:00</text>" not in by_order
    assert f'href="/session/{NGINX}/graphs?view=timeline&amp;show=fixes&amp;x=order"' in by_order  # switching highlight keeps the axis


def test_unknown_filter_values_fall_back_to_the_defaults(sessions):
    plain = render_graphs(sessions / NGINX)
    assert render_graphs(sessions / NGINX, show="<script>", axis="sideways", tool="no-such-tool") == plain
    assert graph_href("a b.jsonl") == "/session/a%20b.jsonl/graphs?view=timeline"
    assert graph_href("s", "fixes", "order", "git") == "/session/s/graphs?view=timeline&show=fixes&x=order&tool=git"


# -- goal map, bars, table ------------------------------------------------------------


def test_goal_map_draws_one_box_per_goal_and_one_line_per_subgoal(sessions):
    _nested(sessions / NGINX)
    html = render_graphs(sessions / NGINX)
    assert html.count("<rect class=node") == 4 and html.count("<path class=edge") == 3
    assert html.count("<rect class=flag") == 1  # only the goal holding the two mistakes
    assert "3 steps, 0m 22s, 2 mistakes" in html
    # a box opens the goal's first mistake when it has one, else its first step
    assert re.search(r'<a href="/session/[^"]+\?step=f5#detail" aria-label="Change the listen port: 3 steps', html)


def test_a_session_with_no_tags_still_draws(sessions):
    _rewrite(sessions / NGINX, lambda o: o.update(type="ignored") if o["type"] in ("annotation", "correction") else None)
    html = render_graphs(sessions / NGINX)
    assert "No goals yet" in html and ">Not annotated</text>" in html
    assert "failed, no category" in html  # exit code 1 with no tag is still a mistake, as in Session review
    assert ">untagged</text>" in html


def test_bars_count_steps_per_tool_and_mistakes_per_category(sessions):
    html = render_graphs(sessions / NGINX)
    assert "nginx: 2 steps, 1 mistake, " in html and "vim: 2 steps, 1 mistake, " in html
    assert "typo: 2 steps" in html
    assert "No mistakes in this session." in render_graphs(sessions / HTOP)


def test_the_same_data_is_there_as_a_table(sessions):
    _, _, steps = _steps(sessions / NGINX)
    html = render_graphs(sessions / NGINX)
    table = html[html.index("<details class=data>"):html.index("</details>")]
    assert table.count("<tr>") == len(steps) + 1
    assert "<code>sudo nginx -t</code>" in table and "<td class=bad>mistake</td>" in table and "<td class=ok>fix</td>" in table


# -- damaged and hostile files --------------------------------------------------------


def test_everything_from_the_session_file_is_escaped(sessions):
    evil = '<script>alert(1)</script>"><img src=x onerror=alert(1)>'

    def poison(o):
        if o["type"] == "session":
            o["id"] = evil
        if o["type"] == "command":
            o["command"] = evil
        if o["type"] == "file_edit":
            o["path"] = evil
        if o["type"] == "annotation":
            o.update(goal=evil, tool=evil, mistake_note=evil)

    _rewrite(sessions / NGINX, poison)
    plain = render_graphs(sessions / NGINX)
    for html in (plain, render_graphs(sessions / NGINX, tool=evil)):
        assert "<script" not in html and "<img" not in html and evil not in html
    assert "tool=%3Cscript%3E" in plain  # the tool filter link carries the name percent-encoded


def test_damaged_and_empty_sessions_do_not_break_the_page(sessions):
    # a step with no end time is drawn as a zero-length step
    _rewrite(sessions / NGINX, lambda o: o.update(t_end=None) if o["type"] in ("command", "file_edit") else None)
    html = render_graphs(sessions / NGINX)
    assert "took 0.0s" in html and len(_marks(html)) == 8
    # events the lenient reader refuses (KAN-137) are left out, and the page says some may be missing
    _rewrite(sessions / NGINX, lambda o: o.update(t_end="soon") if o["type"] == "command" else None)
    html = render_graphs(sessions / NGINX)
    assert "format problems" in html and len(_marks(html)) == 2  # the two file edits are still drawn
    _rewrite(sessions / HTOP, lambda o: o.update(type="ignored") if o["type"] != "session" else None)
    empty = render_graphs(sessions / HTOP)
    assert "This session has no commands or file edits." in empty and "No goals yet" in empty
    (sessions / "junk.events.jsonl").write_text("not json\n", encoding="utf-8")
    assert "can't be drawn" in render_graphs(sessions / "junk.events.jsonl")


def test_a_deeply_nested_goal_tree_is_drawn_without_recursion(sessions):
    lines = [json.loads((sessions / HTOP).read_text(encoding="utf-8").splitlines()[0])]
    for i in range(1500):
        lines.append({"type": "command", "id": f"c{i}", "t": float(i), "t_end": i + .5, "duration": .5, "command": f"step {i}",
                      "cwd": "/", "exit_code": 0, "output": "", "output_truncated": False})
        lines.append({"type": "annotation", "id": f"a{i}", "target": f"c{i}", "goal": f"goal {i}", "tool": "sh",
                      "result": "success", "mistake": "none", "depth": -1, "schema_version": "1.0", "model": "m"})
    (sessions / HTOP).write_text("\n".join(json.dumps(o) for o in lines) + "\n", encoding="utf-8", newline="\n")
    assert render_graphs(sessions / HTOP).count("<rect class=node") == 1500


def test_an_unscrubbed_session_is_drawn_with_a_warning(sessions):
    _rewrite(sessions / NGINX, lambda o: o.pop("redaction", None) if o["type"] == "session" else None)
    assert "Not scrubbed." in render_graphs(sessions / NGINX)


# -- over HTTP ------------------------------------------------------------------------


def test_graphs_page_is_served_with_the_no_script_policy_and_linked_from_session_review(server):
    base, _ = server
    code, html, headers = _get(f"{base}/session/{NGINX}/graphs?show=mistakes&x=order&tool=vim")
    assert code == 200 and "<svg class=graph" in html and "<script" not in html
    assert "default-src 'none'" in headers["Content-Security-Policy"] and "script-src" not in headers["Content-Security-Policy"]
    assert [eid for eid, cls in _marks(html).items() if "dim" not in cls] == ["f5"]  # the one vim step that was a mistake
    assert f'href="/session/{NGINX}"' in html  # back to Session review
    code, review, _ = _get(f"{base}/session/{NGINX}")
    assert code == 200 and f'href="/session/{NGINX}/graphs"' in review


def test_graphs_page_refuses_files_outside_the_session_folder(server):
    base, sessions = server
    (sessions.parent / "secret.events.jsonl").write_text((sessions / NGINX).read_text(encoding="utf-8"), encoding="utf-8")
    for name in ("../secret.events.jsonl", "nope.events.jsonl", "..%2Fsecret.events.jsonl"):
        assert _get(f"{base}/session/{name}/graphs")[0] == 404
    assert _get(f"{base}/session/{NGINX}/graphs/")[0] == 404


def test_a_session_in_a_sub_folder_keeps_its_folder_in_every_link(server):
    base, sessions = server
    (sessions / "run 1").mkdir()
    shutil.move(sessions / NGINX, sessions / "run 1" / "session.events.jsonl")
    code, html, _ = _get(f"{base}/session/{quote('run 1/session.events.jsonl')}/graphs?view=timeline")
    assert code == 200
    assert 'href="/session/run%201/session.events.jsonl?step=c7#detail"' in html
    assert 'href="/session/run%201/session.events.jsonl/graphs?view=timeline&amp;show=mistakes"' in html

def test_default_graph_has_linked_nodes_and_scoped_inspector(server):
    base, _ = server
    code, html, _ = _get(f"{base}/session/{NGINX}/graphs")
    assert code == 200
    assert 'class="event-node mistake"' in html and 'class="event-node fix"' in html
    assert "class=flow-edge" in html and "view=timeline" in html
    code, inspector, _ = _get(f"{base}/session/{NGINX}/graphs?step=f5")
    assert code == 200
    assert "Event f5" in inspector and ">Ask<" in inspector and "Step f5" in inspector
    assert "Entire session" in html and "name=scope" not in inspector


def test_graph_ask_posts_the_selected_scope(server, monkeypatch):
    from urllib.parse import urlencode

    from web.dashboard import session_chat

    base, _ = server
    _, html, _ = _get(f"{base}/session/{NGINX}/graphs?step=f5")
    token = re.search(r'name=csrf value="([^"]+)"', html)[1]
    calls = []

    def fake_answer(question, events, step):
        calls.append((question, step))
        return "The edit is recorded here [1].", [(1, "f5")]

    monkeypatch.setattr(session_chat, "answer", fake_answer)
    body = urlencode({"csrf": token, "q": "What changed?", "step": "f5", "graph": "1"})
    request = urllib.request.Request(f"{base}/session/{NGINX}/ask", data=body.encode())
    with urllib.request.urlopen(request) as response:
        html = response.read().decode()
    assert calls == [("What changed?", "f5")]
    assert "The edit is recorded here" in html and 'href="#s1"' in html
