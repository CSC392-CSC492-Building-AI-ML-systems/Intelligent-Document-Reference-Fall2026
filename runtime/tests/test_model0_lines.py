"""KAN-153: what each typed line is, a command or something typed into a program while it ran (model0.lines)."""

import json
from pathlib import Path

import pytest

from model0 import lines
from model0.prompt import Chunk

RUNTIME = Path(__file__).resolve().parents[1]
RESULTS = RUNTIME / "eval" / "results"
SET = RUNTIME.parent / "data" / "samples" / "SYNTHETIC_steps_v1"
ON, OFF = "\x1b[?2004h", "\x1b[?2004l"
ALT_ON, ALT_OFF = "\x1b[?1049h", "\x1b[?1049l"


class Tape:
    """A recording built an event at a time. ``marker``: the shell prints bracketed-paste marks around its prompts."""

    def __init__(self, prompt="dev@box:~$ ", marker=True, xml=False):
        self.chunks, self.prompt, self.marker, self.xml = [], prompt, marker, xml
        self.out((ON if marker else "") + prompt)

    def out(self, text):
        self.chunks.append(Chunk("system_output", f"{len(self.chunks) / 10:.1f}", text, xml=self.xml))

    def key(self, text):
        self.chunks.append(Chunk("user_input", f"{len(self.chunks) / 10:.1f}", text, xml=self.xml))

    def type(self, text, echo=True):
        for letter in text:
            self.key(letter)
            if echo:
                self.out(letter)

    def enter(self, output=""):
        self.key("\r")
        self.out("\r\n" + output)

    def command(self, text, output="ok\r\n", prompt=True):
        """A command typed at the prompt; with ``prompt`` the shell is back at its prompt after it."""
        self.type(text)
        self.enter((OFF if self.marker else "") + output + (((ON if self.marker else "") + self.prompt) if prompt else ""))

    def back_at_prompt(self, before=""):
        self.out(before + (ON if self.marker else "") + self.prompt)


def kinds(tape, commands=None):
    return [(line.kind, line.text) for line in lines.classify(tape.chunks, commands)]


def test_a_question_an_answer_and_a_password():
    tape = Tape()
    tape.command("./deploy.sh", output="Target environment [staging]: ", prompt=False)
    tape.type("production")
    tape.enter("Deploy password: ")
    tape.type("hunter2", echo=False)
    tape.enter("Continue? [y/N] ")
    tape.type("y")
    tape.enter("done\r\n")
    tape.back_at_prompt()
    tape.command("ls")
    assert kinds(tape) == [("command", "./deploy.sh"), ("answer", "production"), ("secret", ""), ("answer", "y"), ("command", "ls")]
    step = lines.inside(lines.classify(tape.chunks))[0]
    assert step["typed_into"] == {"secret": 1, "answer": 2, "program": 0, "full_screen": 0}
    assert lines.describe(step) == "2 answers to its questions, 1 password (not shown)"
    assert "hunter2" not in json.dumps(lines.inside(lines.classify(tape.chunks)))


def test_lines_typed_at_a_program_s_own_prompt():
    tape = Tape()
    tape.command("python3 -q", output=">>> ", prompt=False)
    tape.type("x = 21")
    tape.enter(">>> ")
    tape.type("print(x * 2)")
    tape.enter("42\r\n>>> ")
    tape.key("\x04")  # Ctrl-D leaves the program: not a line
    tape.back_at_prompt("\r\n")
    tape.command("echo back")
    assert kinds(tape) == [("command", "python3 -q"), ("program", "x = 21"), ("program", "print(x * 2)"), ("command", "echo back")]
    step = lines.inside(lines.classify(tape.chunks))[0]
    assert step["program_lines"] == ["x = 21", "print(x * 2)"] and lines.describe(step) == "2 lines typed at its own prompt"


