"""KAN-153: the grouper (which commands start a new activity) and the script that builds its labelled commands."""

import json
from pathlib import Path

import pytest

from model0 import groups, groups_data
from model0.groups import Command
from model0.prompt import Chunk
from model0.whole import parse

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "runtime" / "eval" / "results"
SESSION = ROOT / "data" / "samples" / "schema_v1_sessions" / "mock-git-conflict.events.jsonl"
ESC = "\x1b"


def session(*lines, gap=1.0):
    """Commands typed one after another: each item is a command, or (command, pause before it, seconds it ran)."""
    out, t = [], 0.0
    for line in lines:
        text, pause, ran = (line, gap, 0.2) if isinstance(line, str) else line
        t += pause
        out.append(Command(text, t, t + ran, t + 0.1, 1))
        t += ran
    return out


def test_a_command_is_read_without_sudo_and_its_flags():
    assert groups.words("sudo -E git add  x") == ["git", "add", "x"]
    assert groups.words("LANG=C time make all") == ["make", "all"]
    assert groups.program("sudo git commit -m 'x'") == ("git", "commit")
    assert groups.program("/usr/bin/ls -la") == ("ls", "")
    assert groups.program("") == ("", "")
    assert groups.tidy("(reverse-i-search)`scp': scp a b") == "scp a b"


@pytest.mark.parametrize("command, kind", [
    ("cd /tmp", "nav"), ("ls -la", "look"), ("sudo git diff", "look"), ("git commit -m x", "vcs"), ("emacs notes.txt", "edit"),
    ("sudo apt install jq", "pkg"), ("apt search jq", "look"), ("dpkg -l", "look"), ("ssh box", "remote"), ("rm a b", "fileop"),
    ("./build.sh", "run"), ("python3 app.py", "run"), ("frobnicate", "other"), ("", "other")])
def test_kinds_of_command(command, kind):
    assert groups.kind(command) == kind
    assert kind in groups.KINDS


def test_a_retry_with_sudo_is_the_same_line():
    assert groups.alike("git rm notes.txt", "sudo git rm notes.txt") == 1.0
    assert groups.alike("ls", "sudo apt update") < 0.5
    assert groups.alike("", "ls") == 0.0
    assert groups.subjects("cp src/app.py /etc/app/app.py -v") == {"src", "app.py", "etc", "app"}


def test_output_facts_reads_failure_from_the_exit_code_or_the_last_lines():
    assert groups.output_facts("a\n\nb\n", 0) == (2, False)
    assert groups.output_facts("fine\n", 1) == (1, True)
    assert groups.output_facts("rm: cannot remove 'x': Permission denied\n") == (1, True)
    assert groups.output_facts("sudo: unable to resolve host box\ndone\n") == (2, False)  # sudo's own complaint is not a failure
    assert groups.output_facts("error\n" * 60) == (60, False)  # a page of output: the word says little


def test_facts_have_known_names_and_read_nothing_after_the_command():
    a = session("cd proj", "ls", "git status", ("make", 40.0, 3.0), "sudo make")
    names = set(groups.all_names())
    for k in range(len(a)):
        assert set(groups.facts(a, k)) <= names
    b = a[:3] + session("rm -rf /", "echo other")
    assert groups.facts(a, 2) == groups.facts(b, 2)
    first = groups.facts(a, 0)
    assert first["first"] == 1.0 and "similar_to_previous" not in first
    retry = groups.facts(a, 4)
    assert retry["sudo_added"] == 1.0 and retry["near_repeat_of_previous"] == 1.0 and retry["pair_run>run"] == 1.0
    assert groups.facts(a, 3)["pause_over_30s"] == 1.0
    assert groups.facts(a, 1)["look_after_nav"] == 1.0


def test_the_shipped_weights_hold_fact_names_and_numbers_only():
    data = json.loads(groups.WEIGHTS.read_text(encoding="utf-8"))
    assert data["version"] == groups.VERSION
    assert set(data["weights"]) <= set(groups.all_names())
    assert all(isinstance(v, float) for v in data["weights"].values())
    report = json.loads((RESULTS / "model0_groups_20261126.json").read_text(encoding="utf-8"))
    assert data["trained_on"]["recordings"] == report["dev"]["recordings"]
    assert data["trained_on"]["commands"] == report["dev"]["commands"]


def test_the_shipped_model_groups_a_small_session_the_way_the_labels_do():
    model = groups.load()
    a = session("cd proj", "ls", "git rm notes.txt", "sudo git rm notes.txt", ("ssh otherbox", 600.0, 2.0))
    starts = model.starts(a)
    assert starts[0]  # the first command starts the first group
    assert not starts[1]  # looking around right after moving belongs with the move
    assert not starts[3]  # the same line again with sudo is a retry
    assert starts[4]  # ten minutes later, going elsewhere
    assert model.starts([]) == []


