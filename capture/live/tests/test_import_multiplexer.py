"""Recordings worked inside screen or tmux import with their commands (KAN-159).

The shell runs on the alternate screen there, and the multiplexer edits the typed line in place (insert
and delete characters, cursor moves). Before KAN-159 the scrubber's full-screen pass could not follow an
edited row and blanked the whole session, so nothing was imported, and the importer's light renderer cut
an edited line short. Made-up sessions only."""

from __future__ import annotations

import json

from capture.live import import_cast
from capture.live import multiplexer

PROMPT = "alice@devbox:~/proj$ "  # a made-up user and host: the scrubber hides them on every prompt row
SCREEN_ON = "\x1b[?1049h\x1b[1;12r\x1b[H\x1b[2J"  # what screen sends first: alternate screen, scroll region, clear
SCREEN_OFF = "\x1b[?1049l[screen is terminating]\r\n"


class Session:
    """A recording built key by key: every keystroke an input event and its echo an output event."""

    def __init__(self, *, width: int = 60, height: int = 12) -> None:
        self.header = {"version": 2, "width": width, "height": height, "timestamp": 1764200000}
        self.ev: list[list] = []
        self.t = 0.1

    def out(self, text: str) -> "Session":
        self.ev.append([round(self.t, 3), "o", text])
        self.t += 0.05
        return self

    def key(self, keys: str, echo: str | None = None) -> "Session":
        """One keystroke (or escape sequence) and what the terminal draws for it."""
        self.ev.append([round(self.t, 3), "i", keys])
        if echo:
            self.ev.append([round(self.t + 0.002, 3), "o", echo])
        self.t += 0.1
        return self

    def type(self, text: str) -> "Session":
        for ch in text:
            self.key(ch, ch)
        return self

    def enter(self, answer: str) -> "Session":
        self.key("\r")
        self.t -= 0.08
        return self.out("\r\n" + answer)

    def cast(self) -> str:
        return "\n".join(json.dumps(x) for x in [self.header, *self.ev]) + "\n"


def commands(cast: str) -> list[dict]:
    _, events, _, _ = import_cast(cast, source="test", consent="yes", license="none")
    return [e for e in events if e["type"] == "command"]


def ssh_fixed_at_home() -> Session:
    """"sh alice@devbox uptime" typed, then Home and "s" inserted with ICH: the user and host, which the
    scrubber finds on screen, move one cell right."""
    s = Session().out(SCREEN_ON).out(PROMPT).type("sh alice@devbox uptime")
    s.key("\x01", "\x1b[22D").key("s", "\x1b[@s")
    return s.enter("ssh: connect to host devbox port 22: Connection refused\r\n" + PROMPT)


def test_a_line_edited_inside_screen_is_scrubbed_and_imported():
    # before KAN-159 the shifted cells could not be mapped, the whole session was blanked and nothing imported
    s = ssh_fixed_at_home().type("ls").enter("notes.txt\r\n" + PROMPT).out(SCREEN_OFF)
    header, events, cast, _ = import_cast(s.cast(), source="test", consent="yes", license="none")
    cmds = [e for e in events if e["type"] == "command"]
    assert [c["command"] for c in cmds] == ["ssh <USER_1>@<HOST_1> uptime", "ls"]
    assert "Connection refused" in cmds[0]["output"] and "notes.txt" in cmds[1]["output"]
    assert "SCREEN" not in header["redaction"]["replaced"]
    assert "alice" not in cast and "devbox" not in cast
    assert all("alice" not in json.dumps(e) and "devbox" not in json.dumps(e) for e in events)


def test_a_line_edited_inside_screen_is_imported_whole():
    # "git sttus": three keys left, then "a" inserted with ICH; screen sends the moves as CUB. Read as a
    # stream the line is "git sttusa"; on the screen it is "git status".
    s = Session().out(SCREEN_ON).out(PROMPT).type("git sttus")
    for _ in range(3):
        s.key("\x1b[D", "\x1b[D")
    s.key("a", "\x1b[@a").enter("On branch main\r\n" + PROMPT).type("ls").enter("notes.txt\r\n" + PROMPT).out(SCREEN_OFF)
    cmds = commands(s.cast())
    assert [c["command"] for c in cmds] == ["git status", "ls"]
    assert "On branch main" in cmds[0]["output"]


def test_a_history_line_recalled_inside_tmux_is_imported_as_shown():
    # Up twice at the prompt on row 3: tmux moves the cursor back after the prompt, clears the rest of
    # the row and draws the recalled line; the second recall leaves only "ls" on screen
    s = Session().out(SCREEN_ON).out(PROMPT).type("make test").enter("ok\r\n" + PROMPT)
    s.key("\x1b[A", "\x1b[3;22Hmake test").key("\x1b[A", "\x1b[3;22H\x1b[Kls").enter("notes.txt\r\n" + PROMPT).out(SCREEN_OFF)
    assert [c["command"] for c in commands(s.cast())] == ["make test", "ls"]


FAKE_TOKEN = "fakeT0ken" + "Va1ue9QxZ"  # split so secret scanners don't flag the made-up value


