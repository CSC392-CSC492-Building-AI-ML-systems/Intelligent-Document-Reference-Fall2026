"""KAN-153: what was done inside a full-screen program (model0.screens), and the line rules it relies on."""

import json
import re
import sys
from pathlib import Path

import pytest

pytest.importorskip("pyte", reason="model0.screens replays the screen with pyte (runtime/requirements.txt)")

from model0 import lines, screens, steps  # noqa: E402
from model0.prompt import Chunk  # noqa: E402

RUNTIME = Path(__file__).resolve().parents[1]
RESULTS = RUNTIME / "eval" / "results"
SET = RUNTIME.parent / "data" / "samples" / "SYNTHETIC_screens_v1"
sys.path.insert(0, str(RUNTIME / "eval" / "step_set"))
import screen_scenarios as S  # noqa: E402

PARTS = [part for part in S.PARTS if (SET / part / "manifest.json").is_file()]
_ADDRESS = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*")


def said(part, name):
    chunks, size, resizes = screens.read_cast(SET / part / f"{name}.cast")
    return [screens.describe(v) for v in screens.visits(chunks, size, resizes)]


# -- keys and command lines -----------------------------------------------------------------------------------------


def test_keys_are_named_and_the_terminal_s_answers_are_not_keys():
    assert screens.key_names("\x18\x13") == ["C-x", "C-s"]
    assert screens.key_names("\x1b[20~\x1bOR\x1b>") == ["F9", "F3", "M->"]
    assert screens.key_names("\x1b[200~ab\x1b[201~q") == ["a", "b", "q"]
    assert screens.key_names("\x1b[24;5R\x1b[>41;393;0c") == []
    assert screens.key_names("\r \x1b") == ["RET", "SPC", "ESC"]


@pytest.mark.parametrize("command, program, family, file", [
    ("sudo -u www vim /etc/hosts", "vim", "editor", "/etc/hosts"),
    ("busybox vi list.txt", "vi", "editor", "list.txt"),
    ("emacs -nw notes.txt", "emacs", "editor", "notes.txt"),
    ("less README.md notes.txt", "less", "pager", "README.md"),
    ("man less", "man", "pager", "less"),
    ("git log --oneline", "git log", "pager", ""),
    ("git rm old.txt", "git rm", "other", ""),
    ("htop", "htop", "monitor", ""),
    ("screen -dr", "screen", "other", ""),
])
def test_the_program_its_family_and_its_file_come_from_the_command_line(command, program, family, file):
    assert screens.program_of(command) == program
    assert screens.family_of(program) == family
    assert screens.file_of(command) == file


# -- what a visit says, on the committed recordings ------------------------------------------------------------------


def test_vim_a_save_a_search_and_a_change_thrown_away():
    out = said("tuned_on", "vim_edits-zsh-rprompt")
    assert out[0].startswith("vim todo.txt: saved todo.txt (")
    assert out[1].startswith("vim app.py: saved app.py, searched for 'total', left without saving the last changes (")


def test_htop_and_top_sorted_searched_and_a_process_killed():
    out = said("tuned_on", "process_lists-bash5.2-debian")
    assert out[0].startswith("htop: searched for 'sleep', sorted by memory, sent a signal to sleep (")
    assert out[1].startswith("top: sorted by cpu (")  # procps top draws over the normal screen


def test_pagers_a_search_the_end_and_git_s_pager_without_the_alternate_screen():
    out = said("tuned_on", "pagers-zsh-arrow")
    assert out[0].startswith("less notes.txt: searched for 'line 60', went to the end (")
    assert out[1].startswith("man less: searched for 'search' (")
    assert out[2].startswith("git log: read it (")


def test_nano_and_emacs_saves_and_a_change_thrown_away_at_the_question():
    assert said("tuned_on", "nano_edits-bash5.2-twoline")[1].startswith("nano notes.txt: left without saving the last changes (")
    assert said("held_out_2", "emacs_third_keys-zsh-rprompt")[0].startswith("emacs notes.txt: saved copy.txt, searched for 'item 7' (")


