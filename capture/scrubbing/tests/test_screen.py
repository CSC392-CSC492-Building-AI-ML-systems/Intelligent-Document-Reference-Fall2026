"""Full-screen programs (KAN-146): secrets drawn in pieces on the alternate screen."""

from __future__ import annotations

import json
import random
import string
import time

import pytest

from capture.scrubbing import read_cast, scrub_cast_text
from capture.scrubbing import screen as screen_mod
from capture.scrubbing.screen import alt_screen_segments

ALT_ON, ALT_OFF = "\x1b[?1049h\x1b[H\x1b[2J", "\x1b[?1049l"


def _cast(*outputs: str, width: int = 80, height: int = 24) -> str:
    header = {"version": 2, "width": width, "height": height}
    events = [[round(0.1 * (i + 1), 3), "o", o] for i, o in enumerate(outputs)]
    return "\n".join(json.dumps(x) for x in [header, *events]) + "\n"


def _output(cast: str) -> str:
    return "".join(e[2] for e in read_cast(cast).events if e[1] == "o")


def _token(seed: int = 1) -> str:
    r = random.Random(seed)
    return "gh" + "p_" + "".join(r.choice(string.ascii_letters + string.digits) for _ in range(36))


def test_segments_found():
    raw = "a" + ALT_ON + "bc" + ALT_OFF + "d\x1b[?47hxy"
    assert [raw[a:b] for a, b in alt_screen_segments(raw)] == ["\x1b[H\x1b[2Jbc", "xy"]


def test_token_drawn_out_of_order_is_one_placeholder():
    tok = _token()
    out = scrub_cast_text(_cast(ALT_ON, f"\x1b[3;21H{tok[20:]}", "\x1b[1;1H|", f"\x1b[3;1H{tok[:20]}", ALT_OFF))
    text = _output(out)
    assert tok[:8] not in text and tok[-8:] not in text
    assert text.count("<TOKEN_1>") == 1 and "<TOKEN_2>" not in text


def test_plain_text_on_the_alternate_screen_is_untouched():
    cast = _cast(ALT_ON, "\x1b[1;1Hserver {", "\x1b[2;5Hlisten 80;", "\x1b[3;1H}", ALT_OFF)
    assert read_cast(scrub_cast_text(cast)).events == read_cast(cast).events


def test_shifted_cells_fall_back_to_blanking_the_screen():
    # ESC[2P deletes two characters, so the cells left of the cursor no longer
    # sit where their raw bytes drew them: the mapping can't be trusted
    tok = _token(2)
    cast = _cast(ALT_ON, "\x1b[1;1HXX" + tok[:15], "\x1b[1;1H\x1b[2P", f"\x1b[1;16H{tok[15:]}", ALT_OFF)
    text = _output(scrub_cast_text(cast))
    assert "<SCREEN_1>" in text
    for i in range(len(tok) - 7):
        assert tok[i : i + 8] not in text


def test_without_pyte_alternate_screens_are_blanked(monkeypatch):
    monkeypatch.setattr(screen_mod, "HAVE_PYTE", False)
    tok = _token(3)
    text = _output(scrub_cast_text(_cast("$ less x\r\n", ALT_ON, f"\x1b[1;1H{tok[:9]}", f"\x1b[1;10H{tok[9:]}", ALT_OFF, "$ ")))
    assert "<SCREEN_1>" in text and "$ less x" in text
    assert all(tok[i : i + 8] not in text for i in range(len(tok) - 7))


def test_v3_terminal_size_is_used():
    tok = _token(4)
    header = {"version": 3, "term": {"cols": 50, "rows": 10}}
    events = [[0.1, "o", ALT_ON], [0.1, "o", f"\x1b[9;31H{tok[20:]}"], [0.1, "o", "\x1b[1;1H|"],
              [0.1, "o", f"\x1b[9;11H{tok[:20]}"], [0.1, "o", ALT_OFF]]
    cast = "\n".join(json.dumps(x) for x in [header, *events]) + "\n"
    assert "<TOKEN_1>" in _output(scrub_cast_text(cast))


def _pieces_cast(tok: str, col: int, before: list, width: int, height: int) -> str:
    """htop-style: the token drawn 4 characters at a time, right to left, with a
    meter redrawn between pieces, so no piece is long enough to match alone."""
    header = {"version": 2, "width": width, "height": height}
    events = [*before, [1.0, "o", ALT_ON]]
    for k, i in enumerate(reversed(range(0, len(tok), 4))):
        events.append([1.1 + k / 10, "o", f"\x1b[5;{col + i}H{tok[i:i + 4]}\x1b[1;1HCPU {10 + k}% "])
    events.append([9.0, "o", ALT_OFF])
    return "\n".join(json.dumps(x) for x in [header, *events]) + "\n"


def _leaked(tok: str, text: str) -> list[str]:
    return [tok[i:i + 4] for i in range(0, len(tok), 4) if tok[i:i + 4] in text]


def test_window_made_wider_before_the_program_starts():
    # recorded at 80 columns, window widened to 200, token drawn at column 100:
    # rendered at the old width every piece would pile up in column 80
    tok = _token(5)
    text = _output(scrub_cast_text(_pieces_cast(tok, 100, [[0.5, "r", "200x50"]], 80, 24)))
    assert _leaked(tok, text) == [] and "<TOKEN_1>" in text
    assert "CPU 10%" in text and "<SCREEN_" not in text  # mapped exactly, nothing else blanked


def test_window_made_wider_while_the_program_runs():
    tok = _token(6)
    header = {"version": 2, "width": 80, "height": 24}
    events = [[0.1, "o", ALT_ON + "\x1b[1;1Hhtop"], [0.2, "r", "160x40"], [0.3, "o", "\x1b[2J"]]
    for k, i in enumerate(reversed(range(0, len(tok), 4))):
        events.append([0.4 + k / 10, "o", f"\x1b[30;{110 + i}H{tok[i:i + 4]}\x1b[1;1HCPU {k}% "])
    events.append([9.0, "o", ALT_OFF])
    cast = "\n".join(json.dumps(x) for x in [header, *events]) + "\n"
    text = _output(scrub_cast_text(cast))
    assert _leaked(tok, text) == [] and "<TOKEN_1>" in text and "<SCREEN_" not in text


def test_window_made_narrower():
    tok = _token(7)
    text = _output(scrub_cast_text(_pieces_cast(tok, 10, [[0.5, "r", "80x24"]], 200, 50)))
    assert _leaked(tok, text) == [] and "<TOKEN_1>" in text


def test_long_vim_session_is_fast_enough():
    """A long full-screen session: about 2,000 redraw events of a 120x32 screen."""
    r = random.Random(5)
    outs = [ALT_ON]
    for i in range(2000):
        row = 1 + i % 31
        outs.append(f"\x1b[{row};1H" + "".join(r.choice(string.ascii_lowercase + " ") for _ in range(60)))
    outs.append(ALT_OFF)
    cast = _cast(*outs, width=120, height=32)
    t = time.perf_counter()
    scrub_cast_text(cast)
    assert time.perf_counter() - t < 30


@pytest.mark.parametrize("rows", [24])
def test_rescrub_after_screen_pass_is_a_no_op(rows):
    tok = _token(6)
    once = scrub_cast_text(_cast(ALT_ON, f"\x1b[3;21H{tok[20:]}", "\x1b[1;1H|", f"\x1b[3;1H{tok[:20]}", ALT_OFF))
    twice = scrub_cast_text(once)
    assert read_cast(twice).events == read_cast(once).events
