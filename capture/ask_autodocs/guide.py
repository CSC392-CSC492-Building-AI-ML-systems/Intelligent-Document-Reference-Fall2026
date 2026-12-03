"""How to use autodocs, task by task, for ``project_guide`` and the ``how_do_i`` prompt.

Every command here is copied exactly from the doc it cites, and ``tests/test_guide.py`` fails when a doc no
longer holds it, so the guide cannot drift from the READMEs. Change a command in its README first, then here.
"""

from __future__ import annotations

import re

from .checks import CheckError
from .docs import _terms

OVERVIEW = (
    "autodocs records what you do in a terminal and turns it into documentation. The flow: record a session "
    "(live, or import an asciinema .cast) -> capture scrubs secrets and personal details on the way in -> a tagger "
    "labels each step (goal, tool, result, mistake) -> a person reviews the tags on the dashboard -> generate a "
    "Bash script, a Dockerfile or a post-mortem from the reviewed session -> search every past session "
    "('how did I fix this before?'), from the dashboard, the command line or Claude over MCP. "
    "Most people start with the dashboard: install, then `python -m web.dashboard`, then open http://127.0.0.1:8398."
)

# Each task: id, what it is for, the words people use for it, ordered steps, and the docs to read for more.
# A step's `run` commands are run from `cwd` (the repo root unless it says otherwise).
TASKS: list[dict] = [
    {
        "id": "install",
        "task": "Install autodocs",
        "words": "install setup set up requirements venv get started first time",
        "steps": [
            {"do": "You need Linux or macOS (or WSL), Python 3.11 or newer, git and bash. From a clone of the repo, "
                   "make one venv and install every folder's requirements into it.",
             "run": ["python3 -m venv .venv",
                     ". .venv/bin/activate",
                     "pip install -r capture/requirements.txt -r understanding/requirements.txt -r runtime/requirements.txt -r artifacts/requirements.txt -r knowledge/requirements.txt"],
             "doc": "README.md"},
        ],
        "read_more": ["README.md"],
    },
    {
        "id": "try_sample",
        "task": "Try the whole flow on the bundled sample recording",
        "words": "try demo sample example quick start tutorial walkthrough first",
        "steps": [
            {"do": "Import the sample recording. Capture scrubs it on the way in.",
             "run": ["python -m capture.live import data/samples/golden/nginx-fix.cast -o runs/nginx-fix.events.jsonl --source sample --consent synthetic --license CC0-1.0"],
             "doc": "README.md"},
            {"do": "Search it.",
             "run": ['(cd knowledge && python -m sessions.tools --sessions ../runs search "nginx -t")'],
             "doc": "README.md"},
            {"do": "Turn it into a Bash script.",
             "run": ["python -m artifacts.generate script runs/nginx-fix.events.jsonl -o runs/nginx-fix.sh"],
             "doc": "README.md"},
        ],
        "read_more": ["README.md"],
    },
    {
        "id": "dashboard",
        "task": "Open the dashboard (the browser app)",
        "words": "dashboard web ui browser app open start run screen page site gui",
        "steps": [
            {"do": "Start it, then open http://127.0.0.1:8398. Without --sessions it uses the session store "
                   "(~/.autodocs/sessions).",
             "run": ["python -m web.dashboard"],
             "doc": "web/README.md"},
            {"do": "To also offer .cast recordings from a folder on the Sessions page:",
             "run": ["python -m web.dashboard --recordings ~/casts"],
             "doc": "web/README.md"},
            {"do": "To look around with the sample sessions and sample documents instead:",
             "run": ["python -m web.dashboard --sessions data/samples/schema_v1_sessions --docs data/samples/docs"],
             "doc": "web/README.md"},
        ],
        "notes": ["Search needs pydantic (pip install -r knowledge/requirements.txt); the other screens work without it.",
                  "Screens: Sessions (add a recording), Capture (record live), a session's Steps / Graphs / Documents, "
                  "Search, Privacy, System."],
        "read_more": ["web/README.md"],
    },
    {
        "id": "record_live",
        "task": "Record a terminal session live",
        "words": "record capture live terminal session start stop hooks shell bash zsh",
        "steps": [
            {"do": "Easiest: on the dashboard's Capture page press Start recording, work in the terminal it opens, "
                   "then press Stop and save.", "doc": "web/README.md"},
            {"do": "Or from your own shell: start loads the capture hooks into it; work; then stop. Replace S, C and L "
                   "with the source, consent and license of the recording.",
             "run": ['eval "$(python -m capture.live start --dir runs/s1 --source S --consent C --license L)"',
                     "python -m capture.live stop --dir runs/s1"],
             "doc": "capture/README.md"},
        ],
        "notes": ["Secrets are scrubbed before anything is written. To check whether a particular command's secret "
                  "would be hidden, use the check_command tool."],
        "read_more": ["capture/README.md", "docs/KAN-2-live-capture.md"],
    },
    {
        "id": "import_cast",
        "task": "Import an existing asciinema .cast recording",
        "words": "import cast asciinema recording file upload add existing old",
        "steps": [
            {"do": "On the dashboard: Sessions page, choose or drop the .cast file, then press Add recording.",
             "doc": "web/README.md"},
            {"do": "Or on the command line (scrubbed on the way in):",
             "run": ["python -m capture.live import old.cast -o old.events.jsonl --source S --consent C --license L"],
             "doc": "capture/README.md"},
        ],
        "read_more": ["capture/README.md"],
    },
    {
        "id": "review_tags",
        "task": "Tag a session's steps and review the tags",
        "words": "tag tags tagging label annotate review correct correction accept mistake steps",
        "steps": [
            {"do": "Open the session on the dashboard. If it has no tags yet, press Tag with rules, or Tag with the "
                   "local model (shown when the model router answers).", "doc": "web/README.md"},
            {"do": "On the Steps tab, pick a step, check its tags, enter your handle and press Tags are right, or "
                   "open Change a tag to correct one. Corrections are added to the session file; the tagger's own "
                   "tags are kept.", "doc": "web/README.md"},
        ],
        "notes": ["Documents can only be generated from a session someone has reviewed (at least one correction or accept)."],
        "read_more": ["web/README.md", "understanding/README.md"],
    },
    {
        "id": "generate",
        "task": "Generate a script, Dockerfile or post-mortem from a session",
        "words": "generate script bash dockerfile docker postmortem post-mortem incident document documentation artifact export training",
        "steps": [
            {"do": "On the dashboard: the session's Documents tab. Pick one, preview it, download it. It refuses "
                   "sessions that were not scrubbed or not reviewed.", "doc": "web/README.md"},
            {"do": "Or on the command line, a Bash script:",
             "run": ["python -m artifacts.generate script runs/nginx-fix.events.jsonl -o runs/nginx-fix.sh"],
             "doc": "README.md"},
            {"do": "A Dockerfile:",
             "run": ["python -m artifacts.generate dockerfile data/samples/schema_v1_sessions/mock-python-venv.events.jsonl --base python:3.12-slim"],
             "doc": "docs/KAN-14-automation.md"},
            {"do": "A post-mortem of the session's incidents:",
             "run": ["python -m artifacts.postmortem S.events.jsonl [-o pm.md] [--json]"],
             "doc": "docs/handover-analysis.md"},
        ],
        "notes": ["Nothing generated is executed."],
        "read_more": ["artifacts/README.md", "docs/handover-analysis.md"],
    },
    {
        "id": "search_past",
        "task": "Search past sessions: how did I fix this before, runbooks, file history",
        "words": "search find past previous before fix fixed how did i error runbook history knowledge ask question",
        "steps": [
            {"do": "On the dashboard: Search (Ask) across every session and document, or Browse records.",
             "doc": "web/README.md"},
            {"do": "Or from the knowledge/ folder on the command line. Without --sessions these read the session "
                   "store, or the mock sessions if it does not exist yet.",
             "cwd": "knowledge",
             "run": ['python -m sessions.tools fix "Peer authentication failed for user"',
                     'python -m sessions.tools search "nginx certificate" -k 3',
                     'python -m sessions.tools runbook "Deploy nginx with TLS" --no-model',
                     "python -m sessions.tools --sessions runs/ history /etc/nginx/sites-available/default"],
             "doc": "knowledge/README.md"},
        ],
        "read_more": ["knowledge/README.md"],
    },
    {
        "id": "connect_claude",
        "task": "Connect Claude (Claude Code or Claude Desktop) to autodocs",
        "words": "claude mcp connect server client desktop code agent tools",
        "steps": [
            {"do": "This server (scrubber checks and the project docs), from the repo root:",
             "run": ['claude mcp add autodocs --env PYTHONPATH="$PWD" -- "$PWD/.venv/bin/python" -m capture.ask_autodocs'],
             "doc": "docs/ask-autodocs-mcp.md"},
            {"do": "The knowledge server (search your recorded sessions and documents from Claude), from the repo root:",
             "run": ['claude mcp add autodocs --env PYTHONPATH="$PWD/knowledge" -- "$PWD/knowledge/.venv/bin/python" -m agent.server --sessions "$PWD/runs" "$HOME/notes"'],
             "doc": "knowledge/README.md"},
        ],
        "notes": ["Both examples use the name 'autodocs': give one of them another name if you add both.",
                  "On Windows the venv's Python is .venv\\Scripts\\python.exe."],
        "read_more": ["docs/TA-GUIDE.md", "docs/ask-autodocs-mcp.md", "knowledge/README.md"],
    },
    {
        "id": "run_stack",
        "task": "Run the router, dashboard and knowledge server as services (Docker)",
        "words": "docker compose deploy services stack server run background production router",
        "steps": [
            {"do": "Needs Docker with Compose v2.24 or newer. The dashboard is then at http://127.0.0.1:8398/, the "
                   "router at :8000 and the knowledge MCP at http://127.0.0.1:8765/mcp.",
             "run": ["cp .env.example .env",
                     "mkdir -m 700 -p ~/.config/autodocs",
                     "mkdir -m 700 -p ~/.autodocs/sessions",
                     "docker compose up -d --build",
                     "docker compose ps"],
             "doc": "deploy/README.md"},
        ],
        "notes": ["Stop with docker compose down."],
        "read_more": ["deploy/README.md"],
    },
    {
        "id": "check_scrubbing",
        "task": "Check what gets scrubbed (secrets, passwords, personal details)",
        "words": "scrub scrubbing secret secrets password passwords hide hidden privacy pii redact wifi token key",
        "steps": [
            {"do": "For one command, call this server's check_command tool: it runs the real scrubber and says what "
                   "would be hidden and what would stay visible."},
            {"do": "To scrub a whole .cast file:",
             "run": ["python -m capture.scrubbing in.cast -o out.cast --source S --consent C --license L"],
             "doc": "capture/README.md"},
            {"do": "Always-scrubbed terms (customer or project names) are set on the dashboard's Privacy page.",
             "doc": "web/README.md"},
        ],
        "read_more": ["docs/KAN-4-scrubbing.md"],
    },
    {
        "id": "test_and_contribute",
        "task": "Run the tests and open a pull request",
        "words": "test tests pytest ci contribute pull request pr branch commit change",
        "steps": [
            {"do": "Every test, from the repo root:",
             "run": [".venv/bin/python -m pytest"],
             "doc": "README.md"},
            {"do": "Branch named after the Jira ticket (KAN-<number>-<short-name>). Before opening the pull request, "
                   "run the local CI and paste the block it prints into the pull request.",
             "run": ["bash evals/install/ci_local.sh"],
             "doc": "AGENTS.md"},
        ],
        "notes": ["Nobody pushes to main. No recordings, secrets or model weights in git."],
        "read_more": ["AGENTS.md", "README.md"],
    },
]

