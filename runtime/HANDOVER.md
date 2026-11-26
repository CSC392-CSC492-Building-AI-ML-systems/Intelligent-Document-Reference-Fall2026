# Handover: local/cloud LLM router (KAN-9)

For someone who didn't build the router and needs to set it up, run it, connect the pipeline to it, and
check the privacy guarantee. The handover passes when you can do all four from this page.

## 1. What it is

`runtime/model_router` is a Python package and an HTTP service. Every pipeline model call goes through it.
For each request it picks:
- **the local model** (the default): a quantized model on this machine; or
- **a cloud model**, but only when the routing flag is on, the cloud is approved for that task, the classifier
  doesn't think the text is sensitive, and the classifier rates it complex enough.

The policy, its graph, the log format and the acceptance tests are in
[docs/KAN-9-llm-router.md](../docs/KAN-9-llm-router.md).

| Role | What | Where it runs |
|---|---|---|
| Classifier | TypeSafe Jev, or Laya, an open model speaking the same format | Laya on this machine (default), or `api.typesafe.ai` |
| Local model | Phi-4 Q4 or any model under 16B, behind an OpenAI-compatible server | this machine |
| Cloud model | any OpenAI-compatible provider; the ethics document decides which | off-machine, scrubbed text only |

## 2. Set up from scratch

Python 3.11+. From `runtime/`:

```sh
python -m venv .venv
.venv/bin/pip install -r requirements.txt          # Windows: .venv\Scripts\pip
cp .env.example .env
python -m pytest tests                             # all pass, no network needed
```

Open `.env` and follow its header. It lists the keys each mode needs (A: demo, B: routing off, C: routing
on, D: cloud allowed), and labels every key required, secret or optional. `tests/test_env_template.py`
fails if a setting is added to the code without being added to the template.

Then start what the router talks to:

