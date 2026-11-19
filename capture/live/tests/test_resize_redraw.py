"""A resize doesn't record the screen again (KAN-147).

less, vim and man repaint their whole screen when the terminal is resized
(SIGWINCH). The repaint is the same page drawn again, not new
output, so a command's output must not hold the page once per resize."""

from __future__ import annotations

import json
from pathlib import Path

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


# Review fixes: a repaint line is left out only when the same whole line was on an earlier screen.

def test_short_lines_a_taller_window_shows_are_kept_even_inside_old_text():
    # "port=80" and "cfg" are parts of lines already on screen, but they are new lines
    old = "server_port=8080\r\nname=app.cfg\r\n:"
    new = "server_port=8080\r\nname=app.cfg\r\nport=80\r\ncfg\r\n:"
    ev = [[1.0, "o", "\x1b[?1049h" + CLEAR + old], [2.0, "r", "80x40"], [2.05, "o", CLEAR + new],
          [3.5, "o", "\x1b[?1049l\r$ "]]
    text, _ = render(ev)
    assert lines(text) == ["server_port=8080", "name=app.cfg", ":", "port=80", "cfg", "$ "]


def test_clear_and_make_right_after_a_resize_is_recorded():
    # make ran, the window was resized, then `clear; make` within a second: the second make's output is new
    build = "cc -c main.c -o main.o\r\ncc -c util.c -o util.o\r\ncc -o app main.o util.o\r\n"
    ev = [[1.0, "o", "$ make\r\n" + build + "$ "], [2.0, "r", "100x30"], [2.1, "o", "$ "],
          [2.3, "o", "clear; make\r\n"], [2.4, "o", CLEAR + build + "$ "]]
    text, _ = render(ev)
    assert text.count("cc -o app main.o util.o") == 2 and text.count("cc -c main.c -o main.o") == 2


def test_repaint_lines_that_are_only_pieces_of_old_lines_are_kept():
    # each new line is a piece of the old screen, but none was on it whole ("$ " was, so it goes);
    # on the alternate screen, the only one whose clears after a resize are repaints
    ev = [[1.0, "o", "\x1b[?1049h$ make all-tests\r\nrunning all-tests now\r\n$ "], [2.0, "r", "100x30"],
          [2.05, "o", CLEAR + "make\r\nall\r\ntests\r\n$ "]]
    text, _ = render(ev)
    assert lines(text) == ["$ make all-tests", "running all-tests now", "$ ", "make", "all", "tests"]


def test_shrink_then_grow_records_the_page_once():
    text, _ = render(pager((2.0, "80x10", 3), (2.3, "80x24", 5)))
    assert [line for line in lines(text) if line.startswith("line")] == [f"line {i} of app.cfg" for i in range(5)]


def test_shrink_then_grow_still_keeps_rows_never_shown():
    text, _ = render(pager((2.0, "80x10", 3), (2.3, "80x40", 8)))
    assert [line for line in lines(text) if line.startswith("line")] == [f"line {i} of app.cfg" for i in range(8)]


def test_a_repaint_that_does_not_clear_first_is_not_recorded_again():
    # macOS less on a taller window: no clear, "...skipping..." and the page again from the bottom row
    ev = [[1.0, "o", "less app.cfg\r\n"], [1.2, "o", "\x1b[?1049h\x1b[24;1H\r" + page(5)],
          [2.0, "r", "100x40"], [2.01, "o", "...skipping...\r\n" + page(7)],
          [3.5, "o", "\r\x1b[K\x1b[?1049l"], [3.6, "o", "$ "]]
    text, _ = render(ev)
    assert [line for line in lines(text) if line.startswith("line")] == [f"line {i} of app.cfg" for i in range(7)]


def test_output_on_the_main_screen_after_a_resize_is_new():
    # no full-screen program: what the shell prints after a resize is never a repaint
    ev = [[1.0, "o", "$ cat a\r\nsame\r\n$ "], [2.0, "r", "100x30"], [2.1, "o", "cat a\r\nsame\r\n$ "]]
    assert render(ev)[0].count("same") == 2


def test_import_of_a_real_less_recording_with_resizes_records_each_line_once():
    # recorded from bash + /usr/bin/less 668 in a pty on macOS: 80x24 -> 100x40 (less repaints without
    # clearing) -> 80x10 -> 100x40 (shrink then grow), then q and `head -3 app.cfg`
    cast = (Path(__file__).parent / "data" / "less-resize.cast").read_text(encoding="utf-8")
    _, evs, _, _ = import_cast(cast, source="test", consent="synthetic", license="none")
    out = {e["command"]: e["output"] for e in evs if e["type"] == "command"}
    shown = [line for line in out["less app.cfg"].split("\n") if line.startswith("setting_")]
    assert shown == [f"setting_{i:02d} = value {i}" for i in range(39)]
    assert out["head -3 app.cfg"].split("\n") == [f"setting_{i:02d} = value {i}" for i in range(3)]
    assert [(e["cols"], e["rows"]) for e in evs if e["type"] == "resize"] == [(100, 40), (80, 10), (100, 40)]


# Second review: repeated lines are counted, and only the alternate screen repaints.

