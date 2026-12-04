# Grading guide

How to run, test and check AutoDocs. Nothing here needs an account, API key, GPU, model download or access from us. The repository is public and all sample data is synthetic.

| Time | What | Needs |
|---|---|---|
| 1 to 3 min | [1. Run the whole pipeline](#1-run-the-whole-pipeline) | Docker |
| 10 min | [2. Use the product](#2-use-the-product) | Docker |
| 5 min | [3. Record your own terminal](#3-record-your-own-terminal) | Docker |
| 6 to 10 min | [4. Run every test](#4-run-every-test) | Docker |
| 5 min | [5. Ask an AI about the project](#5-ask-an-ai-about-the-project) | Claude or ChatGPT |
| reading | [6. Promised and built](#6-promised-and-built), [7. Disclosures](#7-disclosures) | - |

No Docker? Use the [README install](../README.md#install) (Linux, macOS or WSL), then run the same Python commands.

## 1. Run the whole pipeline

On Windows, macOS or Linux. No clone needed.

```bash
docker run --rm python:3.12 sh -c "git clone -q https://github.com/CSC392-CSC492-Building-AI-ML-systems/Intelligent-Document-Reference-Fall2026.git /app && cd /app && pip install -q -r requirements-dev.txt && python -m evals.demo"
```

Expected last line: `12 passed, 1 skipped, 0 failed`. The skipped step (B3) needs the optional routing classifier. [What each step proves](../README.md#check-it-end-to-end).

## 2. Use the product

```bash
git clone https://github.com/CSC392-CSC492-Building-AI-ML-systems/Intelligent-Document-Reference-Fall2026.git autodocs
cd autodocs
```

Start it on a copy of the sample sessions. macOS or Linux:

```bash
cp -r data/samples/schema_v1_sessions grading-sessions
mkdir -p grading-settings
export AUTODOCS_SESSIONS="$PWD/grading-sessions" AUTODOCS_SETTINGS_DIR="$PWD/grading-settings" AUTODOCS_EMBEDDER=hash
docker compose up -d --build --wait
```

Windows PowerShell:

```powershell
Copy-Item -Recurse data/samples/schema_v1_sessions grading-sessions
New-Item -ItemType Directory -Force grading-settings
$env:AUTODOCS_SESSIONS="$PWD\grading-sessions"; $env:AUTODOCS_SETTINGS_DIR="$PWD\grading-settings"; $env:AUTODOCS_EMBEDDER="hash"
docker compose up -d --build --wait
```

Open http://127.0.0.1:8398. On Linux, if your user is not uid 1000, run `chmod -R a+rwX grading-sessions grading-settings` first.

| Do | Expect |
|---|---|
| Open `mock-nginx-port` from Sessions | Its steps as a tree of goals, with the mistake and its fix marked |
| Open Graphs | A timeline, the goal map, and mistakes by category |
| Open Documents before reviewing a session | Refused until a person has reviewed it |
| On Steps, pick a step, enter a handle, press Tags are right | Your review is recorded |
| Open Documents again, make a Dockerfile, script or post-mortem | A preview with a download. Nothing is executed |
| Search for `nginx` | Results that link to the exact step |
| On Sessions, add the bundled sample recording | It is scrubbed, tagged and opened as a new session |
| Open Settings, Privacy | Terms always scrubbed, and what may go to the cloud |

Stop with `docker compose down`. Addresses of the router and knowledge server: [README](../README.md#deploy).

**Why there is no public URL.** AutoDocs records a person's terminal and is meant to run on their own machine. The proposal scoped it to local deployment for one team, and every port is bound to 127.0.0.1 by design. This Compose stack is the deployment.

## 3. Record your own terminal

Capture hooks a bash or zsh shell, so this runs in a container with its own bash:

```bash
docker run --rm -it python:3.12 bash -c "git clone -q https://github.com/CSC392-CSC492-Building-AI-ML-systems/Intelligent-Document-Reference-Fall2026.git /app && cd /app && pip install -q -r requirements-dev.txt && exec bash"
```

Then type, one line at a time:

```bash
eval "$(python -m capture.live start --dir /tmp/s1 --source demo --consent synthetic --license CC0-1.0 --annotate rules)"
export DB_PASSWORD=fakePw7731
ls /nonexistent
echo hi
python -m capture.live stop --dir /tmp/s1
grep -c fakePw7731 /tmp/s1/session.events.jsonl
cat /tmp/s1/session.events.jsonl
```

Expect `0` from grep, `<PASSWORD_1>` where the password was, and the failed `ls` tagged as a mistake. Use made-up values only.

## 4. Run every test

```bash
docker run --rm python:3.12 sh -c "git clone -q https://github.com/CSC392-CSC492-Building-AI-ML-systems/Intelligent-Document-Reference-Fall2026.git /app && cd /app && pip install -q -r requirements-dev.txt && python -m pytest -q"
```

Our run on 3 Dec 2026 at course commit `1c9c652`: **3060 passed, 53 skipped, 3 xfailed, 0 failed**, in 5 min 41 s. Skips are for tools the plain image lacks (zsh, Docker) or data we may not publish; each is explained in the [skip audit](KAN-172-skip-xfail-audit.md).

Cloning inside the container matters on Windows: a checkout with CRLF line endings makes 5 tests that compare committed files fail.

On GitHub, the Gitleaks job on the course repository is red because the action asks organizations for a paid license. It stops before scanning. The test jobs pass.

## 5. Ask an AI about the project

[TA-GUIDE.md](TA-GUIDE.md) connects Claude or ChatGPT to the project's manual through MCP.

## 6. Promised and built

From the proposal's objectives and deliverables. "Built" means it runs and is tested here; it does not mean a quality target was met on real data.

| Promised | State | Check it |
|---|---|---|
| Live terminal capture | Built | Section 3 |
| Scrubbing at capture time | Built. 84 of 84 planted values removed; [known gaps](KAN-4-scrubbing.md) | Section 1, B2 |
| File edits as diffs | Built | Section 1, E4; [KAN-3](KAN-3-file-edit.md) |
| Event boundaries in real time, scored by precision, recall and F1 (objective 1) | Partly. A light classifier and service are built and scored; the fine-tuned Phi-4 has no held-out score | [runtime/](../runtime/README.md) |
| Goal, tool and result tags against a baseline (objective 2) | Built, result provisional. Macro-F1 0.742 against 0.390 for rules, on 10 events from 2 test sessions | [understanding/](../understanding/README.md) |
| Live tagging and a goal tree | Built | Sections 2 and 3 |
| Merge repeated runs (objective 3) | Built, target not met. Precision 1.00 and recall 0.50, but on 4 same-task pairs where 20 are required | Section 1, E3; [KAN-7](KAN-7-procedures.md) |
| Local serving and a local/cloud router (objective 4) | Built with llama.cpp and Compose. No Helm chart. Phi-4 not timed on lab hardware | Section 2; [deploy/](../deploy/README.md) |
| Dockerfiles, scripts, post-mortems (objective 5) | Built. End-to-end results here use synthetic sessions, not real ones | Section 2 |
| Search and Q&A (objective 5) | Built. Written answers need a local model; otherwise results with sources | Sections 1 and 2 |
| Voice interviewer | Typed answers built. Voice path built, not validated on consented real audio | [KAN-10](KAN-10-interviewer.md) |
| Benchmark and retrieval test set | Built. The labelled 100 to 200 event set was not completed | [evals/](../evals/README.md) |
| Correction loop and training data | Built | Section 2 (review), [KAN-16](KAN-16-training-records.md) |
| SFT, DPO, rationale and distillation experiments, one model chosen | Not completed. Only CPU smoke runs; full runs were blocked on a GPU or an approved teacher model, and no candidate was chosen | [CANDIDATE.md](../evals/flywheel/CANDIDATE.md) |
| MCP server, document search (IDR), unified agent | Built | Section 2; [knowledge/](../knowledge/README.md) |
| Terminal copilot | Built | Section 1, E5 |
| Handover | Built, with a timed clean-clone rehearsal | [M4 package](handover/M4-package.md), [rehearsal](KAN-119-handover-rehearsal.md) |

## 7. Disclosures

- Most measured results are on synthetic data. The mentors gave us permission to use all the recordings they gave us ([KAN-101](KAN-101-access-request.md)); the recordings stay out of git.
- The full list of gaps is in the [M4 package](handover/M4-package.md).
- Team areas and where each person's code landed: [README](../README.md#team-and-contributions).
