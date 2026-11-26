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

## Serving the models on CPU (KAN-50)

Both models run quantized on the CPU with llama.cpp (`brew install llama.cpp`, or a release build). Weights
are downloaded into `$AUTODOCS_MODELS_DIR` (default `~/.autodocs/models`) and never go into git.

| What | Start it | Port | Reached through |
|---|---|---|---|
| Model 1 (annotator): Phi-4 14B, Q4_K_M GGUF, named `phi-4-q4_k_m` (the router's default `LOCAL_MODEL`) | `serve/model1.sh` | 8080 | the router only: `RouterClient`, or `model_router.integrations.model1.router_complete` |
| Model 0 (boundary classifier): the Phi-4 Q4_K_M base plus the `Jaiccc/model_0_streaming_timestamp` LoRA | `serve/model0.sh convert <llama.cpp checkout>` once, then `serve/model0.sh` | 8082 | the Model 0 service only |
| Model 0 service | `python -m model0` | 8081 | `POST /boundary`, `GET /health`; `model0.client.Model0Client` |

`docker compose --profile model --profile model0 up -d` runs the same three from the root compose file
(`deploy/README.md`).

Model 0 is not a chat call, so it does not go through the router (`docs/KAN-8-model-deployment.md` §2.1);
its one HTTP call to llama.cpp carries `# router-exempt: Model 0 boundary classifier`. The service rebuilds
the prompt exactly as the training data was written (`model0/prompt.py`; `python -m model0.dataset
train.jsonl` checks it against all 1374 published training rows), sends it greedy with a grammar that only
allows `<timestamp>, new event` or `<timestamp>, old event`, and answers with the decision, P(new), the
model and quantization labels, and the time taken. It never logs chunk text.

```sh
curl -s localhost:8081/boundary -H 'content-type: application/json' -d '{"window": [
  {"kind": "system_output", "timestamp": "0.5", "text": "demo@box:~$ "},
  {"kind": "user_input", "timestamp": "1.25", "text": "l"}]}'
```

The numbers measured so far, and what they do and don't show, are in
`eval/results/model0_cpu_jack-dev-mac-m5pro_20261117.json` and [HANDOVER.md](HANDOVER.md) §2.

#### Model 0 without the 14B model: `--backend light`

```sh
python -m model0 --backend light        # same service, same answers format; no llama.cpp, no GPU, no download
```

The fine-tuned Phi-4 needs an 8.9 GB model and took about 44 s per decision on a CPU. The question it
answers, "does this timestamp start a new event?", is mostly about the window's shape, so `model0/light.py`
answers it with a logistic regression over 30 facts about the same 15-chunk window: is the target typed or
printed, did a prompt just appear, how long was the pause, is the user mid-word. It never reads what the text
says. `model0/light_weights.json` holds the 30 feature names and their numbers, and nothing from a recording.

| | Fine-tuned Phi-4 (`llama`) | `light` |
|---|---|---|
| Needs | 8.9 GB base + adapter, llama.cpp | the standard library |
| One decision | 44.3 s (one timed decision, CPU, dev Mac) | 0.07 ms median, 0.12 ms p95 |
| Held-out accuracy | never measured | 0.929 (new-event precision 0.92, recall 0.86, F1 0.89) |

The `light` numbers are from `python -m model0.light eval train.jsonl` on the public training file
(1,374 rows, 34 recordings), with **whole recordings held out** in 5 folds; always answering "old event"
scores 0.667. They are saved in `eval/results/model0_light_heldout_20261119.json`.

What this does not show:

- That `light` matches the fine-tuned model. That model has no held-out score, so there is nothing to compare.
- That it holds on other shells. All 34 recordings come from one bash setup, and the prompt features lean on
  bash's bracketed-paste marker (`[?2004h`). The same limit applies to anything trained on this file.
- That the remaining 7% are all the model's fault. Some labels contradict the dataset's own definition (a
  keystroke in the middle of a word labelled "new event"), and no structural rule can learn those.

##### On whole recordings (KAN-153)

The scores above are on sampled windows, where one in three is a boundary. In a whole recording about one
chunk in 300 is. `python -m model0.whole <xml_dir> <time_dir>` judges every chunk of a labelled recording and
counts the boundaries. Run on the 39 labelled recordings in the mentors' public repository
(145,622 chunks, 484 labelled boundaries; the files stay under `data/private/`):

| Segmenter | Marks | Exact: precision / recall / F1 | Within 2 chunks: precision / recall / F1 |
|---|---|---|---|
| Rule: the first key typed after a prompt | 806 | 0.22 / 0.37 / 0.28 | 0.51 / 0.84 / 0.64 |
| Rule: every output that shows a prompt | 1,630 | 0.14 / 0.46 / 0.21 | 0.44 / 0.88 / 0.59 |
| `light`, threshold 0.5 | 4,814 | 0.09 / 0.90 / 0.16 | 0.21 / 0.89 / 0.34 |
| `light`, threshold 0.9 | 1,893 | 0.21 / 0.83 / 0.34 | 0.40 / 0.90 / 0.56 |

"Within 2 chunks" joins marks at most two chunks apart into one boundary and counts it right when a label is
within two chunks. It is there because the labels sit sometimes on the prompt and sometimes on the first key
after it. Which tolerance is the project's metric is not decided (`evals/rules.json`).

What this shows:

- **As shipped, `light` is worse than a one-line rule on whole recordings.** At 0.5 it marks ten times the
  labelled boundaries; about 3,000 of its marks are keys in the middle of a command or ordinary output
  (`by_kind_of_chunk` in the report).
- `light` was fitted to windows sampled from these same recordings, so these numbers are not held out and are,
  if anything, flattering.
- The rules stop near precision 0.5 because the labels are coarser than commands: 806 commands, 484 labelled
  events. Deciding which commands start a new event needs what the command says, not the window's shape.

The report is `eval/results/model0_light_whole_20261125.json`: counts only, with a hash of the inputs.

Retrain after changing a feature: `python -m model0.light train train.jsonl` (about a second). The training
file is `Jaiccc/model0_boundary_predict_streaming` on Hugging Face (MIT); it is not in git, so keep it under
`data/private/`.
Checking a quantization's speed and quality before serving it: `python eval/quant_eval.py` (KAN-52), see
[HANDOVER.md](HANDOVER.md) §11.

## Local/cloud router (KAN-9)

Every model call in the pipeline goes through `model_router`. It answers simple work with the local model and
sends hard work to a cloud model only when policy allows, and it logs every decision. The policy, the
decision log and the acceptance tests are in [docs/KAN-9-llm-router.md](../docs/KAN-9-llm-router.md).
To set it up from scratch, connect your stage, or check the privacy guarantee, start with [HANDOVER.md](HANDOVER.md).

Built in four stories: KAN-53 policy (#9), KAN-54 router (#10), KAN-55 every call through it (#11), and
KAN-56 test set, deployment test and handover (#12).

| Path | What it is | Jira |
|---|---|---|
| `model_router/policy.py` | The routing rules: pure functions, no I/O | KAN-53 |
| `model_router/config.py` | Settings from `.env`, with startup checks for the privacy rules | KAN-53 |
| `model_router/schemas.py` | Request, signals and decision types | KAN-53 |
| `.env.example` | Every setting, labeled required, secret or optional, and which keys each mode needs | KAN-53 |
| `model_router/router.py` | Classify, decide, scrub, call the model, fall back, log | KAN-54 |
| `model_router/classifier.py` | One Jev `system_one` call: complexity, sensitivity, task type | KAN-54 |
| `model_router/scrub.py` | `Scrubber` interface; `CaptureScrubber` (capture's KAN-34 scrubber, the default) plus SQL password literals | KAN-54, KAN-131 |
| `model_router/backends.py` | OpenAI-compatible chat backend, used for both the local and the cloud model | KAN-54 |
| `model_router/log.py` | Decision log: one JSON line per request, prompt hash only | KAN-54 |
| `model_router/app.py` | The router as an HTTP service | KAN-54 |
| `model_router/demo.py`, `demo_web.py` | Routing-stage demo in the terminal and the browser | KAN-54 |
| `model_router/client.py` | `RouterClient`: how every other group calls a model | KAN-55 |
| `model_router/integrations/model1.py` | `router_complete(prompt, schema)` for Group 2's Model 1 runner | KAN-55 |
| `model_router/check_calls.py` | Flags model calls that bypass the router | KAN-55 |
| `eval/routing_test_set.jsonl` | 69 requests from the mock sessions, labeled local or cloud from the policy | KAN-56 |
| `eval/route_eval.py`, `eval/results/` | Accuracy and secret-leak report against a live classifier, and the Laya results | KAN-56 |
| `tests/test_router_acceptance.py`, `tests/test_deployment.py` | AT-1 to AT-4, and DT-1 (the section 7 deployment test) | KAN-56 |
| `HANDOVER.md` | Set up, run, connect and check the router from scratch | KAN-56 |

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

### Local stack on Windows

`scripts/start-local.ps1` starts the local model, Laya, the router and (with `-Dashboard`) the dashboard, each in
its own minimized window. Anything that already answers on its port is left alone.

```powershell
powershell -ExecutionPolicy Bypass -File runtime\scripts\start-local.ps1 -Dashboard
```

It serves **Phi-4-mini** (3.8B, Q4_K_M, 2.5 GB) by default, on the GPU. That is a stand-in, not Model 1: Phi-4
(14B, 8.9 GB) does not fit a 6 GB laptop GPU, so the small model runs the real model path end to end. Pass `-Model`
and `-ModelName` for another GGUF, and `-GpuLayers 0` for CPU. One-time setup, from the repo root:

```powershell
# 1. llama.cpp: unzip a Windows release from github.com/ggml-org/llama.cpp (the vulkan-x64 build runs on any GPU)
#    into ~\.autodocs\tools\llama.cpp\<build>\, or put llama-server on PATH.
# 2. The model:
mkdir $HOME\.autodocs\models -Force
curl.exe -L -o $HOME\.autodocs\models\Phi-4-mini-instruct-Q4_K_M.gguf https://huggingface.co/unsloth/Phi-4-mini-instruct-GGUF/resolve/main/Phi-4-mini-instruct-Q4_K_M.gguf
# 3. Python for the router and the dashboard:
python -m venv $HOME\.autodocs\tools\venv
& $HOME\.autodocs\tools\venv\Scripts\pip install -r requirements-dev.txt
# 4. Laya in its own venv (it pulls in torch, and downloads about 2 GB on first start):
python -m venv $HOME\.autodocs\tools\laya-venv
& $HOME\.autodocs\tools\laya-venv\Scripts\pip install -r runtime\requirements-laya.txt
```

Checked on 19 Nov 2026 on a laptop with an RTX 3060 (6 GB), llama.cpp b12400 (Vulkan build) and Laya 0.5.0:

- `python -m evals.real_model --require-model` passed its four router stages: tagging (8 steps in 11.6 s, every
  reply matching the annotation schema), interviewer, runbook and ask. Numbers are in
  [`evals/results/real_model/`](../evals/results/real_model/).
- `python -m evals.demo` passed all 13 steps, including the routing step that needs the classifier.
- Model 0 was not run: it needs the 8.9 GB Phi-4 base.

### Routing demo

A page where you type a request and see its sensitivity and complexity grades, where it would go and why, and
the censored text when sensitivity is over the limit. It needs only the classifier, not a chat model.

```sh
python -m venv .venv-laya                                # Laya's own venv; it pulls in torch
.venv-laya/bin/pip install -r requirements-laya.txt      # Windows: .venv-laya\Scripts\pip
powershell -ExecutionPolicy Bypass -File scripts/start-demo.ps1   # starts Laya on 11436, opens http://localhost:8766
python -m model_router.demo --samples                    # the same grading in the terminal
```

The demo gets Laya's `JEV_*` values (`JEV_MODEL=english`, `JEV_COMPRESSION=false`, `JEV_MAX_CHARS=1500`)
only from `runtime/.env`, so copy it from `.env.example` first (Setup above); `start-demo.ps1` sets only
the `LAYA_*` variables ([decision D7](../docs/decisions-2026-11-16.md)).

On macOS/Linux, start Laya yourself and then the page:
`LAYA_PORT=11436 LAYA_MODELS=english LAYA_DEFAULT_MODEL=english .venv-laya/bin/laya-serve`, then `python -m model_router.demo_web 8766`.

### Calling a model from your group's code

Call the router, not a model. Install it into your folder's venv once, then use `RouterClient`:

```sh
pip install -e ../runtime                      # from your group's folder
```

```python
from model_router.client import RouterClient

llm = RouterClient()                           # ROUTER_URL, default http://localhost:8000
reply = llm.chat(messages, task="summarize", temperature=0.2)
reply.text, reply.target, reply.rule           # the answer, "local" or "cloud", and which rule decided
```

Always pass `task` (`tag_event`, `summarize`, `generate_artifact`, `qa` or `other`): cloud approval is per task.
Pass `local_only=True` for anything that must never leave the machine.

| Group | Model calls | How they go through the router |
|---|---|---|
| 2 · Understanding | Model 1 tagging (`understanding/tagging/model1.py`, PR #8), vLLM loaded in-process | Pass `router_complete` from `model_router.integrations.model1` to `annotate_recording`. It keeps the JSON-schema constrained output and declares `task="tag_event"`. |
| 5 · Artifacts | Dockerfiles, scripts, post-mortems (not written yet) | `RouterClient().chat(..., task="generate_artifact")` |
| 6 · Knowledge | Q&A and the terminal copilot (not written yet) | `RouterClient().chat(..., task="qa")` |
| 4 · Evals | Teacher rationales (not written yet) | `RouterClient().chat(..., task="other")`, with the cloud approved for that task only if the teacher model is |

Embeddings, the Model 0 boundary classifier and Whisper aren't chat calls, so they don't go through the router.
Mark such a line with `# router-exempt: <reason>`.

**Check for bypasses** before a merge, from `runtime/`:

```sh
python -m model_router.check_calls .. --exclude .
```

It fails on hosted model URLs, ngrok or Colab endpoints, direct local model ports, LLM SDK clients and models loaded
in-process (vLLM, llama.cpp, `transformers` text generation), unless the line carries `# router-exempt: <reason>`.

### Test set and evaluation

```sh
python -m pytest tests/test_router_acceptance.py tests/test_deployment.py   # nothing reaches the cloud without approval
python eval/make_test_set.py                                         # rebuild the routing test set
python eval/route_eval.py                                            # live: needs the classifier running
```

`test_deployment.py` starts the real service on loopback with a classifier that calls every request complex and
harmless. It replays the routing test set under each policy and checks the cloud is reached only when approved,
and only with scrubbed text. The live Laya results and what they show are in [HANDOVER.md](HANDOVER.md), section 6.
