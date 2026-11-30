"""Automation scripts and Dockerfiles from canonical procedures (KAN-47, KAN-75)."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from capture.fileedit.snapshot import unified_diff
from contracts.fixtures import load_sessions
from artifacts.generate import to_dockerfile, to_script, variables
from understanding.procedures import canonical_procedure, make_run

S = load_sessions()
BASH = shutil.which("bash")


def proc_for(*sids):
    return canonical_procedure([make_run(*S[s]) for s in sids])


def _bash(script: str, cwd: Path, env: dict | None = None) -> subprocess.CompletedProcess:
    f = cwd / "gen.sh"
    f.write_bytes(script.encode("utf-8"))  # LF endings even on Windows
    return subprocess.run([BASH, f.as_posix()], capture_output=True, text=True, cwd=cwd,
                          env={**os.environ, **(env or {})}, timeout=60)


@pytest.mark.skipif(not BASH, reason="bash not installed")
@pytest.mark.parametrize("sid", sorted(S))
def test_scripts_from_every_fixture_are_valid_bash(sid, tmp_path):
    f = tmp_path / "s.sh"
    f.write_bytes(to_script(proc_for(sid)).encode())
    r = subprocess.run([BASH, "-n", f.as_posix()], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_nginx_script_contents():
    sh = to_script(proc_for("mock-nginx-port", "mock-nginx-port-rerun"))
    assert "set -euo pipefail" in sh
    assert "+\tlisten 8080 default_server;" in sh and "default_server\n" not in sh.split("listen 8080")[1][:20]
    assert sh.index("apply_patch / 1") < sh.index("sh_run 'sudo nginx -t'") < sh.index("systemctl reload")
    assert "[mock-nginx-port-rerun#c7 mock-nginx-port#c12]" in sh  # evidence on every step


def test_variables_from_placeholders():
    p = proc_for("mock-git-conflict")
    assert sorted(variables(p)) == ["HOST_1", "USER_1"]
    sh = to_script(p)
    assert ': "${HOST_1:?set HOST_1' in sh and "https://${HOST_1}/v2" in sh  # inside the recorded quotes


def _sandbox_procedure(tmp: Path) -> list[dict]:
    before = "name = demo\nprice = $5 `not a command`\n"
    after = "name = demo\nprice = $6 `not a command`\nhost = <HOST_1>\n"
    return [
        {"n": 1, "action": "edit", "path": "app.cfg", "cwd": tmp.as_posix(), "diff": unified_diff("app.cfg", before, after),
         "evidence": ["s#f1"], "support": 1.0},
        {"n": 2, "action": "export", "command": "export GREETING=hello", "cwd": tmp.as_posix(), "evidence": ["s#c2"], "support": 1.0},
        {"n": 3, "action": "mkdir", "command": "mkdir -p sub && cd sub", "cwd": tmp.as_posix(), "evidence": ["s#c3"], "support": 1.0},
        {"n": 4, "action": "write", "command": 'echo "$GREETING from $(basename "$PWD")" > out.txt', "cwd": tmp.as_posix(),
         "evidence": ["s#c4"], "support": 1.0},
        {"n": 5, "action": "edit cfg", "command": "vim app.cfg", "cwd": tmp.as_posix(), "evidence": ["s#c5"], "support": 1.0},
    ], before


@pytest.mark.skipif(not BASH or not shutil.which("patch"), reason="bash/patch not installed")
def test_generated_script_really_runs_in_a_sandbox(tmp_path):
    proc, before = _sandbox_procedure(tmp_path)
    (tmp_path / "app.cfg").write_text(before, newline="\n")
    r = _bash(to_script(proc), tmp_path, {"HOST_1": "db.example.org"})
    assert r.returncode == 0, r.stderr
    cfg = (tmp_path / "app.cfg").read_text()
    assert "price = $6 `not a command`" in cfg and "host = db.example.org" in cfg  # literal $ and backticks kept
    # export and cd persisted between steps (steps share one shell)
    assert (tmp_path / "sub" / "out.txt").read_text().strip() == "hello from sub"
    assert "interactive, not automated: vim app.cfg" in to_script(proc)


@pytest.mark.skipif(not BASH, reason="bash not installed")
def test_dry_run_changes_nothing_and_missing_vars_fail(tmp_path):
    proc, before = _sandbox_procedure(tmp_path)
    (tmp_path / "app.cfg").write_text(before, newline="\n")
    r = _bash(to_script(proc), tmp_path, {"HOST_1": "x", "DRY_RUN": "1"})
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "app.cfg").read_text() == before and not (tmp_path / "sub").exists()
    assert "+ export GREETING=hello" in r.stderr
    env = {k: v for k, v in os.environ.items() if k != "HOST_1"}
    f = tmp_path / "gen.sh"
    f.write_bytes(to_script(proc).encode())
    r = subprocess.run([BASH, f.as_posix()], capture_output=True, text=True, cwd=tmp_path, env=env)
    assert r.returncode != 0 and "set HOST_1" in r.stderr


@pytest.mark.skipif(not BASH or not shutil.which("patch"), reason="bash/patch not installed")
def test_patch_refuses_a_file_that_drifted(tmp_path):
    proc, _ = _sandbox_procedure(tmp_path)
    (tmp_path / "app.cfg").write_text("something else entirely\n", newline="\n")
    r = _bash(to_script(proc[:1]), tmp_path, {"HOST_1": "x"})
    assert r.returncode != 0  # fails loudly instead of guessing


def test_dockerfile_rules():
    venv = to_dockerfile(proc_for("mock-python-venv"))
    assert "ENV VIRTUAL_ENV=/home/${USER_1}/projects/report-tool/.venv" in venv
    assert "RUN source" not in venv and "COPY . ." in venv and "ARG USER_1" in venv
    nginx = to_dockerfile(proc_for("mock-nginx-port", "mock-nginx-port-rerun"))
    assert "sudo" not in nginx.replace("# ", "")
    assert "# not available in containers: systemctl reload nginx" in nginx
    assert "RUN nginx -t" in nginx and "RUN <<CSC398_PATCH_EOF cat > /tmp/csc398-step-" in nginx
    assert "RUN d=/; out=$(patch --dry-run --forward --fuzz=0 -p1" in nginx
    docker = to_dockerfile(proc_for("mock-docker-build"))
    assert "RUN docker" not in docker  # no docker-in-docker


def test_cli_refuses_unscrubbed(tmp_path):
    import sys

    f = tmp_path / "raw.events.jsonl"
    f.write_text('{"type":"session","id":"x","redaction":{}}\n')
    r = subprocess.run([sys.executable, "-m", "artifacts.generate", "script", str(f)], capture_output=True, text=True,
                       cwd=next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir()))
    assert r.returncode == 1 and "not scrubbed" in r.stderr


# -- audit regressions (F04, F05, F06, F17) and the sudo -u report -------------------

_STEP = {"cwd": None, "evidence": ["s#c1"], "support": 1.0}


@pytest.mark.skipif(not BASH, reason="bash not installed")
@pytest.mark.parametrize("where", ["why", "title", "evidence", "interactive"])
def test_recorded_text_never_runs_under_dry_run(tmp_path, where):
    """F04: a newline in a summary, title, evidence id or skipped command must stay a comment."""
    evil = "Create file\nprintf proof > marker\n#"
    st = {**_STEP, "n": 1, "command": "true", "cwd": tmp_path.as_posix()}
    title = "Recorded procedure"
    if where == "why":
        st["why"] = evil
    elif where == "title":
        title = evil
    elif where == "evidence":
        st["evidence"] = [evil]
    else:
        st["command"] = "vim x\nprintf proof > marker"
    for env in ({"DRY_RUN": "1"}, {}):
        r = _bash(to_script([st], title=title), tmp_path, env)
        assert r.returncode == 0, r.stderr
        assert not (tmp_path / "marker").exists(), where


@pytest.mark.skipif(not BASH, reason="bash not installed")
@pytest.mark.parametrize("value", ["$(printf proof > marker)", "`printf proof > marker`", "x; printf proof > marker",
                                   "a b\nprintf proof > marker", "it's \"quoted\""])
@pytest.mark.parametrize("recorded", ['printf "%s" "<PASSWORD_1>" > value.txt', "printf %s <PASSWORD_1> > value.txt",
                                      "printf '%s' '<PASSWORD_1>' > value.txt"])
def test_supplied_values_are_data_not_code(tmp_path, value, recorded):
    """F05: a value supplied for a scrubbed placeholder is never parsed as shell."""
    st = {**_STEP, "n": 1, "command": recorded, "cwd": tmp_path.as_posix()}
    r = _bash(to_script([st]), tmp_path, {"PASSWORD_1": value})
    assert r.returncode == 0, r.stderr
    assert not (tmp_path / "marker").exists()
    assert (tmp_path / "value.txt").read_text() == value


@pytest.mark.skipif(not BASH, reason="bash not installed")
@pytest.mark.parametrize("dry", ["1", "0"])
def test_supplied_secrets_are_not_logged(tmp_path, dry):
    """F06: the step log shows ${PASSWORD_1}, never the value."""
    st = {**_STEP, "n": 1, "command": 'printf "%s" "<PASSWORD_1>" > value.txt', "cwd": tmp_path.as_posix()}
    r = _bash(to_script([st]), tmp_path, {"PASSWORD_1": "fakeSensitiveMarker948", "DRY_RUN": dry})
    assert r.returncode == 0, r.stderr
    assert "fakeSensitiveMarker948" not in r.stderr + r.stdout and "${PASSWORD_1}" in r.stderr


@pytest.mark.skipif(not BASH or not shutil.which("patch"), reason="bash/patch not installed")
def test_patch_refuses_near_miss_context(tmp_path):
    """F17: a file that differs from the recording only in a context line is not patched."""
    before, after = "first\nsecond\nport=80\nlast\n", "first\nsecond\nport=8080\nlast\n"
    st = {**_STEP, "n": 1, "path": "app.cfg", "cwd": tmp_path.as_posix(), "diff": unified_diff("app.cfg", before, after)}
    drifted = "CHANGED-CONTEXT\nsecond\nport=80\nlast\n"
    (tmp_path / "app.cfg").write_text(drifted, newline="\n")
    r = _bash(to_script([st]), tmp_path)
    assert r.returncode != 0 and (tmp_path / "app.cfg").read_text() == drifted
    shifted = "new header\n" + before  # same context, different line: also refused
    (tmp_path / "app.cfg").write_text(shifted, newline="\n")
    r = _bash(to_script([st]), tmp_path)
    assert r.returncode != 0 and (tmp_path / "app.cfg").read_text() == shifted
    (tmp_path / "app.cfg").write_text(before, newline="\n")
    r = _bash(to_script([st]), tmp_path)
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "app.cfg").read_text() == after


def _fake_bsd_patch(bindir: Path) -> dict:
    """A `patch` that behaves like macOS's BSD patch: applies with an offset and never says so."""
    real = shutil.which("patch")
    bindir.mkdir()
    (bindir / "patch").write_text(
        "#!/bin/sh\n"
        "if [ \"$1\" = --version ]; then echo 'patch 2.0-12u11-Apple'; exit 0; fi\n"
        f"'{real}' \"$@\" | grep -viE 'offset|fuzz'\n", newline="\n")
    (bindir / "patch").chmod(0o755)
    return {"PATH": f"{bindir}:/usr/bin:/bin"}


