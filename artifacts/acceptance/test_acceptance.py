"""KAN-73 acceptance test: what "the artifact generator works" means.

One test per criterion in `spec.CHECKS`, named after its id so the ids in
`docs/KAN-14-dockerfile.md`, in Jira and in the test report are the same
strings. Read `README.md` in this folder before changing a criterion.

A criterion whose provider is not in the repo yet skips with a reason naming
the ticket or the resource that would provide it; it never fails and it is
never quietly dropped (`test_every_check_is_covered` enforces that).
"""

from __future__ import annotations

import re

import uuid

import pytest

import spec
from conftest import BASES, FROM_MOCK, build, rmi, run_sandboxed, skip_if_offline

MOCK_DERIVED = sorted(FROM_MOCK)


# --- D1/D2/D3: it really builds and really runs ---------------------------


@pytest.fixture
def sandbox_image(docker, build_context, rendered):
    """A built image from the sandbox procedure, removed afterwards."""
    if "sandbox" not in rendered:
        pytest.skip("no renderer and no reviewed sandbox fixture")
    tag = f"autodocs-acceptance-{uuid.uuid4().hex[:8]}"
    try:
        r = build(docker, build_context, rendered["sandbox"], tag, {"HOST_1": "example.internal"})
        skip_if_offline(r)
        assert r.returncode == 0, f"D1 build failed:\n{r.stderr[-3000:]}"
        yield tag
    finally:
        rmi(docker, tag)


def test_d1_dockerfile_builds(sandbox_image):
    """D1: a Dockerfile rendered from a procedure builds with BuildKit."""
    assert sandbox_image  # the fixture asserts the build; getting here is the pass


def test_d2_image_runs_under_the_sandbox_flags(docker, sandbox_image):
    """D2: the image runs with no network, no capabilities and a read-only root,
    and the effects the recording describes are visible."""
    r = run_sandboxed(docker, sandbox_image,
                      "cat /srv/app/app.cfg; cat /srv/app/out/msg.txt; cat /srv/app/out/host.txt")
    assert r.returncode == 0, r.stderr[-2000:]
    assert "port = 8080" in r.stdout                       # the patch applied
    assert "hello from /srv/app" in r.stdout                # ENV from export, WORKDIR from cwd
    assert "example.internal" in r.stdout                   # the build argument reached the step


def test_d3_patch_applies_literally(docker, sandbox_image):
    """D3: `$` and backticks inside an edited file stay literal."""
    r = run_sandboxed(docker, sandbox_image, "cat /srv/app/app.cfg")
    assert r.returncode == 0, r.stderr[-2000:]
    assert "price = $6 `not a command`" in r.stdout


def test_d3_patch_is_a_forward_patch_with_escaped_metacharacters(rendered):
    """D3, without Docker: edits are applied as `patch --forward` heredocs and the
    body escapes what bash would otherwise expand."""
    df = _require(rendered, "sandbox")
    # Either `patch --forward -p1 -d /srv/app` inline, or the shipped renderer's guarded form, which writes the
    # patch to a file, dry-runs it with --fuzz=0 and then applies it with `-d "$d"` where d='/srv/app'.
    applies = [ln for ln in df.splitlines() if ln.startswith("RUN ") and re.search(r"\bpatch --forward\b", ln)]
    assert applies, "no `patch --forward` step"
    assert any("-p1" in ln and "/srv/app" in ln for ln in applies), applies
    terminator = next((t for t in spec.HEREDOCS if f"<<{t}" in df), None)
    assert terminator, f"no patch heredoc with any of {spec.HEREDOCS}"
    body = df.split(f"<<{terminator}", 1)[1].split(terminator, 1)[0]
    assert r"\$5" in body and r"\`not a command\`" in body, "unescaped $ or backtick in the heredoc body"
    assert "price = $5 " not in body


def test_d3b_every_diff_carries_file_headers(procedures):
    """D3b: a hunk-only recorded diff cannot be applied - `patch` would not know
    which file to open - so the adapter must add `--- a/<path>` / `+++ b/<path>`."""
    seen = 0
    for name, proc in procedures.items():
        for st in proc:
            if not st.get("diff"):
                continue
            seen += 1
            rel = st["path"].lstrip("/")
            assert st["diff"].startswith(f"--- a/{rel}\n+++ b/{rel}\n"), f"{name} step {st['n']}: {st['diff'][:60]!r}"
    assert seen >= 3, "the fixtures should cover relative and absolute edit paths"