def test_detail_only_ever_adds_or_removes_starts():
    model = groups.load()
    a = session("cd proj", "ls", "cat a.txt", ("emacs a.txt", 20.0, 30.0), "git diff", "git add a.txt", "git commit -m a", "cd ..")
    coarse, usual, fine = (model.starts(a, d) for d in (-2.0, 0.0, 2.0))
    assert sum(coarse) <= sum(usual) <= sum(fine)
    assert all(u or not c for c, u in zip(coarse, usual)) and all(f or not u for u, f in zip(usual, fine))
    assert [round(x - y, 6) for x, y in zip(model.scores(a, 1.0), model.scores(a))] == [1.0] * len(a)


def test_from_events_keeps_the_commands_and_reads_the_exit_code():
    events = [{"type": "command", "t": 1.0, "t_end": 2.5, "command": "make", "exit_code": 2, "output": "boom\n"},
              {"type": "resize", "t": 3.0, "cols": 80, "rows": 24},
              {"type": "command", "t": 4.0, "t_end": None, "command": "ls", "exit_code": None, "output": None}]
    a = groups.from_events(events)
    assert [c.command for c in a] == ["make", "ls"]
    assert a[0].failed and a[0].output_lines == 1 and a[0].t_end == 2.5
    assert not a[1].failed and a[1].t_end == 4.0


def _made_up(recordings=6, base=(0.0, 0.0)):
    """Recordings where a command starts a group exactly when a long pause comes before it."""
    recs, gold = [], []
    for r in range(recordings):
        lines = [("echo %d" % k, 60.0 if (k + r) % 3 == 0 else 1.0, 0.2) for k in range(12)]
        recs.append(session(*lines))
        gold.append([(k + r) % 3 == 0 for k in range(12)])
    return recs, gold


def test_training_learns_a_plain_rule_and_scores_it_on_other_recordings():
    recs, gold = _made_up()
    model = groups.train(recs[:4], gold[:4])
    assert model.weights["pause_over_30s"] + model.weights["pause_log"] > 0
    for rec, want in zip(recs[4:], gold[4:]):
        assert [z >= 0 for z in model.scores(rec)] == want
    baseline = groups.train(recs[:4], gold[:4], use=groups.BASELINE, own_offsets=False)
    assert set(baseline.weights) <= groups.BASELINE | {"bias"}


def test_summary_counts_and_the_ranking_score():
    assert groups.auc([2.0, 1.0, -1.0], [True, False, False]) == 1.0
    assert groups.auc([1.0, 1.0], [True, False]) == 0.5
    assert groups.auc([1.0], [True]) is None
    s = groups.summary([([2.0, -1.0, 1.0, -2.0], [True, False, False, True]), ([3.0, -3.0], [True, False])])
    assert (s["commands"], s["group_starts"], s["said_yes"], s["right"]) == (6, 3, 3, 2)
    assert s["accuracy"] == round(4 / 6, 4) and s["majority_answer_accuracy"] == 0.5
    assert s["every_command_f1"] == round(2 * 0.5 / 1.5, 4)
    assert s["ranking_inside_a_recording"] == {"recordings": 1, "mean_auc": 0.5}
    assert s["accuracy_at_the_labellers_count"] == round(4 / 6, 4)


def _data(tmp_path):
    recs, gold = _made_up(8)
    rows = []
    for r, (rec, labels) in enumerate(zip(recs, gold)):
        rows.append({"n": r, "part": "test" if r >= 6 else "dev", "session": "same" if r < 2 else str(r), "source": "raw" if r % 2 else "xml",
                     "commands": [{"command": c.command, "t": c.t, "t_end": c.t_end, "t_enter": c.t_enter, "output_lines": c.output_lines,
                                   "failed": c.failed, "host": c.host, "group": g} for c, g in zip(rec, labels)]})
    path = tmp_path / "commands.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


def test_evaluate_holds_out_by_session_and_scores_the_test_part_once(tmp_path):
    report = groups.evaluate(groups.read_commands(_data(tmp_path)))
    assert report["dev"]["commands"] == 72 and report["test"]["commands"] == 24
    assert report["dev"]["groups"]["accuracy"] > 0.9 and report["test"]["groups"]["accuracy"] > 0.9
    assert {"groups", "first_baselines_facts", "groups_on_raw", "groups_on_xml"} <= set(report["test"])
    assert report["test"]["groups_on_raw"]["commands"] + report["test"]["groups_on_xml"]["commands"] == 24


def test_the_commands_train_eval_and_show(tmp_path, capsys):
    data = _data(tmp_path)
    assert groups.main(["train", str(data), "--out", str(tmp_path / "w.json")]) == 0
    assert groups.main(["eval", str(data), "--out", str(tmp_path / "r.json")]) == 0
    report = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    assert report["model"] == groups.VERSION and "echo" not in json.dumps(report)  # counts only, no command text
    capsys.readouterr()
    assert groups.main(["show", str(SESSION), "--weights", str(tmp_path / "w.json")]) == 0
    assert groups.main(["show", str(SESSION)]) == 0
    assert "group 1" in capsys.readouterr().out
    empty = tmp_path / "empty.jsonl"
    empty.write_text(SESSION.read_text(encoding="utf-8").splitlines()[0] + "\n", encoding="utf-8")
    assert groups.main(["show", str(empty)]) == 2


