"""The full-screen scan's shortcuts give the same answers as the slow way (KAN-160).

``detect_lines`` must return ``detect_all``'s findings, the same ones in the same order, and a screen
row that keeps its text (``screen._Line``) must read the same as one built cell by cell, whatever the
terminal did to it. Every value here is made up."""

from __future__ import annotations

import json
import random
import string

import pytest

from capture.scrubbing import detect
from capture.scrubbing.detect import LineMemo, detect_all, detect_lines, strip_controls
from capture.scrubbing.planted_set import build_cases

pyte = pytest.importorskip("pyte")
from capture.scrubbing import screen as screen_mod  # noqa: E402

_RNG = random.Random(160)


def _v(n: int = 12) -> str:
    """A made-up value with letters and digits, built when the test runs (no secret-shaped text in git)."""
    return "".join(_RNG.choice(string.ascii_letters) for _ in range(n - 2)) + str(_RNG.randint(10, 99))


_BARE = _v(13)  # a password typed at the shell by mistake (KAN-157)
TOKEN = "gh" + "p_" + "".join(_RNG.choice(string.ascii_letters + string.digits) for _ in range(36))
KEY = " ".join(("RSA", "PRIVATE", "KEY"))
LINES = [
    f"alice@devbox:~/proj$ export DB_PASSWORD={_v()}",
    f"bob@build-01.corp.internal:/srv$ mysql -u root -p{_v()} app",
    "  inet 10.20.30.40/24 brd 10.20.30.255 scope global eth0",
    "  inet6 fe80::1c2b:3cff:fe4d:5e6f/64 scope link",
    "fe80::1c2b:3cff:fe4d:5e6f",
    "10.1.2.3",
    "carol@laptop",
    "/home/dave",
    "C:\\Users\\Erin\\project>dir",
    "Cloning into 'x'... from https://git.internal.example.dev/x.git",
    f"postgres://app:{_v()}@db.prod.corp:5432/app",
    f"Authorization: Bearer {TOKEN}",
    f"token={TOKEN}",
    f'API_KEY="{TOKEN}"',
    f"curl -u frank:{_v()} https://api.internal.corp/v1",
    f"curl -sSu grace:{_v()} https://x.example.org",
    f"docker login -u me -p {_v()} registry.corp.internal",
    f"sshpass -p {_v()} ssh heidi@10.9.8.7",
    f"htpasswd -b .htpasswd ivan {_v()}",
    f"--password {_v()} --token {_v()}",
    "".join(_RNG.choice(string.ascii_letters + string.digits) for _ in range(32)),
    "nothing to see here, just words and a.b.c and 1.2.3",
    "",
    "   ",
    "Last login: Tue Nov 26 10:00:00 2026 from 192.168.1.50",
    "PASS: test-suite (3 tests passed)",
    f"\tindented\twith tabs password: {_v()}",
    f"line with a carriage\rreturn inside DB_TOKEN={_v()}",
    f"ALTER USER app WITH PASSWORD '{_v()}';",
    f"-----BEGIN {KEY}-----",
    "".join(_RNG.choice(string.ascii_letters + string.digits + "+/") for _ in range(64)),
    f"-----END {KEY}-----",
    'curl -d \'{"a": 1,',
    f'  "b": 2}}\' -u judy:{_v()} https://x.corp.internal',
    'DB_PASSWORD="correct horse',
    'battery staple"',
    "CREATE USER 'kim'@'%'",
    f"  IDENTIFIED BY '{_v()}';",
    "line continued with a backslash \\",
    f"  curl -u leo:{_v()} https://y.corp.internal",
    "GRANT ALL ON db.* TO 'mo'@'%' IDENTIFIED",
    f"   WITH mysql_native_password BY '{_v()}';",
    f"SET PASSWORD FOR 'nia'@'%' = PASSWORD('{_v()}');",
    f"set password = '{_v()}'",
    f"CREATE ROLE ops PASSWORD $${_v()}$$;",
    f"CREATE ROLE dev PASSWORD $tag${_v()}$tag$;",
    f'--password "{_v()} with spaces',
    f'and a second line {_v()}"',
    f"token: '{_v()}' secret: \"{_v()}\" api_key='{_v()}'",
    "PASSWORD='never closed",
    f"OTHER_SECRET=\"it\\'s {_v()} \\\"quoted\\\"\"",
    # KAN-157: Wi-Fi keys, and a password typed at the shell (its answer reads the line before it)
    f"nmcli dev wifi connect HomeNet password {_v()}",
    f"psk={_v()}",
    f'  psk="{_v()}"',
    f"    Key Content            : {_v()}",
    "$ security find-generic-password -wa HomeNet",
    _v(),
    f"wpa_passphrase HomeNet {_v()}",
    f"iwctl --psk '{_v()}' station wlan0 connect HomeNet",
    f"dana@thinkpad:~$ {_BARE}",
    f"bash: {_BARE}: command not found",
    "dana@thinkpad:~$ gti status",
    "bash: gti: command not found",
]


