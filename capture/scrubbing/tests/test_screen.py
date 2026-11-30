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


@pytest.fixture
def unfollowed_shifts(monkeypatch):
    """Cells shifted by ICH/DCH without their raw offsets, as before KAN-159: the mapping can't be
    trusted, so these tests reach the blanking fallback the way a real unmappable screen does."""
    monkeypatch.setattr(screen_mod._TrackingScreen, "insert_characters", screen_mod.pyte.Screen.insert_characters)
    monkeypatch.setattr(screen_mod._TrackingScreen, "delete_characters", screen_mod.pyte.Screen.delete_characters)
    screen_mod._scan_segment_cached.cache_clear()  # a segment rendered by another test is cached
    yield
    screen_mod._scan_segment_cached.cache_clear()


def test_cells_shifted_by_delete_characters_keep_their_raw_offsets():
    # KAN-159: ESC[2P deletes two characters and the rest of the row moves left with its
    # raw offsets, so the token is mapped exactly: replaced, and the screen is not blanked
    tok = _token(2)
    cast = _cast(ALT_ON, "\x1b[1;1HXX" + tok[:15], "\x1b[1;1H\x1b[2P", f"\x1b[1;16H{tok[15:]}", ALT_OFF)
    text = _output(scrub_cast_text(cast))
    assert "<SCREEN_" not in text and text.count("<TOKEN_1>") == 1
    for i in range(len(tok) - 7):
        assert tok[i : i + 8] not in text


def test_cells_shifted_by_insert_characters_keep_their_raw_offsets():
    # KAN-159: a letter inserted mid-value with ICH (readline and screen edit a typed line this way)
    # shifts the rest of the row right with its raw offsets: one placeholder, nothing blanked
    outs = _typed_in_vim("hunt3rPssw0rd", "\x1b[1;20H\x1b[@a") + [ALT_OFF]
    learned, scan = _learned(outs)
    assert learned == [("PASSWORD", _TYPED)]
    assert not any(c.kind == "SCREEN" for c in scan.covers)
    text = _output(scrub_cast_text(_cast(*outs, width=60, height=10)))
    assert text.count("<PASSWORD_1>") == 1 and "<PASSWORD_2>" not in text and "<SCREEN_" not in text
    assert all(_TYPED[i:i + 5] not in text for i in range(len(_TYPED) - 4))


def test_insert_mode_while_drawing_keeps_raw_offsets():
    # insert mode (ESC[4h) makes every drawn character an ICH first
    tok = _token(7)
    cast = _cast(ALT_ON, "\x1b[2;1H" + tok[:10] + tok[12:], "\x1b[2;11H\x1b[4h" + tok[10:12] + "\x1b[4l", ALT_OFF)
    text = _output(scrub_cast_text(cast))
    assert "<SCREEN_" not in text and "<TOKEN_1>" in text
    assert all(tok[i : i + 8] not in text for i in range(len(tok) - 7))


def test_a_cell_erased_under_a_value_still_falls_back_to_blanking():
    # ECH (ESC[X) blanks the X inside the quoted value: the cell shows a space its raw offset
    # did not draw, so the mapping can't be trusted and the segment is blanked
    cast = _cast(ALT_ON, '\x1b[1;1HDB_PASSWORD="correctXhorse battery"', "\x1b[1;21H\x1b[X", ALT_OFF, "$ ")
    text = _output(scrub_cast_text(cast))
    assert "<SCREEN_1>" in text
    assert "horse" not in text and "battery" not in text


def test_shifted_cells_fall_back_to_blanking_the_screen(unfollowed_shifts):
    # the same as above with the shift not followed: the cells left of the cursor no longer
    # sit where their raw bytes drew them, so the whole segment is blanked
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


# Review round 5. Fake values only.
_TYPED = "hunt3r" + "Passw0rd"  # split so the generic-api-key rule of Gitleaks does not flag the fake value