def test_the_committed_report_adds_up():
    report = json.loads((RESULTS / "model0_groups_20261126.json").read_text(encoding="utf-8"))
    for part in ("dev", "test"):
        for name in ("groups", "first_baselines_facts"):
            s = report[part][name]
            assert s["commands"] == report[part]["commands"]
            assert s["right"] <= min(s["said_yes"], s["group_starts"])
            assert s["precision"] == round(s["right"] / s["said_yes"], 4) and s["recall"] == round(s["right"] / s["group_starts"], 4)
            assert 0.5 <= s["majority_answer_accuracy"] <= 1.0
    test = report["test"]
    assert test["groups_on_raw"]["commands"] + test["groups_on_xml"]["commands"] == test["commands"]
    # what the write-up says: on recordings it never saw, it beats the majority answer, "every command" and the baseline's facts
    assert test["groups"]["accuracy"] > test["first_baselines_facts"]["accuracy"] > test["groups"]["majority_answer_accuracy"]
    assert test["groups"]["f1"] > test["groups"]["every_command_f1"]


# --- the builder ---------------------------------------------------------------------------------------------------

def test_the_line_editor_applies_backspace_return_and_erase():
    text = lambda s: "".join(groups_data.edit_line(s)[0])  # noqa: E731
    assert text("ls -la") == "ls -la"
    assert text("lss\x08 \x08") == "ls "
    assert text("$ sudo deborphan" + "\x08" * 9 + "apt autoremove" + ESC + "[K") == "$ sudo apt autoremove"
    assert text("$ git status\r" + ESC + "[2C" + "ls" + ESC + "[K") == "$ ls"
    assert text("old\nnew") == "new"
    assert text(ESC + "]0;title\x07" + "x" + ESC + "[?2004h") == "x"
    assert text("abcdef\r" + ESC + "[2C" + ESC + "[2P") == "abef"
    assert text("ad\x08" + ESC + "[2@bc") == "abcd"


def test_the_host_is_read_from_the_last_prompt_on_the_line():
    assert groups_data.host_of("dev@devbox:~/proj$ ") == "devbox"
    assert groups_data.host_of("no newline at the enddev@devbox:/tmp$ ") == "devbox"
    assert groups_data.host_of("otherbox:/srv# ") == "otherbox"
    assert groups_data.host_of("sh> ") is None
    assert groups_data.visible(ESC + "[1mbold" + ESC + "[0m\r\n") == "bold\n"


def _raw_and_xml():
    """One made-up session as raw events and as Parser 0 XML with one label: `ls`, then `sudo ls` recalled and edited."""
    P = ESC + "[?2004hdev@devbox:~$ "
    raw = [("o", P), ("i", "l"), ("o", "l"), ("i", "s"), ("o", "s"), ("i", "\r"), ("o", "\r\n" + ESC + "[?2004l\ra.txt\r\n"), ("o", P),
           ("i", ESC + "[A"), ("o", "ls"), ("i", "\x01"), ("o", "\x08\x08"), ("i", "sudo "), ("o", "sudo ls\x08\x08"), ("i", "\r"),
           ("o", "\r\n[sudo] password for dev: "), ("i", "hunter2\r"), ("o", "\r\na.txt\r\n"), ("o", P)]
    chunks = [Chunk("user_input" if k == "i" else "system_output", f"{1.0 + n:.6f}", text) for n, (k, text) in enumerate(raw)]
    # Parser 0 keeps Enter as a newline and drops the other control characters
    strip = lambda s: "".join(ch for ch in s.replace("\r", "\n") if ch >= " " or ch == "\n")  # noqa: E731
    xml = "<recording>\n" + "\n".join(
        f'<{c.kind} timestamp="{c.timestamp}">{strip(c.text)}</{c.kind}>' for c in chunks) + "\n</recording>"
    census = [{"id": "0:0", "start": 1, "end": 5, "command": True, "first_key": 1},
              {"id": "0:1", "start": 8, "end": 14, "command": True, "first_key": 8},
              {"id": "0:2", "start": 16, "end": 16, "command": False, "first_key": None}]
    return chunks, parse(xml, "8.000000\n"), census


def test_commands_from_a_raw_recording_follow_the_census():
    chunks, rec, census = _raw_and_xml()
    assert groups_data.typed_lines(chunks) == [(1, 5), (8, 14), (16, 16)]
    assert groups_data.align(chunks, rec) == list(range(len(chunks)))
    commands = groups_data.from_raw(chunks, rec, census)
    assert [c["command"] for c in commands] == ["ls", "sudo ls"]  # the recalled line as the shell ran it; the password line is no command
    assert [c["group"] for c in commands] == [False, True]  # the label sits on the second command's prompt
    assert commands[0]["host"] == "devbox"
    assert commands[0]["output_lines"] == 2 and commands[1]["output_lines"] == 3  # what it printed and the prompt that followed
    assert commands[1]["t"] == 9.0 and commands[1]["t_enter"] == 15.0 and commands[1]["t_end"] == 19.0
    assert "hunter2" not in json.dumps(commands)
    with pytest.raises(ValueError):
        groups_data.from_raw(chunks, rec, census[:2])


