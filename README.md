# AutoDocs (Fall 2026)

AutoDocs captures terminal sessions and turns them into docs, scripts and searchable knowledge. It is a CSC398 project built by six students, split into six groups that each own a folder below, plus a shared contract and dashboard. Tasks are tracked in Jira under project key KAN.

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

Each group sets up its own folder however it likes, with its own README and requirements file; the event format lives only in contracts/.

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

## Making a change

1. Create a branch named after the Jira ticket, e.g. `KAN-86-idr-index`.
2. Open a pull request into `main`.
3. CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs every folder's tests and a Gitleaks secret scan on the pull request; a red check must be fixed before merging.
4. **Run the CI checks yourself too.** GitHub Actions runs on every pull request again since 1 Dec 2026 (from 16 to 30 Nov no job could start). Before you push, run the same checks with `bash evals/install/ci_local.sh` and paste the block it prints into the pull request. The pull request template has a place for it, and [AGENTS.md](AGENTS.md) tells coding agents to do the same. Whoever merges runs it again on the merge result. Details: [docs/KAN-22-testing-and-ci.md](docs/KAN-22-testing-and-ci.md).

## Running every test

One venv and one command, from the repo root (Python 3.11 or newer):

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest            # every folder; add a folder name, e.g. `capture`, to run one
```

On Windows the venv's Python is `.venv\Scripts\python`. CI runs the same command one folder per job. Tests that need zsh, GNU `patch` or Docker skip when those are missing. Details: [docs/KAN-22-testing-and-ci.md](docs/KAN-22-testing-and-ci.md).

Final paper draft (numbers cite committed result files; author list still open):
[docs/paper/final-paper.md](docs/paper/final-paper.md) · M4 handover index
[docs/handover/M4-package.md](docs/handover/M4-package.md).

Nobody pushes straight to `main`.

## Safety rules

1. **No real data in git.** Recordings come from real customer deployments; only fake or scrubbed samples go in `data/samples/`.
2. **No secrets in git.** Keys go in `.env`, which is gitignored; `.env.example` lists every setting with its default and no real values. The one port table is [docs/KAN-133-settings-and-ports.md](docs/KAN-133-settings-and-ports.md).
3. **No model weights or other large files.** They go on Hugging Face or the mentors' storage.
4. **If git ignores a file you want to commit, ask before changing `.gitignore`.**
5. **If a secret does get pushed, change it right away.** Deleting the file doesn't remove it from history.
