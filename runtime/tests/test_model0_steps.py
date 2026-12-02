"""KAN-153: step splitters scored against shell hooks, and the SYNTHETIC step recordings they are scored on."""

import json
import re
import shutil
import sys
from pathlib import Path

import pytest

from model0 import steps
from model0.prompt import Chunk

RUNTIME = Path(__file__).resolve().parents[1]
RESULTS = RUNTIME / "eval" / "results"
SET = RUNTIME.parent / "data" / "samples" / "SYNTHETIC_steps_v1"
sys.path.append(str(RUNTIME / "eval" / "step_set"))
import scenarios as S  # noqa: E402

ON, OFF = "\x1b[?2004h", "\x1b[?2004l"  # bash from 5.1 and zsh print these around every line they read


class Tape:
    """Builds a recording an event at a time, the way a recorder would have written it."""

    def __init__(self, marker=True, prompt="$ "):
        self.chunks, self.marker, self.prompt = [], marker, prompt
        self.out((ON if marker else "") + prompt)

    def out(self, text):
        self.chunks.append(Chunk("system_output", f"{len(self.chunks) / 10:.1f}", text))

    def key(self, text):
        self.chunks.append(Chunk("user_input", f"{len(self.chunks) / 10:.1f}", text))
        return len(self.chunks) - 1

    def type(self, text):
        """Each letter typed and echoed. Returns the event number of the first key."""
        first = None
        for letter in text:
            n = self.key(letter)
            first = n if first is None else first
            self.out(letter)
        return first

    def enter(self, output="", prompt=None):
        self.key("\r")
        self.out("\r\n" + (OFF if self.marker else "") + output)
        self.out((ON if self.marker else "") + (self.prompt if prompt is None else prompt))

    def command(self, text, output="ok\r\n"):
        first = self.type(text)
        self.enter(output)
        return first


@pytest.mark.parametrize("marker", [True, False])
def test_each_finished_line_is_one_step_on_its_first_key(marker):
    tape = Tape(marker)
    want = [tape.command("ls"), tape.command("pwd"), tape.command("id")]
    assert steps.typed_line(tape.chunks) == want
    assert steps.first_key(tape.chunks, steps.prompts_of(tape.chunks)) == want


def test_an_empty_line_and_a_line_of_spaces_are_not_steps():
    tape = Tape()
    tape.enter()
    tape.type("   ")
    tape.enter()
    kept = tape.command("ls")
    assert steps.typed_line(tape.chunks) == [kept]
    assert len(steps.first_key(tape.chunks, steps.prompts_of(tape.chunks))) == 3  # the old rule marks all three


def test_a_line_given_up_with_ctrl_c_is_not_a_step():
    tape = Tape()
    tape.type("rm -rf out")
    tape.key("\x03")
    tape.out("^C\r\n" + OFF)
    tape.out(ON + "$ ")
    kept = tape.command("ls")
    assert steps.typed_line(tape.chunks) == [kept]


def test_a_line_erased_with_ctrl_u_before_enter_is_not_a_step():
    tape = Tape()
    tape.type("cd nowhere")
    tape.key("\x15")
    tape.out("\x08" * 10 + "\x1b[K")  # the shell moves back and clears the line; nothing a reader sees is printed
    tape.key("\r")
    tape.out("\r\n" + OFF)
    tape.out(ON + "$ ")
    kept = tape.command("ls")
    assert steps.typed_line(tape.chunks) == [kept]


def test_a_prompt_printed_again_in_the_middle_of_a_line_does_not_start_another():
    tape = Tape()
    first = tape.type("ls o")
    tape.key("\t")
    tape.out("\r\nout/  output.log\r\n" + ON + "$ ls o")  # the choices, then the prompt and the line again
    tape.type("ut")
    tape.enter("status.txt\r\n")
    assert steps.typed_line(tape.chunks) == [first]
    assert len(steps.first_key(tape.chunks, steps.prompts_of(tape.chunks))) == 2  # the old rule marks the reprint too


def test_lines_typed_at_a_continuation_prompt_belong_to_the_command_above():
    tape = Tape()
    first = tape.type("cat <<EOF")
    tape.enter(prompt="> ")
    tape.type("one")
    tape.key("\r")
    tape.out("\r\n" + OFF + "\r" + ON)  # the continuation prompt arrives split over two events
    tape.out("> ")
    tape.type("EOF")
    tape.enter("one\r\n")
    second = tape.command("ls")
    assert steps.typed_line(tape.chunks) == [first, second]


def test_a_command_brought_back_from_history_is_a_step_on_the_arrow_key():
    tape = Tape()
    tape.command("make")
    arrow = tape.key("\x1b[A")
    tape.out("make")
    tape.enter("done\r\n")
    assert steps.typed_line(tape.chunks)[-1] == arrow