def test_commands_from_xml_take_one_per_typed_line(tmp_path):
    from model0.marks import convert

    chunks, rec, _ = _raw_and_xml()
    commands = groups_data.from_xml(rec, convert(rec))
    assert [c["command"] for c in commands][0] == "ls"
    assert len(commands) == 2 and commands[1]["group"] and not commands[0]["group"]
    assert all(c["host"] == "devbox" for c in commands)


def test_the_builder_answers_help(capsys):
    with pytest.raises(SystemExit) as stop:
        groups_data.main(["--help"])
    assert stop.value.code == 0 and "census" in capsys.readouterr().out


# --- two levels from one labeller: tasks and step groups ----------------------------------------------------------

def test_each_label_has_its_own_weights_file():
    assert groups.weights_for("group") == groups.WEIGHTS
    assert groups.weights_for("task").name == "groups_weights_task.json"
    with pytest.raises(ValueError):
        groups.weights_for("other")
    for label in ("task", "step"):
        data = json.loads(groups.weights_for(label).read_text(encoding="utf-8"))
        assert data["label"] == label and set(data["weights"]) <= set(groups.all_names())
        report = json.loads((RESULTS / f"model0_groups_{label}_v10_20261203.json").read_text(encoding="utf-8"))
        assert report["label"] == label and "Claude" in report["labelled_by"]
        assert data["trained_on"]["commands"] == report["dev"]["commands"] + report["layered"]["commands"]
        assert data["trained_on"]["group_starts"] == report["dev"]["groups"]["group_starts"] + report["layered"]["groups"]["group_starts"]


def test_a_row_s_answers_are_not_part_of_the_command():
    row = {"command": "ls", "t": 1.0, "t_end": 1.2, "t_enter": 1.1, "output_lines": 1, "failed": False, "host": None,
           "group": True, "task": False, "step": True}
    assert groups.as_command(row) == Command("ls", 1.0, 1.2, 1.1, 1, False, None)


def test_agreement_counts_same_answers_and_corrects_for_chance():
    data = [{"commands": [{"group": g, "task": t} for g, t in ((1, 1), (1, 0), (0, 0), (0, 0))]}]
    a = groups.agreement(data, "task", "group")
    assert (a["commands"], a["task_starts"], a["group_starts"], a["same_answer"]) == (4, 1, 2, 0.75)
    assert a["kappa"] == 0.5
    same = groups.agreement([{"commands": [{"group": 1, "task": 1}, {"group": 0, "task": 0}]}], "task", "group")
    assert same["same_answer"] == 1.0 and same["kappa"] == 1.0


def test_two_level_labels_are_added_to_the_commands_and_checked(tmp_path):
    data = [{"n": 0, "commands": [{"command": "a"}, {"command": "b"}, {"command": "c"}]}, {"n": 1, "commands": []}]
    labels = tmp_path / "labels.json"
    labels.write_text(json.dumps({"labels": {"0": "Ts.", "1": ""}}), encoding="utf-8")
    groups_data.add_levels(data, labels)
    assert [(c["task"], c["step"]) for c in data[0]["commands"]] == [(True, True), (False, True), (False, False)]
    for bad in ({"0": "Ts", "1": ""}, {"0": "Tsx", "1": ""}, {"1": ""}):
        labels.write_text(json.dumps({"labels": bad}), encoding="utf-8")
        with pytest.raises(ValueError):
            groups_data.add_levels(data, labels)


def test_a_label_can_be_trained_scored_and_shown(tmp_path, capsys):
    rows = groups.read_commands(_data(tmp_path))
    for row in rows:
        for k, c in enumerate(row["commands"]):
            c["step"], c["task"] = c["group"], c["group"] and k % 2 == 0
    path = tmp_path / "levels.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    assert groups.main(["train", str(path), "--label", "task", "--out", str(tmp_path / "task.json")]) == 0
    assert json.loads((tmp_path / "task.json").read_text(encoding="utf-8"))["label"] == "task"
    assert groups.main(["eval", str(path), "--label", "step", "--out", str(tmp_path / "step_report.json")]) == 0
    report = json.loads((tmp_path / "step_report.json").read_text(encoding="utf-8"))
    assert report["label"] == "step" and report["agreement_with_the_earlier_teams_marks"]["same_answer"] == 1.0
    capsys.readouterr()
    assert groups.main(["show", str(SESSION), "--label", "task"]) == 0
    assert "group 1" in capsys.readouterr().out


def test_the_committed_two_level_reports_say_what_the_write_up_says():
    task = json.loads((RESULTS / "model0_groups_task_20261126.json").read_text(encoding="utf-8"))
    step = json.loads((RESULTS / "model0_groups_step_20261126.json").read_text(encoding="utf-8"))
    marks = json.loads((RESULTS / "model0_groups_20261126.json").read_text(encoding="utf-8"))
    for report in (task, step):
        assert report["test"]["commands"] == marks["test"]["commands"] and report["dev"]["commands"] == marks["dev"]["commands"]
        s = report["test"]["groups"]
        assert s["accuracy"] > s["majority_answer_accuracy"] and s["f1"] > s["every_command_f1"]
        assert s["accuracy"] > marks["test"]["groups"]["accuracy"]  # one labeller is easier to learn than many
    assert task["test"]["groups"]["group_starts"] < step["test"]["groups"]["group_starts"]  # every task start is a step start
    assert step["agreement_with_the_earlier_teams_marks"]["same_answer"] > task["agreement_with_the_earlier_teams_marks"]["same_answer"]


