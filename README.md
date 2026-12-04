# AutoDocs (Fall 2026)

AutoDocs records what you do in a terminal and turns it into documentation. It takes a session (live, or an existing asciinema `.cast`), scrubs secrets from it before anything is stored, labels each step, and produces Bash scripts, Dockerfiles, post-mortems and a searchable history of what worked.

It is a CSC398 project by six students, for the Linux Foundation and Human Feedback Foundation, with mentors Julia Longtin and Arthur Wolf.

**Want to see it first?** The [feature tour](https://claude.ai/artifact/673yx8Afe55VAgZLWZebHX) has a short clip of each of the 24 features, recorded from the running app on made-up data.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/09-dark-session-steps.png">
  <img src="docs/images/01-session-steps.png" alt="The dashboard on a synthetic nginx session: the trail from Recorded to Documents, the steps with two mistakes and their fixes, and one failed step open with its output, its tags and the review button" width="900">
</picture>

**Grading this?** Follow the [grading guide](docs/GRADING.md): run, test and deploy steps, and what we promised against what we built. To ask Claude or ChatGPT questions about the project, follow the [TA guide](docs/TA-GUIDE.md).

## Contents

- [What it does](#what-it-does)
- [How it works](#how-it-works)
- [Install](#install)
- [Check it end to end](#check-it-end-to-end)
- [Using it](#using-it)
- [Ask Claude or ChatGPT about the project](#ask-claude-or-chatgpt-about-the-project)
- [Deploy](#deploy)
- [Configuration](#configuration)
- [Repository layout](#repository-layout)
- [Team and contributions](#team-and-contributions)
- [Known limits](#known-limits)
- [Making a change](#making-a-change)
- [Running every test](#running-every-test)
- [Troubleshooting](#troubleshooting)
- [More documents](#more-documents)
- [Safety rules](#safety-rules)

## What it does

| Feature | What you get | Details |
|---|---|---|
| Capture | Record a bash or zsh session live, or import a `.cast` file | [capture/](capture/README.md) |
| Scrubbing | Passwords, tokens and personal details become placeholders such as `<PASSWORD_1>` before storage | [KAN-4](docs/KAN-4-scrubbing.md) |
| File edits | Which files a command changed, as diffs | [KAN-3](docs/KAN-3-file-edit.md) |
| Tagging | Goal, tool, result and mistake for each step, from rules or a local model | [understanding/](understanding/README.md) |
| Human review | A person accepts or corrects tags; the original tags are kept | [web/](web/README.md) |
| Artifacts | Bash script, Dockerfile, incident post-mortem, training records | [artifacts/](artifacts/README.md) |
| Search and Q&A | "How did I fix this before?", file history, runbooks, over sessions and documents | [knowledge/](knowledge/README.md) |
| Terminal hints | One line after a failure that was fixed before | [KAN-20](docs/KAN-20-copilot.md) |
| Model router | Routes every chat-model call to a local model by default; cloud is off unless allowed | [KAN-9](docs/KAN-9-llm-router.md) |
| Dashboard | All of the above in a browser, on your own machine | [web/](web/README.md) |
| MCP servers | Ask an AI assistant about your sessions, or about this project | [knowledge/](knowledge/README.md), [TA guide](docs/TA-GUIDE.md) |

All screenshots are from the synthetic sample sessions in `data/samples/schema_v1_sessions`.

| Graphs: each mistake linked to its fix | Graphs: timeline, goals, tools and mistakes |
|---|---|
| <img src="docs/images/02-session-graphs.png" alt="Event graph: commands in order, two mistakes and the two steps that fixed them, joined by dashed links" width="440"> | <img src="docs/images/02b-session-timeline.png" alt="Timeline of the session with mistakes in red and fixes in green, a goal map, steps per tool and mistakes by category" width="440"> |
| **Documents: a Bash script** | **Documents: a post-mortem** |
| <img src="docs/images/03-documents-script.png" alt="A Bash script generated from the session, with a download button" width="440"> | <img src="docs/images/04-documents-postmortem.png" alt="A post-mortem generated from the session's mistake and fix" width="440"> |
| **Search over sessions and documents** | **The demo checks, run from Settings** |
| <img src="docs/images/05-search-nginx.png" alt="Search results for nginx: commands from two sessions and two runbook documents" width="440"> | <img src="docs/images/08-settings-system-checks.png" alt="Settings, System: the demo checks, 12 passed, 1 skipped, 0 failed" width="440"> |

Three more, from a dashboard and a terminal on a synthetic store:

**Sessions.** Record a terminal or add a `.cast` file; every session shows how far it has come and what to do next.

![The Sessions page: Record your terminal, Add a recording, and the list of sessions](docs/screenshots/sessions.png)

**A recorded terminal.** The bottom row says that it is being recorded, how many commands so far and how many values were hidden. The line itself is never part of the recording.

![A terminal with the AutoDocs status line on its bottom row](docs/screenshots/status-line.png)

**Asking about a session.** The answer comes from the scrubbed session and lists the steps it used.

![The Ask panel answering why a command failed, with its evidence](docs/screenshots/ask.png)

## How it works

```mermaid
flowchart LR
  A["Live terminal or .cast file"] --> B["Capture and scrub"]
  B --> C[("Session store")]
  C --> D["Tag steps"]
  D --> E["Person reviews tags"]
  E --> F["Script, Dockerfile, post-mortem"]
  E --> H["Training records"]
  C --> G["Search, hints, MCP"]
  D -.-> R["Model router"]
  G -.-> R
```

A session is one `.events.jsonl` file in the format defined in [contracts/](contracts/README.md). Every stage reads and writes that format, so each can be run on its own. Models are optional: with none running, tagging uses rules, search still works, and scripts, Dockerfiles and post-mortems come from deterministic code.

## Install

You need Linux or macOS (or WSL), Python 3.11 or newer, git and bash. Python 3.15 does not work yet: `fastembed` needs `onnxruntime`, which pip cannot find for 3.15. If `python3 --version` shows 3.15, use `python3.12` in the first line below (CI uses 3.12). From a clone of this repository, one venv holds every folder's requirements:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r capture/requirements.txt -r understanding/requirements.txt -r runtime/requirements.txt -r artifacts/requirements.txt -r knowledge/requirements.txt
```

Commands run from the repo root unless they `cd` somewhere. Try it on the sample recording: import it (capture scrubs it on the way in), search it, and turn it into a script.

```bash
python -m capture.live import data/samples/golden/nginx-fix.cast -o runs/nginx-fix.events.jsonl --source sample --consent synthetic --license CC0-1.0
(cd knowledge && python -m sessions.tools --sessions ../runs search "nginx -t")
python -m artifacts.generate script runs/nginx-fix.events.jsonl -o runs/nginx-fix.sh
```

Without `-o`, the import puts the session in the session store (`~/.autodocs/sessions`). `python -m capture.live list` then shows it with its id, and `artifacts.generate`, `artifacts.postmortem` and `understanding.review` take that id in place of a path, or the newest session when none is given (KAN-166, KAN-169).

Each folder's README covers the rest: live capture, the model router, the MCP server, the dashboard. To keep the router, dashboard and MCP server running as services, use the docker-compose stack in [deploy/](deploy/). `evals/install/clean_install.sh` runs exactly these two blocks in a fresh `python:3.12` container every week (KAN-142), so if a step here stops working, that run fails.

### Windows without WSL

Importing a recording, the dashboard and the project MCP server also run on native Windows. Live capture needs Git Bash, and the full test suite is meant for Linux, macOS or WSL.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r capture/requirements.txt -r understanding/requirements.txt -r runtime/requirements.txt -r artifacts/requirements.txt -r knowledge/requirements.txt
python -m capture.live import data/samples/golden/nginx-fix.cast -o runs/nginx-fix.events.jsonl --source sample --consent synthetic --license CC0-1.0
python -m web.dashboard --sessions data/samples/schema_v1_sessions --docs data/samples/docs
```

## Check it end to end

After installing, from the repo root with the venv active. No model, GPU, API key or Docker is needed. All data is synthetic.

**1. Run the demo check.** It runs every stage on this checkout and prints one line for each.

```bash
python -m evals.demo
```

Expected: `12 passed, 1 skipped, 0 failed`. The skip (B3) needs the optional routing classifier. What each line proves:

| Step | Proves |
|---|---|
| B1 | Sessions can be listed |
| B2 | 84 planted secrets in 15 recordings, 0 left after scrubbing |
| B4, E4, E6 | Past fixes, file history, runbooks and questions are answered with their sources |
| B5 | Tagging is scored by the benchmark |
| E1 | A recording becomes a scrubbed, tagged session |
| E2 | A mistake becomes a post-mortem with citations |
| E3 | Two runs of one task become one procedure, a script and a Dockerfile |
| E5 | A repeated failure gets a hint, an unknown one gets none |
| E7 | A person can review tags |
| E8 | The dashboard lists sessions and links search results to steps |

**2. Open the dashboard** on the sample sessions, then go to http://127.0.0.1:8398.

```bash
python -m web.dashboard --sessions data/samples/schema_v1_sessions --docs data/samples/docs
```

Open a session, look at **Steps** and **Graphs**, then search for `nginx`. These samples are inside the repo, so recording and importing are refused there.

**3. Try the whole flow on your own store.** Stop the dashboard, run `python -m web.dashboard`, and on **Sessions** add the bundled sample recording. When it is tagged, review a step (enter a handle, press **Tags are right**), then open **Documents** and generate a script. Documents are refused until someone has reviewed the session; that is deliberate.

**4. Run each output from the command line.**

```bash
python -m artifacts.generate dockerfile data/samples/schema_v1_sessions/mock-python-venv.events.jsonl --base python:3.12-slim
python -m artifacts.postmortem data/samples/schema_v1_sessions/mock-nginx-port.events.jsonl
(cd knowledge && python -m sessions.tools fix "Peer authentication failed for user")
```

Generated scripts are never executed by AutoDocs. Read one before running it; `DRY_RUN=1` prints its steps.

**5. Run the tests**: [Running every test](#running-every-test). **6. Deploy it**: [Deploy](#deploy).

## Using it

| Task | Command (repo root, venv active) |
|---|---|
| Record live (bash or zsh) | `eval "$(python -m capture.live start --dir runs/s1 --source S --consent C --license L)"` |
| Stop recording | `python -m capture.live stop --dir runs/s1` |
| Import a recording | `python -m capture.live import old.cast -o old.events.jsonl --source S --consent C --license L` |
| List sessions | `python -m capture.live list` |
| Review tags | the dashboard, or `python -m understanding.review --help` |
| Generate a script | `python -m artifacts.generate script runs/nginx-fix.events.jsonl -o runs/nginx-fix.sh` |
| Search past sessions | `(cd knowledge && python -m sessions.tools --sessions ../runs search "nginx -t")` |
| Dashboard | `python -m web.dashboard` |

Replace `S`, `C` and `L` with the recording's source, consent and license. Serving the models is in [runtime/](runtime/README.md), terminal hints and the knowledge MCP server in [knowledge/](knowledge/README.md).

## Ask Claude or ChatGPT about the project

The repo has an MCP server that answers from this manual and from the real scrubber. From the repo root after installing, for Claude Code:

```bash
claude mcp add autodocs --env PYTHONPATH="$PWD" -- "$PWD/.venv/bin/python" -m capture.ask_autodocs
```

and for ChatGPT through Codex:

```bash
codex mcp add autodocs --env PYTHONPATH="$PWD" -- "$PWD/.venv/bin/python" -m capture.ask_autodocs
```

The [TA guide](docs/TA-GUIDE.md) covers a smaller install, Windows, the desktop apps, questions to try and troubleshooting. Tool reference: [docs/ask-autodocs-mcp.md](docs/ask-autodocs-mcp.md).

## Deploy

The router, dashboard and knowledge MCP server run as one Docker Compose stack on one machine. You need Docker with Compose v2.24 or newer.

```bash
cp .env.example .env
mkdir -m 700 -p ~/.config/autodocs
mkdir -m 700 -p ~/.autodocs/sessions
docker compose up -d --build
docker compose ps
```

Every service should reach `healthy`. The first start downloads an embedding model of about 130 MB; set `AUTODOCS_EMBEDDER=hash` in `.env` to skip it. Stop with `docker compose down`.

| Service | Address |
|---|---|
| Dashboard | http://127.0.0.1:8398 |
| Model router | http://127.0.0.1:8000/health |
| Knowledge MCP | http://127.0.0.1:8765/mcp |

Everything is published on 127.0.0.1 only. No model is served by default, so the router answers `/health` but returns 502 to chat calls. Serving Phi-4 on CPU takes an 8.9 GB download and, for both model profiles, at least 24 GB of memory: see [deploy/](deploy/README.md), which also covers security, settings and what has been verified. Live capture runs on the host, not in a container, because it hooks your shell.

## Configuration

There is nothing to configure for the steps above. Copying `.env.example` to `.env` changes nothing until you uncomment a line. The settings you are most likely to want:

| Variable | Default | What it does |
|---|---|---|
| `AUTODOCS_SESSIONS` | `~/.autodocs/sessions` | Where sessions are stored |
| `ROUTER_URL` | `http://localhost:8000` | The model router every model call goes through |
| `LOCAL_BASE_URL`, `LOCAL_MODEL` | `http://localhost:8080/v1`, `phi-4-q4_k_m` | The local model server (any OpenAI-compatible one) |
| `CLOUD_ALLOWED` | `false` | Whether anything may go to a cloud model; also needs `CLOUD_BASE_URL` and `CLOUD_MODEL` |
| `AUTODOCS_EMBEDDER` | `bge-small` in Compose | `hash` is offline keyword search |

Every setting is in [.env.example](.env.example), and every port in [docs/KAN-133-settings-and-ports.md](docs/KAN-133-settings-and-ports.md).

## Repository layout

| Folder | What it's for | Jira |
|---|---|---|
| [contracts/](contracts/) | Groups 1 + 2 · the shared event format: terminal events, file edits, corrections, training records | KAN-21 |
| [capture/](capture/) | Group 1 · Capture & Privacy | KAN-2, KAN-3, KAN-4 |
| [understanding/](understanding/) | Group 2 · Live Understanding | KAN-5, KAN-6, KAN-7 |
| [runtime/](runtime/) | Group 3 · Model Runtime | KAN-8, KAN-9, KAN-10, KAN-104 |
| [evals/](evals/) | Group 4 · Evals & Learning Loop | KAN-11, KAN-12, KAN-13 |
| [artifacts/](artifacts/) | Group 5 · Artifact Generation | KAN-14, KAN-15, KAN-16 |
| [knowledge/](knowledge/) | Group 6 · Knowledge & Assistance | KAN-17, KAN-18, KAN-19, KAN-20 |
| [web/](web/) | Shared · browser dashboard | KAN-23 |
| [deploy/](deploy/) | Shared · the docker-compose stack: router, dashboard, knowledge MCP | KAN-51 |
| [docs/](docs/) | One design doc per Jira item | - |
| [data/samples/](data/samples/) | Small fake or scrubbed test data only | - |

Each group sets up its own folder however it likes, with its own README and requirements file; the event format lives only in contracts/. Tasks are tracked in Jira under project key KAN.

## Team and contributions

Areas are as listed in the [system card](docs/KAN-116-ethics-system-card.md) (22 Oct 2026). Folders are the code folders with the most file changes in each author's non-merge commits, so they show where work landed and not how much.

| Member | Git author | Area | Code folders most changed |
|---|---|---|---|
| Alex Gu | `alextgu` | Project lead; Capture and Privacy | `capture/`, `evals/`, `web/`, `knowledge/` |
| Danny Helou | `DannyHelou` | Artifact Generation | `runtime/`, `web/`, `evals/` |
| Richelle Hoang | `richellehoang05` | Live Understanding | `understanding/`, `evals/` |
| Jack Le | `notjackl3` | Evals and Learning Loop | `evals/`, `understanding/`, `runtime/`, `web/` |
| Nathan Nguyen | `pyturtle` | Knowledge and Assistance | `runtime/`, `knowledge/`, `web/`, `capture/` |
| Phineas Truong | `phintruong` | Model Runtime | `capture/`, `web/`, `understanding/`, `evals/`, `artifacts/` |

To check from a clone:

```bash
git shortlog -sn --no-merges
git log --no-merges --author="phintruong\|Phineas" --stat
```

Commit counts do not measure pairing, review, labelling or writing. The longer draft, with Jira tickets, is section 8 of the [paper](docs/paper/final-paper.md).

## Known limits

- **Scrubbing is not perfect.** A plain value with no keyword, prompt or known format (`./deploy summer2024`) is kept. Gaps are listed in [KAN-4](docs/KAN-4-scrubbing.md).
- **Most measured results are synthetic.** Tagging on real recordings was scored on 4 labelled sessions, with 2 in the test split, so that result is provisional.
- **Phi-4 was not timed on lab hardware**, and no fine-tuned candidate model was chosen.
- **Imported recordings hold no exit status**, so whether a step worked is read from its output.
- **Written answers need a model.** Without one, Q&A returns search results with sources.
- **Remote shells** (`ssh`) are not captured on the remote side.

The full list is under Gaps in the [M4 package](docs/handover/M4-package.md).

## Making a change

1. Create a branch named after the Jira ticket, e.g. `KAN-86-idr-index`.
2. Open a pull request into `main`.
3. CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs every folder's tests and a Gitleaks secret scan on the pull request; a red check must be fixed before merging.
4. **Run the CI checks yourself too.** GitHub Actions runs on every pull request again since 1 Dec 2026 (from 16 to 30 Nov no job could start). Before you push, run the same checks with `bash evals/install/ci_local.sh` and paste the block it prints into the pull request. The pull request template has a place for it, and [AGENTS.md](AGENTS.md) tells coding agents to do the same. Whoever merges runs it again on the merge result. Details: [docs/KAN-22-testing-and-ci.md](docs/KAN-22-testing-and-ci.md).

Nobody pushes straight to `main`.

## Running every test

One venv and one command, from the repo root (Python 3.11 or newer):

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest            # every folder; add a folder name, e.g. `capture`, to run one
```

On Windows the venv's Python is `.venv\Scripts\python`. CI runs the same command one folder per job. Tests that need zsh, GNU `patch` or Docker skip when those are missing. Details: [docs/KAN-22-testing-and-ci.md](docs/KAN-22-testing-and-ci.md).

On the course repository the Gitleaks job is red: `gitleaks-action` asks for a paid license when the repository belongs to an organization, and none is set there. It stops before scanning. In the run for the 2 Dec 2026 merge of PR #183, every other CI job that ran passed.

## Troubleshooting

| You see | Do |
|---|---|
| `ResolutionImpossible` or no `onnxruntime` when installing | Python 3.15. Make the venv with `python3.12` |
| `No module named capture` (or `web`, `artifacts`) | Run from the repo root with the venv active |
| `No module named sessions` | Those commands run from `knowledge/` |
| Port 8398, 8000 or 8765 in use | Stop the other copy (`docker compose down`), or pass `--port` to the dashboard |
| Documents tab refuses a session | Review at least one step first |
| Dashboard will not add a recording | It was started on the sample folder; start it without `--sessions` |
| Router returns 502 to chat calls | No local model is running. Expected by default |
| Generated script fails on Windows | Scripts are Bash and for Linux; use WSL or a container |
| Test failures on macOS | See [KNOWN_MACOS_TEST_FAILURES.md](docs/KNOWN_MACOS_TEST_FAILURES.md) |

## More documents

| Document | What it is |
|---|---|
| [docs/GRADING.md](docs/GRADING.md) | Run, test, deploy and check the project |
| [docs/TA-GUIDE.md](docs/TA-GUIDE.md) | Connect Claude or ChatGPT to the project manual |
| [docs/handover/M4-package.md](docs/handover/M4-package.md) | Handover index: documents, results and gaps |
| [docs/paper/final-paper.md](docs/paper/final-paper.md) | Final paper draft |
| [docs/KAN-119-handover-rehearsal.md](docs/KAN-119-handover-rehearsal.md) | Timed install rehearsal from a clean clone |
| [docs/KAN-116-ethics-system-card.md](docs/KAN-116-ethics-system-card.md) | Ethics system card |
| [docs/](docs/README.md) | Design docs, one for each Jira item |

## Safety rules

1. **No real data in git.** Recordings come from real customer deployments; only fake or scrubbed samples go in `data/samples/`. The mentors gave us permission to use all the recordings they gave us ([KAN-101](docs/KAN-101-access-request.md)). That permission is to use them, not to commit them: they hold typed passwords and host names, so they stay under the git-ignored `data/private/`.
2. **No secrets in git.** Keys go in `.env`, which is gitignored; `.env.example` lists every setting with its default and no real values. The one port table is [docs/KAN-133-settings-and-ports.md](docs/KAN-133-settings-and-ports.md).
3. **No model weights or other large files.** They go on Hugging Face or the mentors' storage.
4. **If git ignores a file you want to commit, ask before changing `.gitignore`.**
5. **If a secret does get pushed, change it right away.** Deleting the file doesn't remove it from history.
