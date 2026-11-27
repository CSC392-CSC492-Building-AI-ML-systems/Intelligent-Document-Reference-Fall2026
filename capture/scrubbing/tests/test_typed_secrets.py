"""Wi-Fi passwords and a password typed at the shell by mistake (KAN-157, mentor meeting Nov 26).

Every value is made up and built at run time, so no secret-shaped string sits in the source.
"""

from __future__ import annotations

import json

import pytest

from capture.live import Session, import_cast
from capture.scrubbing import Scrubber, read_cast, scrub_cast_text
from capture.scrubbing.typed import hide_unknown_command, is_command_name
from contracts import loads_session

PW = "maple" + "kitten" + "42"
PHRASE = "maple kitten " + "forty two"
PROMPT = "\x1b[?2004hdemo@laptop:~$ "


@pytest.mark.parametrize("text", [
    f"nmcli dev wifi connect HomeNet password {PW}",
    f'nmcli device wifi connect "Home Net" password "{PHRASE}"',
    f"nmcli connection modify HomeNet wifi-sec.psk {PW}",
    f"sudo nmcli con add type wifi ifname wlan0 ssid HomeNet 802-11-wireless-security.psk {PW}",
    f"iwctl --passphrase {PW} station wlan0 connect HomeNet",
    f"wpa_passphrase HomeNet {PW}",
    f"wpa_cli -i wlan0 set_network 0 psk '\"{PW}\"'",
    f'> set_network 0 psk "{PW}"',
    f"export WIFI_PSK={PW}",
    f"export WIFI_KEY={PW}",
    f'network={{\n  ssid="HomeNet"\n  psk="{PW}"\n}}',
    f"[wifi-security]\nkey-mgmt=wpa-psk\npsk={PW}",
    f"802-11-wireless-security.psk:            {PW}",
    f"    Key Content            : {PW}",
    f"$ security find-generic-password -wa HomeNet\n{PW}",
    f"$ nmcli -s -g 802-11-wireless-security.psk connection show HomeNet\n{PW}",
])
def test_wifi_password_forms(text):
    out = Scrubber().scrub_text(text)
    assert PW not in out and PHRASE not in out
    assert "<PASSWORD_1>" in out


def test_wifi_settings_that_are_not_secrets_stay():
    text = ("key-mgmt=wpa-psk\npsk-flags=0\n802-11-wireless-security.key-mgmt:      wpa-psk\n"
            "$ nmcli -s -g 802-11-wireless-security.psk connection show HomeNet\n")
    s = Scrubber()
    assert s.scrub_text(text) == text
    assert s.map.counts() == {}  # `connection` after the -g field is not learned as a value


def _session(*lines: tuple[str, str], echo: bool = True) -> str:
    """A bash session: each (typed line, the shell's reply), keystroke by keystroke."""
    ev, t = [[0.1, "o", PROMPT]], 0.2
    for typed, reply in lines:
        for ch in typed:
            ev.append([round(t, 3), "i", ch])
            if echo:
                ev.append([round(t + 0.001, 3), "o", "\b \b" if ch == "\x7f" else ch])
            t += 0.08
        ev += [[round(t, 3), "i", "\r"], [round(t + 0.001, 3), "o", "\r\n\x1b[?2004l\r"]]
        t += 0.3
        ev.append([round(t, 3), "o", reply + PROMPT])
        t += 1.0
    header = {"version": 2, "width": 80, "height": 24, "timestamp": 1764200000}
    return "\n".join([json.dumps(header)] + [json.dumps(e) for e in ev]) + "\n"


def _streams(cast_text: str) -> tuple[str, str]:
    evs = read_cast(cast_text).events
    return "".join(e[2] for e in evs if e[1] == "i"), "".join(e[2] for e in evs if e[1] == "o")


@pytest.mark.parametrize("reply", [
    f"bash: {PW}: command not found\r\n",
    f"-bash: {PW}: command not found\r\n",
    f"zsh: command not found: {PW}\r\n",
    f"sh: 1: {PW}: not found\r\n",
    f"-ash: {PW}: not found\r\n",
    f"fish: Unknown command: {PW}\r\n",
    f"{PW}: command not found\r\n",
])
def test_password_typed_at_the_shell_is_hidden(reply):
    typed, shown = _streams(scrub_cast_text(_session((PW, reply), ("ls", "notes.txt\r\n"))))
    assert PW not in typed and PW not in shown
    assert "<PASSWORD_1>" in shown and "notes.txt" in shown


def test_hidden_in_the_imported_session_and_its_keystrokes():
    # typed with a mistake and a backspace: the keystrokes don't hold the value as one string
    keys = PW[:5] + "x\x7f" + PW[5:]
    header, events, cast_text, _ = import_cast(_session((keys, f"bash: {PW}: command not found\r\n"),
                                                       ("ls", "notes.txt\r\n")),
                                               source="t", consent="synthetic", license="none")
    assert [e["command"] for e in events if e["type"] == "command"] == ["<PASSWORD_1>", "ls"]
    typed, shown = _streams(cast_text)
    assert PW[:5] not in typed and PW not in shown
    assert header["redaction"]["replaced"] == {"PASSWORD": 1, "USER": 1, "HOST": 1}