def test_a_line_read_off_the_screen_is_scrubbed_with_the_sessions_map():
    # the key is typed with a letter missing and fixed with ICH, so the output stream never holds
    # "API_TOKEN=" whole; the full-screen pass learns the value, and the line read off the raw screen
    # gets the same placeholder
    s = Session().out(SCREEN_ON).out(PROMPT).type(f"export API_TOKN={FAKE_TOKEN}")
    for _ in range(len(FAKE_TOKEN) + 2):
        s.key("\x1b[D", "\x1b[D")
    s.key("E", "\x1b[@E").enter(PROMPT).type("echo done").enter("done\r\n" + PROMPT).out(SCREEN_OFF)
    header, events, cast, _ = import_cast(s.cast(), source="test", consent="yes", license="none")
    cmds = [e["command"] for e in events if e["type"] == "command"]
    assert cmds == ["export API_TOKEN=<SECRET_1>", "echo done"]
    assert FAKE_TOKEN not in cast and all(FAKE_TOKEN[:8] not in json.dumps(e) for e in events)
    assert header["redaction"]["replaced"].get("SECRET") == 1


def test_no_line_is_read_off_a_screen_the_scrubber_blanked(monkeypatch):
    from capture.scrubbing import screen as screen_mod

    # the shift not followed (as before KAN-159): the segment can't be mapped and is blanked
    monkeypatch.setattr(screen_mod._TrackingScreen, "insert_characters", screen_mod.pyte.Screen.insert_characters)
    screen_mod._scan_segment_cached.cache_clear()

    def must_not_run(*a, **k):
        raise AssertionError("read a blanked screen")

    monkeypatch.setattr(multiplexer, "commands_on_screen", must_not_run)
    header, _, cast, _ = import_cast(ssh_fixed_at_home().out(SCREEN_OFF).cast(), source="test", consent="yes",
                                     license="none")
    assert "SCREEN" in header["redaction"]["replaced"] and "devbox" not in cast
    screen_mod._scan_segment_cached.cache_clear()


def test_a_plain_shell_is_read_as_before(monkeypatch):
    # no alternate screen: the screen pass changes nothing, events are the same with and without it
    s = Session().out(PROMPT).type("echo hi").enter("hi\r\n" + PROMPT).type("vim notes.txt")
    s.enter("\x1b[?1049h\x1b[H\x1b[2J~\r\n~\r\n").key(":", ":").type("q").enter("\x1b[?1049l" + PROMPT)
    s.type("ls").enter("notes.txt\r\n" + PROMPT)
    with_pass = commands(s.cast())
    monkeypatch.setattr(multiplexer, "commands_on_screen", lambda *a, **k: [])
    assert commands(s.cast()) == with_pass
    assert [c["command"] for c in with_pass] == ["echo hi", "vim notes.txt", "ls"]


def test_the_busybox_and_alpine_default_prompt():
    s = Session().out(SCREEN_ON).out("box:~/proj# ").type("apk add git").enter("OK: 20 MiB in 30 packages\r\nbox:~/proj# ")
    s.out(SCREEN_OFF)
    cmds = commands(s.cast())
    assert [(c["command"], c["cwd"]) for c in cmds] == [("apk add git", "~/proj")]


def test_output_that_scrolled_off_the_top_is_kept():
    # a 6-row window: the 10 lines of output scroll the command line itself away before the next prompt
    lines = "".join(f"line {i}\r\n" for i in range(10))
    s = Session(height=6).out(SCREEN_ON.replace("1;12r", "1;6r")).out(PROMPT).type("seq 10")
    s.enter(lines + PROMPT).type("pwd").enter("/srv/proj\r\n" + PROMPT).out(SCREEN_OFF)
    cmds = commands(s.cast())
    assert [c["command"] for c in cmds] == ["seq 10", "pwd"]
    assert cmds[0]["output"].split("\n") == [f"line {i}" for i in range(10)]
    assert cmds[1]["output"] == "/srv/proj"  # the prompt drawn after it is not output


def test_a_screen_nothing_was_drawn_on_is_not_read_again():
    # screen's C-a s stops output: the next Enter comes with nothing drawn since, and the row still shows
    # the line before, which is not what that Enter ran
    s = Session().out(SCREEN_ON).out(PROMPT).type("make").enter("done\r\n" + PROMPT).type("ls")
    s.key("\x01").key("s").key("\r").key("\r")  # nothing is echoed any more
    reads = multiplexer.lines_at_enter(
        [e for e in s.ev], [e[0] for e in s.ev if e[1] == "i" and e[2] == "\r"],
        lambda ln: __import__("capture.live.importer", fromlist=["_match_prompt"])._match_prompt(ln, None),
        {"cols": 60, "rows": 12})
    got = [r.command if r else None for _, r in sorted(reads.items())]
    assert got == ["make", "ls", None]


def test_spans_of_the_alternate_screen():
    ev = [[0.1, "o", "$ "], [0.5, "o", "\x1b[?1049hx"], [0.9, "o", "\x1b[?1049l$ "], [1.2, "o", "\x1b[?47h"]]
    assert multiplexer.alternate_screen_spans(ev) == [(0.5, 0.9), (1.2, float("inf"))]


def test_a_prompt_shaped_line_typed_in_vim_is_not_a_command():
    """A README in vim with a `$ make` line: the stretch belongs to vim (multiplexer.NOT_A_SHELL), so an Enter
    there is not read as a shell command, even with a prompt-shaped row at the cursor."""
    s = Session().out(PROMPT).type("vim README.md").enter("\x1b[?1049h\x1b[1;12r\x1b[H\x1b[2J")
    s.key("i", "\x1b[12;1H-- INSERT --\x1b[1;1H").out(PROMPT).type("make install")
    s.enter("\x1b[2;1H").key("\x1b", "\x1b[12;1H            \x1b[2;1H").type(":wq")
    s.key("\r", "\x1b[?1049l").out(PROMPT).type("ls").enter("README.md\r\n" + PROMPT)
    assert [c["command"] for c in commands(s.cast())] == ["vim README.md", "ls"]