@pytest.mark.skipif(not BASH or not shutil.which("patch"), reason="bash or patch not installed")
def test_patch_refuses_without_gnu_patch(tmp_path):
    """BSD patch never reports an offset, so the script refuses rather than trust it (KNOWN_MACOS_TEST_FAILURES §1)."""
    before, after = "first\nport=80\nlast\n", "first\nport=8080\nlast\n"
    work = tmp_path / "w"
    work.mkdir()
    st = {**_STEP, "n": 1, "path": "app.cfg", "cwd": work.as_posix(), "diff": unified_diff("app.cfg", before, after)}
    env = _fake_bsd_patch(tmp_path / "bin")
    for text in ("new header\n" + before, before):  # shifted, and even an exact match: no GNU patch, no edit
        (work / "app.cfg").write_text(text, newline="\n")
        r = _bash(to_script([st]), work, env)
        assert r.returncode != 0 and (work / "app.cfg").read_text() == text
        assert "needs GNU patch" in r.stderr


def test_dockerfile_keeps_sudo_user_and_comments_stay_comments():
    steps = [{**_STEP, "n": 1, "command": 'sudo -u postgres createdb app', "cwd": "/srv"},
             {**_STEP, "n": 2, "command": "sudo -E apt-get install -y curl", "cwd": "/srv"},
             {**_STEP, "n": 3, "command": "sudo -i bash", "cwd": "/srv"},
             {**_STEP, "n": 4, "command": "echo ok", "cwd": "/srv", "why": "line one\nRUN rm -rf /"}]
    df = to_dockerfile(steps)
    assert "RUN -u" not in df and "USER postgres\nRUN createdb app\nUSER root" in df
    assert "RUN apt-get install -y curl" in df
    assert "# sudo with options" in df
    assert "\nRUN rm -rf /" not in df and "# RUN rm -rf /" in df


