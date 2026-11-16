"""Handoff §7 step 2, live capture through the daemon (KAN-124/135/139).

`capture.live start` starts the in-memory daemon and prints the shell lines to load. A real interactive bash
(and zsh, where installed) on a real pty loads them as its rc file, and the test types into it: commands, a
planted secret, a terminal resize (TIOCSWINSZ on the pty, so the shell gets SIGWINCH), `clear`, `make -n`.
`capture.live stop` must leave exactly one finished session in the store, remove the capture folder, stop the
daemon, and keep the planted value out of every file. The test is the terminal emulator: it records what the
pty shows to the raw .cast path start names for asciinema, as `capture.live record` would with asciinema."""

import pytest

pytestmark = pytest.mark.e2e


@pytest.mark.parametrize("shell", ["bash", "zsh"])
def test_live_capture_in_a_real_shell(e2e, planted, shell):
    from contracts import validate_session

    (e2e.work / "notes.txt").write_text("something for ls to list\n", encoding="utf-8")
    cap = e2e.live_capture(shell, e2e.live_steps(planted))

    # the shell really ran the commands: the pty showed their output, and the value reached the shell
    assert f"token is {planted}" in cap.screen and "resized 120" in cap.screen

    # one finished session at the top of the store (plus its scrubbed .cast); the capture folder is gone
    assert e2e.sessions() == [cap.session]
    assert not cap.capture_dir.exists()
    leftovers = list((e2e.store / "live").rglob("*")) if (e2e.store / "live").exists() else []
    assert leftovers == [], leftovers
    assert validate_session(cap.header, cap.events) == []
    assert cap.header["shell"] == shell and cap.header["origin"] == "live"

    # every typed command, in order, with its exit code; the planted value replaced by a placeholder
    commands = [(c["command"], c["exit_code"]) for c in cap.commands()]
    exported = next(c for c, _ in commands if c.startswith("export API_TOKEN="))
    assert exported != f"export API_TOKEN={planted}" and "<" in exported, exported
    assert commands == [
        ("echo hi", 0), (exported, 0), ("ls", 0), ('echo "token is $API_TOKEN"', 0), ("cat no-such-file", 1),
        ("echo resized $COLUMNS", 0), ("clear", 0), ("make -n || true", 0), ("exit", None),
    ], commands
    assert cap.command("echo hi")["output"].strip() == "hi"
    assert "notes.txt" in cap.command("ls")["output"]
    assert "make" in cap.command("make -n || true")["output"]

    # the resize: recorded as an event, and the shell itself saw the new size (the hooks report $COLUMNS/$LINES)
    resizes = [(e["cols"], e["rows"]) for e in cap.events if e["type"] == "resize"]
    assert (120, 40) in resizes, resizes
    assert cap.command("echo resized $COLUMNS")["output"].strip() == "resized 120"
    assert cap.command("clear")["term"] == {"cols": 120, "rows": 40}
    assert cap.command("echo hi")["term"] == {"cols": 80, "rows": 24}

    # the streaming annotator (--annotate rules) tagged the session while it ran
    assert any(e["type"] == "annotation" for e in cap.events)

    # privacy: the planted value is nowhere on disk -- not the session, not the scrubbed .cast, not the spool
    assert e2e.leaks(planted, e2e.store) == []
    assert cap.session.read_text(encoding="utf-8").count(planted) == 0
