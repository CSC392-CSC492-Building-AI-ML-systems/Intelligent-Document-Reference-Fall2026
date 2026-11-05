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

Out of the box nothing leaves the machine: `ROUTING_ENABLED` and `CLOUD_ALLOWED` both default to `false`.
