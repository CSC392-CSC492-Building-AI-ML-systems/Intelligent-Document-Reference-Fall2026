# Design: real-model smoke test

Jira: [KAN-128](https://alexsworkspace-43428909.atlassian.net/browse/KAN-128), [KAN-150](https://alexsworkspace-43428909.atlassian.net/browse/KAN-150) (the `model0` stage)
Code: `evals/real_model/smoke.py` · Tests: `evals/real_model/tests/` (`test_smoke_stages.py`, `test_smoke_skip.py`) · CI job: `real-model smoke (KAN-128)`

## Problem

Every model caller had only been tested with stubs or replayed replies. PR #51 says no real model has written a runbook, and the end-to-end check in PR #52 used a stub model behind the real router.

## Running it

Serve a local model and start the router in front of it (`runtime/README.md`; `LOCAL_BASE_URL` and `LOCAL_MODEL` name the model server, e.g. `llama-server -m model.gguf --port 8080`). Then, from the repo root:

```bash
python -m evals.real_model                          # router at $ROUTER_URL, default http://localhost:8000
python -m evals.real_model --stage ask --stage interviewer
python -m evals.real_model --require-model --out runs/kan128-smoke.json   # exit 1 when there is no model
python -m evals.real_model --stage model0 --model0 http://127.0.0.1:8081   # Model 0 only (runtime/serve/model0.sh, then python -m model0)
```

It prints one line per stage and writes a JSON report to `--out` (default `data/private/real_model/summary.json`, gitignored): the router, the local model's name, and per stage the status, seconds and what came back.

## Stages

Model 0 isn't behind the router, so the `model0` stage runs with or without one. The other stages are all on the synthetic `data/samples/schema_v1_sessions/mock-nginx-port.events.jsonl` and `data/samples/docs/`, every call `local_only`.

| Stage | Caller | Passes when |
|---|---|---|
| `model1_tagging` | `understanding.modelio.router.model1()` in the streaming annotator (KAN-127) | every reply matches the AnnotationStandard reply schema, nothing was refused, and the annotations pass `validate_session` |
| `interviewer` | `understanding.interview.core.questions(..., model=...)` | at least one rephrasing passed the interviewer's own checks |
| `generate_runbook` | `knowledge` `SessionTools.generate_runbook` | the runbook is the model's numbered list (`written_by: model`) |
| `ask` | `knowledge` `agent.ask.ask` over the docs and the session | the answer cites a source (`answered_by: model`) |
| `model0` | the Model 0 boundary service, `runtime/model0` (KAN-50), at `$MODEL0_URL` or `--model0` (KAN-150) | every chunk of the sample session (the shell prompt, the typed command, its output, as Parser 0 chunks) gets an answer in Model 0's format for that chunk's timestamp. Whether the answers are right is the benchmark's job (`evals.bench`) |

The product falls back when a reply is unusable (template questions, recorded commands, search results). Here that is a failure, since the question is whether the model's output is valid.

## Skipping

Before any stage it checks `GET /health` and sends one short `qa` call. No router, or a router whose local model doesn't answer, skips every router stage with the reason and exits 0 (1 with `--require-model`), so CI and the weekly run (KAN-110) can call it on any machine. The `model0` stage checks the Model 0 service's `GET /health` instead and skips when the service isn't up or reports no model behind it (`backend_ready: false`). Exit status is 1 if a stage ran and failed, including `model0` when the router is down. The report keeps `ready`, `reason` and `skipped` at the top level for the CI job.

## Tests

The tests run the real router app under uvicorn (routing off, as deployed) in front of a fake llama.cpp server: good replies pass every stage and Model 1's decoding parameters reach the model server, unusable replies fail every stage, and no router or no model skips everything. The `model0` tests run `runtime/model0`'s real service app under uvicorn with a fake llama.cpp server behind it: well-formed answers pass without a router, answers out of format fail, and no service or no model skips. No real model runs in CI.

## Limits

* KAN-38's batch runner (`understanding/tagging/model1.py generate`) is not a stage: it needs the private Parser 1 XML. It already goes through the router by default.
* Times on a fake server mean nothing; record real numbers from the weekly run with the model and hardware named.