def test_new_rows_that_repeat_a_line_on_the_old_screen_are_kept():
    # a taller window shows b(), whose "return 0;" and "}" are also in a(): each old line hides one row only
    ev = [[1.0, "o", "\x1b[?1049h" + CLEAR + "int a() {\r\n  return 0;\r\n}\r\n:"], [2.0, "r", "80x40"],
          [2.05, "o", CLEAR + "int a() {\r\n  return 0;\r\n}\r\nint b() {\r\n  return 0;\r\n}\r\n:"],
          [3.5, "o", "\x1b[?1049l\r$ "]]
    text, _ = render(ev)
    assert lines(text) == ["int a() {", "  return 0;", "}", ":", "int b() {", "  return 0;", "}", "$ "]


def test_a_command_after_ctrl_l_right_after_a_resize_is_recorded():
    # main screen: resize, Ctrl-L (the shell clears and prints its prompt), then the same command again
    ev = [[1.0, "o", "$ ls\r\na.txt\r\nb.txt\r\n$ "], [2.0, "r", "100x30"], [2.1, "o", CLEAR + "$ "],
          [2.4, "o", "ls"], [2.5, "o", "\r\na.txt\r\nb.txt\r\n$ "]]
    text, _ = render(ev)
    assert text.count("$ ls") == 2 and text.count("a.txt") == 2 and text.count("b.txt") == 2


def test_a_new_row_on_the_alternate_screen_right_after_a_resize_is_kept():
    # no clear and not the whole screen again: the program printed a new row that repeats one on screen
    ev = [[1.0, "o", "\x1b[?1049hhello\r\nworld\r\n"], [2.0, "r", "81x24"], [2.2, "o", "world\r\n"]]
    assert render(ev)[0].count("world") == 2


# Third review: the no-clear check looks at each line once, not at how often the screen list holds it.

def _cast_events(name: str) -> list[list]:
    cast = (Path(__file__).parent / "data" / name).read_text(encoding="utf-8")
    return [json.loads(line) for line in cast.splitlines()[1:] if line.strip()]


def test_a_no_clear_repaint_after_scrolling_back_is_not_recorded_again():
    # less on 80x10: j, then k (ESC M and the top row drawn again, so the screen list holds "1" twice),
    # then a taller window: less answers without clearing, "...skipping..." and rows 1-19
    ev = [[1.0, "o", "\x1b[?1049h\x1b[10;1H\r" + "".join(f"{i}\r\n" for i in range(1, 10)) + "nums.txt"],
          [1.5, "o", "\r\x1b[K10\r\n:\x1b[K"], [2.0, "o", "\r\x1b[K\x1b[H\x1bM1\r\n\x1b[10;1H\r\x1b[K:\x1b[K"],
          [2.5, "r", "80x20"],
          [2.51, "o", "...skipping...\r\n" + "".join(f"{i}\r\n" for i in range(1, 20)) + ":\x1b[K"],
          [4.0, "o", "\r\x1b[K\x1b[?1049l$ "]]
    before, _ = render(ev[:3])
    text, _ = render(ev)
    assert lines(text) == [*lines(before), "...skipping...", *[str(i) for i in range(11, 20)], "$ "]


def test_import_of_a_real_less_recording_scrolled_back_then_resized_records_each_line_once():
    # recorded from bash + /usr/bin/less 668 in a pty on macOS: `less nums.txt` (seq 1 100) on 80x10,
    # j, k, then 80x20, q and `head -3 nums.txt`
    evs = _cast_events("less-jk-resize.cast")
    resize_at = next(i for i, e in enumerate(evs) if e[1] == "r")
    before = lines(render(evs[:resize_at])[0])  # what was recorded up to the resize ("1" twice: k drew it)
    _, out, _, _ = import_cast((Path(__file__).parent / "data" / "less-jk-resize.cast").read_text(encoding="utf-8"),
                               source="test", consent="synthetic", license="none")
    cmd = {e["command"]: e["output"] for e in out if e["type"] == "command"}
    assert cmd["less nums.txt"].split("\n") == [*before[1:], "...skipping...", *[str(i) for i in range(11, 20)]]
    assert cmd["head -3 nums.txt"].split("\n") == ["1", "2", "3"]


# KAN-148: git's default pager (less -FRX) repaints on the main screen.

def git_pager(*resizes: tuple[float, str, str]) -> list[list]:
    """`git log` in less -X (main screen) on a 6-row window, then each resize (time, size, its repaint)."""
    ev = [[0.5, "o", "$ "], [1.0, "o", "git log\r\n"], [1.2, "o", page(5)]]
    for t, size, repaint in resizes:
        ev += [[t, "r", size], [t + 0.01, "o", repaint]]
    end = (resizes[-1][0] if resizes else 1.2) + 1.5
    return ev + [[end, "o", "\r\x1b[K"], [end + 0.1, "o", "$ "]]


def test_git_pager_repaint_on_the_main_screen_is_not_recorded_again():
    ev = git_pager((2.0, "100x6", CLEAR + page(5)), (3.0, "120x6", CLEAR + page(5)))
    text, _ = render(ev, rows=6)
    assert [line for line in lines(text) if line.startswith("line")] == [f"line {i} of app.cfg" for i in range(5)]