def test_keys_typed_into_a_program_are_not_steps():
    tape = Tape()
    first = tape.type("./deploy.sh")
    tape.key("\r")
    tape.out("\r\n" + OFF + "Proceed? [y/N] ")
    tape.key("y")
    tape.out("y")
    tape.key("\r")
    tape.out("\r\nDeployed.\r\n")
    tape.out(ON + "$ ")
    assert steps.typed_line(tape.chunks) == [first]


def test_where_the_shell_marks_its_prompts_a_program_prompt_is_not_one():
    tape = Tape()
    first = tape.type("python3")
    tape.key("\r")
    tape.out("\r\n" + OFF + ">>> ")
    tape.type("x = 1")
    tape.key("\r")
    tape.out("\r\n>>> ")
    assert steps.typed_line(tape.chunks) == [first]


def test_without_the_marker_a_prompt_is_what_ends_like_the_first_one():
    tape = Tape(marker=False, prompt="\u2514\u2500\u25b6 ")  # no prompt pattern knows this one
    first = tape.type("vi notes")
    tape.key("\r")
    tape.out("\r\n- notes 1/1 100%")  # an editor's status line ends in %, which is not how this prompt ends
    tape.key("i")
    tape.key("\r")
    tape.out("\r\n\u2514\u2500\u25b6 ")
    second = tape.command("ls")
    assert steps.typed_line(tape.chunks) == [first, second]
    old = steps.first_key(tape.chunks, steps.prompts_of(tape.chunks))  # it takes the status line for a prompt, and never sees the real one
    assert first not in old and second not in old


def test_with_nothing_printed_before_the_first_key_the_usual_prompt_endings_are_used():
    chunks = [Chunk("user_input", "0.0", "\r"), Chunk("system_output", "0.1", "\r\nuser@box:~$ ")]
    is_prompt = steps.prompt_test(chunks)
    assert is_prompt("user@box:~$ ") and is_prompt("root# ") and not is_prompt("Password: ")


def test_a_prompt_that_ends_in_the_folder_is_known_by_how_it_starts():
    """bash before 5.1 draws no bracketed-paste mark, and PS1='λ \\W ' ends in the folder's name: after a cd its last
    two characters change, but its start does not (SYNTHETIC_sessions_v1, held_out_3)."""
    chunks = [Chunk("system_output", "0.0", "λ ~ "), Chunk("user_input", "0.1", "c")]
    is_prompt = steps.prompt_test(chunks)
    assert is_prompt("λ ~ ") and is_prompt("\r\nλ proj ") and is_prompt("λ logs-2026 ")
    assert not is_prompt("requests==2.31.0\r\nflask==3.0.0\r\n") and not is_prompt("λ proj") and not is_prompt("λ")
    assert steps.prompt_start("λ ~ ") == "λ " and steps.prompt_start("➜  proj ") == "➜ "
    for fixed in ("$ ", "dev@box:~$ ", "dev ~ ± ", "[06:54] dev@devbox ~$ ", "~$ "):
        assert steps.prompt_start(fixed) is None, fixed


def _session(lines, chunks=40, events=()):
    return steps.Session("s", [], list(events), {}, {"scenario": "a", "shell": "bash5.2", "theme": "plain", "chunks": chunks, "lines": lines})


def test_marks_on_lines_the_hooks_do_not_report_are_not_judged():
    session = _session([
        {"chunk": 2, "end_chunk": 5, "where": "shell", "ran": True, "how": "typed", "command": "sh"},
        {"chunk": 8, "end_chunk": 8, "where": "terminal reply"},  # the terminal answering the nested shell's prompt
        {"chunk": 9, "end_chunk": 12, "where": "nested shell"},
        {"chunk": 20, "end_chunk": 24, "where": "shell", "ran": False, "unhooked": True, "how": "leading space"},
        {"chunk": 30, "end_chunk": 33, "where": "program"},
    ])
    assert session.steps == frozenset({2}) and session.not_judged == frozenset({8, 9, 20})
    assert steps.judged([2, 8, 9, 20, 30], session, 0) == [2, 30]  # the mark on program input stays, and is wrong
    assert steps._where(30, session) == "keys typed into a program"


def _write_set(folder, name, tape, lines, scenario="plain", shell="bash5.2", theme="plain"):
    folder.mkdir(exist_ok=True)
    events = [[float(c.timestamp), "i" if c.kind == "user_input" else "o", c.text] for c in tape.chunks]
    (folder / f"{name}.cast").write_text("\n".join([json.dumps({"version": 2, "width": 80, "height": 24})] + [json.dumps(e) for e in events]) + "\n",
                                         encoding="utf-8")
    truth = {"id": name, "scenario": scenario, "shell": shell, "theme": theme, "chunks": len(tape.chunks), "lines": lines}
    (folder / f"{name}.truth.json").write_text(json.dumps(truth), encoding="utf-8")


