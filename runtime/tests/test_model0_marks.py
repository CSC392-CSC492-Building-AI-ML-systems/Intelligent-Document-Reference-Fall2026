"""KAN-153: the flat boundary labels sorted into step, group and phase marks, and the per-step grouper baseline."""

import json
from pathlib import Path

from model0 import grouper, marks, whole

RESULTS = Path(__file__).resolve().parents[1] / "eval" / "results"
PROMPT = "[?2004huser@box:~$ "  # what bash prints for a prompt, as Parser 0's XML holds it


class Doc:
    """Builds a Parser 0 document a chunk at a time and hands back each chunk's timestamp."""

    def __init__(self, start=1.0):
        self.lines, self.t = ['<recording version="2" width="80" height="24">'], start

    def _add(self, kind, text, wait):
        stamp = f"{self.t:.3f}"
        self.lines.append(f'<{kind} timestamp="{stamp}">{text}</{kind}>')
        self.t += wait
        return stamp

    def out(self, text, wait=0.5):
        return self._add("system_output", text, wait)

    def key(self, text, wait=0.1):
        return self._add("user_input", text, wait)

    def command(self, text, output="done\n", pause=2.0):
        """A prompt, the letters typed and echoed, Enter and the output. Returns the timestamps of the prompt,
        of each key and of the output."""
        prompt = self.out(PROMPT, wait=pause)
        keys = []
        for letter in text:
            keys.append(self.key(letter, wait=0.002))
            self.out(letter, wait=0.1)
        self.key("\n", wait=0.05)
        return prompt, keys, self.out(output)

    def xml(self):
        return "\n".join(self.lines + ["</recording>"])


def converted(doc, labels):
    rec = whole.parse(doc.xml(), "\n".join(labels) + "\n")
    return rec, marks.convert(rec)


def test_a_label_on_the_prompt_and_a_label_on_the_first_key_mark_the_same_step():
    doc = Doc()
    p1, k1, _ = doc.command("ls")
    p2, k2, _ = doc.command("pwd")
    p3, k3, _ = doc.command("id")
    rec, m = converted(doc, [p1, k2[0]])
    assert [s.group for s in m.steps] == [True, True, False]
    assert [rec.chunks[s.chunk].timestamp for s in m.steps] == [k1[0], k2[0], k3[0]]  # every step sits on its first key
    assert [m.anchor(s, rec.prompts) for s in m.steps if s.group] == ["prompt", "first_key"]
    assert m.phases == [] and m.unplaced == []


def test_two_labels_on_one_command_make_one_group_start():
    doc = Doc()
    p1, k1, _ = doc.command("ls")
    rec, m = converted(doc, [p1, k1[0]])
    assert len(m.steps) == 1 and len(m.steps[0].labels) == 2
    assert m.anchor(m.steps[0], rec.prompts) == "several"


def test_a_label_between_the_prompt_and_the_first_key_belongs_to_that_step():
    doc = Doc()
    doc.out(PROMPT)
    notice = doc.out("[1]+  Done   sleep 5\n")  # a background job reports while the prompt waits
    doc.key("l")
    rec, m = converted(doc, [notice])
    assert m.steps[0].group and m.anchor(m.steps[0], rec.prompts) == "between"


def test_a_label_inside_a_command_is_a_phase_of_that_step():
    doc = Doc()
    doc.command("ls")
    _, keys, building = doc.command("make", output="Building dependency tree\n")
    stage = doc.out("Copying the config space\n")
    answer = doc.key("y")  # typed into the running program, not at a prompt
    doc.command("id")
    rec, m = converted(doc, [keys[1], stage, answer])
    assert [s.group for s in m.steps] == [False, False, False]
    assert [(rec.chunks[p.chunk].timestamp, p.step, p.typed, p.near) for p in m.phases] == [
        (keys[1], 1, True, True),  # the second letter: two chunks after the first key, so flagged as near
        (stage, 1, False, False),
        (answer, 1, True, False),
    ]