def _typed_in_vim(value: str, fix: str = "") -> list[str]:
    """DB_PASSWORD= drawn, then the value one key per event, as vim echoes typing."""
    outs = [ALT_ON, "\x1b[1;1HDB_PASSWORD="]
    outs += [f"\x1b[1;{13 + k}H{ch}" for k, ch in enumerate(value)]
    return outs + ([fix] if fix else [])


def _learned(outputs: list[str], width: int = 60, height: int = 10):
    raw = "".join(outputs)
    bounds, pos = [], 0
    for o in outputs:
        bounds.append((pos, pos + len(o)))
        pos += len(o)
    scan = screen_mod.scan_alt_screens(raw, bounds, width, height)
    return sorted((f.kind, f.value) for f in scan.findings), scan


def test_screen_pass_learns_only_the_finished_value():
    # N10: every intermediate screen (hunt, hunt3r, ...) is a finding; only the full value is learned
    learned, scan = _learned(_typed_in_vim("hunt3rPassw0rd") + [ALT_OFF])
    assert learned == [("PASSWORD", _TYPED)]
    assert not any(c.kind == "SCREEN" for c in scan.covers)


def test_blanking_fallback_learns_one_value_per_secret(unfollowed_shifts):
    # N10 (review G5): a missed letter inserted mid-line with ICH (CSI @), the shift not followed,
    # makes the cell mapping unsafe, so the segment is blanked. Still learn the value, once, in full.
    outs = _typed_in_vim("hunt3rPssw0rd", "\x1b[1;20H\x1b[@a") + [ALT_OFF]
    learned, scan = _learned(outs)
    assert learned == [("PASSWORD", _TYPED)]
    assert any(c.kind == "SCREEN" for c in scan.covers)


def test_unrelated_text_sharing_a_prefix_survives_the_fallback(unfollowed_shifts):
    after = "\r\n$ echo hunting season; ls hunt3r-notes/\r\nhunting season\r\n$ echo hunt3rPassw0rd\r\n"
    text = _output(scrub_cast_text(_cast(*_typed_in_vim("hunt3rPssw0rd", "\x1b[1;20H\x1b[@a"), ALT_OFF, after, width=60, height=10)))
    assert "<SCREEN_1>" in text
    assert "echo hunting season; ls hunt3r-notes/\r\nhunting season" in text
    assert "hunt3rPassw0rd" not in text and "$ echo <PASSWORD_" in text  # the value learned on screen spreads


def test_unrelated_text_sharing_a_prefix_survives_the_mapped_path():
    after = "\r\n$ echo hunting season; ls hunt3r-notes/\r\nhunting season\r\n"
    text = _output(scrub_cast_text(_cast(*_typed_in_vim("hunt3rPassw0rd"), ALT_OFF, after, width=60, height=10)))
    assert "echo hunting season; ls hunt3r-notes/\r\nhunting season" in text
    assert "hunt3rPassw0rd" not in text and "<SCREEN_" not in text


_WRAP_ROW = "# padding text ab DB_PASSWORD=fakeScre"  # fills the row: the value wraps after "fakeScre"


def _no_fragment(text: str, value: str = "fakeScreenSecret42") -> bool:
    return all(value[i:i + 6] not in text for i in range(len(value) - 5))


def test_value_wrapped_at_the_right_edge_drawn_bottom_up():
    # N11 (review C2): less scrolling back: the continuation row is drawn first, ESC M
    # (reverse index) scrolls it down, then the first row is drawn above it
    w = len(_WRAP_ROW)
    text = _output(scrub_cast_text(_cast(ALT_ON, "\x1b[1;1HenSecret42", "\x1b[1;1H\x1bM\x1b[1;1H" + _WRAP_ROW, ALT_OFF,
                                         width=w, height=10)))
    assert _no_fragment(text) and text.count("<PASSWORD_1>") == 1 and "<PASSWORD_2>" not in text
    assert "# padding text ab DB_PASSWORD=" in text and "<SCREEN_" not in text