def _long_value(units: int, escaped: bool) -> str:
    """A quoted value of exactly ``units`` pattern units, running over several lines: with ``escaped``
    every unit is a backslash and one character (twice as long), the longest a value can be."""
    if escaped:
        return "".join("\\" + ("\n" if k % 40 == 39 else _RNG.choice("ab")) for k in range(units))
    return "".join("\n" if k % 70 == 69 else _RNG.choice("xyz0123 ") for k in range(units))


def _corpus() -> list[str]:
    texts = []
    for case in build_cases():
        events = [json.loads(ln) for ln in case.cast.splitlines()[1:] if ln.strip()]
        for code in ("o", "i"):
            raw = "".join(e[2] for e in events if len(e) >= 3 and e[1] == code)
            clean, _ = strip_controls(raw)
            texts.append(clean.replace("\r\n", "\n"))
    texts.append("\n".join(LINES))
    return texts


def _windows(text: str, rows: int, rng: random.Random):
    """The screens a terminal of ``rows`` rows would show while ``text`` scrolls past, with some rows
    changed on the way, as a multiplexer redraws them."""
    lines = text.split("\n")
    for top in range(0, max(1, len(lines) - rows + 1)):
        screen = lines[top : top + rows]
        if screen and rng.random() < 0.3:
            k = rng.randrange(len(screen))
            screen[k] = screen[k][: rng.randrange(len(screen[k]) + 1)]
        yield "\n".join(screen)


def test_the_detectors_are_still_the_ones_detect_lines_reproduces():
    # detect_lines spells out DETECTORS pass by pass: a detector added there must be added here too
    assert [d.__name__ for d in detect.DETECTORS] == [
        "detect_private_keys", "detect_known_tokens", "detect_connection_strings", "detect_assignments",
        "detect_inline_credentials", "detect_unknown_commands", "detect_printed_keys", "detect_user_at_host",
        "detect_home_dirs", "detect_ips",
        "detect_hostnames", "detect_high_entropy"]


@pytest.mark.parametrize("rows", [1, 3, 8, 24])
def test_detect_lines_is_detect_all_screen_after_screen(rows):
    rng = random.Random(rows)
    memo = LineMemo()  # one memo for every screen, as a scan keeps it
    checked = 0
    for text in _corpus():
        for window in _windows(text, rows, rng):
            assert detect_lines(window, memo) == detect_all(window)
            checked += 1
    assert checked > 100


def test_detect_lines_is_detect_all_on_shuffled_and_cut_lines():
    rng = random.Random(7)
    memo = LineMemo()
    pool = [ln for t in _corpus() for ln in t.split("\n")] + LINES
    for _ in range(400):
        picked = [rng.choice(pool) for _ in range(rng.randrange(1, 30))]
        if rng.random() < 0.5:  # a line cut anywhere, a value split over two lines
            k = rng.randrange(len(picked))
            cut = rng.randrange(len(picked[k]) + 1)
            picked[k : k + 1] = [picked[k][:cut], picked[k][cut:]]
        text = "\n".join(picked)
        assert detect_lines(text, memo) == detect_all(text)