def test_score_counts_right_wrong_and_missed_and_says_what_went_wrong(tmp_path):
    tape = Tape()
    tape.enter()  # an empty line: the old rule marks it
    first = tape.command("ls")
    second = tape.command("pwd")
    lines = [{"chunk": 1, "end_chunk": 1, "where": "shell", "ran": False, "how": "empty"},
             {"chunk": first, "end_chunk": first + 4, "where": "shell", "ran": True, "how": "typed", "command": "ls"},
             {"chunk": second, "end_chunk": second + 6, "where": "shell", "ran": True, "how": "typed", "command": "pwd"}]
    _write_set(tmp_path / "set", "a", tape, lines)
    out = tmp_path / "r.json"
    assert steps.main([str(tmp_path / "set"), "--out", str(out)]) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["synthetic"] is True and report["counts_as_result"] is False
    assert (report["recordings"], report["steps"], report["typed_lines"]) == (1, 2, 3)
    old, new = report["splitters"]["rule.first_key"]["exact"], report["splitters"]["rule.typed_line"]["exact"]
    assert (old["right"], old["wrong"], old["missed"]) == (2, 1, 0)
    assert (new["right"], new["wrong"], new["missed"]) == (2, 0, 0)
    assert report["wrong_marks_landed_on"]["rule.first_key"]["a line that did not run"] == 1
    assert report["shells_that_mark_their_prompts"]["recordings"] == 1 and report["shells_that_do_not"]["recordings"] == 0
    assert report["by_shell"]["bash5.2"]["rule.typed_line"]["right"] == 2


def test_command_line_says_so_when_the_folder_has_no_recordings(tmp_path, capsys):
    assert steps.main([str(tmp_path)]) == 2
    assert "no .cast files" in capsys.readouterr().err


# -- the committed set -----------------------------------------------------------------------------

PARTS = [part for part in S.PARTS if (SET / part / "manifest.json").is_file()]
_ADDRESS = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*")


def test_the_tuned_on_part_is_committed():
    assert "tuned_on" in PARTS