# --- v2: the stage of a job, the fix-and-retry loop, and the mentors' layered sessions ----------------------------

@pytest.mark.parametrize("command, stage", [
    ("wget https://example.org/x.tar.gz", "obtain"), ("git clone https://example.org/x.git", "obtain"), ("tar -xzf x.tar.gz", "unpack"),
    ("./configure --prefix=/usr", "configure"), ("make -j", "build"), ("sudo make install", "install"), ("apk add gcc", "fix"),
    ("x --version", "verify"), ("which x", "verify"), ("ls", None), ("", None)])
def test_stages_of_a_job(command, stage):
    assert groups.stage(command) == stage
    assert stage is None or stage in groups.STAGES


def test_the_fix_and_retry_loop_is_seen():
    a = [Command("./configure", 1.0, 2.0, 1.1, 5, True), Command("apk add gcc", 3.0, 4.0, 3.1, 3, False),
         Command("./configure", 5.0, 6.0, 5.1, 40, False), Command("make -j", 7.0, 9.0, 7.1, 200, False)]
    fix, retry, build = groups.facts(a, 1), groups.facts(a, 2), groups.facts(a, 3)
    assert fix["fix_after_a_failure"] == 1.0 and fix["stage_fix"] == 1.0 and fix["new_stage_of_the_job"] == 0.0
    assert retry["returns_to_an_earlier_command"] == 1.0 and retry["retry_after_a_fix"] == 1.0 and retry["new_stage_of_the_job"] == 0.0
    assert build["new_stage_of_the_job"] == 1.0 and build["returns_to_an_earlier_command"] == 0.0
    assert set(fix) | set(retry) | set(build) <= set(groups.all_names())
    model = groups.load(groups.weights_for("task"))
    assert model.starts(a)[:3] == [True, False, False]  # the loop stays inside the task that began with configure


# --- v4: a package installed to fix a job stays in the job's step group (GROUP_LABEL_RULES.md rule 8) --------------

@pytest.mark.parametrize("lines, k, inside", [
    (["./configure", "apk add gcc"], 1, True),                         # straight after configure
    (["make", "apk add gcc", "sudo apk add gcc"], 2, True),            # after a run of installs that began after a build
    (["sudo make install", "pip install x"], 1, True),
    (["apk add gcc"], 0, False),                                       # nothing before it
    (["cd proj", "apk add gcc"], 1, False),                            # setting up, not fixing a job
    (["cd proj", "apk add gcc", "apk add make"], 2, False),
    (["./configure", "ls"], 1, False),                                 # not an install
])
def test_an_install_fixes_a_job_only_straight_after_one_of_its_steps(lines, k, inside):
    assert groups.fixes_a_job(lines, k) is inside


def test_an_install_straight_after_any_failed_command_is_a_fix_too():
    """v5, rule 8 widened: a script that wants a module, the module installed (refused, then with --user), the script again."""
    lines = ["python3 report.py", "pip install tabulate", "pip install --user tabulate", "python3 report.py"]
    failed = [True, True, False, False]
    assert [groups.fixes_a_job(lines, k, failed) for k in range(4)] == [False, True, True, False]
    assert [groups.fixes_a_job(lines, k) for k in range(4)] == [False, False, False, False]  # without the failures: v4
    assert [groups.retries_the_fixed_step(lines, k, failed) for k in range(4)] == [False, False, False, True]
    assert not groups.fixes_a_job(["ls", "pip install x"], 1, [False, False])  # setting up, not fixing
    assert not groups.retries_the_fixed_step(["make", "apk add z", "make check"], 2, [True, False, False])  # another step


def test_the_step_model_keeps_the_failed_step_its_fix_and_the_retry_together():
    """Use Case 1: a learner sees what was tried, what failed and how it was fixed, as one piece of work."""
    a = [Command("cat README", 0.0, 0.5, 0.2, 30, False), Command("./configure", 2.0, 3.0, 2.1, 12, True),
         Command("apk add libgreet-dev", 4.0, 4.5, 4.1, 2, True), Command("sudo apk add libgreet-dev", 5.0, 6.0, 5.1, 4, False),
         Command("./configure", 7.0, 8.0, 7.1, 20, False), Command("make", 9.0, 12.0, 9.1, 80, False)]
    assert [groups.facts(a, k)["fix_inside_a_job"] for k in (2, 3)] == [1.0, 1.0]
    starts = groups.load(groups.weights_for("step")).starts(a)
    assert starts[1:] == [True, False, False, False, True]  # configure starts the group; the fix and the retry continue it
    b = [Command("cat README", 0.0, 0.5, 0.2, 30, False), Command("python3 report.py", 2.0, 3.0, 2.1, 6, True),
         Command("pip install tabulate", 4.0, 4.5, 4.1, 5, True), Command("pip install --user tabulate", 5.0, 6.0, 5.1, 3, False),
         Command("python3 report.py", 7.0, 8.0, 7.1, 9, False), Command("vim requirements.txt", 12.0, 30.0, 12.1, 0, False)]
    assert groups.load(groups.weights_for("step")).starts(b)[1:] == [True, False, False, False, True]  # the same for a script (v5)