1. **Local model** (always). `serve/model1.sh` downloads Phi-4 Q4_K_M into `$AUTODOCS_MODELS_DIR` once and
   runs llama.cpp on 127.0.0.1:8080 under the name `phi-4-q4_k_m` (the router's default `LOCAL_MODEL`), CPU
   only, with `--jinja` so `response_format` JSON schemas are enforced. Or Ollama with
   `LOCAL_BASE_URL=http://localhost:11434/v1`. Set `LOCAL_MODEL` to the name the server uses. Check the
   port is free first: on the dev laptop, another program has answered on 8080 before. Model 0 (the
   boundary classifier) is served separately, not through the router: see the README's "Serving the
   models on CPU".
2. **Classifier** (once `ROUTING_ENABLED=true`). Laya runs on CPU in its own venv, because it pulls in torch:
   ```sh
   python -m venv .venv-laya
   .venv-laya/bin/pip install -r requirements-laya.txt
   LAYA_HOST=127.0.0.1 LAYA_PORT=11436 LAYA_MODELS=english LAYA_DEFAULT_MODEL=english .venv-laya/bin/laya-serve
   ```
   On Windows, `scripts/start-demo.ps1` does this. The first start downloads the model from Hugging Face.
   - For hosted Jev instead: `JEV_BASE_URL=https://api.typesafe.ai`, `JEV_ALLOW_REMOTE=true`,
     `JEV_MODEL=jev-latest`, `TYPESAFE_API_KEY=ts_...`, `JEV_COMPRESSION=true`, `JEV_MAX_CHARS=8000`.
3. **Cloud model** (once `CLOUD_ALLOWED=true`): `CLOUD_BASE_URL`, `CLOUD_MODEL`, `CLOUD_API_KEY`.

Run the router:

```sh
uvicorn --factory model_router.app:create_app --port 8000
curl localhost:8000/health
```

## 3. The settings that control what leaves the machine

| Variable | Default | Effect |
|---|---|---|
| `ROUTING_ENABLED` | `false` | Off: always local, and the classifier is never called. |
| `CLOUD_ALLOWED` | `false` | Cloud approval. Off: always local. |
| `CLOUD_TASKS` | `*` | Which declared tasks the approval covers, e.g. `summarize,generate_artifact`. |
| `JEV_ALLOW_REMOTE` | `false` | Required before a classifier that isn't on this machine is accepted; the router won't start without it. |
| `SENSITIVE_GATE` / `COMPLEXITY_THRESHOLD` / `CONFIDENCE_FLOOR` | `0.5` / `1.3` / `0` | Provisional thresholds. `CONFIDENCE_FLOOR` stays 0 with Laya. |

The first three can change without a restart:
`curl -X PUT localhost:8000/routing -H 'content-type: application/json' -d '{"routing_enabled": true, "cloud_tasks": "summarize"}'`

## 4. Connect the pipeline

Each stage calls the router, never a model. In your group's venv, run `pip install -e ../runtime`. Then:

```python
from model_router.client import RouterClient

reply = RouterClient().chat(messages, task="generate_artifact", temperature=0.2)   # ROUTER_URL, default :8000
reply.text, reply.target, reply.rule
```

- **Always declare `task`** (`tag_event`, `summarize`, `generate_artifact`, `qa`, `other`): cloud approval is per task.
- **Pass `local_only=True`** for anything that must never leave the machine.
- **Model 1 tagging** (Group 2) passes `model_router.integrations.model1.router_complete` to `annotate_recording`. It keeps the JSON-schema output.
- **Not chat calls:** embeddings, Model 0 and Whisper. Mark those lines `# router-exempt: <reason>`.

Check for bypasses before merging, from `runtime/`: `python -m model_router.check_calls .. --exclude .`
On Nov 2 the only bypass in the repo was Model 1's in-process vLLM, on the KAN-38 branches.

## 5. Check the privacy guarantee

```sh
python -m pytest tests/test_router_acceptance.py tests/test_deployment.py -v
```

- **AT-1:** across all 240 combinations of flag, approval, local-only, task scope and classifier outcome, the cloud is reached only when every approval holds.
- **AT-2:** a remote classifier is contacted only for approved requests.
- **AT-3:** simple events stay local, and complex ones go to the cloud only if allowed.
- **AT-4:** what reaches the cloud is scrubbed.
- **DT-1** (`test_deployment.py`): the real service on loopback, with a classifier that calls everything complex and harmless. The 69-case test set is replayed under each policy:
  - flag off or cloud not approved: nothing reaches the cloud or the classifier;
  - one approved task: only that task leaves;
  - everything approved: everything leaves, scrubbed;
  - every request is logged without its text.

Removing any single safety rule makes these fail (see the doc for counts).

## 6. Measure routing quality

```sh
python eval/make_test_set.py       # rebuild eval/routing_test_set.jsonl from data/samples/mock_events
python eval/route_eval.py          # needs the classifier running; writes eval/results/
```

The test set has 69 requests built from the fake mock sessions, labeled from the written policy: 55 local, 14 cloud.
Four of them carry the planted password `example-password`. The eval reports two things:
- accuracy per category;
- every local-labeled request the router would send out, and whether a planted secret would survive scrubbing.

**Laya results (Nov 2, CPU, median about 1 s per request)** are in `eval/results/`:
- **Accuracy:** 63/69 (91%) on the routing test set and 15/20 (75%) on the 20 hand-written prompts.
- **No planted secret reached a cloud payload.**

What the results show:
- **The sensitivity check catches whole sessions but missed the single line that sets the password** (`tag-evt_pg_03`, sensitivity 0.39). That request stayed local only because it was rated simple. The scrubber is the backstop; since KAN-131 it is KAN-34's scrubber.
- **Requests already scrubbed at capture still look sensitive** (`PASSWORD '<PASSWORD_1>'`, 0.67) and stay local. That's the safe direction, but it costs cloud use.
- **Laya under-rates cross-session questions** (1 of 3 sent out) and rated one simple tag complex (`tag-evt_pg_02`, 1.46, no secret).
- **Thresholds:** set them from this report and the Evals benchmark before the Nov 24 freeze, not by fitting this set.

## 7. Operating it

- **Where a request went:** look at the response headers `x-route-target`, `x-route-rule`, `x-route-model`, `x-route-fallback`, or at `logs/decisions.jsonl` (prompt hash only).
- **A decision without calling a model:** `POST /route` with `{"messages": [...], "task": "..."}`.
- **The demo:** `scripts/start-demo.ps1` or `python -m model_router.demo_web 8766` shows the grades, the route and the censored text.

| Symptom | Likely cause |
|---|---|
| Every decision is `classifier_unavailable` | The classifier isn't running at `JEV_BASE_URL`, or its key is wrong |
| Router won't start, error mentions `JEV_ALLOW_REMOTE` | `JEV_BASE_URL` isn't local. Set `JEV_ALLOW_REMOTE=true` on purpose, or use Laya |
| Router won't start, error mentions `CLOUD_BASE_URL` | `CLOUD_ALLOWED=true` without the cloud settings |
| HTTP 502 | The local model is down, or `LOCAL_MODEL` doesn't match its name |
| Complex requests stay local | Check `CLOUD_TASKS` and the caller's `task`; the `x-route-rule` header says which rule decided |

## 8. Known limitations

- **The scrubber can only hide what the prompt shows.** Since KAN-131 the router uses capture's scrubber (48/48 on capture's planted set, against 22/48 for the old regex placeholder). Customer or project names are hidden only if listed in `SCRUB_EXTRA_TERMS`, and a password typed at a no-echo prompt is caught by capture, not by the router, because it never appears in prompt text.
- **Laya reads about 512 tokens,** so the classifier sees only the last 1,500 characters (`JEV_MAX_CHARS`). A secret early in a long request is invisible to it, which is another reason the scrubber matters.
- **No streaming:** `stream: true` returns 400. The terminal copilot will likely want it.
- **Live runs so far used a stand-in Model 1.** On 17 Nov (KAN-50) the router served `Qwen2.5-0.5B-Instruct` Q4_K_M from llama.cpp b12359 on CPU: the KAN-128 smoke (`python -m evals.real_model --require-model`) passed all four stages, and `router_complete` with the real generation schema came back schema-shaped (llama.cpp enforced `response_format`), but the 0.5B model looped inside `summary` until the 700-token cap. Phi-4 Q4_K_M as Model 1 has not been run through the router; its quality is KAN-52's question. No cloud model has run live.
- **gpt-oss-20b** (Model 1's default) has about 21B parameters in total; check it against the mentors' "under 16B" guidance.

## 9. Code map

| File | Responsibility |
|---|---|
| `model_router/policy.py` | The routing rules. Pure functions; start here |
| `model_router/router.py` | Classify, decide, scrub, call, fall back, log |
| `model_router/classifier.py` | The three questions and the `typesafe-sdk` call |
| `model_router/scrub.py` | `Scrubber` interface, `CaptureScrubber` (default) and the old regex placeholder |
| `model_router/config.py` | Settings and their startup checks |
| `model_router/backends.py` | OpenAI-compatible chat backend (local and cloud) |
| `model_router/app.py` | HTTP endpoints |
| `model_router/client.py`, `integrations/model1.py` | How other groups call the router |
| `model_router/check_calls.py` | The bypass check |
| `eval/` | Test sets, the eval runner and the Laya results |
| `tests/test_router_acceptance.py`, `tests/test_deployment.py` | AT-1 to AT-4 and DT-1 |

## 10. Voice interviewer (KAN-10)

The "why?" interviewer asks the person a few short questions about their mistakes and fixes and stores the
answers, typed or spoken, on the events they explain. It lives in `understanding/interview/`, not in
`runtime/`; it is here because Group 3 owns the voice path. Design, rules and acceptance tests:
[docs/KAN-10-interviewer.md](../docs/KAN-10-interviewer.md).

### Set up

Typed answers need only the root install (`requirements-dev.txt`). Spoken answers need local Whisper, in its
own venv because it pulls in CTranslate2 and PyAV:

```bash
python3.12 -m venv .venv-whisper
.venv-whisper/bin/pip install -r requirements-dev.txt -r understanding/requirements-whisper.txt
export AUTODOCS_WHISPER_MODEL_DIR=~/.autodocs/models/whisper     # optional; default is the Hugging Face cache
.venv-whisper/bin/python -m understanding.interview transcribe any-clip.wav --model base --download   # once
```

After that one download no run touches the network: the model loads with `local_files_only`.

### Run

```bash
S=~/.autodocs/sessions/<session>.events.jsonl
python -m understanding.interview questions $S                                   # what it will ask
sox -d -r 16000 -c 1 ~/.autodocs/interview/audio/evt_nginx_04.wav                 # record one answer (any tool)
.venv-whisper/bin/python -m understanding.interview answer $S --target evt_nginx_04 --question "..." \
    --audio ~/.autodocs/interview/audio/evt_nginx_04.wav --author handle --model base \
    --consent-dir ~/.autodocs/interview/consent
.venv-whisper/bin/python -m understanding.interview run $S --audio-dir ~/.autodocs/interview/audio \
    --author handle --model base --wait 120                                     # every open question in turn
```

`run` prints each question with the file name to record (`<audio-dir>/<target>.wav`), waits for it, then
transcribes and stores it. Exit codes: 0 ok · 2 input or usage error (also: Whisper or its model missing) ·
3 nothing transcribed · 4 the session file could not be written.

### Connect

Answers are `explanation` events appended to the session file (`source: "voice"`, `confidence`), scrubbed
with the capture scrubber first. The post-mortems (`python -m artifacts.postmortem`) quote them under "In the
author's words" with a citation; nothing else needs changing downstream. Whisper does not go through the router.

### Check

```bash
python -m pytest understanding/interview -q        # 93 passed, 5 skipped, 2 xfailed without Whisper
AUTODOCS_WHISPER_MODEL_DIR=... AUTODOCS_WHISPER_TEST_CLIP=/path/outside/repo/clip.wav \
  .venv-whisper/bin/python -m pytest understanding/interview -q     # also runs the three real-model tests
cd runtime && python -m model_router.check_calls .. --exclude .     # the Whisper import is router-exempt
```

The integration checks I1-I5 are listed in the design doc. Real runs so far (counts only, never content):

| Date | Session | Audio | Model | Questions | Voice answers | Confidence | Quoted in post-mortem | Time per clip |
|---|---|---|---|---|---|---|---|---|
| 2026-11-17 | mock `s_2026-09-14_nginx` (stand-in, not a real session) | one 4.8 s self-made clip (macOS `say`, not a person) | `base`, int8, CPU | 1 of 6 | 1 | 0.77 | yes (I4 path) | about 6 s wall, model load included |

That row is a stand-in. No real session has been run: it needs a session with real tags and a consented clip
from a real person (KAN-101). When one exists, add a row here with the same columns.

### Deleting a person's voice data

Everything is on the capture machine; nothing is in git. To remove one clip: delete the audio file (its
`storage_path`), its consent record (`~/.autodocs/interview/consent/<clip_id>.json`) and any kept transcript
(`<keep-dir>/<clip_id>.transcript.json`). The `explanation` event itself is a line in the local session file:
session files are append-only and there is no tool to drop one line yet, so remove it by hand (find it by its
`id` and `author`) and re-run `python -m artifacts.postmortem` for that session.

### Known limitations

- **No real session or consented clip yet** (KAN-101). The only real Whisper run is the stand-in above.
- **Spoken secrets:** the scrubber's rules are written for typed text. A spoken IP ("ten dot zero dot four")
  and a password said in prose are not caught (strict xfail I2-gap). Review transcripts before training on them.
- **Technical words are misheard** by small models (`nginx` became "in ginks"). Use `small` or larger for
  real clips, and `--language en` when you know it.
- **PyAV 19** breaks faster-whisper 1.2.1 decoding, so `requirements-whisper.txt` pins `av<19`.
- **No microphone capture** and no live back-and-forth: `small` on CPU is about real time.
- **One answer per target;** a spoken answer to an already explained target is appended, not merged.

### Code map

| File | Responsibility |
|---|---|
| `understanding/interview/core.py` | Questions, `answer()` (scrub, append), `secret_targets()` |
| `understanding/interview/transcribe.py` | `transcribe()`, the confidence formula, the faster-whisper backend |
| `understanding/interview/voice.py` | Spoken answers: consent check, secret guard, kept transcript, clip lookup |
| `understanding/interview/__main__.py` | `questions`, `answer [--text/--audio]`, `run`, `transcribe` |
| `understanding/requirements-whisper.txt` | The optional Whisper install |
| `understanding/interview/tests/test_transcribe.py` | KAN-59 unit tests (fake backend; real model if present) |
| `understanding/interview/tests/test_interview_integration.py` | KAN-60 checks I1-I5 |

## 11. Quantized models: check speed and quality, serve, re-check (KAN-52)

One command measures every quantization you give it, on this machine, through the production path, and
writes one results file. Weights stay in `$AUTODOCS_MODELS_DIR` (never in git); one model is in memory at a time.

**Set up** (once): `brew install llama.cpp` (or a release build, same tag as compose), the venv from §2, and the
files to compare. Every family needs one unquantized file (F16/BF16), or its speed check is `undecided`:

```sh
export AUTODOCS_MODELS_DIR=~/.autodocs/models
serve/fetch.sh unsloth/phi-4-GGUF phi-4-Q4_K_M.gguf                       # what ships today (Model 1 and Model 0's base)
serve/fetch.sh Qwen/Qwen2.5-0.5B-Instruct-GGUF qwen2.5-0.5b-instruct-fp16.gguf   # small stand-in family
serve/fetch.sh Qwen/Qwen2.5-0.5B-Instruct-GGUF qwen2.5-0.5b-instruct-q8_0.gguf
serve/fetch.sh Qwen/Qwen2.5-0.5B-Instruct-GGUF qwen2.5-0.5b-instruct-q4_k_m.gguf
```

**Run the check** (from `runtime/`; stop Docker Desktop and other large apps first, the machine must not swap):

```sh
M=$AUTODOCS_MODELS_DIR
python eval/quant_eval.py --label <machine-name> \
  --model qwen2.5-0.5b,F16,$M/qwen2.5-0.5b-instruct-fp16.gguf \
  --model qwen2.5-0.5b,Q8_0,$M/qwen2.5-0.5b-instruct-q8_0.gguf \
  --model qwen2.5-0.5b,Q4_K_M,$M/qwen2.5-0.5b-instruct-q4_k_m.gguf \
  --stand-in qwen2.5-0.5b --n 10 --llama-bench --context "<what else was running>"
```

For each file it starts `llama-server` on CPU on a free loopback port (the `serve/model1.sh` flags, plus
`--cache-ram 0` so a repeated prompt is not answered from cache), puts the router in front with routing off,
times one annotation per prompt with the KAN-49 harness, optionally runs `llama-bench`, and stops the server.
Output: `eval/results/quant_<machine>_<date>.json` (timings, token counts, file sha256s, aggregate scores, never
prompt or reply text).

| Check | Passes when | Reads |
|---|---|---|
| speed | each quantized file has lower p50 **and** p95 than the unquantized file of its family, same prompts, same machine | nothing to agree: the ticket's "faster" |
| latency target | p95 ≤ `p95_per_event_ms` | `eval/latency_target.json` (unset, so `undecided`) |
| quality | each quantized Model 1 passes the dev rules against the rule-tagger floor via `evals.bench.compare` | `evals/rules.json` (draft, so report mode, `undecided`) |

Exit 0 = all pass, 1 = something measured failed, 2 = nothing failed but something could not be decided.
`--split test` is refused: the held-out split is scored once, at the final audit. Quality needs the dev split's
event XML in `data/private/model_1/inputs/` (or `AUTODOCS_EVENT_XML_DIR`); without it the section says `blocked`
and names the missing recordings. The file also records a **fidelity** check: whether each quantized file's
tool/result/mistake agree with the unquantized file's reply to the same prompt. That shows whether quantization
changed the answer; it is not the quality test (no gold labels).

**What the 18 Nov run showed** (`eval/results/quant_jack-dev-mac-m5pro_20261118.json`; dev Mac M5 Pro, 24 GB,
not the lab machine, Docker running and ~36 GB of swap in use; Qwen2.5-0.5B stand-in, 5 synthetic prompts of
1.3k-8k tokens, each timed twice, so n=10 per file):

| File | per-event p50 | per-event p95 | llama-bench prompt tok/s | llama-bench gen tok/s | speed check |
|---|---|---|---|---|---|
| F16 (reference) | 13.4 s | 94.5 s | 505 | 27 | - |
| Q8_0 | 10.6 s (1.26x) | 96.8 s (0.98x) | 597 | 161 | fail at p95 |
| Q4_K_M | 12.3 s (1.09x) | 97.0 s (0.97x) | 393 | 113 | fail at p95 |

Quantization made generation 4-6x faster, but a tagging call reads a long prompt and writes about 90 tokens,
so on CPU prompt processing dominates and the per-event gain is small at p50 and nil at p95 (the 8k-token
prompt takes ~95 s in every file). Both quantized files gave the same tool/result/mistake as F16 on all 5
prompts. The KAN-49 floor (router + HTTP, about 1.5 ms) is under 0.02 % of a call. Phi-4 has no F16 run here
(29 GB does not fit in 24 GB), and Phi-4 Q4_K_M as Model 1 has still not been timed through the router; the only
Phi-4 numbers are KAN-50's Model 0 decisions (28-67 s each on a swapping machine, `eval/results/model0_cpu_*`).

**25 Nov 2026, on synthetic mock data (decision D13).** Latency target recorded by Jack Le in
`eval/latency_target.json`: **p95 ≤ 30 s per event**, on `jack-dev-mac-m5pro`, provisional until the lab machine is
named (KAN-101 H1). Reason: a terminal session's commands are usually seconds to minutes apart, so 30 s keeps
live annotation within one or two commands of the user. `model0_p95_per_decision_ms` stays null
(`--require-target` does not need it). Speed prompts: the 23 mock **dev** events of `data/samples/SYNTHETIC_v2`
built with Model 1's real prompt builder (`eval/bench_prompts_SYNTHETIC_v2_dev.jsonl`, 4.7k-5.9k characters).
Quality: the mock dev split, through `eval/quant_eval_SYNTHETIC.py` (calls `quant_eval.main` unchanged, with the
mock split, XML and gold labels). Same dev Mac, again shared with other running apps and swapping (~43-50 GB of
swap in use).

```sh
python ../data/samples/SYNTHETIC_v2/make_corpus.py --xml-out ~/SYNTHETIC_v2_xml
python eval/quant_eval_SYNTHETIC.py prompts --xml ~/SYNTHETIC_v2_xml
python eval/quant_eval_SYNTHETIC.py run --xml ~/SYNTHETIC_v2_xml -- --label jack-dev-mac-m5pro \
  --model qwen2.5-0.5b,F16,$M/qwen2.5-0.5b-instruct-fp16.gguf --model qwen2.5-0.5b,Q4_K_M,$M/qwen2.5-0.5b-instruct-q4_k_m.gguf \
  --stand-in qwen2.5-0.5b --prompts eval/bench_prompts_SYNTHETIC_v2_dev.jsonl --n 10 --require-target \
  --out eval/results/quant_SYNTHETIC_jack-dev-mac-m5pro_20261125.json
python eval/quant_eval_SYNTHETIC.py run --xml ~/SYNTHETIC_v2_xml -- --label jack-dev-mac-m5pro \
  --model phi-4,Q4_K_M,$M/phi-4-Q4_K_M.gguf --prompts eval/bench_prompts_SYNTHETIC_v2_dev.jsonl --n 2 --warmup 0 \
  --timeout 900 --load-timeout 600 --skip-quality --require-target \
  --out eval/results/quant_SYNTHETIC_phi-4_jack-dev-mac-m5pro_20261125.json
```

| On synthetic mock data, dev Mac | per-event p50 | per-event p95 | 30 s target | speed vs F16 |
|---|---|---|---|---|
| Qwen2.5-0.5B F16 (stand-in, reference) | 9.6 s | 14.3 s | met | - |
| Qwen2.5-0.5B Q4_K_M (stand-in) | 6.4 s | 10.8 s | **met** | **pass** (p50 1.49x, p95 1.33x faster) |
| Phi-4 Q4_K_M (ships as Model 1) | 271.5 s (1 of 2 calls) | 271.5 s | **not met** | undecided: no F16 row |

So **the 30 s target is met only by the Qwen2.5-0.5B stand-in (both F16 and Q4_K_M), on mock prompts, on the dev
Mac. Phi-4 Q4_K_M does not meet it there:** one call took 271.5 s and the second hit the router's 300 s local
timeout (HTTP 502). **Phi-4 F16 cannot run on this Mac** (29 GB does not fit in 24 GB), so there is no Phi-4
reference row and Phi-4's speed check stays undecided. Q4_K_M and F16 gave the same tool/result/mistake on all 10
timed prompts (fidelity 1.0). **Quality on the mock dev split: measured, report mode, "undecided"**, because
`evals/rules.json` is not frozen (the tool also warns the Model 0 floor is missing). Mean macro-F1: rule tagger
0.604, Qwen F16 0.214, Qwen Q4_K_M 0.214, so both stand-in files are 0.39 below the rule tagger on mock dev. No
floor was invented: `floor.*` stays unset. Results files: `eval/results/quant_SYNTHETIC_*_20261125.json`
(`"synthetic": true`, `"counts_as_result": false`). **Still owed:** the run on the named lab machine with real dev
XML, and a Phi-4 F16 reference on a machine that holds it.

**Serve the chosen file:** `serve/model1.sh` (Model 1, defaults to Phi-4 Q4_K_M as `phi-4-q4_k_m`; another file
with `MODEL1_HF_REPO`/`MODEL1_GGUF` and a matching `LOCAL_MODEL`), `serve/model0.sh` (Model 0 on the same base;
`MODEL0_BASE_GGUF` picks another quant of `unsloth/phi-4-GGUF`), or `docker compose --profile model --profile
model0 up -d` (`deploy/README.md`).

**Add a quantization:** download it with `serve/fetch.sh`, add one `--model family,QUANT,path`, re-run, commit the
new results file. **Still open:** the latency target, the rule margins and freeze (KAN-64), the dev XML on the
measuring machine, the lab machine (KAN-101), and a Phi-4 run on a machine that holds its F16 file.