def test_a_command_s_summary_says_what_was_done_in_its_program():
    chunks, size, resizes = screens.read_cast(SET / "tuned_on" / "vim_edits-zsh-rprompt.cast")
    step = next(s for s in screens.inside(chunks, size, resizes) if s["command"] == "vim todo.txt")
    assert step["screen"]["actions"] == [["save", "todo.txt"]]
    assert lines.describe(step).startswith("1 line of keys") is False
    assert lines.describe(step).startswith("in vim: saved todo.txt (")


def test_without_pyte_there_are_no_visits(monkeypatch, capsys):
    monkeypatch.setattr(screens, "HAVE_PYTE", False)
    chunks, size, resizes = screens.read_cast(SET / "tuned_on" / "vim_edits-zsh-rprompt.cast")
    assert screens.visits(chunks, size, resizes) == []
    assert screens.main(["show", str(SET / "tuned_on" / "vim_edits-zsh-rprompt.cast")]) == 2


# -- a recording built by hand -----------------------------------------------------------------------------------------


class Tape:
    def __init__(self):
        self.chunks = []
        self.out("\x1b[?2004hdev@box:~$ ")

    def out(self, text):
        self.chunks.append(Chunk("system_output", f"{len(self.chunks) / 10:.1f}", text))

    def key(self, text, echo=None):
        self.chunks.append(Chunk("user_input", f"{len(self.chunks) / 10:.1f}", text))
        if echo is not None:
            self.out(echo)

    def command(self, text):
        for letter in text:
            self.key(letter, letter)
        self.key("\r", "\r\n\x1b[?2004l\r")


def test_a_save_message_drawn_again_without_a_key_is_not_another_save():
    tape = Tape()
    tape.command("vim a.txt")
    tape.out("\x1b[?1049h\x1b[H\x1b[2Jhello\x1b[24;1H\"a.txt\" 1L, 6B")
    tape.key(":", "\x1b[24;1H\x1b[K:")
    tape.key("w", "w")
    tape.key("\r", '\x1b[24;1H\x1b[K"a.txt" 1L, 6B written')
    tape.out("\x1b[H\x1b[2Jhello")  # the screen cleared and redrawn (a window switched), the message last
    tape.out('\x1b[24;1H"a.txt" 1L, 6B written')
    tape.key(":", "\x1b[24;1H\x1b[K:")
    tape.key("q", "q")
    tape.key("\r", "\x1b[?1049l\x1b[?2004hdev@box:~$ ")
    tape.command("ls")
    v = screens.visits(tape.chunks)[0]
    assert v.actions == [("save", "a.txt")]


def test_a_tab_completed_command_is_named_as_the_screen_shows_it():
    tape = Tape()
    for letter in "vim no":
        tape.key(letter, letter)
    tape.key("\t", "tes.txt ")
    tape.key("\r", "\r\n\x1b[?2004l\r")
    tape.out("\x1b[?1049h\x1b[H\x1b[2Jline 1\x1b[24;1H\"notes.txt\" 1L, 7B")
    tape.key(":", "\x1b[24;1H:")
    tape.key("q", "q")
    tape.key("\r", "\x1b[?1049l\x1b[?2004hdev@box:~$ ")
    tape.command("ls")
    command = next(line for line in lines.classify(tape.chunks) if line.kind == "command")
    assert command.text == "vim no" and command.command == "vim notes.txt"
    assert screens.visits(tape.chunks)[0].file == "notes.txt"


# -- the committed set --------------------------------------------------------------------------------------------------


def test_every_part_is_committed():
    assert PARTS == ["tuned_on", "held_out", "held_out_2"]