# -- second review (N1, F17 for Dockerfiles) ---------------------------------------


def _dockerfile_as_bash(df: str) -> str:
    """The RUN instructions of a generated Dockerfile as one bash script (what the build's shell runs)."""
    out, in_doc = ["set -euo pipefail"], False
    for line in df.splitlines():
        if in_doc:
            out.append(line)
            in_doc = line != "CSC398_PATCH_EOF"
        elif line.startswith("RUN "):
            out.append(line[4:])
            in_doc = line.startswith("RUN <<CSC398_PATCH_EOF")
    return "\n".join(out) + "\n"


@pytest.mark.skipif(not BASH or not shutil.which("patch"), reason="bash/patch not installed")
def test_dockerfile_patch_directory_is_data_not_code(tmp_path):
    """N1: a recorded directory name can't add commands to the RUN line."""
    work = tmp_path / "work; touch marker; #"  # (no > in names on Windows)
    work.mkdir()
    before, after = "port=80\n", "port=8080\n"
    (work / "app.cfg").write_text(before, newline="\n")
    st = {**_STEP, "n": 1, "path": "app.cfg", "cwd": work.as_posix(), "diff": unified_diff("app.cfg", before, after)}
    df = to_dockerfile([st])
    assert "-d work;" not in df
    r = _bash(_dockerfile_as_bash(df), tmp_path)
    assert r.returncode == 0, r.stderr
    assert not (tmp_path / "marker").exists() and (work / "app.cfg").read_text() == after