def test_password_at_a_wifi_key_prompt():
    for prompt in ("Wi-Fi key for HomeNet: ", "Network key: ", "Security key: "):
        ev = [[0.1, "o", PROMPT], [0.2, "i", "nmcli --ask dev wifi connect HomeNet\r"],
              [0.3, "o", "nmcli --ask dev wifi connect HomeNet\r\n"], [0.4, "o", prompt]]
        ev += [[0.5 + i / 100, "i", ch] for i, ch in enumerate(PW)] + [[0.9, "i", "\r"], [1.0, "o", "\r\nConnected.\r\n"]]
        text = "\n".join([json.dumps({"version": 2, "width": 80, "height": 24})] + [json.dumps(e) for e in ev]) + "\n"
        typed, shown = _streams(scrub_cast_text(text))
        assert PW not in typed and PW not in shown, prompt


@pytest.mark.parametrize("typed, reply", [
    ("pyhton", "bash: pyhton: command not found\r\n"),  # a near typo of a command
    ("gti", "bash: gti: command not found\r\n"),  # too short to be a password
    ("kubectl", "bash: kubectl: command not found\r\n"),  # a real program, not installed
    ("python3.11", "bash: python3.11: command not found\r\n"),
    ("./configure", "bash: ./configure: No such file or directory\r\n"),
    ("terraform plan", "bash: terraform: command not found\r\n"),  # arguments: a program name
    ("./deploy.sh", "./deploy.sh: line 4: frobnicate: command not found\r\n"),  # from a script, not typed
])
def test_typos_and_missing_programs_are_kept(typed, reply):
    s_typed, s_shown = _streams(scrub_cast_text(_session((typed, reply))))
    assert typed in s_typed and reply.strip() in s_shown and "<PASSWORD_" not in s_shown


def test_a_plain_word_the_session_uses_elsewhere_is_kept():
    # GNU hello, run before it was installed: a name, not a secret
    text = _session(("hello", "bash: hello: command not found\r\n"), ("./hello", "Hello, world!\r\n"))
    _, shown = _streams(scrub_cast_text(text))
    assert "bash: hello: command not found" in shown and "<PASSWORD_" not in shown


def test_rules():
    assert is_command_name("dokcer") and is_command_name("node18") and not is_command_name("passwd1")
    assert hide_unknown_command(PW, used_elsewhere=False)
    assert hide_unknown_command(PW, used_elsewhere=True)  # digits: hidden wherever else it shows up
    assert hide_unknown_command("sunflowerfield", used_elsewhere=False)
    assert not hide_unknown_command("sunflowerfield", used_elsewhere=True)
    assert not hide_unknown_command("quit", used_elsewhere=False)


def test_live_capture_without_a_recording_hides_exit_127(tmp_path):
    sess = Session.start(tmp_path / "s", source="t", consent="synthetic", license="none", cols=80, rows=24,
                         now=1000.0, memory=False)
    Session.load(sess.dir).preexec(PW, str(tmp_path), t=1.0)
    Session.load(sess.dir).precmd(127, t=1.1)
    Session.load(sess.dir).preexec("gti status", str(tmp_path), t=2.0)
    Session.load(sess.dir).precmd(127, t=2.1)
    Session.load(sess.dir).preexec("pyhton", str(tmp_path), t=3.0)
    Session.load(sess.dir).precmd(127, t=3.1)
    out = Session.load(sess.dir).stop(t=4.0)
    text = out.read_text(encoding="utf-8")
    _, evs = loads_session(text)
    assert PW not in text
    assert [e["command"] for e in evs if e["type"] == "command"] == ["<PASSWORD_1>", "gti status", "pyhton"]


@pytest.mark.parametrize("line", ["Wi-Fi key for HomeNet: {v}", "Network key: {v}", "  wireless key:  {v}"])
def test_a_key_echoed_after_its_prompt_is_found_in_shown_text_alone(line):
    """The router builds prompts from the screen, without the keystrokes (runtime/tests/test_capture_scrubber.py).
    "Security key:" is left to the keystrokes: on screen, netsh prints "Security key : Present"."""
    out = Scrubber().scrub_text("$ nmcli --ask dev wifi connect HomeNet\n" + line.format(v=PW) + "\nConnected.")
    assert PW not in out and "<PASSWORD_1>" in out


def test_key_settings_shown_without_a_value_stay():
    text = "Security key: none\nNetwork key: (hidden)\nwep key index: 1\nkey-mgmt: wpa-psk"
    assert Scrubber().scrub_text(text) == text