def test_the_task_model_puts_a_login_and_the_work_on_that_host_in_one_task():
    """GROUP_LABEL_RULES.md, moving between hosts: the ssh starts the task, the first command there does not."""
    a = [Command("cd proj", 0.0, 0.2, 0.1, 0, False, "devbox"), Command("git pull", 1.0, 2.0, 1.1, 3, False, "devbox"),
         Command("ssh web2", 30.0, 31.0, 30.1, 4, False, "devbox"), Command("systemctl status app", 33.0, 33.5, 33.1, 12, False, "web2"),
         Command("sudo systemctl restart app", 36.0, 37.0, 36.1, 1, False, "web2")]
    assert groups.load(groups.weights_for("task")).starts(a)[2:] == [True, False, False]


def test_a_layered_session_gives_commands_and_the_mentors_goal_starts(tmp_path):
    prompt = "~ # [6n"
    rows = [("system_output", prompt), ("user_input", "[24;5R")]
    for word in ("wget x", "make"):
        rows += [("user_input", ch) for ch in word] + [("system_output", word), ("user_input", "\n"), ("system_output", "\ndone\n" + prompt),
                                                       ("user_input", "[24;5R")]
    body = "\n".join(f'<{kind} timestamp="{10 + n}.5">{text}</{kind}>' for n, (kind, text) in enumerate(rows))
    first_make = 10 + next(n for n, (kind, text) in enumerate(rows) if kind == "user_input" and text == "m")
    xml = ('<recording><annotations><layer title="Overarching goals"><annotation beginning="12000" end="99000">Goal: all</annotation>'
           f'<annotation beginning="{first_make * 1000}" end="99000">Goal: build</annotation></layer>'
           '<layer title="Individual commands"><annotation beginning="12000" end="13000">Goal: one</annotation></layer></annotations>\n'
           + body + "\n</recording>")
    path = tmp_path / "demo_session.annotated.xml"
    path.write_text(xml, encoding="utf-8")
    commands = groups_data.from_layered(path)
    assert [c["command"] for c in commands] == ["wget x", "make"]  # the cursor answers are not commands, the prompt is taken off
    assert [c["mentor_goal"] for c in commands] == [True, True] and not any(c["group"] for c in commands)
    data = []
    groups_data.add_layered(data, tmp_path)
    assert [(d["n"], d["part"], len(d["commands"])) for d in data] == [("demo", "layered", 2)]
    assert groups.as_command(data[0]["commands"][0]).command == "wget x"


def test_the_committed_v10_reports_cover_the_layered_sessions():
    for label in ("task", "step"):
        report = json.loads((RESULTS / f"model0_groups_{label}_v10_20261203.json").read_text(encoding="utf-8"))
        assert report["model"] == groups.VERSION == "model0-groups-v10"
        s = report["layered"]["groups"]
        assert report["layered"]["recordings"] == 5 and s["commands"] == report["layered"]["commands"]
        assert s["accuracy"] > s["majority_answer_accuracy"]
    theirs = json.loads((RESULTS / "model0_groups_task_v10_20261203.json").read_text(encoding="utf-8"))["layered"]["groups_against_the_mentors_goals"]
    assert theirs["right"] <= min(theirs["said_yes"], theirs["group_starts"])


def test_the_exit_that_ends_a_recording_continues_its_group():
    """GROUP_LABEL_RULES.md, moving between hosts, rule 5 (v7): the task and step models never start a group at the exit
    that ends a recording. Only a caller that knows the recording ended says so (``ended``); an exit that leaves another
    host, and the earlier teams' model, are scored as before."""
    a = [Command("cd proj", 0.0, 0.2, 0.1, 0, False), Command("vim notes.txt", 2.0, 20.0, 2.1, 0, False),
         Command("git commit -qam 'Notes'", 23.0, 23.5, 23.1, 1, False), Command("exit", 26.0, 26.1, 26.0, 0, False)]
    away = [Command("ssh web2", 0.0, 1.0, 0.1, 2, False, "devbox"), Command("systemctl status app", 2.0, 2.5, 2.1, 9, False, "web2"),
            Command("exit", 4.0, 4.2, 4.1, 1, False, "web2"), Command("cd proj", 6.0, 6.1, 6.0, 0, False, "devbox")]
    for label in ("task", "step"):
        model = groups.load(groups.weights_for(label))
        assert model.rules
        assert model.starts(a, ended=True)[-1] is False
        assert model.scores(a, ended=True)[:-1] == model.scores(a)[:-1] and model.scores(a, ended=True)[-1] <= groups.RULE_5
        assert model.scores(away, ended=True) == model.scores(away)  # the last command is not an exit
        assert model.scores(away[:3], ended=True)[:2] == model.scores(away[:3])[:2]
    earlier = groups.load()
    assert not earlier.rules and earlier.scores(a, ended=True) == earlier.scores(a)
    assert groups.load(groups.weights_for("step")).starts(a[-1:], ended=True) == [True]  # a lone exit still starts the recording