@pytest.mark.parametrize("part", PARTS)
def test_the_set_is_what_the_plan_says_and_every_step_is_a_typed_event(part):
    manifest = json.loads((SET / part / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["synthetic"] is True and manifest["part"] == part
    planned = {f"{scenario}-{shell}-{theme}" for scenario, shell, theme in S.plan(part)}
    assert {r["id"] for r in manifest["recordings"]} == planned
    assert {p.name[: -len(".cast")] for p in (SET / part).glob("*.cast")} == planned
    for name in sorted(planned):
        session = steps.load(SET / part / f"{name}.cast")
        assert "SYNTHETIC" in session.header["title"]
        assert session.truth["synthetic"] is True and session.truth["chunks"] == len(session.chunks)
        assert session.truth["steps"] == len(session.steps) > 0
        for line in session.truth["lines"]:
            assert session.chunks[line["chunk"]].kind == "user_input", (name, line)
            assert line["chunk"] <= line["end_chunk"] < len(session.chunks)


@pytest.mark.parametrize("part", PARTS)
def test_nothing_in_the_set_names_a_real_person_or_machine(part):
    for path in sorted((SET / part).iterdir()):
        text = path.read_text(encoding="utf-8")
        if path.suffix == ".cast":  # what was typed and printed, as text
            text = "".join(json.loads(line)[2] for line in text.splitlines()[1:])
        for address in _ADDRESS.findall(steps.visible(text)):
            user, host = address.split("@")
            # the made-up user at the made-up host, or the made-up git identity; a redraw can cut either short
            assert user.endswith("dev"[-len(user):]) and ("devbox".startswith(host) or host == "example.com"), (path.name, address)
        assert "/Users/" not in text and "/mnt/c/" not in text, path.name  # no path from the machine that recorded it


@pytest.mark.parametrize("part", PARTS)
def test_the_committed_report_is_what_the_rules_score_on_the_committed_set(part):
    report = json.loads((RESULTS / f"model0_steps_SYNTHETIC_{part}_20261126.json").read_text(encoding="utf-8"))
    casts = sorted((SET / part).glob("*.cast"))
    assert report["inputs_sha256"] == steps.fingerprint(casts)
    sessions = [steps.load(c) for c in casts]
    for name, marks in (("rule.first_key", [steps.first_key(s.chunks, steps.prompts_of(s.chunks)) for s in sessions]),
                        ("rule.typed_line", [steps.typed_line(s.chunks) for s in sessions])):
        right = wrong = missed = 0
        for s, m in zip(sessions, marks):
            r, w, x = steps.count(steps.judged(m, s, 0), s.steps, 0)
            right, wrong, missed = right + r, wrong + w, missed + x
        exact = report["splitters"][name]["exact"]
        assert (exact["right"], exact["wrong"], exact["missed"]) == (right, wrong, missed), name
    assert report["steps"] == sum(len(s.steps) for s in sessions)
    assert report["synthetic"] is True and report["counts_as_result"] is False


def test_every_scenario_ends_the_session_and_names_are_not_shared_between_parts():
    assert not set(S.SCENARIOS) & set(S.HELD_OUT)
    assert not (set(S.BASH_THEMES) | set(S.ZSH_THEMES)) & (set(S.HELD_OUT_BASH_THEMES) | set(S.HELD_OUT_ZSH_THEMES))
    for part in S.PARTS:
        for name in S.scenarios(part):
            for family in ("bash", "zsh"):
                script = S.script(part, name, family)
                assert script[-1].last and sum(isinstance(a, S.Shell) and a.last for a in script) == 1


# -- the recorder (needs a pty and bash, so not on Windows) ------------------------------------------------


def test_the_recorder_takes_its_truth_from_the_hooks(tmp_path, monkeypatch):
    record = pytest.importorskip("record", reason="the recorder needs a pty (Linux or macOS)")
    bash = shutil.which("bash")
    if not bash or not shutil.which("python3"):
        pytest.skip("needs bash and python3")
    monkeypatch.setitem(S.SHELLS, "bash5.2", ("bash", bash))
    script = [S.sh("echo one"), S.sh(how="empty"), S.sh("cat", until=""), S.prog("typed into cat"),
              S.prog(S.Raw(S.CTRL_D), end="", back=True), S.sh("false"), S.sh("exit", last=True)]
    for attempt in range(3):  # a busy machine can make a wait time out
        session = record.Session("tuned_on", "plain", "bash5.2", "plain", tmp_path / f"try{attempt}", seed=1)
        try:
            session.start()
            session.run(script)
            truth = session.truth()
            break
        except record.Stuck:
            if attempt == 2:
                raise
    ran = [line for line in truth["lines"] if line.get("ran")]
    assert [line["command"] for line in ran] == ["echo one", "cat", "false", "exit"]
    assert [line.get("exit_code") for line in ran][:3] == [0, 0, 1]
    assert [line["where"] for line in truth["lines"]].count("program") == 2
    assert [line["how"] for line in truth["lines"] if line["where"] == "shell" and not line["ran"]] == ["empty"]
    events = [json.loads(line) for line in session.cast().splitlines()[1:]]
    typed = [e for e in events if e[1] in ("i", "o")]
    assert all(typed[line["chunk"]][1] == "i" for line in truth["lines"])
    assert typed[ran[0]["chunk"]][2] == "e"  # the step sits on the first key of `echo one`


# --- full-screen programs (the alternate screen) -------------------------------------------------------------------

ALT_ON, ALT_OFF = "\x1b[?1049h", "\x1b[?1049l"


def test_a_line_typed_inside_a_full_screen_program_is_not_a_step():
    tape = Tape()
    editor = tape.type("emacs notes.txt")
    tape.key("\r")
    tape.out("\r\n" + OFF + ALT_ON + ON + "-UUU:----F1  notes.txt")  # emacs takes the screen and turns bracketed paste on
    tape.type("a line of text")
    tape.key("\r")  # Enter inside the editor
    tape.out("\r\n")
    tape.type("more")
    tape.key("\x18\x13")  # save: no Ctrl-C in it, so nothing drops the line by accident
    tape.out(ALT_OFF + ON + "$ ")  # the editor gives the screen back and the shell prompts
    after = tape.command("ls")
    assert steps.typed_line(tape.chunks) == [editor, after]


def test_a_shell_inside_a_program_that_keeps_the_screen_still_gives_steps():
    tape = Tape()
    attach = tape.type("screen -dr")
    tape.key("\r")
    tape.out("\r\n" + OFF + ALT_ON + ON + "inner$ ")  # screen takes the screen and shows the shell inside it
    first = tape.command("make")  # the prompt after it is the second mark: a shell is hosted here
    second = tape.command("make test")
    assert steps.typed_line(tape.chunks) == [attach, first, second]


def test_one_line_inside_a_program_that_then_gives_the_screen_back_is_dropped():
    tape = Tape()
    pager = tape.type("less notes.txt")
    tape.key("\r")
    tape.out("\r\n" + OFF + ALT_ON + ON + "notes.txt (END)")
    tape.type("/word")
    tape.key("\r")  # a search inside the pager
    tape.out("\r\n")
    tape.key("q")
    tape.out(ALT_OFF + ON + "$ ")
    assert steps.typed_line(tape.chunks) == [pager]
