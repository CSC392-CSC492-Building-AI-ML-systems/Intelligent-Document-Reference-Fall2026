# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

AutoDocs (CSC398, Fall 2026) captures terminal sessions and turns them into docs, scripts and searchable knowledge. Six student groups each own one top-level folder; tasks are tracked in Jira under project key **KAN**.

The repo is currently a skeleton: each folder holds only a README naming its Jira tickets and the prior-year repo / Hugging Face model it should start from. There is no shared build, lint or test setup. Each group sets up its own folder (own README, own requirements file), so look for commands inside the folder you're working in.

- `runtime/`: `cd runtime && python -m pytest tests`, which needs no GPU. Latency benchmark usage is in `runtime/README.md`.

## Architecture

The groups form a pipeline, joined by the shared event format in `contracts/`:

- `capture/` (Group 1, KAN-2/3/4): live terminal capture, file-edit context, privacy scrubbing. Produces events.
- `understanding/` (Group 2, KAN-5/6/7): tagging, live annotation, merging repeated runs. Consumes events.
- `runtime/` (Group 3, KAN-8/9/10/104): model serving, local/cloud router, voice interviewer. Heavy deps (torch, vLLM) stay in this folder's requirements only.
- `evals/` (Group 4, KAN-11/12/13): benchmark, data flywheel, retrieval eval.
- `artifacts/` (Group 5, KAN-14/15/16): generates Dockerfiles, scripts, post-mortems, training data.
- `knowledge/` (Group 6, KAN-17/18/19/20): search engine, MCP servers, terminal copilot.
- `web/` (shared, KAN-23): browser dashboard.
- `docs/`: one design doc per Jira epic, named like `KAN-17-idr.md` (goal, approach, inputs/outputs, acceptance test, plan by sprint).

`contracts/` (KAN-21; KAN-102 event schema, KAN-103 correction/training formats) is the **only** place the event format is defined. Don't redefine or copy it in a group folder. Changing it needs agreement from both the Group 1 and Group 2 owners.

## Workflow

- Branch named after the Jira ticket, e.g. `KAN-86-idr-index`, then a PR into `main`. Never push to `main` directly.

## Data and secrets rules

- No real data in git: recordings come from real customer deployments. Only fake/scrubbed samples go in `data/samples/`. `.gitignore` blocks `*.cast`, `*.rec`, audio, `data/raw/`, `data/private/`.
- No model weights or local DBs (`*.safetensors`, `*.gguf`, `*.pt`, `*.db`, ...). They go on Hugging Face or the mentors' storage.
- Secrets go in `.env` (gitignored); `.env.example` lists the names (`HF_TOKEN`, `DATABASE_URL`, `JWT_SECRET`, `ML_URL`) with empty values.
- If git ignores a file that should be committed, ask before editing `.gitignore`.