@pytest.mark.parametrize("lines, failed, k, opens", [
    (["ssh web1"], [False], 0, True),
    (["ssh -p 2222 -i key.pem web1"], [False], 0, True),          # the option values are not the host
    (["sudo ssh dev@web1"], [False], 0, True),
    (["mosh web1"], [False], 0, True),
    (["ssh web1 uptime"], [False], 0, False),                      # runs one command there: no shell opened
    (["scp app.tar.gz web1:"], [False], 0, False),
    (["ssh web1", "ssh web1"], [True, False], 1, False),           # a retry of a failed login (host rule 2)
    (["ssh web1", "ssh web1"], [False, False], 1, False),          # the same line again
    (["ls", "ssh web2"], [False, False], 1, True),
])
def test_a_command_that_opens_a_shell_on_another_host(lines, failed, k, opens):
    cs = [Command(line, float(n), float(n) + 0.5, None, 0, f) for n, (line, f) in enumerate(zip(lines, failed))]
    assert groups.opens_a_shell_elsewhere(cs, k) is opens


def test_a_login_starts_a_task_and_a_commit_or_a_shell_left_often_ends_one():
    """v8: host rule 1 as a rule for the task and step models, and two facts about the command before."""
    a = [Command("cd proj", 0.0, 0.2, 0.1, 0, False, "devbox"), Command("git commit -qam 'Notes'", 2.0, 2.5, 2.1, 1, False, "devbox"),
         Command("ssh web2", 4.0, 5.0, 4.1, 2, False, "devbox"), Command("tail -2 app.log", 6.0, 6.2, 6.1, 2, False, "web2"),
         Command("exit", 8.0, 8.2, 8.1, 1, False, "web2"), Command("ssh web2 uptime", 10.0, 10.5, 10.1, 1, False, "devbox")]
    f = [groups.facts(a, k) for k in range(len(a))]
    assert f[2]["previous_was_commit"] == 1.0 and f[3]["previous_was_commit"] == 0.0
    assert f[5]["previous_left_a_shell"] == 1.0 and f[4]["previous_left_a_shell"] == 0.0
    assert [x["opens_a_shell_elsewhere"] for x in f] == [0.0, 0.0, 1.0, 0.0, 0.0, 0.0]
    for label in ("task", "step"):
        z = groups.load(groups.weights_for(label)).scores(a)
        assert z[2] >= groups.RULE_1  # the login starts the task done on web2
    earlier = groups.load()
    assert not earlier.rules
    assert set(groups.all_names()) >= {"previous_was_commit", "previous_left_a_shell", "opens_a_shell_elsewhere"}


def test_the_second_stage_adds_to_one_weight_and_leaves_the_rest():
    """v9: a fact the labelled recordings have too few cases of gets an extra weight from scripted sessions, fitted
    with the first stage's score held fixed. Nothing else about the model moves."""
    first = groups.Model({"bias": -2.5, "previous_left_a_shell": -0.2, "class_nav": 0.3}, True)
    back = [Command("ssh web1", 0.0, 1.0, 0.1, 2, False), Command("ls", 2.0, 2.2, 2.1, 3, False), Command("exit", 4.0, 4.1, 4.0, 1, False),
            Command("cd proj", 6.0, 6.1, 6.0, 0, False), Command("ls", 8.0, 8.1, 8.0, 3, False)]
    recordings = [back] * 12
    labels = [[True, False, False, True, False]] * 11 + [[True, False, False, False, False]]  # back to something else, 11 times of 12
    extra = groups.second_stage(first, recordings, labels)
    assert set(extra) == set(groups.SECOND_STAGE) and 2.5 < extra["previous_left_a_shell"] < 8.0  # it settles: no overshoot
    model = groups.with_second_stage(first, recordings, labels)
    assert model.rules and {n: v for n, v in model.weights.items() if n != "previous_left_a_shell"} == {"bias": -2.5, "class_nav": 0.3}
    assert first.starts(back)[3] is False and model.starts(back)[3] is True
    assert [a == b for a, b in zip(first.scores(back), model.scores(back))] == [True, True, True, False, True]
    # the shipped task weights say where their second stage came from; the other two have none
    task = json.loads(groups.weights_for("task").read_text(encoding="utf-8"))
    assert task["second_stage"]["facts"] == list(groups.SECOND_STAGE) and task["second_stage"]["added"]["previous_left_a_shell"] > 0
    assert task["second_stage"]["parts"] == ["held_out", "held_out_2", "held_out_3", "held_out_4"]  # never the blind part after them
    for label in ("step", "group"):
        assert "second_stage" not in json.loads(groups.weights_for(label).read_text(encoding="utf-8"))