def test_keys_in_a_pager_then_a_command_after_quitting_it():
    tape = Tape()
    tape.command("less notes.txt", output=ALT_ON + "line 1\r\nnotes.txt", prompt=False)
    tape.type("/word")
    tape.enter("line 9\r\n:")
    tape.key("q")
    tape.back_at_prompt(ALT_OFF)
    tape.command("git status")
    assert kinds(tape) == [("command", "less notes.txt"), ("full_screen", "/word"), ("command", "git status")]


def test_quitting_a_pager_and_typing_a_command_in_one_run_of_keys():
    tape = Tape()
    tape.command("man tar", output=ALT_ON + " Manual page tar(1) line 1 (press h for help or q to quit)", prompt=False)
    tape.key("q")
    tape.back_at_prompt(ALT_OFF)
    tape.command("ls")  # q and then ls, with no Enter in between
    found = lines.classify(tape.chunks)
    assert [(line.kind, line.text) for line in found] == [("command", "man tar"), ("command", "ls")]
    assert found[1].shown.endswith("$")  # the prompt the command was typed at, not the pager's status line


def test_an_editor_the_terminal_answered_then_the_shell_again():
    tape = Tape()
    tape.command("emacs notes.txt", output="\x1b[c", prompt=False)  # emacs asks what kind of terminal this is
    tape.key("\x1b[>41;393;0c\x1b]11;rgb:0000/0000/0000\x1b\\")  # ... and the terminal answers, as if typed
    tape.type("a line")
    tape.enter("-UUU:----F1  notes.txt      All L2")
    tape.key("\x18\x03")  # C-x C-c: leaves emacs; Ctrl-C ends no line here
    tape.back_at_prompt("\r\n")
    tape.command("cat notes.txt")
    assert [k for k, _ in kinds(tape)] == ["command", "full_screen", "command"]


def test_inside_screen_questions_and_passwords_are_still_seen():
    tape = Tape(marker=False)
    tape.command("screen -dr", output=ALT_ON + "dev@inner:~$ ", prompt=False)
    tape.type("sudo apt remove x")
    tape.enter("[sudo] password for dev: ")
    tape.type("pw", echo=False)
    tape.enter("Do you want to continue? [Y/n] ")
    tape.type("y")
    tape.enter("Removing x\r\ndev@inner:~$ ")
    tape.command("ls", output="a b\r\ndev@inner:~$ ", prompt=False)
    assert kinds(tape) == [("command", "screen -dr"), ("command", "sudo apt remove x"), ("secret", ""), ("answer", "y"), ("command", "ls")]


def test_typed_ahead_while_a_command_ran_is_a_command():
    tape = Tape()
    tape.command("sleep 2", output="", prompt=False)
    tape.type("echo next")  # typed while sleep runs: the shell reads it when it is back
    tape.enter("")
    tape.back_at_prompt()
    assert kinds(tape)[1] == ("command", "echo next")


def test_a_line_given_up_with_ctrl_c_is_not_a_line_and_enter_alone_is_empty():
    tape = Tape()
    tape.type("rm -rf out")
    tape.key("\x03")
    tape.back_at_prompt("^C\r\n")
    tape.key("\r")
    tape.back_at_prompt("\r\n")
    tape.command("pwd")
    assert kinds(tape) == [("empty", ""), ("command", "pwd")]


def test_parser_0_xml_without_escape_characters():
    """In Parser 0's XML the escape character is gone: a cursor question is "[6n", an arrow key "[A"."""
    tape = Tape(prompt="~ # [6n", marker=False, xml=True)
    tape.key("[24;5R")  # the terminal's answer to the cursor question
    tape.command("vi config.log", output="[?1049h[1;1H- config.log 1/302 0%", prompt=False)
    tape.type("Gjj:q", echo=False)
    tape.enter("[?1049l~ # [6n")
    tape.key("[A")  # the last command again, from history
    tape.out("vi config.log")
    tape.enter("")
    found = lines.classify(tape.chunks, commands={2})
    assert [line.kind for line in found] == ["command", "full_screen", "command"]


