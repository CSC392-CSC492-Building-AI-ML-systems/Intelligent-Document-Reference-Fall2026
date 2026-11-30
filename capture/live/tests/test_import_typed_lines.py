"""KAN-153: with the typed keys recorded, the importer takes its commands from Model 0's reader of typed lines
(``runtime/model0/lines.py``) and not from a list of prompt shapes; the prompt rule stays for the rest."""

from __future__ import annotations

import json

import pytest

from capture.live import importer
from capture.live.importer import import_cast
from contracts import validate_session

ON, OFF = "\x1b[?2004h", "\x1b[?2004l"
PROMPT = ON + "dev@box:~/proj$ "


def _cast(events, header=None) -> str:
    h = header or {"version": 2, "width": 80, "height": 24}
    return "\n".join(json.dumps(x) for x in [h, *events]) + "\n"


def _keys(t, text, echo=True):
    """Each key, and its echo a moment later."""
    out = []
    for i, ch in enumerate(text):
        out.append([round(t + i * 0.01, 4), "i", ch])
        if echo:
            out.append([round(t + i * 0.01 + 0.002, 4), "o", ch])
    return out


def _import(events, **kw):
    header, evs, _, _ = import_cast(_cast(events), source="t", consent="synthetic", license="none", **kw)
    return header, [e for e in evs if e["type"] == "command"]


def test_a_command_behind_a_prompt_no_rule_knows():
    prompt = ON + "λ proj → "  # a prompt theme no prompt pattern matches as a whole
    events = [[0.1, "o", prompt], *_keys(0.2, "ls"), [0.3, "i", "\r"], [0.31, "o", "\r\n" + OFF + "a.txt  b.txt\r\n"],
              [0.32, "o", prompt], *_keys(0.4, "pwd"), [0.5, "i", "\r"], [0.51, "o", "\r\n" + OFF + "/srv/app\r\n"],
              [0.52, "o", prompt]]
    header, cmds = _import(events)
    assert [c["command"] for c in cmds] == ["ls", "pwd"]
    assert cmds[0]["output"] == "a.txt  b.txt" and cmds[1]["output"] == "/srv/app"
    assert cmds[0]["t"] == 0.3 and cmds[0]["t_end"] == 0.32  # Enter, and when the next prompt was drawn
    assert header["import"]["commands"].startswith(importer.FROM_TYPED_LINES + " (model0-lines")
    validate_session(header, [*cmds])
    # KAN-155: the prompt rule now learns a prompt the shell marks (bracketed paste on), so it finds them too
    assert [c["command"] for c in _import(events, finder="prompts")[1]] == ["ls", "pwd"]


def test_answers_and_a_password_typed_into_a_program_are_not_commands():
    events = [[0.1, "o", PROMPT], *_keys(0.2, "./deploy.sh"), [0.4, "i", "\r"],
              [0.41, "o", "\r\n" + OFF + "Target [staging]: "], *_keys(0.5, "production"), [0.7, "i", "\r"],
              [0.71, "o", "\r\nPassword: "], *_keys(0.8, "hunter22", echo=False), [0.9, "i", "\r"],
              [0.91, "o", "\r\ndeployed\r\n" + PROMPT], *_keys(1.0, "whoami"), [1.1, "i", "\r"],
              [1.11, "o", "\r\n" + OFF + "dev\r\n" + PROMPT]]
    _, cmds = _import(events)
    assert [c["command"] for c in cmds] == ["./deploy.sh", "whoami"]
    assert "Target [staging]:" in cmds[0]["output"] and "deployed" in cmds[0]["output"]
    assert "hunter22" not in json.dumps(cmds)


def test_a_loop_typed_over_three_lines_is_one_command_and_a_prompt_that_only_looks_like_ps2_is_not():
    events = [[0.1, "o", PROMPT], *_keys(0.2, "for f in a b; do"), [0.4, "i", "\r"], [0.41, "o", "\r\n> "],
              *_keys(0.5, "echo $f"), [0.6, "i", "\r"], [0.61, "o", "\r\n> "], *_keys(0.7, "done"), [0.8, "i", "\r"],
              [0.81, "o", "\r\n" + OFF + "a\r\nb\r\n" + PROMPT],
              *_keys(1.0, "PS1='work> '"), [1.2, "i", "\r"], [1.21, "o", "\r\n" + OFF + ON + "work> "],
              *_keys(1.3, "pwd"), [1.4, "i", "\r"], [1.41, "o", "\r\n" + OFF + "/home\r\n" + ON + "work> "],
              *_keys(1.5, "ls"), [1.6, "i", "\r"], [1.61, "o", "\r\n" + OFF + "x\r\n" + ON + "work> "]]
    _, cmds = _import(events)
    assert [c["command"] for c in cmds] == ["for f in a b; do\necho $f\ndone", "PS1='work> '", "pwd", "ls"]
    assert cmds[0]["output"] == "a\nb" and cmds[2]["output"] == "/home"


def test_output_starts_at_the_line_break_after_enter_wherever_the_recorder_logged_it():
    events = [[0.1, "o", PROMPT], [0.2, "i", "\x1b[A"], [0.21, "o", "cat notes.txt"], [0.3, "i", "\r"],
              [0.33, "o", "\r\n" + OFF + "one\r\n" + PROMPT],
              # over a slow link the last key is drawn after Enter: it is the command line, not output
              [0.4, "i", "\x1b[A"], [0.41, "o", "ls -l"], [0.42, "i", "a"], [0.5, "i", "\r"], [0.52, "o", "a"],
              [0.53, "o", "\r\n" + OFF + "total 0\r\n" + PROMPT],
              # the shell's line break logged a moment before the Enter key: what follows is output, all of it
              [0.6, "i", "\x1b[A"], [0.61, "o", "df"], [0.699, "o", "\r\n"], [0.7, "i", "\r"],
              [0.71, "o", "Filesystem\r\n/srv/disk\r\n" + PROMPT]]
    _, cmds = _import(events)
    assert [(c["command"], c["output"]) for c in cmds] == [
        ("cat notes.txt", "one"), ("ls -la", "total 0"), ("df", "Filesystem\n/srv/disk")]