def test_value_wrapped_with_crlf_at_the_right_edge():
    # N11 (review D): the program writes CRLF where the row is full instead of relying on autowrap
    w = len(_WRAP_ROW)
    text = _output(scrub_cast_text(_cast(ALT_ON, "\x1b[1;1H" + _WRAP_ROW + "\r\nenSecret42", ALT_OFF, width=w, height=10)))
    assert _no_fragment(text) and "<PASSWORD_1>" in text and "<PASSWORD_2>" not in text and "<SCREEN_" not in text


def test_rescrub_of_an_overdrawn_value_is_a_no_op():
    # N13: Secret42 drawn at column 21, then DB_PASSWORD=fakeScreen from column 1 hides its "Se".
    # The hidden "Se" is removed too, so a second scrub finds nothing new.
    w = len(_WRAP_ROW)
    once = scrub_cast_text(_cast(ALT_ON, "\x1b[3;21HSecret42", "\x1b[3;1HDB_PASSWORD=fakeScreen", ALT_OFF, width=w, height=10))
    twice = scrub_cast_text(once)
    assert read_cast(twice).events == read_cast(once).events
    assert read_cast(twice).header["redaction"] == read_cast(once).header["redaction"]
    assert read_cast(once).header["redaction"]["replaced"] == {"PASSWORD": 1}
    # Review round 6 (R6-scrub-9): the placeholder goes where the value starts on screen now,
    # after its key; the suffix drawn first at column 21 is only removed.
    assert "Se<PASSWORD_1>" not in _output(once) and "\x1b[3;21H\x1b[3;1HDB_PASSWORD=<PASSWORD_1>" in _output(once)


# Review round 6 (R6-scrub-9..12). Fake values only.

_V = "fakeQvXr7mTzK2pLw9"


def _cup(r: int, c: int) -> str:
    return f"\x1b[{r};{c}H"


def _once_twice(*outs: str, width: int = 40, height: int = 6):
    once = scrub_cast_text(_cast(*outs, width=width, height=height))
    return once, scrub_cast_text(once)


def test_value_drawn_before_its_key_then_redrawn_is_removed():
    # R6-scrub-9 O1: the value is drawn first, then the whole line over it. The first draw
    # is no longer on screen, but it is in the recording.
    once, twice = _once_twice(ALT_ON, _cup(2, 17) + _V[4:], _cup(2, 1) + "DB_PASSWORD=" + _V, ALT_OFF)
    assert all(_V[i:i + 4] not in _output(once) for i in range(len(_V) - 3))
    assert read_cast(twice).events == read_cast(once).events
    assert read_cast(twice).header["redaction"] == read_cast(once).header["redaction"] == {
        "version": read_cast(once).header["redaction"]["version"], "replaced": {"PASSWORD": 1}}


def test_rescrub_with_a_placeholder_drawn_over_in_part_is_a_no_op():
    # R6-scrub-9 O3: a re-render shows the tail of one placeholder next to another
    once, twice = _once_twice(ALT_ON, _cup(2, 32) + "mTzK2pLw9", _cup(2, 11) + "DB_PASS", _cup(2, 18) + "WORD=fakeQvXr7",
                              _cup(3, 18) + "  ", _cup(2, 11) + "DB_PASSWORD=" + _V, ALT_OFF + "$ ")
    assert read_cast(twice).events == read_cast(once).events
    assert read_cast(twice).header["redaction"] == read_cast(once).header["redaction"]