def test_in_parser_0_xml_a_control_key_it_took_out_starts_the_line():
    """Ctrl-R is an empty chunk in Parser 0's XML: the line found with it starts there, as in the raw recording.
    An empty key that a prompt follows (Ctrl-D ended a shell, Ctrl-L cleared the screen) starts nothing."""
    tape = Tape(prompt="dev@box:~$ ", marker=False, xml=True)
    tape.key("")  # Ctrl-R
    tape.out("(reverse-i-search)`': ")
    tape.key("m")
    tape.out("\x08\x08\x08m': make test")
    tape.enter("ok\r\ndev@box:~$ ")
    tape.key("")  # Ctrl-D
    tape.out("exit\r\n")
    tape.out("dev@laptop:~$ ")
    tape.command("ls", output="a\r\n")
    assert [line.first for line in lines.classify(tape.chunks)] == [1, 10]
    assert lines.leaves(tape.chunks) == [7]


def test_a_shell_left_with_ctrl_d_at_an_empty_prompt_is_a_step_of_its_own():
    tape = Tape()
    tape.command("ssh build", output="Welcome\r\n")
    left = len(tape.chunks)
    tape.key("\x04")
    tape.out("logout\r\nConnection to build closed.\r\n" + ON + tape.prompt)
    tape.type("cat a")
    tape.key("\x04")  # in a line it deletes a character: not leaving
    tape.out("\x1b[K")
    tape.enter(OFF + "x\r\n" + ON + tape.prompt)
    assert lines.leaves(tape.chunks) == [left]


def test_a_shell_on_another_host_is_left_at_its_own_prompt():
    """The other host's shell draws its own prompt, not the one this recording learnt: a screen line that ends like a
    shell's prompt counts as one. busybox asks where the cursor is at every prompt; the terminal's answer is no key.
    Ctrl-D in a program reading lines (cat) is not leaving a shell."""
    tape = Tape(prompt="dev ~ ± ", marker=False)
    tape.command("ssh buildhost", output="Linux buildhost\r\n", prompt=False)
    tape.out("dev@buildhost:~$ \x1b[6n")
    tape.key("\x1b[24;18R")
    left = len(tape.chunks)
    tape.key("\x04")
    tape.out("\r\nlogout\r\nConnection to buildhost closed.\r\n" + tape.prompt)
    tape.command("cat > note.txt", output="", prompt=False)
    tape.type("a line")
    tape.enter()
    tape.key("\x04")
    tape.out(tape.prompt)
    assert lines.leaves(tape.chunks) == [left]


def test_a_status_line_ending_in_percent_is_not_a_prompt_but_a_prompt_after_one_is():
    assert lines._status("- config.log 1/302 0%")
    assert not lines._status("- config.log 111/302 36%~/bc-1.08.1 #")
    assert not lines._status("config.log 111/302 36%~/bc # apk add make")
    assert lines._status("---F1  GRUB           All L1     (Fundamental) -")


def test_what_was_typed_at_a_password_prompt_is_never_kept_whatever_the_kind():
    tape = Tape(marker=False)
    tape.command("ssh box", output=ALT_ON + "[sudo] password for dev: ", prompt=False)  # a full-screen look and a password prompt
    tape.type("pw", echo=False)
    tape.enter("")
    line = lines.classify(tape.chunks)[1]
    assert line.text == ""


def test_typed_follows_a_line_editor():
    assert lines.typed("abc\x7f\x7fx") == "ax"
    assert lines.typed("one\x15two") == "two"
    assert lines.typed("\x1b[A\x1bOBls") == "ls"
    assert lines.program_name("sudo -E python3 -q") == "python3"
    assert lines.program_name("(reverse-i-search)`scr': screen -dr") == "screen"


