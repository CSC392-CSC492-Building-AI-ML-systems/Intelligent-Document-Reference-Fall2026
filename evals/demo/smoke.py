"""Demo smoke test (KAN-132): run every demo step on this checkout and save what it printed.

    python -m evals.demo                      # from the repo root; output goes to data/private/demo/
    python -m evals.demo --out some/folder
    python -m evals.demo --list               # the steps and their commands, without running them

Steps B1 to B5 are Path B of docs/presentation/demo-script.md. Where that script names a command
that is not on main, the nearest command that is on main runs instead and the step says so. Steps
E1 to E8 are stages that reached main after the script was written.

Each step's output is saved as <out>/<step>.txt, and <out>/summary.json lists every step as passed,
failed or skipped. A step that needs something this machine doesn't have (a model server, an optional
package, the private recordings) is skipped with the reason, never failed. Exit status is 1 if any
step failed.

Everything here uses synthetic sessions and planted, fake secrets. Nothing calls a model, nothing goes
through a proxy, and no step reads the developer's own session store: every command runs with HOME and
$AUTODOCS_SESSIONS pointed inside <out>/home/, where no store exists.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
SAMPLES = ROOT / "data" / "samples"
DEFAULT_OUT = ROOT / "data" / "private" / "demo"  # data/private/ is gitignored
PROVENANCE = ["--source", "demo", "--consent", "synthetic", "--license", "CC0-1.0"]
STEP_TIMEOUT_S = 180

NGINX_ERROR = 'nginx: [emerg] invalid parameter "root"'
QUESTION = "why did the nginx config test fail?"


def hermetic_env(out: Path) -> dict[str, str]:
    """The environment every demo command runs in. HOME (USERPROFILE on Windows) is a folder under <out>, and
    $AUTODOCS_SESSIONS names a store there that is never created, so a command given no --sessions falls back to
    the mock sessions in data/samples/mock_events/ instead of reading ~/.autodocs/sessions (the session store, #72)."""
    home = out / "home"
    home.mkdir(parents=True, exist_ok=True)
    return {**os.environ, "HOME": str(home), "USERPROFILE": str(home),
            "AUTODOCS_SESSIONS": str(home / ".autodocs" / "sessions"),
            "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}


# The dashboard checks go straight to 127.0.0.1, never through $http_proxy.
NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class Skip(Exception):
    """This machine can't run the step; the message says what is missing."""


@dataclass
class Result:
    step: str
    title: str
    status: str  # passed | failed | skipped
    detail: str = ""
    commands: list[str] = field(default_factory=list)
    seconds: float = 0.0


@dataclass
class Demo:
    out: Path
    log: list[str] = field(default_factory=list)
    commands: list[str] = field(default_factory=list)

    @property
    def sessions(self) -> Path:
        """One flat folder of <name>.events.jsonl, which every reader on main can use."""
        return self.out / "sessions"

    def say(self, text: str) -> None:
        self.log.append(text)

    def run(self, args: list[str], cwd: Path = ROOT, check: bool = True, pythonpath: Path | None = None) -> str:
        """Run `python <args>` in cwd and return what it printed. A non-zero exit fails the step."""
        shown = "python " + " ".join(_shown(a, cwd) for a in args) + (f"   (from {cwd.relative_to(ROOT).as_posix()}/)" if cwd != ROOT else "")
        self.commands.append(shown)
        env = hermetic_env(self.out)
        if pythonpath:
            env["PYTHONPATH"] = str(pythonpath)
        done = subprocess.run([sys.executable, *args], cwd=cwd, env=env, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=STEP_TIMEOUT_S)
        self.say(f"$ {shown}\n{done.stdout.rstrip()}")
        if done.returncode != 0 and check:
            self.say(done.stderr.rstrip()[-2000:])
            raise AssertionError(f"exit {done.returncode}: {shown}")
        return done.stdout


def _shown(arg: str, cwd: Path = ROOT) -> str:
    """A command-line argument as someone would type it from cwd: paths are relative, and text is quoted."""
    if os.path.isabs(arg):
        arg = Path(os.path.relpath(arg, cwd)).as_posix()
    if '"' in arg:
        return f"'{arg}'"
    return f'"{arg}"' if (" " in arg or not arg) else arg


def need(module: str, why: str) -> None:
    if importlib.util.find_spec(module) is None:
        raise Skip(f"needs the `{module}` package ({why})")


def expect(condition: bool, what: str) -> None:
    if not condition:
        raise AssertionError(what)


# -- Path B, as in docs/presentation/demo-script.md ----------------------------------------------


def b1_captured_session(d: Demo) -> str:
    """B1 · Here is a captured session"""
    need("pydantic", "knowledge/requirements.txt")
    out = d.run(["-m", "sessions.mock"], cwd=ROOT / "knowledge")
    expect("events" in out and "mistakes" in out, "sessions.mock did not list the mock sessions")
    return f"{len(out.splitlines())} mock sessions listed"


def b2_privacy_first(d: Demo) -> str:
    """B2 · Privacy first: planted secrets are scrubbed before anything is stored"""
    planted = d.out / "planted"
    d.run([str(ROOT / "capture" / "scrubbing" / "planted_set.py"), str(planted)], pythonpath=ROOT)
    manifest = json.loads((planted / "manifest.json").read_text(encoding="utf-8"))
    scrubbed = d.out / "scrubbed"
    scrubbed.mkdir(exist_ok=True)
    values = leaked = 0
    for n, case in enumerate(manifest):
        args = ["-m", "capture.scrubbing", str(planted / case["file"]), "-o", str(scrubbed / case["file"]), *PROVENANCE]
        for term in case.get("extra_terms", []):
            args += ["--term", term]
        if n == 0:  # one command on screen is enough; the rest run the same way
            d.run(args)
        else:
            subprocess.run([sys.executable, *args], cwd=ROOT, check=True, capture_output=True, timeout=STEP_TIMEOUT_S,
                           env=hermetic_env(d.out))
        text = (scrubbed / case["file"]).read_text(encoding="utf-8")
        for item in case["planted"]:
            values += 1
            leaked += item["value"] in text
    d.commands.append(f"... and the same for the other {len(manifest) - 1} planted recordings")
    lines = (scrubbed / "ssh_and_mysql.cast").read_text(encoding="utf-8").splitlines()
    sample = next((line for line in lines if "<PASSWORD_" in line and '"o"' in line), "") or next(
        (line for line in lines if "<PASSWORD_" in line), "")
    d.say(f"one scrubbed line: {sample[:160]}\nplanted values: {values}   still present after scrubbing: {leaked}")
    expect(values > 0 and leaked == 0, f"{leaked} of {values} planted values survived scrubbing")
    return f"{values} planted values in {len(manifest)} recordings, {leaked} left after scrubbing"


WARM_UP_TIMEOUT_S = 30.0  # the classifier's first answer after a start, or after a while idle, can take this long


def warm_classifier(d: Demo) -> None:
    """Ask the classifier one question, with time to spare, before B3's graded run (KAN-177).

    The router gives the classifier jev_timeout_s (2 s) and no retry, so routing stays fast and falls back to
    local; the first answer after the classifier starts, or has been idle a while, can take longer, and the
    demo then exits 1. This call uses the router's own client with only the timeout raised. Its answer is not
    used, and if it fails the graded run still decides the step."""
    from model_router.classifier import JevClassifier
    from model_router.config import Settings

    started = time.perf_counter()
    try:
        classifier = JevClassifier(Settings(jev_timeout_s=WARM_UP_TIMEOUT_S))
        try:
            classifier.classify([{"role": "user", "content": "list the files in this folder"}])
        finally:
            classifier.close()
        d.say(f"warmed the classifier with one request ({time.perf_counter() - started:.1f} s)")
    except Exception as e:  # noqa: BLE001 - only a warm-up; the graded command below decides
        d.say(f"classifier warm-up did not answer ({type(e).__name__}); running the demo anyway")


def b3_what_may_leave(d: Demo) -> str:
    """B3 · What may leave this machine"""
    need("typesafe_sdk", "runtime/requirements.txt")
    sys.path.insert(0, str(ROOT / "runtime"))
    from model_router.config import Settings

    url = Settings().jev_base_url
    host, _, port = url.split("//", 1)[-1].partition("/")[0].partition(":")
    try:
        socket.create_connection((host, int(port or 80)), timeout=2).close()
    except OSError:
        raise Skip(f"needs the classifier at {url} (see runtime/README.md, 'Routing demo')") from None
    warm_classifier(d)
    out = d.run(["-m", "model_router.demo", "--samples"], cwd=ROOT / "runtime")
    expect("local" in out.lower(), "the routing demo printed no decision")
    return "routing decisions printed for the sample requests"


def b4_ask_the_past(d: Demo) -> str:
    """B4 · Ask the past"""
    need("pydantic", "knowledge/requirements.txt")
    # No --sessions: the mock sessions (data/samples/mock_events/, the only ones with this postgres fix) are not
    # *.events.jsonl files, so they are read as the fallback when there is no session store. hermetic_env makes
    # sure there is none, so this never reads the developer's ~/.autodocs/sessions.
    out = d.run(["-m", "sessions.tools", "fix", "Peer authentication failed for user"], cwd=ROOT / "knowledge")
    expect("WORKED" in out and "pg_hba.conf" in out, "how_did_i_fix did not find the fix in the mock sessions")
    found = "the past fix was found with its session and time"
    if importlib.util.find_spec("mcp") is None or importlib.util.find_spec("sqlite_vec") is None:
        d.say("skipped the document question: it needs knowledge/requirements.txt (mcp, sqlite-vec)")
        return found + "; document search skipped (knowledge requirements not installed)"
    docs = SAMPLES / "docs"
    if not docs.is_dir():
        raise Skip("data/samples/docs is missing")
    out = d.run(["-m", "idr.server", str(docs), "--db", str(d.out / "docs.db"), "--embedder", "hash", "--once",
                 "--ask", "how do I rotate the TLS certificate?"], cwd=ROOT / "knowledge")
    expect("›" in out or ".md" in out, "document search returned nothing")
    return found + "; a question was answered from the sample documents with a citation"


def b5_how_we_score(d: Demo) -> str:
    """B5 · And this is how we score it"""
    gold = SAMPLES / "schema_v1_sessions"
    d.run(["-m", "evals.bench", "baseline", "--gold", str(gold), "--out", str(d.out / "pred-rules"), "--model", "rules"])
    out = d.run(["-m", "evals.bench", "run", "--gold", str(gold), "--pred", str(d.out / "pred-rules"),
                 "-o", str(d.out / "bench-rules.json")])
    report = json.loads((d.out / "bench-rules.json").read_text(encoding="utf-8"))
    expect(isinstance(report, dict) and report, "the benchmark wrote no report")
    d.say("The script's own command, `python -m tagging.baseline`, needs the private recordings in data/private/, "
          "which are not in the repo. This is the benchmark gate CI runs, on the synthetic sessions.")
    return f"the rule baseline was scored on the synthetic sessions ({len(out.splitlines())} lines of report)"


# -- Stages on main that the script doesn't use yet ----------------------------------------------


def e1_import_and_tag(d: Demo) -> str:
    """E1 · A recording becomes a scrubbed, tagged session"""
    d.sessions.mkdir(parents=True, exist_ok=True)
    golden = d.sessions / "golden.events.jsonl"
    d.run(["-m", "capture.live", "import", str(SAMPLES / "golden" / "nginx-fix.cast"), "-o", str(golden), *PROVENANCE])
    replaced = json.loads(golden.read_text(encoding="utf-8").splitlines()[0])["redaction"]["replaced"]
    d.say(f"scrubbed at import: {replaced}")
    expect(replaced, "the import scrubbed nothing from a recording with a planted password")

    # No command tags an imported session yet (live capture does it with --annotate rules), so this calls the library.
    sys.path.insert(0, str(ROOT))
    from contracts import dumps_session, loads_session, validate_session
    from understanding.modelio.rules import RuleAnnotator
    from understanding.streaming import annotate_session

    header, events = loads_session(golden.read_text(encoding="utf-8"))
    annotations, _ = annotate_session(RuleAnnotator(), header, events)
    problems = validate_session(header, events + annotations)
    expect(not problems, f"the tagged session is not valid: {problems[:2]}")
    golden.write_text(dumps_session(header, events + annotations), encoding="utf-8", newline="\n")
    mistakes = [a for a in annotations if a["mistake"] != "none"]
    d.say("\n".join(f"  {a['target']}: {a['result']:8} {a['mistake']:12} {a.get('summary', '')[:90]}" for a in annotations))
    expect(mistakes, "the rule annotator found no mistake in a session with a failed command")

    for sample in sorted((SAMPLES / "schema_v1_sessions").glob("*.events.jsonl")):
        (d.sessions / sample.name).write_bytes(sample.read_bytes())
    d.run(["-m", "capture.live", "validate", *[str(p) for p in sorted(d.sessions.glob("*.events.jsonl"))]])
    return (f"imported with {sum(replaced.values())} values scrubbed ({', '.join(sorted(replaced))}), "
            f"tagged {len(annotations)} events, {len(mistakes)} mistake found")


def e2_post_mortem(d: Demo) -> str:
    """E2 · The mistake becomes a post-mortem, every claim cited"""
    out = d.run(["-m", "artifacts.postmortem", str(d.sessions / "golden.events.jsonl")])
    expect("Root cause" in out and "#c2]" in out, "the post-mortem has no cited root cause")
    return "post-mortem written with a timeline, root cause and fix"


def e3_procedure_to_script(d: Demo) -> str:
    """E3 · Two runs of one task become one procedure, a script and a Dockerfile"""
    runs = [str(d.sessions / "mock-nginx-port.events.jsonl"), str(d.sessions / "mock-nginx-port-rerun.events.jsonl")]
    same = json.loads(d.run(["-m", "understanding.procedures", "same-task", "--json", *runs]))
    pairs = same if isinstance(same, list) else same.get("pairs", [])
    expect(pairs and pairs[0].get("same_task"), "the two nginx runs were not recognised as the same task")
    script = d.run(["-m", "artifacts.generate", "script", *runs])
    expect(script.startswith("#!/usr/bin/env bash") and "DRY_RUN" in script, "no script was generated")
    dockerfile = d.run(["-m", "artifacts.generate", "dockerfile", *runs])
    expect("FROM " in dockerfile, "no Dockerfile was generated")
    (d.out / "procedure.sh").write_text(script, encoding="utf-8", newline="\n")
    (d.out / "Dockerfile").write_text(dockerfile, encoding="utf-8", newline="\n")
    return f"same task (score {pairs[0].get('score')}), script and Dockerfile generated (not run)"


def e4_find_the_fix(d: Demo) -> str:
    """E4 · Search the captured sessions: how did I fix this, and what changed in this file"""
    need("pydantic", "knowledge/requirements.txt")
    knowledge = ROOT / "knowledge"
    fix = d.run(["-m", "sessions.tools", "--sessions", str(d.sessions), "fix", NGINX_ERROR, "--command", "sudo nginx -t"], cwd=knowledge)
    expect("WORKED" in fix, "how_did_i_fix found no fix in the captured sessions")
    history = d.run(["-m", "sessions.tools", "--sessions", str(d.sessions), "history", "/etc/nginx/sites-available/default"], cwd=knowledge)
    expect("listen 8080" in history, "get_file_history returned no diff")
    runbook = d.run(["-m", "sessions.tools", "--sessions", str(d.sessions), "runbook",
                     "Serve the site on port 8080 instead of 80", "--no-model"], cwd=knowledge)
    expect("1. " in runbook, "no runbook steps")
    return "the fix, the file's diffs and a runbook came back, each with its session"


def e5_terminal_hint(d: Demo) -> str:
    """E5 · The same failure in the terminal gets a one-line hint"""
    need("pydantic", "knowledge/requirements.txt")
    out = d.run(["-m", "copilot", "--sessions", str(d.sessions), "check", "sudo nginx -t", "--exit", "1", "--columns", "150"],
                cwd=ROOT / "knowledge")
    expect(out.startswith("autodocs: ") and "[session " in out, "no hint for a failure that was fixed before")
    quiet = d.run(["-m", "copilot", "--sessions", str(d.sessions), "check", "ls /nowhere", "--exit", "2"], cwd=ROOT / "knowledge")
    expect("No hint" in quiet, "a hint was shown for a failure never seen before")
    return "one hint for the known failure, none for an unknown one"


def e6_ask_with_citations(d: Demo) -> str:
    """E6 · One question over documents and sessions, answered with sources"""
    need("mcp", "knowledge/requirements.txt")
    need("sqlite_vec", "knowledge/requirements.txt")
    env_before = os.environ.get("ROUTER_URL")
    os.environ["ROUTER_URL"] = "http://127.0.0.1:9"  # no model in a smoke test: the answer is the search results
    try:
        out = d.run(["-m", "agent.server", str(SAMPLES / "docs"), "--sessions", str(d.sessions), "--db", str(d.out / "knowledge.db"),
                     "--zones", str(d.out / "no-zones.toml"), "--embedder", "hash", "--once", "--answer", QUESTION], cwd=ROOT / "knowledge")
    finally:
        os.environ.pop("ROUTER_URL") if env_before is None else os.environ.update(ROUTER_URL=env_before)
    expect("[1]" in out and "session " in out, "the answer cites no session")
    return "answered from search results with numbered sources (no model: `answered by: search`)"


def e7_review_and_interview(d: Demo) -> str:
    """E7 · A person can review the tags and is asked why"""
    session = str(d.sessions / "mock-nginx-port.events.jsonl")
    review = d.run(["-m", "understanding.review", "list", session])
    expect("MISTAKE" in review, "the review list shows no mistake")
    questions = d.run(["-m", "understanding.interview", "questions", session])
    expect("?" in questions, "the interviewer asked nothing")
    return "tags listed for review; the interviewer asked about the mistake and the fix"


def e8_dashboard(d: Demo) -> str:
    """E8 · The dashboard lists the sessions, shows one with its incident, and an Ask result opens its step in Session review"""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    args = ["-m", "web.dashboard", "--sessions", str(d.sessions), "--docs", str(ROOT / "data/samples/docs"),
            "--settings", str(d.out / "privacy.json"), "--port", str(port)]
    d.commands.append("python " + " ".join(_shown(a) for a in args[:-2]) + "   (then open the address it prints)")
    server = subprocess.Popen([sys.executable, *args], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              env=hermetic_env(d.out))
    try:
        base = f"http://127.0.0.1:{port}"
        deadline = time.monotonic() + 20
        while True:
            try:
                home = NO_PROXY_OPENER.open(base + "/", timeout=5).read().decode("utf-8")
                break
            except OSError:
                expect(server.poll() is None and time.monotonic() < deadline, "the dashboard did not start")
                time.sleep(0.2)
        listed = home.count('href="/session/') + home.count("href='/session/")
        expect(listed >= 2, "the Sessions page lists no sessions")
        page = NO_PROXY_OPENER.open(base + "/session/mock-nginx-port.events.jsonl", timeout=5).read().decode("utf-8")
        expect("Incident" in page, "the session page shows no incident")
        privacy = NO_PROXY_OPENER.open(base + "/privacy", timeout=5).read().decode("utf-8")
        expect("Scrubbing" in privacy, "the Privacy page did not load")
        d.say(f"GET /  -> {listed} sessions listed\nGET /session/mock-nginx-port.events.jsonl -> incident shown\nGET /privacy -> ok")
        seen = f"{listed} sessions listed; a session page shows its incident; the Privacy page loads"
        if importlib.util.find_spec("pydantic") is None:  # the Ask screen then says what to install; nothing to follow
            d.say("GET /ask -> not checked: knowledge/requirements.txt is not installed")
            return seen + "; Ask not checked"
        question = "why did the nginx config test fail"
        asked = NO_PROXY_OPENER.open(base + "/ask?q=" + urllib.parse.quote(question), timeout=30).read().decode("utf-8")
        # Ask links to /session/<file>?step=<id>#detail: Session review opens that step in its detail pane
        top = re.search(r'<li id="s1">.*?<a href="(/session/[^"?#]+\?step=([^"#&]+)#detail)">', asked, re.S)
        expect(top is not None, "Ask's first result does not link to a session step")
        step = NO_PROXY_OPENER.open(base + top.group(1), timeout=5).read().decode("utf-8")
        expect(f"<section id=detail><h2>Step {top.group(2)} " in step, "Ask's first result links to a step Session review does not open")
        d.say(f"GET /ask?q={question} -> {asked.count('<li id=')} results; result 1 opens step {top.group(2)} ({top.group(1)})")
        return seen + f"; Ask's first result opens step {top.group(2)} of its session in Session review"
    finally:
        server.terminate()
        server.wait(timeout=10)


STEPS: list[tuple[str, Callable[[Demo], str]]] = [
    ("B1", b1_captured_session), ("B2", b2_privacy_first), ("B3", b3_what_may_leave), ("B4", b4_ask_the_past),
    ("B5", b5_how_we_score), ("E1", e1_import_and_tag), ("E2", e2_post_mortem), ("E3", e3_procedure_to_script),
    ("E4", e4_find_the_fix), ("E5", e5_terminal_hint), ("E6", e6_ask_with_citations), ("E7", e7_review_and_interview),
    ("E8", e8_dashboard),
]
NEEDS_E1 = {"E2", "E3", "E4", "E5", "E6", "E7", "E8"}  # they read the session folder E1 builds


def run_all(out: Path, only: set[str] | None = None) -> list[Result]:
    out.mkdir(parents=True, exist_ok=True)
    results: list[Result] = []
    built = False
    for name, step in STEPS:
        if only and name not in only and not (name == "E1" and only & NEEDS_E1):
            continue
        title = (step.__doc__ or name).split("·", 1)[-1].strip()
        demo = Demo(out)
        started = time.monotonic()
        try:
            if name in NEEDS_E1 and not built:
                raise Skip("E1 did not build the session folder")
            detail, status = step(demo), "passed"
            built = built or name == "E1"
        except Skip as skip:
            detail, status = str(skip), "skipped"
        except Exception as error:  # a broken step must not stop the ones after it
            detail, status = f"{type(error).__name__}: {error}", "failed"
        seconds = round(time.monotonic() - started, 1)
        (out / f"{name}.txt").write_text(f"{name} · {title}\n{status}: {detail}\n\n" + "\n\n".join(demo.log) + "\n",
                                         encoding="utf-8", newline="\n")
        results.append(Result(name, title, status, detail, [c for c in demo.commands if c], seconds))
    summary = {"root": str(ROOT), "steps": [vars(r) for r in results]}
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8", newline="\n")
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.demo", description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help=f"where to save each step's output (default {DEFAULT_OUT.relative_to(ROOT).as_posix()}/)")
    parser.add_argument("--only", nargs="+", metavar="STEP", help="run only these steps, e.g. --only B2 E5")
    parser.add_argument("--list", action="store_true", help="print the steps without running them")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    if args.list:
        for name, step in STEPS:
            print(f"{name}  {(step.__doc__ or '').split('·', 1)[-1].strip()}")
        return 0

    results = run_all(args.out.resolve(), set(args.only) if args.only else None)
    for r in results:
        print(f"{r.status.upper():8} {r.step}  {r.title}  ({r.seconds}s)\n         {r.detail}")
    counts = {s: sum(r.status == s for r in results) for s in ("passed", "skipped", "failed")}
    print(f"\n{counts['passed']} passed, {counts['skipped']} skipped, {counts['failed']} failed. Output saved in {args.out}")
    return 1 if counts["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