def test_overdraw_fuzz_leaves_no_piece_and_rescrub_is_a_no_op():
    # R6-scrub-9: the reviewer's fuzzer (fixed seed). DB_PASSWORD=<V> is cut into 2-4 pieces drawn
    # in random order with filler drawn over them, then the whole line is redrawn.
    rng = random.Random(1234)
    pieces6 = {_V[i:i + 6] for i in range(len(_V) - 5)}
    bad = []
    for t in range(300):
        w, line = 40, "DB_PASSWORD=" + _V
        col = rng.randint(1, w - len(line) + 1)
        cuts = sorted(rng.sample(range(1, len(line)), rng.randint(1, 3)))
        segs, prev = [], 0
        for c in cuts + [len(line)]:
            segs.append((prev, line[prev:c]))
            prev = c
        rng.shuffle(segs)
        evs = ["\x1b[?1049h"]
        for off, s in segs:
            evs.append(_cup(2, col + off) + s)
            if rng.random() < 0.4:
                fc = rng.randint(1, w - 3)
                evs.append(_cup(2 if rng.random() < 0.5 else 3, fc) + rng.choice(["ab", "xyz", "  ", "QQQQ"]))
        evs += [_cup(2, col) + line, ALT_OFF + "$ "]
        once, twice = _once_twice(*evs, width=w)
        out = _output(once)
        if any(p in out for p in pieces6) or read_cast(twice).events != read_cast(once).events \
                or read_cast(twice).header["redaction"] != read_cast(once).header["redaction"]:
            bad.append(t)
    assert bad == []


_ROW = "# prod settings: DB_PASSWORD=fakeVal9xyz"  # fills the row exactly


def test_full_row_followed_by_another_line_is_not_joined():
    # R6-scrub-10 W4b: the next row is a different line (reached with CRLF); it stays, and the
    # value on the full row is learned and replaced on the main screen too
    after = "$ echo $DB_PASSWORD\r\nfakeVal9xyz\r\n"
    text = _output(scrub_cast_text(_cast(ALT_ON, _cup(1, 1) + _ROW + "\r\nStatus:ok", ALT_OFF, after, width=len(_ROW), height=10)))
    assert "Status:ok" in text and "fakeVal9xyz" not in text
    # W4: the same reached with a cursor move; the value is still learned on its own
    text = _output(scrub_cast_text(_cast(ALT_ON, _cup(1, 1) + _ROW + _cup(2, 1) + "Status:ok", ALT_OFF, after,
                                         width=len(_ROW), height=10)))
    assert "fakeVal9xyz" not in text


def test_two_secrets_on_the_same_cells_are_both_learned_on_the_fallback(unfollowed_shifts):
    # R6-scrub-11 W5: one secret cleared and another drawn on the same cells, then an ICH (the shift
    # not followed) forces the blanking fallback. Both values are learned, so the first one echoed
    # later is replaced.
    a, b = "fakeAlpha1x", "fakeBravoLonger22zz"
    text = _output(scrub_cast_text(_cast(
        ALT_ON, _cup(1, 13) + a + _cup(1, 1) + "DB_PASSWORD=", _cup(1, 1) + "\x1b[2K",
        _cup(1, 14) + b + _cup(1, 1) + "API_PASSWORD=", _cup(1, 30) + "\x1b[@q", ALT_OFF,
        "$ echo $DB_PASSWORD\r\n" + a + "\r\n", width=60, height=10)))
    assert a not in text and b not in text and "<SCREEN_1>" in text


def test_value_wrapped_behind_a_number_gutter_or_showbreak():
    # R6-scrub-12: vim :set number (blank gutter on the continuation row) and showbreak="> "
    v = "fakeScreenSecret42QwXyZ9876543mnop"
    w = 40
    head = "  1 DB_PASSWORD="
    text = _output(scrub_cast_text(_cast(
        ALT_ON, _cup(1, 1) + head + v[: w - len(head)] + _cup(2, 1) + "    " + v[w - len(head):], ALT_OFF, width=w, height=10)))
    assert _no_fragment(text, v)
    head = "DB_PASSWORD="
    text = _output(scrub_cast_text(_cast(
        ALT_ON, _cup(1, 1) + head + v[: w - len(head)] + _cup(2, 1) + "> " + v[w - len(head):], ALT_OFF, width=w, height=10)))
    assert _no_fragment(text, v)