def test_script_kinds_and_scoring_add_up():
    class Item:
        def __init__(self, *parts):
            self.parts = parts

    assert lines.script_kind("questions", Item("correct-horse-demo")) == "secret"
    assert lines.script_kind("questions", Item("y")) == "answer"
    assert lines.script_kind("repl", Item("x = 1")) == "program"
    assert lines.script_kind("pager_editor", Item("/line 60")) == "full_screen"
    c = lines.confusion([("command", "command"), ("answer", "program"), ("program", "program")])
    assert (c["lines"], c["right"]) == (3, 2) and c["by_kind"]["program"] == {"lines": 1, "said": 2, "right": 1, "precision": 0.5, "recall": 1.0}


@pytest.mark.parametrize("part", ["tuned_on", "held_out"])
def test_the_committed_reports_equal_a_fresh_score(part):
    report = json.loads((RESULTS / f"model0_lines_SYNTHETIC_{part}_20261127.json").read_text(encoding="utf-8"))
    fresh = lines.score_set(SET / part)
    assert {k: report[k] for k in fresh} == json.loads(json.dumps(fresh))
    assert report["synthetic"] is True and report["counts_as_result"] is False


def test_the_cli_shows_and_scores(tmp_path, capsys):
    cast = sorted((SET / "tuned_on").glob("questions-*.cast"))[0]
    assert lines.main(["show", str(cast)]) == 0
    out = capsys.readouterr().out
    assert "answer" in out and "correct-horse-demo" not in out and "1 password (not shown)" in out
    assert lines.main(["eval", str(SET / "held_out"), "--out", str(tmp_path / "r.json")]) == 0
    assert json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))["lines"] > 0


# --- a command line read back from the screen (the importer takes its commands from here) ---------------------------


def commands(tape, width=None, cells=None):
    return [line.command for line in lines.classify(tape.chunks, width=width, cells=cells) if line.kind == "command"]


def test_a_completed_recalled_or_searched_line_is_read_back_from_the_screen():
    tape = Tape()
    tape.type("cat req")
    tape.key("\t")
    tape.out("uirements.txt ")
    tape.enter(OFF + "flask\r\n" + ON + tape.prompt)
    tape.key("\x1b[A")
    tape.out("cat requirements.txt")
    tape.key("\x1b[A")
    tape.out("\x08" * 20 + "make test\x1b[K")
    tape.enter(OFF + "ok\r\n" + ON + tape.prompt)
    tape.key("\x12")
    tape.out("\r(reverse-i-search)`': ")
    tape.key("m")
    tape.out("\x08\x08\x08m': make test\x08" * 1)
    tape.enter(OFF + "ok\r\n" + ON + tape.prompt)
    assert commands(tape) == ["cat requirements.txt", "make test", "make test"]


def test_a_list_of_completions_under_the_line_and_a_right_prompt_are_not_part_of_it():
    tape = Tape(prompt="dev@box:~% ")
    tape.out("\x1b[K\x1b[60C[0]\x1b[63D")  # zsh's right prompt, then back to the line
    tape.type("ls o")
    tape.key("\t")
    tape.out("ut")
    tape.key("\t")
    tape.out("\x07\r\r\n\x1b[Jout/        output.log\x1b[A\r\x1b[11Cls out\x1b[K\x1b[54C[0]\x1b[57D")
    tape.type("put.log")
    tape.enter(OFF + "x\r\n" + ON + tape.prompt)
    assert commands(tape, width=80) == ["ls output.log"]


def test_in_a_scrubbed_recording_a_name_in_the_prompt_is_not_a_password_question():
    """The scrubber puts <PASSWORD_1> wherever a password typed somewhere also appears, a user name in a prompt
    included: that is not a prompt asking for a password, and the command typed at it is kept."""
    tape = Tape(prompt="<USER_1>@<PASSWORD_1>box:~$ ")
    tape.command("git status")
    assert [(line.kind, line.command) for line in lines.classify(tape.chunks)] == [("command", "git status")]


