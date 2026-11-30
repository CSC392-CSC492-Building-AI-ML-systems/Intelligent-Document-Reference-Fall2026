"""A recording worked inside `screen` imports with its commands (KAN-159).

The shell runs on the alternate screen there, and readline and screen edit a typed line in place with
insert-character and delete-character codes. Before KAN-159 the scrubber's full-screen pass couldn't follow
those shifts, blanked the whole alternate-screen segment (`<SCREEN_n>`), and the importer found no command
in what was left. Made-up sessions only.

Commands are still read from the scrubbed stream, so a line edited in the middle can come out as it was
typed rather than as the screen showed it; nothing raw is read.
"""

from __future__ import annotations

import json

from capture.live import import_cast

PROMPT = "alice@devbox:~/proj$ "  # a made-up user and host: the scrubber hides them on every prompt row
SCREEN_ON = "\x1b[?1049h\x1b[1;12r\x1b[H\x1b[2J"  # what screen sends first: alternate screen, scroll region, clear
SCREEN_OFF = "\x1b[?1049l[screen is terminating]\r\n"


class Session:
    """A recording built key by key: every keystroke an input event and its echo an output event."""

    def __init__(self) -> None:
        self.header = {"version": 2, "width": 60, "height": 12, "timestamp": 1764200000}
        self.ev: list[list] = []
        self.t = 0.1

    def out(self, text: str) -> "Session":
        self.ev.append([round(self.t, 3), "o", text])
        self.t += 0.05
        return self

    def key(self, keys: str, echo: str | None = None) -> "Session":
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


def test_a_session_inside_screen_with_an_edited_line_is_imported_and_scrubbed():
    # "sh alice@devbox uptime" typed, then Home and "s" inserted with ICH: the user and host, which the scrubber
    # finds on screen, move one cell right. Before KAN-159 the whole session was blanked and nothing imported.
    s = Session().out(SCREEN_ON).out(PROMPT).type("sh alice@devbox uptime")
    s.key("\x01", "\x1b[22D").key("s", "\x1b[@s")
    s.enter("ssh: connect to host devbox port 22: Connection refused\r\n" + PROMPT)
    s.type("ls").enter("notes.txt\r\n" + PROMPT).out(SCREEN_OFF)
    header, events, cast, _ = import_cast(s.cast(), source="test", consent="yes", license="none")
    cmds = [e for e in events if e["type"] == "command"]
    assert "SCREEN" not in header["redaction"]["replaced"]
    assert len(cmds) == 2 and cmds[1]["command"] == "ls" and "notes.txt" in cmds[1]["output"]
    assert "alice" not in cast and "devbox" not in cast
    assert all("alice" not in json.dumps(e) and "devbox" not in json.dumps(e) for e in events)


def test_the_busybox_and_alpine_default_prompt():
    s = Session().out(SCREEN_ON).out("box:~/proj# ").type("apk add git").enter("OK: 20 MiB in 30 packages\r\nbox:~/proj# ")
    s.out(SCREEN_OFF)
    _, events, _, _ = import_cast(s.cast(), source="test", consent="yes", license="none")
    assert [(e["command"], e["cwd"]) for e in events if e["type"] == "command"] == [("apk add git", "~/proj")]


def test_the_alpine_prompt_shape_printed_by_a_program_is_not_a_command():
    """Like every prompt shape, it counts only on a line someone typed and pressed Enter on."""
    s = Session().out("$ ").type("cat notes.txt").enter("root:/var/www # restart nginx after edits\r\n$ ")
    _, events, _, _ = import_cast(s.cast(), source="test", consent="yes", license="none")
    assert [e["command"] for e in events if e["type"] == "command"] == ["cat notes.txt"]