@pytest.mark.parametrize("units", [500, 511, 512, 513, 700])
@pytest.mark.parametrize("escaped", [False, True])
def test_a_quoted_value_as_long_as_a_pattern_allows_is_found_the_same(units, escaped):
    # the quoted-value passes search each line with the text cut _QUOTED_REACH past it: a value of the
    # longest length the pattern takes, with backslashes doubling it, must still end inside that cut
    value = _long_value(units, escaped)
    for key in ("DB_PASSWORD=", "--token "):
        for q in ('"', "'"):
            for text in (f"x\n{key}{q}{value}{q}\ny", f"{key}{q}{value}{q} and {key}{q}short1234{q}"):
                found = detect_all(text)
                assert detect_lines(text, LineMemo()) == found
                # up to 512 units the whole value is one finding, from the line its key is on
                assert any(f.value == value for f in found) == (units <= 512)


def test_a_full_memo_starts_again_and_still_answers_the_same(monkeypatch):
    monkeypatch.setattr(detect, "LINE_MEMO_MAX", 3)
    memo = LineMemo()
    text = "\n".join(LINES)
    for _ in range(3):
        assert detect_lines(text, memo) == detect_all(text)
    assert len(memo.lines) <= 3 and len(memo.commands) <= 3


# -- rows that keep their text ---------------------------------------------------------------------

def _plain_row(screen, y: int) -> str:
    """How the scan built a row before KAN-160: ask every column for its character."""
    line = screen.buffer[y]
    return "".join(line[x].data or " " for x in range(screen.columns)).rstrip()


_PIECES = [
    "\x1b[{r};{c}H", "\x1b[K", "\x1b[1K", "\x1b[2K", "\x1b[J", "\x1b[1J", "\x1b[2J", "\x1b[{n}@", "\x1b[{n}P",
    "\x1b[{n}X", "\x1b[{n}L", "\x1b[{n}M", "\x1b[{t};{b}r", "\x1bD", "\x1bM", "\x1bE", "\r\n", "\n", "\r", "\x08",
    "\x1b[?5h", "\x1b[?5l", "\x1b[4h", "\x1b[4l", "\x1b[?7l", "\x1b[?7h", "\x1b#8", "\x1b[{n}S", "\x1b[{n}T",
    "\t", "e\u0301", "中文", "\x1b[1;31m", "\x1b[0m", "RESIZE", "\x1bc",
]


def _feed(rng: random.Random) -> str:
    p = rng.choice(_PIECES)
    if p == "RESIZE":
        return p
    if "{" in p:
        p = p.format(r=rng.randint(1, 12), c=rng.randint(1, 30), n=rng.randint(1, 5), t=rng.randint(1, 5),
                     b=rng.randint(6, 12))
    if rng.random() < 0.6:
        p += "".join(rng.choice(string.ascii_letters + string.digits + " =:-_") for _ in range(rng.randint(1, 40)))
    return p


@pytest.mark.parametrize("seed", range(12))
def test_a_row_that_keeps_its_text_reads_like_one_built_cell_by_cell(seed):
    rng = random.Random(seed)
    cols, lines = rng.choice([(20, 6), (30, 12), (80, 24)])
    kept, plain = screen_mod._TrackingScreen(cols, lines), pyte.Screen(cols, lines)
    streams = pyte.Stream(kept), pyte.Stream(plain)
    for _ in range(600):
        piece = _feed(rng)
        if piece == "RESIZE":
            size = (rng.randint(3, 14), rng.randint(10, 40))
            kept.resize(*size)
            plain.resize(*size)
        else:
            for s in streams:
                s.feed(piece)
        if rng.random() < 0.5:
            rows = [y for y in range(kept.lines)]
            assert [screen_mod._row_text(kept, y) for y in rows] == [_plain_row(plain, y) for y in rows]
    assert [screen_mod._row_text(kept, y) for y in range(kept.lines)] == [_plain_row(plain, y) for y in range(plain.lines)]