@pytest.mark.skipif(not BASH or not shutil.which("patch"), reason="bash/patch not installed")
def test_dockerfile_patch_refuses_offset(tmp_path):
    """F17: the Dockerfile refuses a patch that would land on another line, like the script does."""
    before, after = "first\nport=80\nlast\n", "first\nport=8080\nlast\n"
    st = {**_STEP, "n": 1, "path": "app.cfg", "cwd": tmp_path.as_posix(), "diff": unified_diff("app.cfg", before, after)}
    shifted = "new header\n" + before
    (tmp_path / "app.cfg").write_text(shifted, newline="\n")
    r = _bash(_dockerfile_as_bash(to_dockerfile([st])), tmp_path)
    assert r.returncode != 0 and (tmp_path / "app.cfg").read_text() == shifted
    (tmp_path / "app.cfg").write_text(before, newline="\n")
    r = _bash(_dockerfile_as_bash(to_dockerfile([st])), tmp_path)
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "app.cfg").read_text() == after


# -- round 3 (F05: arithmetic contexts) ----------------------------------------------

_ARITH_CMDS = ['a=(0); declare -i x="<PASSWORD_1>"; touch done', 'echo "$((<PASSWORD_1>))" > done',
               'arr=(0); echo "${arr[<PASSWORD_1>]}" > done', 'let "y=<PASSWORD_1>"; touch done',
               '[[ "<PASSWORD_1>" -eq 0 ]]; touch done', 'v=abc; echo "${v:<PASSWORD_1>}" > done',
               'local -i n="<PASSWORD_1>"; touch done']


@pytest.mark.skipif(not BASH, reason="bash not installed")
@pytest.mark.parametrize("recorded", _ARITH_CMDS)
def test_supplied_values_never_reach_arithmetic(tmp_path, recorded):
    """F05 (round 3): bash evaluates arithmetic again whatever the quoting, so such steps are not run."""
    st = {**_STEP, "n": 1, "command": recorded, "cwd": tmp_path.as_posix()}
    sh = to_script([st])
    assert not any(ln.startswith("sh_run") and "PASSWORD_1" in ln for ln in sh.splitlines())
    assert "bash evaluates arithmetic" in sh
    r = _bash(sh, tmp_path, {"PASSWORD_1": "a[$(touch marker)]"})
    assert r.returncode == 2 and "could run part of it as code" in r.stderr, r.stderr  # refused before any step
    assert not (tmp_path / "marker").exists() and not (tmp_path / "done").exists()
    r = _bash(sh, tmp_path, {"PASSWORD_1": "fake-plain-value"})
    assert r.returncode == 0, r.stderr  # the risky step is still left to a human
    assert not (tmp_path / "done").exists()
    assert "bash evaluates arithmetic" in to_dockerfile([st]) and "RUN " + recorded[:6] not in to_dockerfile([st])


