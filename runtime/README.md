# runtime/

Group 3 · Model Runtime: model serving, local/cloud router, voice interviewer. Heavy packages (torch, vLLM) stay in this folder's requirements.

**Jira:** KAN-8, KAN-9, KAN-10, KAN-104

**Start from:** [`host_pipeline.ipynb`](https://github.com/CSC392-CSC492-Building-AI-ML-systems/AutoDocs-Winter2026/blob/main/host_pipeline.ipynb) in https://github.com/CSC392-CSC492-Building-AI-ML-systems/AutoDocs-Winter2026

## Setup

Run from this folder, with Python 3.11 or newer:

```sh
python -m venv .venv
.venv/bin/pip install -r requirements.txt      # Windows: .venv\Scripts\pip
cp .env.example .env                           # then follow its header
python -m pytest tests                         # with the venv active; no network needed
```

## Local/cloud router (KAN-9)

Every model call in the pipeline goes through `model_router`. It answers simple work with the local model and
sends hard work to a cloud model only when policy allows, and it logs every decision. The policy, the
decision log and the acceptance tests are in [docs/KAN-9-llm-router.md](../docs/KAN-9-llm-router.md).

| Path | What it is | Jira |
|---|---|---|
| `model_router/policy.py` | The routing rules: pure functions, no I/O | KAN-53 |
| `model_router/config.py` | Settings from `.env`, with startup checks for the privacy rules | KAN-53 |
| `model_router/schemas.py` | Request, signals and decision types | KAN-53 |
| `.env.example` | Every setting, labeled required, secret or optional, and which keys each mode needs | KAN-53 |
| `model_router/router.py` | Classify, decide, scrub, call the model, fall back, log | KAN-54 |
| `model_router/classifier.py` | One Jev `system_one` call: complexity, sensitivity, task type | KAN-54 |
| `model_router/scrub.py` | `Scrubber` interface and a regex placeholder until KAN-34 lands | KAN-54 |
| `model_router/backends.py` | OpenAI-compatible chat backend, used for both the local and the cloud model | KAN-54 |
| `model_router/log.py` | Decision log: one JSON line per request, prompt hash only | KAN-54 |
| `model_router/app.py` | The router as an HTTP service | KAN-54 |
| `model_router/demo.py`, `demo_web.py` | Routing-stage demo in the terminal and the browser | KAN-54 |

Out of the box nothing leaves the machine: `ROUTING_ENABLED` and `CLOUD_ALLOWED` both default to `false`.

### Run the router

```sh
uvicorn --factory model_router.app:create_app --port 8000      # from runtime/, with .env filled in
```

| Endpoint | What it does |
|---|---|
| `POST /v1/chat/completions` | OpenAI-compatible. Add `"task"` (what the stage is doing) and optionally `"local_only": true`. The response says where it went in `x-route-target`, `x-route-rule`, `x-route-model` and `x-route-fallback`. |
| `POST /route` | Dry run: the decision and the classifier's grades, without calling a model |
| `GET` / `PUT /routing` | Read or change `routing_enabled`, `cloud_allowed` and `cloud_tasks` without a restart |
| `GET /health` | Liveness and the current policy |

The router needs a local model behind an OpenAI-compatible API (llama.cpp server, Ollama or vLLM), and, once
routing is on, a classifier. The classifier is either hosted Jev, or Laya on this machine (below).

### Routing demo

A page where you type a request and see its sensitivity and complexity grades, where it would go and why, and
the censored text when sensitivity is over the limit. It needs only the classifier, not a chat model.

```sh
python -m venv .venv-laya                                # Laya's own venv; it pulls in torch
.venv-laya/bin/pip install -r requirements-laya.txt      # Windows: .venv-laya\Scripts\pip
powershell -ExecutionPolicy Bypass -File scripts/start-demo.ps1   # starts Laya on 11436, opens http://localhost:8766
python -m model_router.demo --samples                    # the same grading in the terminal
```

On macOS/Linux, start Laya yourself and then the page:
`LAYA_PORT=11436 LAYA_MODELS=english LAYA_DEFAULT_MODEL=english .venv-laya/bin/laya-serve`, then `python -m model_router.demo_web 8766`.