_BY_ID = {t["id"]: t for t in TASKS}


def _score(task: dict, terms: list[str]) -> float:
    words = set(_terms(task["words"] + " " + task["task"]))
    return sum(2.0 if t in words else (1.0 if any(w.startswith(t) or t.startswith(w) for w in words if len(w) > 3 and len(t) > 3) else 0.0)
               for t in terms)


def project_guide(task: str = "") -> dict:
    """With no task: the overview and the list of tasks. With a task id or a few words: that task's steps,
    plus the next best matches."""
    menu = [{"id": t["id"], "task": t["task"]} for t in TASKS]
    task = (task or "").strip()
    if not task:
        return {"overview": OVERVIEW, "tasks": menu,
                "notice": "Call project_guide(task=<id or a few words>) for exact steps. Each step cites its doc."}
    pick = _BY_ID.get(task.lower().replace("-", "_").replace(" ", "_"))
    ranked: list[tuple[float, dict]] = []
    if pick is None:
        terms = _terms(task)
        if not terms:
            raise CheckError("task needs at least one word")
        ranked = sorted(((s, t) for t in TASKS if (s := _score(t, terms)) > 0), key=lambda x: -x[0])
        if not ranked:
            return {"overview": OVERVIEW, "tasks": menu, "matched": None,
                    "notice": "No task in the guide matches. Pick one from tasks, or call search_docs."}
        pick = ranked[0][1]
    top = ranked[0][0] if ranked else 0.0  # a related task must fit about as well, not share one word ("open")
    also = [{"id": t["id"], "task": t["task"]} for sc, t in ranked[1:3] if sc > max(2.0, top / 2)]
    return {"matched": pick["id"], "task": pick["task"], "steps": pick["steps"], "notes": pick.get("notes", []),
            "read_more": pick["read_more"], "also_relevant": also,
            "notice": "Give the commands exactly as written and cite the doc each step names. Commands run from the "
                      "repo root unless a step has cwd. For anything the steps don't cover, read_doc the read_more docs."}


def match(query: str) -> dict | None:
    """The guide task a search query is about, if it clearly is one (two or more of its words fit)."""
    terms = _terms(query or "")
    best = max(((_score(t, terms), t) for t in TASKS), key=lambda x: x[0], default=(0.0, None))
    return {"id": best[1]["id"], "task": best[1]["task"]} if best[1] and best[0] >= 4 else None


def commands() -> list[tuple[str, str]]:
    """(doc, command) for every command in the guide: what the drift test checks."""
    return [(s["doc"], c) for t in TASKS for s in t["steps"] for c in s.get("run", [])]


def normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()