def test_git_pager_on_a_taller_window_keeps_only_the_new_rows():
    # less -X answers a taller window with "...skipping..." and the page again, without clearing
    text, _ = render(git_pager((2.0, "80x12", "...skipping...\r\n" + page(11))), rows=6)
    assert [line for line in lines(text) if line.startswith("line")] == [f"line {i} of app.cfg" for i in range(11)]


def test_main_screen_repaint_needs_the_window_height():
    # without the height, render can't tell which rows the window showed: recorded again, as before
    ev = git_pager((2.0, "100x6", CLEAR + page(5)))
    assert render(ev)[0].count("line 0 of app.cfg") == 2


def test_the_shell_after_ctrl_l_right_after_a_resize_is_still_recorded_with_the_height_known():
    ev = [[1.0, "o", "$ ls\r\na.txt\r\nb.txt\r\n$ "], [2.0, "r", "100x30"], [2.1, "o", CLEAR + "$ "],
          [2.4, "o", "ls"], [2.5, "o", "\r\na.txt\r\nb.txt\r\n$ "]]
    text, _ = render(ev, rows=4)
    assert text.count("$ ls") == 2 and text.count("a.txt") == 2 and text.count("b.txt") == 2


def test_output_between_takes_the_height_from_the_last_resize_before_the_command():
    ev = [[0.1, "r", "80x6"], *git_pager((2.0, "100x6", CLEAR + page(5)))]
    out, _ = output_between(ev, 1.1, None, rows=40)
    assert out.count("line 0 of app.cfg") == 1


def test_import_of_a_real_git_log_recording_with_resizes_records_each_commit_once():
    # recorded in a pty (Linux, less 590, git with LESS unset so it runs less -FRX): 30 commits on
    # 80x10, then 80x16 (taller: "...skipping..." and the page again) and 90x16 (wider: clear and repaint)
    cast = (Path(__file__).parent / "data" / "git-log-resize.cast").read_text(encoding="utf-8")
    _, evs, _, _ = import_cast(cast, source="test", consent="synthetic", license="none")
    out = {e["command"]: e["output"] for e in evs if e["type"] == "command"}
    shown = [line.split(" ", 1)[1] for line in out["git log --oneline"].split("\n") if "commit number" in line]
    assert shown == [f"commit number {n}" for n in range(30, 15, -1)]
    assert out["echo done"] == "done"


# KAN-149: rows placed with cursor moves (vim) are separate lines.

def test_rows_placed_with_cursor_moves_are_separate_lines():
    ev = [[1.0, "o", "\x1b[?1049h" + CLEAR + "1\r\n2\x1b[2;2H\x1b[K\x1b[3;1H3\x1b[4;1H~\x1b[5;1H~\x1b[6;1Hf.txt  1,1  All"],
          [2.0, "o", "\x1b[?1049l$ "]]
    assert lines(render(ev)[0]) == ["1", "2", "3", "~", "~", "f.txt  1,1  All", "$ "]


def test_a_move_to_column_one_of_the_same_row_overwrites_it():
    ev = [[1.0, "o", "\x1b[?1049h" + CLEAR + "\x1b[3;1H-- INSERT --\x1b[3;1H\x1b[Kabc"], [2.0, "o", "\x1b[?1049l$ "]]
    assert lines(render(ev)[0]) == ["abc", "$ "]


def test_vim_repaint_placed_with_cursor_moves_is_not_recorded_again():
    screen = "  1 alpha\r\n  2 beta\r\n~\x1b[4;1H~\x1b[5;1Hg.txt   1,1   All\x1b[1;5H"
    ev = [[1.0, "o", "\x1b[?1049h" + CLEAR + screen], [2.0, "r", "100x5"],
          [2.05, "o", CLEAR + screen.replace("   ", "      ")], [3.5, "o", "\x1b[?1049l$ "]]
    text, _ = render(ev)
    assert lines(text) == ["  1 alpha", "  2 beta", "~", "~", "g.txt   1,1   All", "$ "]


def test_import_of_a_real_vim_recording_with_resizes_records_the_screen_once():
    # recorded in a pty (Linux, vim 9 -u NONE, number + laststatus=2): 80x10, then 80x20 and 100x14.
    # vim 9 sends CSI > 4 ; 2 m on start, which crashed the scrubber's pyte screen before.
    cast = (Path(__file__).parent / "data" / "vim-resize.cast").read_text(encoding="utf-8")
    _, evs, _, _ = import_cast(cast, source="test", consent="synthetic", license="none")
    out = {e["command"]: e["output"] for e in evs if e["type"] == "command"}
    vim = out["vim g.txt"].split("\n")
    assert vim.count("  1 alpha") == 1 and vim.count("  2 beta") == 1
    assert sum(1 for line in vim if line.startswith("g.txt") and "All" in line) == 1
    # rows a taller window shows for the first time are kept (6 tildes on 80x10), each row at most once
    assert 6 < sum(1 for line in vim if line.strip() == "~") <= 17
    assert out["echo done"] == "done"