def test_a_label_that_fits_no_kind_is_listed_with_the_reason():
    doc = Doc()
    banner = doc.out("Welcome to box\n")
    doc.command("ls")
    last_prompt = doc.out(PROMPT)  # the recording ends at a prompt
    _, m = converted(doc, [banner, last_prompt])
    assert [why for _, why in m.unplaced] == ["before the first step", "on a prompt nothing was typed after"]
    assert not any(s.group for s in m.steps) and m.phases == []


def test_every_label_is_counted_once_in_the_summary():
    doc = Doc()
    banner = doc.out("Welcome\n")
    p1, k1, _ = doc.command("ls")
    _, k2, out2 = doc.command("make", output="stage one\n")
    p3, k3, _ = doc.command("id")
    rec, m = converted(doc, [banner, p1, k1[0], out2, k3[0]])
    s = marks.summary([(rec, m, rec.prompts)])
    assert s["labels"] == 5
    assert s["labels_that_became_group_starts"] + s["labels_that_became_phases"] + s["labels_unplaced"] == s["labels"]
    assert (s["steps"], s["group_starts"]) == (3, 2)
    assert s["group_start_label_was_on"] == {"first_key": 1, "prompt": 0, "between": 0, "several": 1}


def _write(tmp_path, name, doc, labels):
    (tmp_path / "xml").mkdir(exist_ok=True)
    (tmp_path / "time").mkdir(exist_ok=True)
    (tmp_path / "xml" / f"{name}_parsed.xml").write_text(doc.xml(), encoding="utf-8")
    (tmp_path / "time" / f"{name}.time.txt").write_text("\n".join(labels) + "\n", encoding="utf-8")


def test_marks_command_line_writes_marks_and_a_report_with_no_recording_text(tmp_path, capsys):
    doc = Doc()
    p1, _, _ = doc.command("secretcommand", output="hunter2\n")
    _, k2, _ = doc.command("pwd")
    _write(tmp_path, "a", doc, [p1, k2[0]])
    out = tmp_path / "report.json"
    assert marks.main([str(tmp_path / "xml"), str(tmp_path / "time"), "--marks-out", str(tmp_path / "m"), "--out", str(out)]) == 0
    written = json.loads((tmp_path / "m" / "a.marks.json").read_text(encoding="utf-8"))
    assert [s["group"] for s in written["steps"]] == [True, True]
    assert written["steps"][0]["label_was_on"] == "prompt" and written["steps"][0]["label_timestamps"] == [p1]
    everything = out.read_text(encoding="utf-8") + (tmp_path / "m" / "a.marks.json").read_text(encoding="utf-8") + capsys.readouterr().out
    assert "secretcommand" not in everything and "hunter2" not in everything and "user@box" not in everything
    assert '"a' not in out.read_text(encoding="utf-8")  # the report does not name the recording


def test_marks_command_line_says_so_when_nothing_is_paired(tmp_path, capsys):
    (tmp_path / "empty").mkdir()
    assert marks.main([str(tmp_path / "empty"), str(tmp_path / "empty")]) == 2
    assert "no <id>.xml" in capsys.readouterr().err


def test_the_committed_marks_report_adds_up():
    report = json.loads((RESULTS / "model0_marks_20261126.json").read_text(encoding="utf-8"))
    assert report["labels_that_became_group_starts"] + report["labels_that_became_phases"] + report["labels_unplaced"] == report["labels"]
    assert sum(report["group_start_label_was_on"].values()) == report["group_starts"]
    assert sum(r["steps"] for r in report["per_recording"]) == report["steps"]
    assert sum(r["labels"] for r in report["per_recording"]) == report["labels"]
    whole_report = json.loads((RESULTS / "model0_light_whole_20261125.json").read_text(encoding="utf-8"))
    assert report["inputs_sha256"] == whole_report["inputs_sha256"]  # the same recordings the whole-recording score used
    assert report["steps"] == whole_report["segmenters"]["rule.first_key"]["marks"]
    assert set(report["per_recording"][0]) == {"chunks", "labels", "steps", "group_starts", "phases", "unplaced"}


# -- the grouper baseline ---------------------------------------------------------------------------


