"""Regressions from the KAN-157 review (27 Nov): a stall on hostile output, keys missed after bash's and zsh's
line endings, Wi-Fi settings hidden as if they were keys, and command names hidden as if they were passwords.

Every value is made up and built at run time.
"""

from __future__ import annotations

import json
import time

import pytest

from capture.live import Session
from capture.scrubbing import Scrubber, read_cast, scrub_cast_text
from capture.scrubbing.detect import detect_printed_keys
from contracts import loads_session

PW = "maple" + "kitten42"
PROMPT = "\x1b[?2004hdemo@laptop:~$ "


def _cast(events) -> str:
    header = {"version": 2, "width": 80, "height": 24, "timestamp": 1764200000}
    return "\n".join([json.dumps(header)] + [json.dumps(e) for e in events]) + "\n"


def _typed_session(*lines, prompt=PROMPT, after_enter="\r\n\x1b[?2004l\r"):
    """(typed line, the shell's reply) pairs, keystroke by keystroke with echo; a reply ends at the next prompt."""
    ev, t = [[0.1, "o", prompt]], 0.2
    for typed, reply in lines:
        for ch in typed:
            ev.append([round(t, 3), "i", ch])
            if ch >= " ":
                ev.append([round(t + 0.001, 3), "o", ch])
            t += 0.08
        ev += [[round(t, 3), "i", "\r"], [round(t + 0.001, 3), "o", after_enter]]
        t += 0.3
        ev.append([round(t, 3), "o", reply + prompt])
        t += 1.0
    return _cast(ev)


def _shown(cast_text: str) -> str:
    return "".join(e[2] for e in read_cast(cast_text).events if e[1] == "o")


def _typed(cast_text: str) -> str:
    return "".join(e[2] for e in read_cast(cast_text).events if e[1] == "i")


def test_hostile_output_does_not_stall_the_printed_key_rule():
    text = "nmcli -g psk " * 400 + "\n\n" + ("security find-generic-password -w " * 200) + "x" * 4000 + "\n"
    t = time.perf_counter()
    detect_printed_keys(text)
    assert time.perf_counter() - t < 1.0


@pytest.mark.parametrize("after_enter", ["\r\n\x1b[?2004l\r", "\r\n\x1b[?2004l\r\r\n"], ids=["bash", "zsh"])
@pytest.mark.parametrize("command", ["security find-generic-password -wa HomeNet",
                                     "nmcli -s -g 802-11-wireless-security.psk connection show HomeNet"])
def test_a_printed_key_is_hidden_after_bash_and_zsh_line_endings(command, after_enter):
    out = scrub_cast_text(_typed_session((command, PW + "\r\n"), after_enter=after_enter))
    assert PW not in out


@pytest.mark.parametrize("text", [
    "    Security key           : Present\nopen Presentation.pptx",
    "wpa_key_mgmt=WPA-PSK\nkey_mgmt=WPA-PSK",
    "wpa_psk_file=/etc/hostapd.wpa_psk\nls /etc/hostapd.wpa_psk",
    "PSK-AES128-CBC-SHA:PSK-AES256-CBC-SHA:ECDHE-PSK-AES128-CBC-SHA",
    "tls-psk-identity: client1\nhello client1",
    "Security key: YubiKey 5 NFC",
    "Shared key rotation guide: docs/rotation.md",
])
def test_wifi_settings_and_prose_are_not_keys(text):
    s = Scrubber()
    assert s.scrub_text(text) == text
    assert "PASSWORD" not in s.map.counts()


def test_a_yes_or_no_answer_to_a_key_question_is_not_learned():
    ev = [[0.1, "o", "Use PSK authentication? "], [0.2, "i", "yes\r"], [0.3, "o", "yes\r\nyesterday's config kept\r\n"]]
    out = scrub_cast_text(_cast(ev))
    assert "yesterday" in _shown(out)


def test_wpa_passphrase_reading_the_key_from_stdin():
    ev = [[0.1, "o", PROMPT], [0.2, "i", "wpa_passphrase HomeNet\r"], [0.3, "o", "wpa_passphrase HomeNet\r\n"],
          [0.4, "o", "# reading passphrase from stdin\r\n"], [0.5, "i", PW + "\r"], [0.6, "o", PW + "\r\nnetwork={\r\n"]]
    out = scrub_cast_text(_cast(ev))
    assert PW not in _shown(out) and PW not in _typed(out)


@pytest.mark.parametrize("word", ["s3cmd", "Rscript", "cd.."])
def test_a_program_named_with_a_digit_or_capital_that_the_session_uses_is_kept(word):
    later = {"s3cmd": ("sudo apt install s3cmd", "s3cmd ls"), "Rscript": ("Rscript analysis.R", "ls"),
             "cd..": ("ls", "ls")}[word]
    out = scrub_cast_text(_typed_session((word, f"bash: {word}: command not found\r\n"),
                                         (later[0], "ok\r\n"), (later[1], "ok\r\n")))
    assert f"bash: {word}: command not found" in _shown(out)


def test_a_password_with_a_colon_typed_at_the_shell_is_hidden():
    pw = "ab:" + PW
    out = scrub_cast_text(_typed_session((pw, f"bash: {pw}: command not found\r\n")))
    assert pw not in _shown(out) and pw not in _typed(out)


def test_a_line_erased_with_ctrl_u_then_typed_is_hidden():
    keys = "oops\x15" + PW
    out = scrub_cast_text(_typed_session((keys, f"bash: {PW}: command not found\r\n")))
    assert PW not in _typed(out) and f"bash: {PW}:" not in _shown(out)


def test_live_capture_with_a_cast_leaves_a_missing_program_named_like_its_directory(tmp_path):
    """`rails` exits 127 inside ~/rails-app: the recording's own answer and prompt decide, and the word stays."""
    sess = Session.start(tmp_path / "s", source="t", consent="synthetic", license="none", cols=80, rows=24,
                         now=1000.0, memory=False)
    work = tmp_path / "rails-app"
    work.mkdir()
    Session.load(sess.dir).preexec("rails", str(work), t=1.0)
    Session.load(sess.dir).precmd(127, t=1.1)
    cast = tmp_path / "raw.cast"
    cast.write_text(_cast([[0.1, "o", "demo@laptop:~/rails-app$ "], [0.2, "i", "rails\r"],
                           [0.3, "o", "rails\r\nbash: rails: command not found\r\n"]]), encoding="utf-8")
    out = Session.load(sess.dir).stop(cast_path=cast, t=2.0)
    _, evs = loads_session(out.read_text(encoding="utf-8"))
    cmd = next(e for e in evs if e["type"] == "command")
    assert cmd["command"] == "rails" and "rails-app" in cmd["cwd"]