def test_d3b_is_necessary_because_the_mock_diffs_lack_headers(mock_events):
    """The requirement above is not hypothetical: every recorded Group 6 diff is
    hunk-only today, so KAN-74's adapter has to synthesise the headers."""
    diffs = [e["diff"] for e in mock_events.values() if e.get("diff")]
    assert diffs, "no file_edit events in data/samples/mock_events"
    assert all(d.lstrip().startswith("@@") for d in diffs)


# --- D4: mistakes and diagnostics are not steps ---------------------------


@pytest.mark.parametrize("name", MOCK_DERIVED)
def test_d4_no_mistake_or_diagnostic_event_becomes_a_step(name, procedures, mock_events):
    """D4: every step cites a real event that succeeded, was not tagged
    `mistake`/`discovery`/`secret`, and is not a read-only diagnostic."""
    for eid in spec.step_ids(procedures[name]):
        ev = mock_events.get(eid)
        assert ev is not None, f"{eid} is not an event in data/samples/mock_events"
        bad = spec.EXCLUDING_TAGS & set(ev.get("tags") or ())
        assert not bad, f"{eid} is tagged {sorted(bad)} and must not be a step"
        if ev["kind"] == "command":
            assert ev.get("exit_code") in (0, None), f"{eid} failed (exit {ev.get('exit_code')})"
            assert not spec.is_read_only(ev["command"]), f"{eid} only looks around: {ev['command']!r}"


def test_d4_step_filter_agrees_with_the_group_6_answer_key(procedures, answer_key, mock_events, root):
    """D4, cross-group: the Dockerizer's clean-step rule must be Nathan's
    `generate_runbook` rule minus read-only diagnostics - no wider, no narrower."""
    by_goal = {e["goal"]: e["sources"] for e in answer_key["generate_runbook"]}
    sessions = spec.mock_sessions(root)
    checked = 0
    for name, sid in FROM_MOCK.items():
        title = sessions[sid]["title"]
        if title not in by_goal:
            continue
        checked += 1
        runbook = {f"{sid}#{e}" for e in by_goal[title]}
        mine = set(spec.step_ids(procedures[name]))
        assert mine <= runbook, f"{name}: steps the runbook does not list: {sorted(mine - runbook)}"
        dropped = runbook - mine
        for eid in dropped:
            ev = mock_events[eid]
            assert ev["kind"] == "command" and spec.is_read_only(ev["command"]), (
                f"{name}: dropped {eid} ({ev.get('command')!r}) but it is not a read-only diagnostic")
    assert checked == 2, "the answer key should cover the postgres and nginx goals"


# --- D5/D6: the rules that keep generated code honest ---------------------


def test_d5_interactive_and_host_only_commands_become_comments(rendered, procedures):
    """D5: nothing that needs a terminal, and nothing that manages a machine,
    is ever emitted as a RUN line; each one is still visible as a comment."""
    for name, df in rendered.items():
        for cmd in spec.run_lines(df):
            assert not spec.is_interactive(cmd), f"{name}: interactive command in a RUN line: {cmd!r}"
            assert not spec.is_host_only(cmd), f"{name}: host-only command in a RUN line: {cmd!r}"
        for st in procedures[name]:
            c = st.get("command")
            if c and (spec.is_interactive(c) or spec.is_host_only(c)):
                assert c.removeprefix("sudo ") in df, f"{name}: step {st['n']} vanished instead of becoming a comment"


def test_d6_scrubbed_placeholders_become_build_arguments(rendered):
    """D6: `<HOST_1>` becomes `ARG HOST_1` + `${HOST_1}`; the renderer never
    invents a value for it."""
    df = _require(rendered, "sandbox")
    assert "ARG HOST_1" in df
    assert "${HOST_1}" in df
    assert "<HOST_1>" not in df
    assert "example.internal" not in df, "the renderer guessed a scrubbed value"
    for kind, n in spec.PLACEHOLDER.findall("".join(rendered.values())):
        pytest.fail(f"placeholder <{kind}_{n}> survived into the output")


def test_d6_build_refuses_to_guess_a_missing_value(docker, build_context, rendered):
    """D6, the other half: with the build argument unset the build stops instead
    of writing an empty value."""
    df = _require(rendered, "sandbox")
    tag = f"autodocs-acceptance-noarg-{uuid.uuid4().hex[:8]}"
    try:
        r = build(docker, build_context, df, tag)  # no --build-arg
        skip_if_offline(r)
        assert r.returncode != 0, "the build succeeded without HOST_1"
        assert "HOST_1" in (r.stderr + r.stdout)
    finally:
        rmi(docker, tag)


# --- D7/D9: not here yet, and saying so is part of the contract -----------