def test_step_texts_reads_the_command_the_pause_and_the_output():
    doc = Doc()
    doc.command("ls", output="a\nb\n\nc\n", pause=7.0)
    doc.command("sudo apt2 install", output="", pause=1.0)
    rec, m = converted(doc, [])
    first, second = grouper.step_texts(rec, m)
    assert (first.command, first.first_word, first.output_lines) == ("ls", "ls", 3)
    assert abs(first.pause - 7.0) < 1e-6
    assert (second.command, second.first_word, second.output_lines) == ("sudo apt2 install", "sudo apt0", 0)


def test_vocabulary_keeps_the_common_first_words_in_a_fixed_order():
    words = ["ls"] * 5 + ["cd"] * 5 + ["make"] * 3 + ["rare"] * 2
    assert grouper.vocabulary(words) == {"cd": len(grouper.FACTS), "ls": len(grouper.FACTS) + 1, "make": len(grouper.FACTS) + 2}


def test_fit_learns_a_pattern_that_one_column_decides():
    rows = [[(0, 1.0), (1, float(i % 2))] for i in range(40)]
    w = grouper.fit(rows, [bool(i % 2) for i in range(40)], width=2)
    # ridge keeps the weights small, so the answers are firm, not certain
    assert grouper.probability(w, [(0, 1.0), (1, 1.0)]) > 0.8 and grouper.probability(w, [(0, 1.0)]) < 0.2


def test_every_recording_is_held_out_exactly_once():
    fold = grouper.folds_of([30, 5, 20, 20, 1, 9, 14])
    assert len(fold) == 7 and set(fold) == set(range(grouper.FOLDS))
    assert grouper.folds_of([30, 5, 20, 20, 1, 9, 14]) == fold  # the split is fixed, not random


def _many(n, commands, group_words):
    """``n`` recordings of the same commands, where a step starts a group when its first word is in ``group_words``."""
    out = []
    for r in range(n):
        doc, labels = Doc(start=1.0 + r), []
        for command in commands:
            prompt, _, _ = doc.command(command)
            if command.split()[0] in group_words:
                labels.append(prompt)
        out.append((doc, labels))
    return out


def test_the_held_out_model_learns_which_first_words_start_a_group():
    made = _many(10, ["cd src", "ls", "make all", "ls", "cd docs", "make html", "ls"], {"cd"})
    converted_all = []
    for doc, labels in made:
        rec, m = converted(doc, labels)
        converted_all.append((rec, m, rec.prompts))
    report = grouper.evaluate(converted_all)
    assert report["held_out"]["steps"] == 70 and report["held_out"]["group_starts"] == 20
    assert report["held_out"]["accuracy"] == 1.0
    assert report["every_step"]["precision"] == round(20 / 70, 4) and report["every_step"]["recall"] == 1.0
    assert sum(report["fold_sizes_in_steps"]) == 70
    assert sum(b["steps"] for b in report["by_share_labelled"].values()) == 70


def test_grouper_command_line_writes_a_report_with_no_recording_text(tmp_path, capsys):
    for r, (doc, labels) in enumerate(_many(6, ["secretcommand one", "ls", "ls"], {"secretcommand"})):
        _write(tmp_path, f"rec{r}", doc, labels)
    out = tmp_path / "g.json"
    assert grouper.main([str(tmp_path / "xml"), str(tmp_path / "time"), "--out", str(out)]) == 0
    everything = out.read_text(encoding="utf-8") + capsys.readouterr().out
    assert "secretcommand" not in everything and "rec0" not in everything and "user@box" not in everything
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["weights_saved"] is False and report["held_out_by"] == "recording"


def test_the_committed_grouper_report_adds_up():
    report = json.loads((RESULTS / "model0_grouper_baseline_20261126.json").read_text(encoding="utf-8"))
    marks_report = json.loads((RESULTS / "model0_marks_20261126.json").read_text(encoding="utf-8"))
    assert report["inputs_sha256"] == marks_report["inputs_sha256"]
    for name in ("every_step", "held_out", "told_the_share"):
        assert (report[name]["steps"], report[name]["group_starts"]) == (marks_report["steps"], marks_report["group_starts"])
    assert sum(b["steps"] for b in report["by_share_labelled"].values()) == marks_report["steps"]
    assert sum(b["recordings"] for b in report["by_share_labelled"].values()) + report["recordings_with_no_step"] == report["recordings"]
    assert report["weights_saved"] is False