_STATEFUL = [
    # round 4, repro A: the integer attribute comes from an earlier step
    ["a=(0); declare -gi x=0", 'x="<PASSWORD_1>"'],
    # round 4, repro B: the flag is held in a variable
    ['a=(0); flags=-i; declare $flags x="<PASSWORD_1>"'],
]


@pytest.mark.skipif(not BASH, reason="bash not installed")
@pytest.mark.parametrize("cmds", _STATEFUL)
@pytest.mark.parametrize("value", ["a[$(printf proof > marker)]", "a[`printf proof > marker`]"])
def test_values_that_could_run_as_code_are_refused_whatever_the_steps(tmp_path, cmds, value):
    """F05 (round 4): no per-line check sees integer state or dynamic flags, so the value itself is checked."""
    sh = to_script([{**_STEP, "n": i + 1, "command": c, "cwd": tmp_path.as_posix()} for i, c in enumerate(cmds)])
    r = _bash(sh, tmp_path, {"PASSWORD_1": value})
    assert r.returncode == 2 and "PASSWORD_1" in r.stderr, r.stderr
    assert not (tmp_path / "marker").exists()


@pytest.mark.skipif(not BASH, reason="bash not installed")
@pytest.mark.parametrize("value", ["fake$ecret!", "fake[pass]word", "fake`tick", "p@ss w0rd;|&"])
def test_ordinary_secret_characters_are_accepted(tmp_path, value):
    sh = to_script([{**_STEP, "n": 1, "command": 'printf "%s" "<PASSWORD_1>" > v', "cwd": tmp_path.as_posix()}])
    r = _bash(sh, tmp_path, {"PASSWORD_1": value})
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "v").read_text() == value


def test_plain_uses_of_values_are_still_automated():
    for cmd in ('printf "%s" "<PASSWORD_1>" > v', "curl https://<HOST_1>/v2", "[ -n \"<HOST_1>\" ] && echo ok"):
        assert "sh_run" in to_script([{**_STEP, "n": 1, "command": cmd}]).split("# Step 1", 1)[1], cmd
    assert "sh_run" in to_script([{**_STEP, "n": 1, "command": "echo $((1+2))"}]).split("# Step 1", 1)[1]  # no value


def test_cli_creates_the_output_folder(tmp_path):
    """`-o runs/x.sh` works on a fresh clone with no runs/ folder (KAN-142)."""
    import sys

    root = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
    out = tmp_path / "runs" / "docker.sh"
    r = subprocess.run([sys.executable, "-m", "artifacts.generate", "script",
                        str(root / "data/samples/schema_v1_sessions/mock-docker-build.events.jsonl"), "-o", str(out)],
                       capture_output=True, text=True, cwd=root)
    assert r.returncode == 0, r.stderr
    assert out.read_text(encoding="utf-8").startswith("#!/usr/bin/env bash")


def test_comments_drop_c1_controls_and_bidi_overrides():
    """KAN-140: an 8-bit CSI or a bidi override in recorded text can't reach a reviewer's terminal or editor."""
    from artifacts.generate.core import comment

    assert comment("a\x9b2Jb\x85c\u202ed\u2066e\u200ff") == ["# a?2Jb?c?d?e?f"]


@pytest.mark.skipif(not BASH, reason="bash not installed")
@pytest.mark.parametrize("value,refused", [("a[$(printf proof > marker)]", True), ("a[`printf proof > marker`]", True),
                                           ("fake[pass]word", False), ("fake$ecret!", False)])
def test_dockerfile_checks_build_args_before_any_step(tmp_path, value, refused):
    """F05 (round 5): the Dockerfile's RUN steps are bash too, and build args are supplied values."""
    df = to_dockerfile([{**_STEP, "n": 1, "command": c} for c in _STATEFUL[1]]).splitlines()
    first_run = next(i for i, ln in enumerate(df) if ln.startswith("RUN "))
    assert "check_value PASSWORD_1" in df[first_run] and df.index("ARG PASSWORD_1") < first_run
    r = subprocess.run([BASH, "-euo", "pipefail", "-c", df[first_run][4:]], cwd=tmp_path, capture_output=True,
                       text=True, env={**os.environ, "PASSWORD_1": value})
    assert (r.returncode == 2) == refused, r.stderr
    assert not (tmp_path / "marker").exists()


# -- round 6 (R6-scrub-1: commands that parse a value again; R6-scrub-2: narrower value check) ------