def test_a_scrubbed_prompt_redrawn_from_the_left_edge_in_its_old_width():
    """dev@box:~$ was 11 columns wide and is 21 after scrubbing: the shell still moves 11 columns right to redraw."""
    tape = Tape(prompt="<USER_1>@<HOST_1>:~$ ")
    tape.key("\x1b[A")
    tape.out("asciinema rec x.rec")
    tape.key("\x1b[A")
    tape.out("\r" + "\x1b[C" * 11 + "screen -dr\x1b[K")
    tape.enter(OFF + "[detached]\r\n" + ON + tape.prompt)
    assert commands(tape) == ["screen -dr"]


def test_with_the_old_widths_a_redraw_that_keeps_the_start_of_the_line_reads_right():
    """The case the guess above gets wrong: the first move from the left edge goes past the prompt, to the end of
    what the shell keeps (``git ``). With each placeholder's old width the prompt is 11 columns again."""
    tape = Tape(prompt="<USER_1>@<HOST_1>:~$ ")
    tape.key("\x1b[A")
    tape.out("git log")
    tape.key("\x1b[A")
    tape.out("\r\x1b[15Cstatus\x1b[K")
    tape.enter(OFF + "clean\r\n" + ON + tape.prompt)
    assert commands(tape, cells={"<USER_1>": 3, "<HOST_1>": 3}) == ["git status"]


def test_with_the_old_widths_a_placeholder_in_the_line_takes_the_columns_its_value_took():
    """ssh 172.16.0.17 was 15 columns and is ssh <IP_1> now: the shell still steps back 15 to the start of the line."""
    tape = Tape(prompt="<USER_1>@<HOST_1>:~$ ")
    tape.key("\x1b[A")
    tape.out("ssh <IP_1>")
    tape.key("\x1b[H")  # Home
    tape.out("\x08" * 15)
    for ch in "sudo ":  # each key goes in front of the line, and the shell redraws the rest and steps back over it
        tape.key(ch)
        tape.out(ch + "ssh <IP_1>" + "\x08" * 15)
    tape.enter(OFF + "ok\r\n" + ON + tape.prompt)
    assert commands(tape, cells={"<USER_1>": 3, "<HOST_1>": 3, "<IP_1>": 11}) == ["sudo ssh <IP_1>"]


def test_the_echo_of_the_last_key_after_enter_and_a_page_of_output_never_read_as_a_line():
    tape = Tape()
    tape.key("\x1b[A")
    tape.out("zcat data1.bin data2.bin")
    for _ in range(11):
        tape.key("\x7f")
        tape.out("\x08\x1b[K")
    tape.key("n")
    tape.key("\r")  # over a slow link the n is drawn after Enter
    tape.out("n")
    tape.out("\r\n" + OFF + "data\r\n" + ON + tape.prompt)
    assert commands(tape) == ["zcat data1.bin"]
    assert lines._typed_line(["$ "], ["x" * (lines.MAX_LINE + 10)]) == ""


def test_lines_typed_with_control_keys_in_the_step_set_read_as_the_hooks_recorded_them():
    """Every command line in SYNTHETIC_steps_v1 typed with Tab, arrows, Ctrl-R or Ctrl-L reads as the shell's hook
    recorded it, but for the slash completion adds to a directory: zsh draws it and leaves it out of its history."""
    from model0 import steps

    seen = 0
    for cast in sorted(SET.rglob("*.cast")):
        s = steps.load(cast)
        want = {r["chunk"]: r["command"].strip() for r in s.truth["lines"] if r.get("ran")}
        for line in lines.classify(s.chunks, width=s.header.get("width")):
            keys = "".join(c.text for c in s.chunks[line.first:line.enter + 1] if c.kind == "user_input")
            hook = next((w for k, w in want.items() if line.first <= k <= line.enter), None)
            if line.kind == "command" and hook and any(ch < " " and ch not in "\r\n" for ch in keys):
                seen += 1
                assert line.command.rstrip("/") == hook.rstrip("/"), (cast.name, keys)
    assert seen >= 80
