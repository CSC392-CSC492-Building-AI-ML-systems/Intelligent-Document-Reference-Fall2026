"""A resize doesn't record the screen again (KAN-147).

less, vim, man and git's pager repaint their whole screen when the terminal
is resized (SIGWINCH). The repaint is the same page drawn again, not new
output, so a command's output must not hold the page once per resize."""

from __future__ import annotations

import json

import pytest

from capture.live import Session, import_cast
from capture.live.text import RESIZE_REDRAW_S, output_between, render
from contracts import loads_session

CLEAR = "\x1b[H\x1b[2J"


def page(n: int, first: int = 0) -> str:
    return "".join(f"line {i} of app.cfg\r\n" for i in range(first, first + n)) + ":"


def lines(text: str) -> list[str]:
    return [line for line in text.split("\n") if line]


def pager(*resizes: tuple[float, str, int]) -> list[list]:
    """less app.cfg showing 5 lines, then each resize (time, size, lines shown after it) and its repaint."""
    ev = [[0.5, "o", "$ "], [1.0, "o", "less app.cfg\r\n"], [1.2, "o", "\x1b[?1049h" + CLEAR + page(5)]]
    for t, size, n in resizes:
        ev += [[t, "r", size], [t + 0.05, "o", CLEAR + page(n)]]
    end = (resizes[-1][0] if resizes else 1.2) + 1.5
    return ev + [[end, "o", "\x1b[?1049l\r$ "]]


def test_resize_repaint_is_not_recorded_again():
    text, times = render(pager((2.0, "100x30", 5), (3.0, "120x40", 5)))
    assert lines(text) == ["$ less app.cfg", *[f"line {i} of app.cfg" for i in range(5)], ":", "$ "]
    assert len(times) == len(text)


def test_dragging_the_window_records_the_page_once():
    drag = [(2.0 + i * 0.02, f"{80 + i}x24", 5) for i in range(30)]
    text, _ = render(pager(*drag))
    assert text.count("line 0 of app.cfg") == 1 and text.count("line 4 of app.cfg") == 1


def test_lines_a_taller_window_shows_for_the_first_time_are_kept():
    text, _ = render(pager((2.0, "80x40", 8)))
    assert [line for line in lines(text) if line.startswith("line")] == [f"line {i} of app.cfg" for i in range(8)]


def test_a_repaint_without_a_resize_is_still_recorded():
    # `clear; cat app.cfg` twice, or paging back in less: the screen is drawn again on purpose
    ev = [[1.0, "o", CLEAR + page(3)], [2.0, "o", CLEAR + page(3)]]
    assert render(ev)[0].count("line 0 of app.cfg") == 2


def test_a_resize_long_before_the_repaint_does_not_hide_it():
    ev = [[1.0, "o", CLEAR + page(3)], [2.0, "r", "100x30"], [2.0 + RESIZE_REDRAW_S + 0.5, "o", CLEAR + page(3)]]
    assert render(ev)[0].count("line 0 of app.cfg") == 2


def test_output_after_the_repaint_is_kept():
    # quit less, then print the same file: that output is new
    ev = pager((2.0, "100x30", 5)) + [[4.0, "o", "cat app.cfg\r\n" + page(5).rstrip(":") + "$ "]]
    text, _ = render(ev)
    assert text.count("line 0 of app.cfg") == 2


def test_a_cleared_screen_starts_a_new_line():
    assert lines(render([[1.0, "o", "page one:" + CLEAR + "page two\r\n"]])[0]) == ["page one:", "page two"]


def test_output_between_ignores_the_repaint():
    ev = [[e[0] + 1000, *e[1:]] for e in pager((2.0, "100x30", 5), (3.0, "120x40", 6))]
    out, _ = output_between(ev, 1001.0, 1005.0)
    assert out.count("line 0 of app.cfg") == 1 and "line 5 of app.cfg" in out


def _cast(events: list[list]) -> str:
    return "\n".join([json.dumps({"version": 2, "width": 80, "height": 24, "timestamp": 1000})]
                     + [json.dumps(e) for e in events]) + "\n"


def test_import_records_the_page_once():
    _, evs, _, _ = import_cast(_cast(pager((2.0, "100x30", 5), (3.0, "120x40", 5))),
                               source="test", consent="synthetic", license="none")
    cmd = next(e for e in evs if e["type"] == "command")
    assert cmd["command"] == "less app.cfg" and cmd["output"].count("line 0 of app.cfg") == 1
    assert [(e["cols"], e["rows"]) for e in evs if e["type"] == "resize"] == [(100, 30), (120, 40)]


@pytest.fixture
def sess(tmp_path):
    return Session.start(tmp_path / "s", source="t", consent="synthetic", license="none", cols=80, rows=24,
                         now=1000.0, memory=False)


def test_stop_records_the_page_once(tmp_path, sess):
    sess.raw_cast_path.write_text(_cast(pager((2.0, "100x30", 5), (3.0, "120x40", 5))), encoding="utf-8")
    Session.load(sess.dir).preexec("less app.cfg", str(tmp_path), t=1.05)
    Session.load(sess.dir).precmd(0, t=4.6)
    out = Session.load(sess.dir).stop(t=5.0)
    _, evs = loads_session(out.read_text(encoding="utf-8"))
    cmd = next(e for e in evs if e["type"] == "command")
    assert cmd["output"].count("line 0 of app.cfg") == 1