def test_d7_bad_input_exits_cleanly(generator):
    """D7: malformed JSON, an empty procedure, an unscrubbed session or a diff
    containing the heredoc terminator must exit 1 with a message and no
    traceback. Needs the CLI."""
    if generator.cli() is None:
        pytest.skip(f"no artifact generator CLI in the repo yet; {spec.CHECKS['D7'][1]} provides it")
    pytest.skip("KAN-76 owns the full bad-input matrix (artifacts/tests/test_bad_input.py)")


def test_d9_model_written_output_must_pass_d1_to_d8():
    """D9: output from the Model 2 path is accepted only if every check above
    still holds. Needs the adapter served behind the router."""
    pytest.skip(f"the model path is not runnable here; {spec.CHECKS['D9'][1]} provides it "
                "(see docs/KAN-14-dockerfile.md, option A)")


# --- D10/D11: the safety boundary ----------------------------------------


def test_d10_sandbox_flags_are_the_boundary():
    """D10: the flag list is the privacy boundary, so it is asserted here and a
    change to it has to be deliberate."""
    assert spec.SANDBOX_FLAGS == (
        "--rm", "--network", "none", "--read-only", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges", "--memory", "256m",
        "--pids-limit", "128", "--tmpfs", "/tmp:rw,size=16m")


def test_d11_secrets_never_reach_the_output(procedures, rendered, answer_key, root):
    """D11: the planted secret and the event carrying it stay out of every
    procedure and every rendered artifact."""
    secret = answer_key["secret"]
    sid = next(s for s, v in spec.mock_sessions(root).items() if any(e["id"] == secret["event"] for e in v["events"]))
    banned_id = f"{sid}#{secret['event']}"
    for name, proc in procedures.items():
        assert banned_id not in spec.step_ids(proc), f"{name} cites the secret-tagged event"
        for st in proc:
            blob = " ".join(str(st.get(k, "")) for k in ("command", "diff", "why", "path"))
            assert secret["text"] not in blob, f"{name} step {st['n']} carries the planted secret"
    for name, df in rendered.items():
        assert secret["text"] not in df, f"{name}: the planted secret reached the output"


# --- the suite keeps itself honest ---------------------------------------


def test_d8_every_emitted_step_cites_its_evidence(rendered, procedures):
    """D8: every step in the output names the evidence ids it came from, and
    every id is a well-formed `session#event`."""
    for name, df in rendered.items():
        headers = spec.step_headers(df)
        assert len(headers) == len(procedures[name]), f"{name}: {len(headers)} step comments for " \
                                                      f"{len(procedures[name])} steps"
        for line, ids in headers:
            assert ids, f"{name}: step comment with no evidence: {line!r}"
            for eid in ids:
                assert spec.EVIDENCE_ID.match(eid), f"{name}: {eid!r} is not an evidence id"
    for name, proc in procedures.items():
        for st in proc:
            assert st["evidence"], f"{name} step {st['n']} has no evidence"


def test_every_check_is_covered(request):
    """Every id in spec.CHECKS has at least one test named after it, so a
    criterion cannot be dropped by deleting a test."""
    names = {i.name for i in request.session.items}
    for cid in spec.CHECKS:
        tag = cid.lower() + "_"
        assert any(tag in n for n in names), f"{cid} has no test"


def test_every_step_has_the_required_fields(procedures):
    for name, proc in procedures.items():
        for i, st in enumerate(proc, 1):
            for f in spec.STEP_REQUIRED:
                assert f in st, f"{name} step {i}: missing {f!r}"
            assert st["n"] == i, f"{name} step {i}: n is {st['n']}"
            assert ("command" in st) != ("path" in st), f"{name} step {i}: needs a command xor a path+diff"
            assert isinstance(st["support"], (int, float)) and 0 < st["support"] <= 1


def test_no_model_weights_are_tracked_in_git(root):
    """Shared brief rule 4: weights live on Hugging Face, never in this repo.
    KAN-73 assessed the Model 2 adapter without downloading it."""
    import subprocess

    r = subprocess.run(["git", "-C", str(root), "ls-files"], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        pytest.skip("not a git checkout")
    bad = [p for p in r.stdout.split()
           if p.endswith((".safetensors", ".gguf", ".bin", ".pt", ".pth", ".ckpt"))]
    assert not bad, f"model weights tracked in git: {bad}"


def _require(rendered: dict[str, str], name: str) -> str:
    if name not in rendered:
        pytest.skip(f"the generator cannot render {name!r} yet (KAN-74)")
    return rendered[name]
