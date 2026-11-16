"""AutoDocs command-line demo: one terminal session, from recording to docs, search and scripts.

    python docs/presentation/autodocs_demo.py              # from the repo root; press Enter between steps
    python docs/presentation/autodocs_demo.py --auto       # no pauses
    python docs/presentation/autodocs_demo.py --only 4 5   # some steps only (steps 1 and 2 always run: the others need them)

The story: Dana fixes a broken nginx config while recording her terminal. AutoDocs scrubs the
recording, tags each step, writes a post-mortem, and later helps someone who hits the same error.

Everything is synthetic (data/samples/ in the repo) and no model is called: tagging uses the
rule-based stand-in. Output files go to data/private/cli-demo/, which is gitignored.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
DEFAULT_OUT = REPO / "data" / "private" / "cli-demo"  # data/private/ is gitignored
PROVENANCE = ["--source", "demo", "--consent", "synthetic", "--license", "CC0-1.0"]
NGINX_ERROR = 'nginx: [emerg] invalid parameter "root"'

BOLD, DIM, CYAN, GREEN, RED, YELLOW, RESET = "\033[1m", "\033[2m", "\033[36m", "\033[32m", "\033[31m", "\033[33m", "\033[0m"


class Demo:
    def __init__(self, repo: Path, out: Path, auto: bool):
        self.repo, self.out, self.auto = repo, out, auto
        self.sessions = out / "sessions"
        self.golden = self.sessions / "golden.events.jsonl"

    # -- output helpers -------------------------------------------------------------------------

    def title(self, n: int, text: str, story: str) -> None:
        print(f"\n{BOLD}{CYAN}{'━' * 78}\n {n}. {text}\n{'━' * 78}{RESET}")
        print(f"{DIM}{story}{RESET}\n")

    def note(self, text: str) -> None:
        print(f"{YELLOW}→ {text}{RESET}")

    def pause(self) -> None:
        if not self.auto:
            input(f"\n{DIM}[Enter] next step{RESET}")

    def run(self, args: list[str], cwd: str = "", show: bool = True, limit: int | None = None) -> str:
        """Run `python <args>` inside the repo (or a subfolder of it), print the command and its output."""
        where = self.repo / cwd if cwd else self.repo
        shown = " ".join(_short(a, where) for a in args)
        print(f"{GREEN}$ python {shown}{RESET}" + (f"{DIM}   (in {cwd}/){RESET}" if cwd else ""))
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
        done = subprocess.run([sys.executable, *args], cwd=where, env=env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=180)
        if done.returncode != 0:
            print(f"{RED}{done.stdout}{done.stderr[-1500:]}{RESET}")
            raise SystemExit(f"step failed: python {shown}")
        if show:
            lines = done.stdout.rstrip().splitlines()
            if limit and len(lines) > limit:
                lines = lines[:limit] + [f"{DIM}... ({len(lines) - limit} more lines){RESET}"]
            print("\n".join(lines))
        return done.stdout

    # -- the steps ------------------------------------------------------------------------------

    def step1_record_and_scrub(self) -> None:
        self.title(1, "Capture: a terminal recording, scrubbed before it is stored",
                   "Dana changes nginx to listen on port 8080, breaks the config, and fixes it. "
                   "Her terminal was recorded with asciinema.")
        cast = self.repo / "data" / "samples" / "golden" / "nginx-fix.cast"
        frames = [json.loads(line) for line in cast.read_text(encoding="utf-8").splitlines()[1:] if line.strip()]
        keystrokes = sum(1 for f in frames if f[1] == "i")
        password = _typed_after_prompt(frames, "password for")
        print(f"Raw recording: {len(frames)} frames, {keystrokes} of them single keystrokes.")
        print(f"It contains her user and host in the prompt ({BOLD}dana@web-01.corp.internal{RESET}) "
              f"and the sudo password she typed: {BOLD}{password}{RESET}\n")

        self.sessions.mkdir(parents=True, exist_ok=True)
        self.run(["-m", "capture.live", "import", str(cast), "-o", str(self.golden), *PROVENANCE], show=False)
        lines = self.golden.read_text(encoding="utf-8").splitlines()
        header = json.loads(lines[0])
        print(f"\nScrubbed at import: {header['redaction']['replaced']}   (redaction {header['redaction']['version']})")
        print(f"Provenance stored with it: {header['provenance']}\n")
        print("The same keystrokes, now as clean command events:")
        for line in lines[1:]:
            event = json.loads(line)
            if event["type"] == "command":
                first = (event.get("output") or "").splitlines()[:1]
                print(f"  {event['id']:>3}  {event['command']}")
                if first:
                    print(f"       {DIM}{first[0][:100]}{RESET}")
        leaked = password and password in self.golden.read_text(encoding="utf-8")
        self.note(f"the password appears in the stored session: {'YES' if leaked else 'no'}")

        for sample in sorted((self.repo / "data" / "samples" / "schema_v1_sessions").glob("*.events.jsonl")):
            shutil.copy(sample, self.sessions / sample.name)
        self.pause()

    def step2_tag(self) -> None:
        self.title(2, "Understand: every step gets a goal, a result and a mistake tag",
                   "Group 2's AnnotationStandard. Here the rule-based tagger stands in for Model 1, "
                   "so the demo needs no GPU.")
        code = (
            "import sys, json\n"
            "from contracts import dumps_session, loads_session, validate_session\n"
            "from understanding.modelio.rules import RuleAnnotator\n"
            "from understanding.streaming import annotate_session\n"
            "p = sys.argv[1]\n"
            "h, ev = loads_session(open(p, encoding='utf-8').read())\n"
            "ann, _ = annotate_session(RuleAnnotator(), h, ev)\n"
            "assert not validate_session(h, ev + ann)\n"
            "open(p, 'w', encoding='utf-8', newline='\\n').write(dumps_session(h, ev + ann))\n"
            "for a in ann: print(json.dumps(a))\n"
        )
        out = self.run(["-c", code, str(self.golden)], show=False)
        print(f"{'step':>5}  {'result':8} {'mistake':12} summary")
        for line in out.splitlines():
            a = json.loads(line)
            colour = RED if a["mistake"] != "none" else ""
            print(f"{colour}{a['target']:>5}  {a['result']:8} {a['mistake']:12} {a.get('summary', '')[:70]}{RESET}")
        self.note("the failed config test is tagged as a mistake; that is what the next steps build on")
        self.pause()

    def step3_review(self) -> None:
        self.title(3, "Review: a person checks the tags, and is asked \"why?\"",
                   "Corrections are stored as new events (never edits), so they can become training data.")
        session = str(self.sessions / "mock-nginx-port.events.jsonl")
        self.run(["-m", "understanding.review", "list", session], limit=16)
        print()
        self.run(["-m", "understanding.interview", "questions", session])
        self.pause()

    def step4_postmortem(self) -> None:
        self.title(4, "Artifact: the mistake becomes a post-mortem",
                   "Timeline, root cause and fix. Every claim cites the event it came from, e.g. [session#c2].")
        self.run(["-m", "artifacts.postmortem", str(self.golden)], limit=30)
        self.pause()

    def step5_ask_the_past(self) -> None:
        self.title(5, "Knowledge: two weeks later, someone hits the same error",
                   "Search past sessions for how it was fixed, and what changed in the file.")
        knowledge = "knowledge"
        sessions = str(self.sessions)
        self.run(["-m", "sessions.tools", "--sessions", sessions, "fix", NGINX_ERROR, "--command", "sudo nginx -t"], knowledge)
        print()
        self.run(["-m", "sessions.tools", "--sessions", sessions, "history", "/etc/nginx/sites-available/default"],
                 knowledge, limit=12)
        print()
        self.run(["-m", "sessions.tools", "--sessions", sessions, "runbook",
                  "Serve the site on port 8080 instead of 80", "--no-model"], knowledge)
        self.pause()

    def step6_hint(self) -> None:
        self.title(6, "Copilot: the terminal itself offers a one-line hint",
                   "A shell hook sends the failed command to a local API. Known failure: one hint. Unknown: silence.")
        sessions = str(self.sessions)
        self.run(["-m", "copilot", "--sessions", sessions, "check", "sudo nginx -t", "--exit", "1", "--columns", "150"], "knowledge")
        print()
        self.run(["-m", "copilot", "--sessions", sessions, "check", "ls /nowhere", "--exit", "2"], "knowledge")
        self.pause()

    def step7_automate(self) -> None:
        self.title(7, "Automate: two runs of the same task become one script and a Dockerfile",
                   "Repeated runs are aligned; typos and mistakes drop out; the clean procedure is generated.")
        runs = [str(self.sessions / "mock-nginx-port.events.jsonl"), str(self.sessions / "mock-nginx-port-rerun.events.jsonl")]
        self.run(["-m", "understanding.procedures", "same-task", "--json", *runs])
        script = self.run(["-m", "artifacts.generate", "script", *runs], show=False)
        dockerfile = self.run(["-m", "artifacts.generate", "dockerfile", *runs], show=False)
        (self.out / "procedure.sh").write_text(script, encoding="utf-8", newline="\n")
        (self.out / "Dockerfile").write_text(dockerfile, encoding="utf-8", newline="\n")
        print("\nThe generated script's steps (the mistake and its fix are gone):")
        for line in script.splitlines():
            if line.startswith("# Step") or line.startswith("sh_run '") or line.startswith("apply_patch /"):
                print(f"  {line[:110]}")
        self.note(f"full files: {self.out / 'procedure.sh'} and {self.out / 'Dockerfile'} (safe: DRY_RUN=1 prints only)")
        self.pause()

    def step8_dashboard(self) -> None:
        self.title(8, "Dashboard: the same sessions in the browser",
                   "Sessions home, a session page with its incident, and the Privacy settings.")
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        args = ["-m", "web.dashboard", "--sessions", str(self.sessions), "--settings", str(self.out / "privacy.json"), "--port", str(port)]
        print(f"{GREEN}$ python {' '.join(_short(a, self.repo) for a in args)}{RESET}")
        server = subprocess.Popen([sys.executable, *args], cwd=self.repo, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        url = f"http://127.0.0.1:{port}/"
        try:
            deadline = time.monotonic() + 20
            while True:
                try:
                    urllib.request.urlopen(url, timeout=3).read()
                    break
                except OSError:
                    if server.poll() is not None or time.monotonic() > deadline:
                        raise SystemExit("the dashboard did not start")
                    time.sleep(0.2)
            print(f"Dashboard running at {BOLD}{url}{RESET}")
            if self.auto:
                print("(--auto: checked that it answers, now stopping it)")
            else:
                webbrowser.open(url)
                input(f"\n{DIM}[Enter] stop the dashboard and finish{RESET}")
        finally:
            server.terminate()
            server.wait(timeout=10)


def _typed_after_prompt(frames: list, prompt: str) -> str:
    """What was typed after the first output containing `prompt`, up to Enter."""
    typed, armed = [], False
    for _, kind, text in frames:
        if kind == "o" and prompt in text:
            armed = True
        elif armed and kind == "i":
            if "\r" in text or "\n" in text:
                break
            typed.append(text)
    return "".join(typed)


def _short(arg: str, cwd: Path) -> str:
    if os.path.isabs(arg):
        try:
            arg = os.path.relpath(arg, cwd)
        except ValueError:
            pass
        if arg.startswith(".." + os.sep + "..") or len(arg) > 60:
            arg = Path(arg).name
    if "\n" in arg:
        return "<inline tagger>"
    return f"'{arg}'" if (" " in arg or '"' in arg) else arg


STEPS = {1: "step1_record_and_scrub", 2: "step2_tag", 3: "step3_review", 4: "step4_postmortem",
         5: "step5_ask_the_past", 6: "step6_hint", 7: "step7_automate", 8: "step8_dashboard"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="where outputs go (default data/private/cli-demo/)")
    parser.add_argument("--auto", action="store_true", help="run without pausing")
    parser.add_argument("--only", nargs="+", type=int, choices=sorted(STEPS), metavar="N", help="run only these steps")
    args = parser.parse_args()

    if os.name == "nt":
        os.system("")  # turns on ANSI colours in the Windows console
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    repo = REPO
    if args.out.exists():
        shutil.rmtree(args.out)
    args.out.mkdir(parents=True)

    demo = Demo(repo, args.out.resolve(), args.auto)
    wanted = set(args.only or STEPS) | {1}
    if any(n >= 3 for n in wanted):
        wanted.add(2)  # later steps read the session step 2 tags
    for n in sorted(wanted):
        getattr(demo, STEPS[n])()
    print(f"\n{BOLD}{GREEN}Done.{RESET} Everything ran on synthetic data with no model. Outputs: {demo.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