def test_an_exit_never_starts_a_task_and_work_after_a_cd_is_told_from_looking_around():
    """v10. Host rules 3 and 5 as a rule for the task model alone: leaving a host is a step group, the last exit
    continues, so no exit starts a task. And two facts after a cd: ls or pwd only looks around (step rule 1); cat, grep,
    echo or anything else that is not a cd is the first work there."""
    a = [Command("ssh web1", 0.0, 1.0, 0.1, 2, False, "devbox"), Command("tail -3 error.log", 200.0, 200.2, 200.1, 3, False, "web1"),
         Command("exit", 600.0, 600.1, 600.0, 1, False, "web1"), Command("cd proj", 602.0, 602.1, 602.0, 0, False, "devbox"),
         Command("ls", 603.0, 603.1, 603.0, 4, False, "devbox"), Command("cd logs", 604.0, 604.1, 604.0, 0, False, "devbox"),
         Command("grep -c error run-2.log", 605.0, 605.1, 605.0, 1, False, "devbox"), Command("exit", 900.0, 900.1, 900.0, 0, False, "devbox")]
    task, step, earlier = (groups.load(groups.weights_for(label)) for label in ("task", "step", "group"))
    assert (task.task, step.task, earlier.task) == (True, False, False)
    z = task.scores(a)
    assert z[2] <= groups.RULE_3 and z[7] <= groups.RULE_3  # neither exit starts a task, whatever the pause before it
    assert step.scores(a)[2] > groups.RULE_3  # the step model is free to start a group at the exit that leaves the host
    f = [groups.facts(a, k) for k in range(len(a))]
    assert [(x.get("looks_around_after_nav"), x.get("work_after_nav")) for x in f[4:7]] == [(1.0, 0.0), (0.0, 0.0), (0.0, 1.0)]
    assert {"looks_around_after_nav", "work_after_nav"} <= set(groups.all_names())
    assert step.starts(a)[6] is True and step.starts(a)[4] is False  # the grep starts the work in logs; the ls does not


def test_a_command_typed_over_several_lines_is_one_step():
    """A heredoc, a backslash, an open quote, a loop: the lines typed at the continuation prompt are more of the command
    (the importer's more_of), not steps of their own. Each step starts where the hooks say a command did."""
    from model0 import steps

    s = steps.load(ROOT / "data" / "samples" / "SYNTHETIC_steps_v1" / "tuned_on" / "multiline-bash5.2-plain.cast")
    found = groups.from_chunks(s.chunks)
    assert [i for i, _ in found] == [r["chunk"] for r in s.truth["lines"] if r.get("ran")]
    assert "cat > hello.txt <<EOF line one line two EOF" in [c.command for _, c in found]


# --- KAN-178: scores() keeps what it knows of the earlier commands ---------------------------------------------------

_LONG = ["cd /srv/app", "ls -la", "git status", "git add src/app.py", "git commit -m 'fix'", "./configure --prefix=/opt", "make",
         "sudo apt-get install -y libssl-dev", "./configure --prefix=/opt", "make install", "vim src/app.py", "python3 app.py",
         "pip install requests", "python3 app.py", "ssh web01", "exit", "wget https://example.org/pkg.tar.gz",
         "tar xzf pkg.tar.gz", "which gcc", "grep -r TODO src", "cp a.txt b/c.txt", "docker build -t app .", "cd ..",
         "ls", "cat /etc/nginx/nginx.conf", "sudo systemctl restart nginx", "curl -s http://localhost:8080/health",
         "git diff", "git commit -am 'done'", "exit"]


def _long(n: int) -> list[Command]:
    out = []
    for k in range(n):
        t = 3.0 * k + (60 if k % 7 == 0 else 0)
        out.append(Command(_LONG[k % len(_LONG)] + ("" if k < len(_LONG) else f" f{k % 13}"), t, t + 1.0, t + 0.1,
                           k % 5, k % 6 == 3, "web01" if 14 < k % len(_LONG) < 16 else "box"))
    return out


def test_facts_are_the_same_with_and_without_what_scores_keeps():
    a = _long(30)
    prefix = groups._Prefix(a)
    for k in range(len(a)):
        assert groups.facts(a, k, prefix) == groups.facts(a, k), k
        prefix.passed(a[k].command)


def test_the_helpers_that_are_remembered_still_hand_out_their_own_copies():
    groups.subjects("cp src/app.py /etc").add("changed")
    groups.words("git add x").append("changed")
    assert groups.subjects("cp src/app.py /etc") == {"src", "app.py", "etc"} and groups.words("git add x") == ["git", "add", "x"]


def test_a_thousand_commands_are_grouped_in_well_under_a_few_seconds():
    """Each command was compared with every one before it: 1,000 commands took 10 s to import, 5,000 took 89 s."""
    import time

    a = _long(1000)
    t = time.perf_counter()
    for label in ("task", "step"):
        groups.load(groups.weights_for(label)).starts(a, ended=True)
    assert time.perf_counter() - t < 10.0  # about 0.2 s on a laptop; loose, for slow CI machines