@pytest.mark.parametrize("part", PARTS)
def test_the_set_is_what_the_plan_says_and_its_truth_is_the_script_s(part):
    manifest = json.loads((SET / part / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["synthetic"] is True and manifest["part"] == part
    planned = {f"{scenario}-{shell}-{theme}" for scenario, shell, theme in S.plan(part)}
    assert {r["id"] for r in manifest["recordings"]} == planned
    assert {p.name[: -len(".cast")] for p in (SET / part).glob("*.cast")} == planned
    for scenario, shell, theme in S.plan(part):
        session = steps.load(SET / part / f"{scenario}-{shell}-{theme}.cast")
        assert "SYNTHETIC screens v1" in session.header["title"]
        script = S.script(part, scenario, S.SHELLS[shell][0])
        programs = [act for act in script if isinstance(act, S.Program)]
        rows = [row for row in session.truth["lines"] if row["where"] == "program"]
        assert [row.get("does", []) for row in rows] == [[list(d) for d in act.does] for act in programs]
        assert "files" in session.truth


@pytest.mark.parametrize("part", PARTS)
def test_the_step_finder_marks_no_line_typed_inside_a_program(part):
    """The line rules this reader stands on, against the hooks: vim's paste mark and its ruler, a command typed straight
    after quitting a pager, keys typed before an editor had drawn its screen."""
    for cast in sorted((SET / part).glob("*.cast")):
        session = steps.load(cast)
        want = {(r["chunk"], r["end_chunk"]) for r in session.truth["lines"] if r.get("ran")}
        got = {(line.first, line.enter) for line in lines.classify(session.chunks) if line.kind == "command"}
        assert got == want, cast.name


@pytest.mark.parametrize("part", PARTS)
def test_nothing_in_the_set_names_a_real_person_or_machine(part):
    for path in sorted((SET / part).iterdir()):
        text = path.read_text(encoding="utf-8")
        if path.suffix == ".cast":
            text = "".join(json.loads(line)[2] for line in text.splitlines()[1:])
        for address in _ADDRESS.findall(steps.visible(text)):
            if address in PUBLIC:
                continue
            user, host = address.split("@")
            assert user.endswith("dev"[-len(user):]) and ("devbox".startswith(host) or host == "example.com"), (path.name, address)
        assert "/Users/" not in text and "/mnt/c/" not in text, path.name


PUBLIC = {"help-nano@gnu.org"}  # printed by nano's man page: a project's address, not a person's


@pytest.mark.parametrize("part", PARTS)
def test_the_committed_report_is_a_fresh_score_and_every_save_said_changed_a_file(part):
    report = json.loads((RESULTS / f"model0_screens_SYNTHETIC_{part}_20261127.json").read_text(encoding="utf-8"))
    fresh = screens.score_set(SET / part)
    assert {k: report[k] for k in fresh} == json.loads(json.dumps(fresh))
    assert report["synthetic"] is True and report["counts_as_result"] is False
    disk = report["saves_checked_on_disk"]
    assert disk["saves_said"] == disk["file_changed_on_disk"]


@pytest.mark.parametrize("part, right", [("held_out", 10), ("held_out_2", 14)])
def test_each_held_out_part_s_one_score_is_kept_with_what_changed_after_it(part, right):
    report = json.loads((RESULTS / f"model0_screens_SYNTHETIC_{part}_first_score_20261127.json").read_text(encoding="utf-8"))
    assert report["scored_once"] is True and "no longer held out" in report["note"]
    assert report["visits"] == 16 and report["visits_said_right"] == right
    assert report["synthetic"] is True and report["counts_as_result"] is False


def test_the_cli_shows_and_scores(tmp_path, capsys):
    assert screens.main(["show", str(SET / "tuned_on" / "nano_edits-zsh-default.cast")]) == 0
    assert "in nano: saved todo.txt" in capsys.readouterr().out
    assert screens.main(["eval", str(SET / "held_out"), "--out", str(tmp_path / "r.json")]) == 0
    assert json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))["visits"] == 16