def test_the_prompt_rule_is_used_when_asked_or_when_model0_cannot_help(monkeypatch):
    events = [[0.1, "o", "$ "], *_keys(0.2, "ls"), [0.3, "i", "\r"], [0.31, "o", "\r\nx\r\n$ "]]
    header, cmds = _import(events, prompt_regex=r"^(?P<p>\$ )")
    assert [c["command"] for c in cmds] == ["ls"] and "import" not in header
    header, cmds = _import([[0.1, "o", "$ ls\r\nx\r\n$ "]])  # no keys recorded
    assert [c["command"] for c in cmds] == ["ls"] and "no input recorded" in header["import"]["commands"]
    monkeypatch.setattr(importer, "_model0", lambda: None)  # runtime/ not next to capture/
    header, cmds = _import(events)
    assert [c["command"] for c in cmds] == ["ls"] and "import" not in header
    with pytest.raises(ValueError):
        _import(events, finder="screens")


def test_a_secret_typed_in_a_command_is_scrubbed_whichever_way_commands_are_found():
    """The command text can come from the keys now, so the keys must be scrubbed as the screen is (they are)."""
    events = [[0.1, "o", PROMPT], *_keys(0.2, "mysql -u root -pS3cr3tPassw0rd!"), [0.6, "i", "\r"],
              [0.61, "o", "\r\n" + OFF + "ERROR 1045\r\n" + PROMPT],
              *_keys(0.7, "export AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMIK7MDENGbPxRfiCYEXAMPLEKEY"), [1.5, "i", "\r"],
              [1.51, "o", "\r\n" + OFF + PROMPT]]
    for finder in importer.FINDERS:
        header, cmds = _import(events, finder=finder)
        assert [c["command"] for c in cmds] == ["mysql -u root -p<PASSWORD_1>",
                                                "export AWS_SECRET_ACCESS_KEY=<SECRET_1>"]
        assert "S3cr3t" not in json.dumps([header, cmds]) and "wJalrX" not in json.dumps([header, cmds])


def _corrected_address():
    """ssh to an address typed with a slip: 10.2. is typed, rubbed out with Backspace, then 172.16.0.17."""
    events = [[0.1, "o", PROMPT], *_keys(0.2, "ssh 10.2.")]
    events += [[0.3 + i * 0.01, k, "\x7f" if k == "i" else "\x08\x1b[K"] for i in range(5) for k in ("i", "o")]
    events += [*_keys(0.4, "172.16.0.17"), [0.6, "i", "\r"], [0.61, "o", "\r\n" + OFF + "ssh: timed out\r\n" + PROMPT]]
    return events


def test_a_value_typed_with_a_correction_is_scrubbed_in_the_session():
    """The scrubber reads the streams as recorded, where Backspace splits the address, and can miss it. The command
    text is read with the editing applied, where it is whole, so it goes through the scrubber once more."""
    for finder in importer.FINDERS:
        header, cmds = _import(_corrected_address(), finder=finder)
        assert [c["command"] for c in cmds] == ["ssh <IP_1>"]
        assert header["redaction"]["replaced"]["IP"] == 1 and "172.16.0.17" not in json.dumps([header, cmds])


@pytest.mark.xfail(strict=True, reason="the stream scrubber misses a value typed with a correction (Group 1)")
def test_the_scrubbed_recording_itself_has_no_value_typed_with_a_correction():
    _, _, clean, _ = import_cast(_cast(_corrected_address()), source="t", consent="synthetic", license="none")
    rows = [json.loads(line) for line in clean.splitlines()[1:]]
    for code in ("i", "o"):
        assert "172.16.0.17" not in "".join(r[2] for r in rows if r[1] == code)


def _recalled_and_edited():
    """ssh to an address, recalled with the Up arrow, then Home and sudo typed in front of it. bash steps back over
    the line one column at a time, 15 for ssh 172.16.0.17, and that count stays as it was in the scrubbed recording."""
    line = "ssh 172.16.0.17"
    events = [[0.1, "o", PROMPT], *_keys(0.2, line), [0.4, "i", "\r"], [0.41, "o", "\r\n" + OFF + "ok\r\n" + PROMPT],
              [0.5, "i", "\x1b[A"], [0.51, "o", line], [0.6, "i", "\x1b[H"], [0.61, "o", "\x08" * len(line)]]
    for i, ch in enumerate("sudo "):
        events += [[0.7 + i * 0.01, "i", ch], [0.702 + i * 0.01, "o", ch + line + "\x08" * len(line)]]
    return events + [[0.8, "i", "\r"], [0.81, "o", "\r\n" + OFF + "ok\r\n" + PROMPT]]


def test_a_line_redrawn_by_counting_columns_reads_right_where_the_scrubber_changed_a_width(monkeypatch):
    _, cmds = _import(_recalled_and_edited())
    assert [c["command"] for c in cmds] == ["ssh <IP_1>", "sudo ssh <IP_1>"]
    monkeypatch.setattr(importer, "placeholder_widths", lambda scrubber: {})  # without the widths, as before
    assert _import(_recalled_and_edited())[1][1]["command"] != "sudo ssh <IP_1>"