_REPARSE = [('bash -c "echo <PASSWORD_1>" > out', "$(printf proof > marker)"),
            ("sh -c 'echo <PASSWORD_1>' > out", "$(printf proof > marker)"),
            ('eval "echo <PASSWORD_1>" > out', "$(printf proof > marker)"),
            ('eval echo "<PASSWORD_1>" > out', "x; printf proof > marker"),
            ('env FOO=1 bash -c "echo <PASSWORD_1>" > out', "`printf proof > marker`"),
            ('echo ok | xargs -I{} sh -c "echo {} <PASSWORD_1>" > out', "$(printf proof > marker)"),
            ('source <(echo "export V=<PASSWORD_1>")', "1; printf proof > marker"),
            ('. <(echo "export V=<PASSWORD_1>")', "1; printf proof > marker"),
            (r'\eval "echo <PASSWORD_1>" > out', "$(printf proof > marker)"),
            ('"ba""sh" -c "echo <PASSWORD_1>" > out', "$(printf proof > marker)"),
            ('$BASH -c "echo <PASSWORD_1>" > out', "$(printf proof > marker)"),
            ("trap 'echo <PASSWORD_1> > out' EXIT", "$(printf proof > marker)"),
            ("awk 'BEGIN { print \"<PASSWORD_1>\" }' > out", '" ; system("printf proof > marker") ; print "'),
            ("python3 -c 'print(\"<PASSWORD_1>\")' > out", '"); open("marker", "w"); print("')]


@pytest.mark.skipif(not BASH, reason="bash not installed")
@pytest.mark.parametrize("recorded,value", _REPARSE)
def test_values_passed_to_a_second_parser_are_not_automated(tmp_path, recorded, value):
    """R6-scrub-1: eval, bash -c, source, xargs sh -c, ... parse the value again, whatever the quoting."""
    st = {**_STEP, "n": 1, "command": recorded, "cwd": tmp_path.as_posix()}
    sh = to_script([st])
    assert not any(ln.startswith("sh_run") and "PASSWORD_1" in ln for ln in sh.splitlines()), sh
    assert "parses it again as code" in sh
    r = _bash(sh, tmp_path, {"PASSWORD_1": value})
    assert r.returncode == 0, r.stderr
    assert not (tmp_path / "marker").exists()
    df = to_dockerfile([st])
    assert "parses it again as code" in df and not any(ln.startswith("RUN") and "PASSWORD_1}" in ln for ln in df.splitlines())


def test_ordinary_commands_with_values_are_still_automated():
    """R6-scrub-1: the rule looks for a second parser, not for shell-looking words in general."""
    for cmd in ('printf "%s" "<PASSWORD_1>" > v', "./deploy.sh <HOST_1>", "python manage.py check --host <HOST_1>",
                "cp <HOST_1>.conf .", "ssh-keygen -C <USER_1> -f key", "bash -c 'echo no value here'",
                "chmod +x setup.sh && ./setup.sh <HOST_1>"):
        assert "sh_run" in to_script([{**_STEP, "n": 1, "command": cmd}]).split("# Step 1", 1)[1], cmd
        assert "RUN " in to_dockerfile([{**_STEP, "n": 1, "command": cmd}]), cmd


@pytest.mark.skipif(not BASH, reason="bash not installed")
@pytest.mark.parametrize("value,refused", [("Xk[9$mQ2!", False), ("p[a]$$w", False), ("a[$x]", False),
                                           ("a[${x:-$(printf proof > marker)}]", True),
                                           ("a[$(printf proof > marker)]", True)])
def test_value_check_refuses_only_what_can_run(tmp_path, value, refused):
    """R6-scrub-2: '[' with a plain '$' can't run code in a subscript; '$(', '${' and '`' can."""
    for cmds in _STATEFUL:
        sh = to_script([{**_STEP, "n": i + 1, "command": c, "cwd": tmp_path.as_posix()} for i, c in enumerate(cmds)])
        r = _bash(sh, tmp_path, {"PASSWORD_1": value})
        assert (r.returncode == 2) == refused, r.stderr
        assert not (tmp_path / "marker").exists()
    sh = to_script([{**_STEP, "n": 1, "command": 'printf "%s" "<PASSWORD_1>" > v', "cwd": tmp_path.as_posix()}])
    r = _bash(sh, tmp_path, {"PASSWORD_1": value})
    assert (r.returncode == 2) == refused, r.stderr
    if not refused:
        assert (tmp_path / "v").read_text() == value
