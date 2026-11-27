"""Scripts from imported recordings, the mentors' "test the documents for real" (KAN-158, Nov 26).

An imported recording has no exit statuses, so the rule tagger reads each result from the output. These
tests build small sessions the way the importer stores them (``exit_code: None``) and check what reaches
the script: a build whose output names lib/error.o is kept, a mistyped option is dropped, programs that
wait for a person are commented out, a repeat is written once, and the Dockerfile's base matches the system.
"""

from __future__ import annotations

import json

import pytest

from artifacts.generate import to_dockerfile, to_script
from artifacts.generate.core import _interactive, base_image
from understanding.modelio import Guarded
from understanding.modelio.rules import RuleAnnotator
from understanding.procedures import canonical_procedure, make_run
from understanding.streaming import annotate_session

HEADER = {"type": "session", "id": "imp-test", "redaction": {"version": "scrub-test", "replaced": {}}}


def _session(*steps: tuple[str, str]) -> tuple[dict, list[dict]]:
    """Imported commands (no exit status), tagged by the rule tagger like the dashboard does."""
    events = [{"type": "command", "id": f"c{i}", "t": float(i), "t_end": i + 0.5, "duration": 0.5, "command": cmd,
               "cwd": "~/hello-2.12", "exit_code": None, "output": out} for i, (cmd, out) in enumerate(steps, 1)]
    anns, _ = annotate_session(Guarded(RuleAnnotator()), HEADER, events, model_name="rules")
    return HEADER, events + anns


def _procedure(*steps: tuple[str, str]) -> list[dict]:
    return canonical_procedure([make_run(*_session(*steps))])


def test_a_build_whose_output_names_error_files_is_kept_and_a_typo_is_dropped():
    proc = _procedure(
        ("./configure", "checking for gcc... gcc\nconfig.status: creating Makefile"),
        ("make -j", "  CC       lib/error.o\n  CC       lib/exitfail.o\n  CCLD     hello"),
        ("./hello --helpt", "./hello: unrecognized option '--helpt'\nTry './hello --help' for more information."),
        ("./hello", "Hello, world!"),
    )
    assert [p["command"] for p in proc] == ["./configure", "make -j", "./hello"]


def test_a_repeat_with_nothing_in_between_is_written_once():
    proc = _procedure(("make", "make: Nothing to be done for 'all'."), ("ls", "Makefile"), ("make", "make: Nothing"),
                      ("make install", "install -c hello"), ("make", "make: Nothing"))
    assert [p["command"] for p in proc] == ["make", "make install", "make"]
    assert proc[0]["evidence"] == ["imp-test#c1", "imp-test#c3"]  # both runs still cited


def test_steps_without_an_exit_status_say_how_their_result_was_known():
    proc = _procedure(("make", "  CCLD     hello"), ("touch done", ""))
    assert [p.get("result_from") for p in proc] == ["output", "nothing"]
    script = to_script(proc)
    assert "# 2 of 2 steps were recorded without an exit status" in script and "(1 had no output to read)" in script
    assert "(result read from its output)" in script and "(result unknown: no exit status or output)" in script
    assert "without an exit status" in to_dockerfile(proc)


def test_a_live_step_with_an_exit_status_has_no_note():
    events = [{"type": "command", "id": "c1", "t": 1.0, "command": "make", "cwd": "~", "exit_code": 0, "output": ""}]
    proc = canonical_procedure([make_run(HEADER, events)])
    assert "result_from" not in proc[0] and "without an exit status" not in to_script(proc)


@pytest.mark.parametrize("cmd", ["passwd", "sudo passwd demo", "bc", "bc -l", "guile", "python3", "python3 -q",
                                 "setup-apkrepos", "sudo setup-alpine", "su -", "git commit", "git commit -a",
                                 "git rebase -i HEAD~2", "crontab -e", "sqlite3 app.db", "node"])
def test_programs_that_wait_for_a_person_are_not_run(cmd):
    assert _interactive(cmd)
    assert "interactive, not automated: " + cmd.removeprefix("sudo ") in to_dockerfile([{"n": 1, "command": cmd, "cwd": None,
                                                                                         "evidence": ["s#c1"]}])
    assert "sh_run '" + cmd not in to_script([{"n": 1, "command": cmd, "cwd": None, "evidence": ["s#c1"]}])


@pytest.mark.parametrize("cmd", ["python3 app.py", "python3 -m venv .venv", "python3 -c 'print(1)'", "bc < calc.bc",
                                 "echo 2+2 | bc", "node --version", "git commit -m 'Fix'", "git commit -am 'Fix'",
                                 "sudo apt install bc", "setup.py install", "make passwd"])
def test_programs_that_run_on_their_own_still_run(cmd):
    assert not _interactive(cmd)


@pytest.mark.parametrize("commands, image", [
    (["apk add build-base", "make"], "alpine:3.20"),
    (["sudo apt-get install -y gcc", "make"], "ubuntu:24.04"),
    (["sudo dnf install -y gcc"], "fedora:40"),
    (["sudo pacman -S gcc"], "archlinux:latest"),
    (["sudo zypper install gcc"], "opensuse/leap:15.6"),
    (["make", "./hello"], "ubuntu:24.04"),
])
def test_the_base_image_follows_the_package_manager(commands, image):
    proc = [{"n": i, "command": c, "cwd": None, "evidence": [f"s#c{i}"]} for i, c in enumerate(commands, 1)]
    assert base_image(proc) == image
    df = to_dockerfile(proc)
    assert f"FROM {image}" in df
    # Alpine has no bash: it is installed before the steps switch to it
    assert ("RUN apk add --no-cache bash" in df) == (image.startswith("alpine"))
    assert df.index("FROM") < df.index("SHELL")
    assert to_dockerfile(proc, base="python:3.12-slim").count("FROM python:3.12-slim") == 1  # a base given wins


