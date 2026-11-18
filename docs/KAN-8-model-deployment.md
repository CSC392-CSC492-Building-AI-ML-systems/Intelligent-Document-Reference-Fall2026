# KAN-8 · Model deployment: quantized models, serving, docker-compose

Epic [KAN-8](https://alexsworkspace-43428909.atlassian.net/browse/KAN-8) · stories
[KAN-49](https://alexsworkspace-43428909.atlassian.net/browse/KAN-49) (this design + the latency baseline),
[KAN-50](https://alexsworkspace-43428909.atlassian.net/browse/KAN-50) (serve the models),
[KAN-51](https://alexsworkspace-43428909.atlassian.net/browse/KAN-51) (docker-compose),
[KAN-52](https://alexsworkspace-43428909.atlassian.net/browse/KAN-52) (speed + quality).
Written 2026-11-05 against the router on `origin/KAN-9-llm-router` (PR #13) and the Model 1 runner on
`origin/KAN-38-dev-tuning` (PR #8), neither of which is on `main` yet.

This page is the contract KAN-50, KAN-51 and KAN-52 implement. Where it says **TBD** the number or the
machine is not written anywhere; it has not been guessed. See [Open questions](#7-open-questions-and-blockers).

## 1. Goal

Replace the Colab + ngrok notebook setup with models served on machines the team controls, fast enough to
annotate a terminal session as it is recorded, and reproducible from one command. Deliver:

- the event boundary classifier (Model 0) quantized and running on CPU;
- Model 1 (the annotator) served behind the existing FastAPI router, under the mentors' 16B guidance;
- one `docker-compose` stack that brings the pipeline up with no external session;
- a measured per-event latency baseline, and a target to hold it to.

## 2. Approach

### 2.1 Topology

Every chat model call already goes through one FastAPI service: the router (`runtime/model_router/app.py`,
KAN-9). **The epic does not add a second FastAPI service in front of Model 1.** "Model 1 served behind
FastAPI" is satisfied by the router plus an OpenAI-compatible model server on loopback at `LOCAL_BASE_URL`.
Building another wrapper would duplicate PR #13 and split the privacy policy across two places.

```
  capture hooks ─┐
  dashboard ─────┤                      ┌──► Model 1 server          :8080   llama.cpp (CPU/GGUF)
  artifacts ─────┼──► router  :8000 ────┤                                    or vLLM (GPU)
  knowledge Q&A ─┘    (FastAPI,         │
                       policy, log)     └──► classifier (Laya/Jev)   :11436  routing only
                            │
  streaming annotator ──────┴──────────────► Model 0 service         :8081   quantized, CPU, # router-exempt
                                             POST /boundary
  knowledge MCP server                       :8765
```

Three serving roles, all on loopback, none published to the internet:

| Role | What it is | Who calls it | Ticket |
|---|---|---|---|
| **Model 1 annotator** | GGUF behind `llama-server` (CPU first), or a vLLM OpenAI server on a GPU box. Reached only through the router. | `understanding/tagging/model1.py` via `model_router.integrations.model1.router_complete`; anything else via `RouterClient.chat(task="tag_event")` | KAN-50 |
| **Model 0 boundary classifier** | Not a chat call: one small CPU service, `POST /boundary`, one decision per timestamp from the previous 15 timestamps. Call sites carry `# router-exempt: Model 0 boundary classifier`, which `check_calls.py` already expects. | the capture/streaming side | KAN-50 |
| **Routing classifier** | Laya on this machine (default) or hosted Jev. Already built in PR #10; listed here only so compose starts it. | the router | done (KAN-9) |

### 2.2 Why Model 1 is CPU-first

KAN-50 requires the classifier on CPU, the mentors' box is a CPU box, and the weekly run (KAN-110) happens
there. llama.cpp enforces a JSON schema through `response_format` on its OpenAI endpoint, which is what
`tagging_params()` already sends, so the constrained-output contract survives the move off vLLM. vLLM stays
supported for whoever has a GPU: it is the same endpoint shape, so nothing above the router changes.

One conflict to resolve before KAN-50 quotes a number: Model 1's default in PR #8 is `openai/gpt-oss-20b`,
about 21B parameters, over the mentors' "below 16B" guidance (already flagged in `runtime/HANDOVER.md` §8).
The previous semester served `Qwen/Qwen2.5-7B-Instruct`; the router's placeholder `LOCAL_MODEL` is
`phi-4-q4_k_m`. **Owner: Richelle (Model 1), with Danny.** This design does not pick the model.

### 2.3 Model storage

Weights live on Hugging Face (`Jaiccc/*` plus any new quantized exports under a team org) and are pulled at
container start into a named volume. Nothing binary enters git; the root `.gitignore` already blocks
`*.gguf`, `*.safetensors`, `*.bin`, `*.pt`, `*.onnx`. `HF_TOKEN` comes from the root `.env`.

### 2.4 Measurement

`runtime/bench_latency.py` times one call per event through the path production uses. It has one honest
split, because only part of the path can be measured before KAN-50 serves a model:

| Mode | Measures | Needs |
|---|---|---|
| `floor` | the serving stack's own per-event cost: harness + loopback HTTP + JSON serialization, and the router's own dispatch cost. Runs the real router in front of a stub local server that answers instantly. **No inference.** | nothing; runs anywhere |
| `served` | real per-event latency of one Model 1 annotation, including inference, and tokens/second when the server reports `usage` | a served model (KAN-50) on the agreed machine (KAN-101) |
| `model0` | per-boundary-decision latency | Model 0 weights and service (KAN-50). Refuses to time a stand-in and exits 3. |

Results go to `runtime/eval/results/latency_<mode>_<label>_<date>.json`: sizes, hashes and timings only,
never prompt or completion text (prompts embed event XML from real recordings). `--require-target` makes an
unset target a failure, for KAN-52's check.

## 3. Inputs and outputs

### 3.1 Services, ports, env

The one port table for the whole system is [KAN-133-settings-and-ports.md](KAN-133-settings-and-ports.md),
and every setting with its default is in the root [`.env.example`](../.env.example). Compose uses those
two. The table below only adds what compose needs on top.

Env names reuse `runtime/.env.example` section 3; new names are marked *new* and belong to KAN-50/51.

| Service | Port (loopback) | Key settings | Published to host? |
|---|---|---|---|
| router | 8000 | `ROUTER_URL` (callers), `ROUTING_ENABLED=false`, `CLOUD_ALLOWED=false`, `LOCAL_BASE_URL`, `LOCAL_MODEL`, `LOCAL_TIMEOUT_S`, `DECISION_LOG_PATH` | yes |
| Model 1 server | 8080 | `LOCAL_BASE_URL` (127.0.0.1:8080, unchanged: compose shares one namespace); `MODEL1_HF_REPO`, `MODEL1_GGUF`, `AUTODOCS_MODELS_DIR` (KAN-50) | no |
| classifier (Laya) | 11436 | `JEV_BASE_URL`, `JEV_MODEL`, `JEV_MAX_CHARS` | no |
| Model 0 service | 8081 (its llama.cpp server: 8082) | `MODEL0_URL`, `MODEL0_LLAMA_URL`, `MODEL0_BASE_GGUF`, `MODEL0_LORA_GGUF`, `MODEL0_QUANT` (KAN-50). The window is fixed at 15 by the training data, so it is not a setting | no |
| knowledge MCP | 8765 | needs `--host` to bind in a container (KAN-51's pre-approved one-line change to Nathan's file) | yes |
| dashboard | 8398 | decision D2 (dashboard stack) is resolved: the dependency-free Python server in `web/` (`python -m web.dashboard`; [D4, 16 Nov](decisions-2026-11-16.md)); not in the core profile | — |

Two things KAN-51 must handle, both already known:

- `config.is_local_url` treats only `localhost`, `127.*`, `::1`, `0.0.0.0` as local, so `http://laya:11436`
  inside compose looks remote and the router refuses to start without `JEV_ALLOW_REMOTE=true`. KAN-51 owns
  that change and must agree it with Danny; this design records it rather than touching `model_router/`.
- `JEV_BASE_URL`'s port is **11436**. KAN-133 moved the code default from 11435 to 11436 to match
  `HANDOVER.md` §2, the demo script and `runtime/.env.example`. The reasoning is in
  [KAN-133-settings-and-ports.md](KAN-133-settings-and-ports.md#two-decisions).

### 3.2 Latency inputs and outputs

- **Input prompts:** the real ones come from `python -m tagging.model1 prompts --split dev --out <file>` and
  stay under gitignored `data/private/`. A committed synthetic fixture,
  `runtime/eval/bench_prompts_synthetic.jsonl` (5 prompts, 4.8k–16.2k characters, fake event XML through the
  real prompt template), lets anyone run `floor` with no private data. Regenerate it with
  `python bench_latency.py synthetic`.
- **Output:** `runtime/eval/results/latency_*.json` — p50/p95/p99, mean, stdev, min/max, prompt-size
  distribution, tokens/second when known, plus `measured` and `not_measured` lists and the hardware record.
- **Target:** `runtime/eval/latency_target.json`, one named parameter per model. Unset (§5).

## 4. Baseline measured on 2026-11-05

**Machine: the developer's Mac, not the lab machine.** Apple M5 Pro, 15 logical cores, 24 GB, macOS 26.3.1
arm64, Python 3.12.13. `is_agreed_lab_hardware: false` in the results file. Epic KAN-8 says "measured on the
agreed lab hardware" and no machine is named anywhere, so nothing here may be quoted as a lab number.

Committed run: `runtime/eval/results/latency_floor_jack-dev-mac-m5pro_20261105.json`
(`floor` mode, 100 timed calls per path, 10 warm-up calls discarded, 5 synthetic prompts cycled,
`annotation_v1` generation schema sent as `response_format`, `ROUTING_ENABLED=false`, `CLOUD_ALLOWED=false`).

| Path | p50 | p95 | max |
|---|---|---|---|
| straight to the local server (harness + loopback HTTP + JSON) | 0.41 ms | 0.55 ms | 0.66 ms |
| through the router (`RouterClient` → router → local server) | 1.55 ms | 2.36 ms | 3.06 ms |
| **router's own dispatch cost** (per-prompt difference) | **1.13 ms** | **1.96 ms** | — |

Three repeat runs on the same machine gave router p50 1.25–1.92 ms and p95 1.70–4.57 ms, with the direct path
stable at p50 ≈ 0.42 ms. Treat the stack's own cost as **about 1–2 ms per event at p50 and under ~5 ms at
p95 on this machine**, and expect a loaded laptop to move p95 by 3×.

**What this is real evidence for:** the serving stack (client → FastAPI router → loopback model server, with
policy checks, the decision log and a constrained-output schema) costs single-digit milliseconds per event.
Against Model 1 inference, which the previous semester measured in tens of seconds to about a minute per
chunk on CPU, the plumbing is noise. So the latency target is a statement about the model and the
quantization, not about the architecture — and a routing-related slowdown of more than ~10 ms per event
should be read as a bug, not as cost of doing business.

**What it is not:** it contains no inference. The local server is a stub that answers instantly and
deliberately reports no `usage` block, so token counts and tokens/second are `null`, not zero. A floor number
must never be presented as a per-event model latency.

Still unmeasured, with the ticket that unblocks each:

| Missing number | Blocked on |
|---|---|
| per-event Model 1 latency (p50/p95, tokens/s) with a real served model | KAN-50 |
| the same, on the machine the team agreed to measure on | KAN-101 (and the machine being named at all) |
| per-decision Model 0 latency, per quantization | KAN-50 |
| cost of real constrained decoding (a stub does not enforce `response_format`) | KAN-50 |
| quantized vs unquantized speed and quality | KAN-52 |

## 5. The latency target: named, documented, unset

Jira KAN-49 says latency is judged against a number "the proposal sets at M1". That number is **not in
KAN-49, not in epic KAN-8, not in KAN-50/51/52, and not anywhere in this repository**. It was not invented.

It lives in exactly one machine-readable place, `runtime/eval/latency_target.json`:

```json
{ "parameter": "p95_per_event_ms", "p95_per_event_ms": null,
  "model0_p95_per_decision_ms": null, "status": "unset", "hardware": null }
```

- `p95_per_event_ms` — 95th-percentile wall time of one Model 1 annotation of one event, end to end through
  `RouterClient.chat` → router → local server, at temperature 0, `max_tokens` 700, seed 42, with the
  `annotation_v1` generation schema as `response_format`.
- `model0_p95_per_decision_ms` — 95th-percentile wall time of one Model 0 boundary decision over a
  15-timestamp window.
- `hardware` — the machine the target applies to. A latency target without a machine means nothing.

While these are `null`, `bench_latency.py` reports `meets_target: null` and KAN-52's check cannot pass.
Setting them needs a date, a person and a machine (a test enforces that: a set target without `agreed_at`,
`agreed_by` and `hardware` fails). **Owner: Jack Le, needed before KAN-52 (due 2026-11-19).** Blocker filed
in `docs/jira-handoffs/BLOCKERS.md`.

## 6. Acceptance test (proposed for agreement with the epic owner)

| ID | Passes when | Owner |
|---|---|---|
| **DEP-1** | This page names the hardware, the models, the quantization, the ports and the latency target, and Danny (epic owner) plus the mentors have agreed it in a Jira comment or PR approval. Today the hardware and the target are TBD, so DEP-1 is **not** passed. | KAN-49 |
| **DEP-2** | `runtime/eval/results/latency_*.json` exists for at least one named machine, produced by the committed harness, with p50/p95 per event, and each file states which parts are real measurements and which are not. **Partly passed:** the `floor` run above is committed; the `served` run is not possible yet. | KAN-49 → KAN-50 |
| **DEP-3** | `runtime/eval/latency_target.json` holds a number, with the machine and who agreed it, and nothing else in the repo hard-codes a latency threshold. **Not passed** (unset by design, not by omission). | KAN-49 |
| **DEP-4** | The chosen quantization is faster than the unquantized baseline on the same prompts and machine, meets DEP-3's target, and stays within the KAN-64 quality rules on the dev split. **Not passed (18 Nov):** checked by `runtime/eval/quant_eval.py`; on the stand-in model the quantized files were not faster at p95, the target is unset, and quality is blocked (§7, KAN-52 results). | KAN-52 |
| **DEP-5** | `docker compose up -d` from a fresh clone plus `.env` brings the core services up healthy on a second machine, with no Colab and no ngrok anywhere. | KAN-51 |

## 7. Plan by sprint

| Sprint | Ticket | What lands |
|---|---|---|
| 1 (overdue) | **KAN-49** | this design; `bench_latency.py`; the `floor` baseline above; the target file as an explicit unset parameter; the hardware and target blockers filed |
| 2 | **KAN-50** | Model 0 exported to quantized GGUF and served on CPU (`runtime/model0/`, `POST /boundary`); a ≤16B Model 1 GGUF served behind the router; `bench_latency.py served` and `model0` runs committed; accuracy per quantization |
| 3 | **KAN-51** | root `docker-compose.yml` + `deploy/` from §3.1's table; the `is_local_url` / `--host` changes agreed with their owners; CMP-1..5 |
| 4 | **KAN-52** | speed × quality matrix against the compose stack; `--require-target`; chosen quantization recorded here; handover setup commands |

**KAN-50 status (17 Nov 2026).** Built: `runtime/serve/model1.sh` (Phi-4 Q4_K_M as `phi-4-q4_k_m` on 8080),
`runtime/serve/model0.sh` and `runtime/model0/` (the Model 0 LoRA on the same Phi-4 Q4_K_M base, CPU only,
behind `POST /boundary` on 8081), the `model`/`model0` compose profiles, and `bench_latency.py model0`. Model 0
was not merged or re-uploaded: llama.cpp applies the converted adapter at load time, so the only new artifact
is a 131 MB LoRA GGUF that `model0.sh convert` rebuilds from the pinned HF commit. Measured on the dev Mac
while it was swapping: 28-67 s per decision, agreeing with the training label on 2 of 2 training rows
(`runtime/eval/results/model0_cpu_jack-dev-mac-m5pro_20261117.json`). A 14B classifier on CPU costs about
1,500-2,000 prompt tokens per timestamp, so per-decision latency, not quality, is the open question for
KAN-52. Model 1 through the router has run live only with a 0.5B stand-in (runtime/HANDOVER.md §8). Still
open: the agreed hardware, the latency target, quantization choice (KAN-52), and held-out Model 0 accuracy.

**KAN-52 results (18 Nov 2026).** `runtime/eval/quant_eval.py` runs speed and quality for every GGUF given to it,
one at a time, through the router (handover: `runtime/HANDOVER.md` §10). Committed run:
`runtime/eval/results/quant_jack-dev-mac-m5pro_20261118.json`, on the dev Mac (not the lab machine; Docker
running, ~36 GB swap in use), with **Qwen2.5-0.5B-Instruct as a stand-in for Model 1**, because Phi-4's F16 file
(29 GB) does not fit in 24 GB of memory. 5 synthetic prompts (1.3k-8k tokens), each timed twice, n=10 per file,
llama.cpp b12359, CPU only, 5 threads, prompt cache off.

| File | p50 per event | p95 per event | llama-bench pp / tg tok/s | faster than F16? |
|---|---|---|---|---|
| F16 | 13.4 s | 94.5 s | 505 / 27 | reference |
| Q8_0 | 10.6 s (1.26x) | 96.8 s (0.98x) | 597 / 161 | no: p95 not lower |
| Q4_K_M | 12.3 s (1.09x) | 97.0 s (0.97x) | 393 / 113 | no: p95 not lower |

- **Speed:** quantization speeds up generation 4-6x, but a tagging call is mostly prompt processing (long event
  XML in, ~90 tokens out), so on CPU the per-event gain is small at p50 and none at p95. Against the KAN-49
  baseline (router + HTTP ≈ 1.5 ms per call), the stack is under 0.02 % of a call: the time is the model.
  Shorter prompts (or a GPU) would move p95 more than a smaller quantization.
- **Quality:** not measured. The dev split's event XML (real recordings) is not on this machine, and
  `evals/rules.json` is a draft with every margin and the floor unset, so even with the data the comparison
  runs in report mode with no pass marks. Neither was changed to get a result. Both quantized files gave the
  same tool/result/mistake as F16 on all 5 prompts (a fidelity check, not the quality test).
- **Decision:** none taken. The compose default stays Phi-4 Q4_K_M (KAN-50). Needs: the latency target, the
  KAN-64 margins and freeze, the dev XML on the measuring machine, and a Phi-4 run on a machine that holds F16.

## 8. Open questions and blockers

1. **Which machine is "the agreed lab hardware"?** Candidates: the mentors' CPU box (where KAN-110's weekly
   run happens), a lab/Colab GPU, the mentors' Xeon Phi llama.cpp port (meeting 1). Owner: Nathan via
   KAN-101. Until it is named, every number in this repo carries the machine it was taken on and
   `is_agreed_lab_hardware: false`.
2. **What is the M1 numeric latency target?** §5. Owner: Jack. Blocks DEP-3 and DEP-4.
3. **Which model does Model 1 serve?** `gpt-oss-20b` (≈21B) is over the mentors' 16B guidance. Owner:
   Richelle.
4. ~~**`JEV_BASE_URL` port: 11435 or 11436?**~~ Resolved by KAN-133: 11436 (§3.1).
5. ~~**Dashboard in compose** waits on decision D2 (dashboard stack).~~ D2 is resolved: the dashboard is the
   dependency-free Python server in `web/dashboard/` ([decisions 16 Nov](decisions-2026-11-16.md), D4). Adding it
   to compose is not done.
6. **CPU inference vs `LOCAL_TIMEOUT_S=300`.** A 20B model on CPU can exceed it per event. Raise it for a
   measurement run and record the value used; do not change the default silently.
7. **Does llama.cpp accept the stripped schema?** `tagging_params()` removes `uniqueItems` for xgrammar;
   verify llama.cpp's `json_schema` accepts the result before quoting a constrained latency.
8. **Phuc's CSC398 `runtime.Model.complete(task, evidence_ids, prompt)`** is a different interface from the
   router's OpenAI chat shape. If those modules are ported, an adapter is needed. Not built here.

## 9. Suggested section for `runtime/README.md` (Danny's file — not edited by this ticket)

`runtime/README.md` belongs to the router owner, so KAN-49 does not modify it. Proposed addition:

```markdown
### Deployment and latency (KAN-8)

The serving topology, ports, the acceptance test and the latency baseline are in
[docs/KAN-8-model-deployment.md](../docs/KAN-8-model-deployment.md).

| Path | What it is |
|---|---|
| `bench_latency.py` | Per-event latency harness. `floor` runs anywhere (no model); `served` needs a served model; `model0` needs KAN-50 |
| `eval/latency_target.json` | The one place a latency target lives. Unset until it is agreed |
| `eval/bench_prompts_synthetic.jsonl` | Synthetic prompts so `floor` needs no private data |
| `eval/results/latency_*.json` | Measured numbers; sizes and timings only, never prompt text |

```sh
python bench_latency.py floor --n 100 --label <machine-name>     # the stack's own cost, no model
python bench_latency.py served --prompts <prompts.jsonl> --n 50 --label <machine-name>
```
```