def test_patch_is_installed_with_the_systems_own_tool():
    edit = {"n": 2, "path": "a.txt", "diff": "--- a/a.txt\n+++ b/a.txt\n@@ -1 +1 @@\n-a\n+b\n", "cwd": "/w",
            "evidence": ["s#f1"]}
    assert "RUN apk add --no-cache patch" in to_dockerfile([{"n": 1, "command": "apk add gcc", "cwd": "/w",
                                                              "evidence": ["s#c1"]}, edit])
    assert "apt-get install -y --no-install-recommends patch" in to_dockerfile([edit])


def test_rule_tags_read_from_the_output():
    tag = lambda cmd, out, code=None: json.loads(RuleAnnotator().complete(  # noqa: E731
        "annotate", [], json.dumps({"type": "command", "id": "c1", "command": cmd, "exit_code": code, "output": out})))
    # no output and no exit status: still "success", because contracts.group6 drops an unknown step with no exit
    # code and search would lose it; the procedure marks the step instead (result_from "nothing")
    assert tag("mkdir build", "")["result"] == "success"
    assert tag("make", "  CC  lib/error.o")["result"] == "success"
    assert tag("pytest", "5 passed, 0 failed")["result"] == "success"
    hello = tag("./hello --helpt", "./hello: unrecognized option '--helpt'")
    assert hello["result"] == "failure" and hello["mistake"] == "wrong_usage"


def test_a_repeat_with_a_step_in_between_stays():
    """Installing again after adding a repository upgrades the package; after removing it, installs it again."""
    proc = _procedure(("apt install -y nodejs", "Setting up nodejs"), ("bash nodesource_setup.sh", "repo added"),
                      ("apt install -y nodejs", "Setting up nodejs (20.1)"), ("make", "  CCLD  hello"),
                      ("make", "make: Nothing to be done"))
    assert [p["command"] for p in proc] == ["apt install -y nodejs", "bash nodesource_setup.sh",
                                            "apt install -y nodejs", "make"]


def test_a_repeated_command_that_writes_a_file_is_not_merged():
    proc = _procedure(("echo 'export A=1' >> ~/.bashrc", ""), ("echo 'export A=1' >> ~/.bashrc", ""))
    assert len(proc) == 2


@pytest.mark.parametrize("cmd, out", [
    ("./configure --enable-x", "checking for gcc... gcc\nconfigure: WARNING: unrecognized options: --enable-x\n"
                               "config.status: creating Makefile"),
    ("cat README.md", "# hello\nUsage: hello [OPTION]...\n"),
    ("java -help", "Usage: java [options] <mainclass> [args...]"),
    ("gcc --help=common", "Usage: gcc [options] file...\nThe following options are language-independent:"),
])
def test_warnings_help_and_shown_files_are_not_failures(cmd, out):
    tag = json.loads(RuleAnnotator().complete(
        "annotate", [], json.dumps({"type": "command", "id": "c1", "command": cmd, "exit_code": None, "output": out})))
    assert tag["result"] == "success"


@pytest.mark.parametrize("base", ["python:3.12-alpine", "node:20-alpine", "registry:5000/alpine:3.20"])
def test_an_alpine_image_named_by_hand_gets_bash_and_apk(base):
    edit = {"n": 2, "path": "a.txt", "diff": "--- a/a.txt\n+++ b/a.txt\n@@ -1 +1 @@\n-a\n+b\n", "cwd": "/w",
            "evidence": ["s#f1"]}
    df = to_dockerfile([{"n": 1, "command": "make", "cwd": "/w", "evidence": ["s#c1"]}, edit], base=base)
    assert "RUN apk add --no-cache bash" in df and "RUN apk add --no-cache patch" in df and "apt-get" not in df


@pytest.mark.parametrize("cmd, waits", [
    ("mc alias set local http://localhost:9000", False),  # the MinIO client, not Midnight Commander
    ("sftp user@host", True), ("git -C repo commit", True), ("git commit --fixup=abc123", False),
    ("git commit --reuse-message=HEAD", False),
])
def test_more_programs_that_wait_or_not(cmd, waits):
    assert _interactive(cmd) is waits


def test_a_program_answering_with_its_usage_line_was_called_wrongly():
    tag = lambda cmd, out: json.loads(RuleAnnotator().complete(  # noqa: E731
        "annotate", [], json.dumps({"type": "command", "id": "c1", "command": cmd, "exit_code": None, "output": out})))
    assert tag("gzip", "usage: gzip [-123456789acdfhklLNnqrtVv] [-S .suffix] [<file> [<file> ...]]")["result"] == "failure"
    assert tag("tar -xz", "tar: Refusing to read archive contents from terminal\nTry 'tar --help' or 'tar --usage' for "
                          "more information.")["result"] == "failure"
    assert tag("./hello --help", "Usage: ./hello [OPTION]...\nPrint a friendly greeting.")["result"] == "success"
