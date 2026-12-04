# KAN-123 · M3 integration check: every ticket's working part on `main`, gaps listed

**Status: verified against `main` at `2add95d` (16 Nov 2026), for Phuc Truong (ticket owner) to check.**
First drafted on `f2e605f`; re-checked after #91 and #93-#99 merged. Every file, test and command in the table
was checked on `2add95d` (see [How this was checked](#how-this-was-checked)). Nothing in Jira was changed by this
PR. The 16 Nov decisions are in [`docs/decisions-2026-11-16.md`](decisions-2026-11-16.md) (D1-D11); what they
leave open is listed under [Known limitations](#known-limitations).

Jira "Done when": on merged `main`, a table lists every story and task with its working part and the test or
command that shows it, or else the gap; the table says where the first SFT results stand and is posted where
the team can see it (this PR, then link it from KAN-123).

## Summary

- **123 stories and tasks** (epics left out; KAN-147 has no epic). **94 are Done in Jira** (16 Nov, after today's
  closes: KAN-143, and KAN-88 / KAN-96 closed 16 Nov per decisions D1 / D2).
- **88 have a working part on `main` with no gap**, shown by a named test or command.
- **22 have something on `main` but an open gap** (target or evidence rule not met, provisional result, admin
  step left, model or real data missing).
- **12 have nothing on `main` yet.** (KAN-123 itself is this file.)
- Jira and `main` disagree in 6 places: KAN-28, KAN-32, KAN-85, KAN-93, KAN-97 and KAN-116 are Done but have a
  gap. Per D8 they are not reopened; their gaps are under [Known limitations](#known-limitations). No open ticket
  has a working part with no gap (KAN-96, the one in the first draft, is now Done).
- **First SFT results: none exist.** No SFT run has happened; see [First SFT results](#first-sft-results).
- Test run on a Mac on `2add95d` (one pytest call per folder): **2162 passed, 27 skipped, 1 xfailed, 27 failed.
  All 27 failures are on the known macOS-only list; none points at a code gap.** The 4 Docker sandbox tests pass
  once `DOCKER_CONFIG` points at the real `~/.docker` (D10). `evals/e2e`: 8 passed. See [Test run](#test-run).

How to read a row: *working part* is a file or module that exists on `main` (checked with `git ls-tree`, not
guessed). *Test or command* is a pytest node that was collected and run here, with its result in brackets, or
a CLI command that was run (or, for `gh`, the listing it came from). "macOS-env" marks failures that are on
the known macOS-only list (`docs/KNOWN_MACOS_TEST_FAILURES.md`); they pass in CI on Linux and are not gaps.
"(was X)" in the status column means the 16 Nov morning snapshot said X. "Done (16 Nov, D1)" means the
ticket was closed on 16 Nov under that decision in `docs/decisions-2026-11-16.md`.

## Gaps at a glance

Every row whose gap is not "none", in key order. Details are in the table. KAN-38, 40, 44, 50, 51, 52, 59, 60, 61,
66, 67, 68, 110, 127, 128 and 129 are the D11 tickets (need a model, GPU or real recordings); see
[Known limitations](#known-limitations) (d) for how they are reported.

| key | Jira status | gap |
|---|---|---|
| KAN-28 | Done | Handover notes are on main, but the integration checks on real DocStream recordings have not been run: only synthetic recordings so far (handover doc, item 1). Waits on KAN-101. |
| KAN-32 | Done | Same as KAN-28: notes on main, real-recording checks not run yet (KAN-101). |
| KAN-38 | In Progress | Code and a recorded result (test macro-F1 0.742) are on main, but the runner needs vLLM + GPU and the event XML (gitignored), so the tests that read events skip here. Jira still In Progress. |
| KAN-40 | In Progress | Verdict is provisional: +0.352 over the baseline on only 2 test sessions (needs >= 12), and the 0.10 margin is not signed off. |
| KAN-44 | To Do | Only the rule exists (stay within max_drop of batch). No streaming-vs-batch measurement: blocked on the real Model 1 (KAN-127). Acceptance row S8 says 'Not done'. |
| KAN-48 | To Do | Evidence rule not met (D3): precision 1.00 at threshold 0.40, but only 4 'same' pairs in the 19 labelled sessions; the rule (kept, D3) needs >= 20. Blocked by KAN-129 (real recordings). |
| KAN-50 | To Do | Not on main: no quantized classifier and no Model 1 FastAPI server (`runtime/model_router/app.py` is the router, not Model 1). `artifacts/acceptance/test_model2.py` skips naming KAN-50. |
| KAN-51 | To Do | Compose stack is on main (#91: router, dashboard, knowledge MCP), but there is no served Model 1 to add to it, so it does not yet replace Colab/ngrok for the whole pipeline. Stays open until KAN-50 (D11). `clean-install.yml` still has its 'Left for KAN-51' note. |
| KAN-52 | To Do | Not done: depends on KAN-50. `bench_latency.py` has the hook (`--require-target`), but no quantized model to measure. |
| KAN-59 | To Do | Not on main: no Whisper transcription; the voice path is a skip that names KAN-59. |
| KAN-60 | To Do | Not done: needs consented clips (KAN-101) and Whisper (KAN-59). |
| KAN-61 | To Do | Baseline not reproduced: `model0.windowdiff` is not computed (reported N/A), and there is no run on labelled real sessions. |
| KAN-64 | In Progress | Mechanism on main, but per its own doc 'the numbers are not agreed, so the rules are not frozen', and no candidate has been compared on dev yet. |
| KAN-65 | In Progress | Correction API, teacher models, GPU, data permission and trainrec ratification are all still `pending` in DECISIONS.md. |
| KAN-66 | To Do | Not on main: no export/train_sft/predict scripts and no training run. The Oct 29 date has passed. |
| KAN-67 | To Do | Not on main: no SFT result, no DPO/distillation. `evals/results/flywheel/` holds only `.gitkeep`. See 'First SFT results' below. |
| KAN-68 | To Do | Not done: no candidate chosen (depends on KAN-66/67). |
| KAN-85 | Done | Design doc not on main: `knowledge/README.md` links `docs/KAN-17-idr.md`, which does not exist. Code and tests are there. |
| KAN-93 | Done | Design doc (merge vs route, provenance) is not on main as a file; the decision is only visible in code and tests. |
| KAN-97 | Done | Design doc (`docs/KAN-20-*`) not on main; the hook, latency target and UX are in code, README and tests. |
| KAN-101 | In Progress | Not done: no real recordings, audio or permissions in the repo; D-DATA is `pending`. **Update 3 Dec 2026:** the mentors' permission is recorded and D-DATA is decided ([KAN-101](KAN-101-access-request.md)); the recordings stay out of git. This blocks KAN-28/32/60/129 and the real-data side of KAN-40/66. **Update 3 Dec 2026:** the mentors' permission is recorded and D-DATA is decided ([KAN-101](KAN-101-access-request.md)); the recordings stay out of git. |
| KAN-105 | To Do | Tools only: the packet and agreement scorer are on main, but two people have not labelled yet (only a SYNTHETIC demo report). |
| KAN-107 | In Progress | Bypass check blocks; admin step left: the workflow is on main and the `router bypass check` job now fails the PR (#97), but making the checks required on `main` (branch protection) is the repo admin's step (D6). Until then: nobody merges on a red check. |
| KAN-110 | To Do | Job exists but is off (`vars.FULL_BENCH_ENABLED`); it has never run on the mentors' machine and there is no labelled gold set. |
| KAN-116 | Done | Done in Jira, but the ethics document is not in the repo (the paper says so in section 6). Add it or link where it lives. |
| KAN-117 | In Progress | Outline and demo script on main; timed run-through, real outputs and the backup recording are unchecked in the rehearsal checklist. |
| KAN-118 | To Do | Not done: `evals/FREEZE.md` is structure only, values `UNSET`; waits on KAN-66/67/68. |
| KAN-119 | To Do | Not done: no handover rehearsal yet. |
| KAN-120 | To Do | Not done: M4 release due Dec 3. |
| KAN-121 | To Do | First draft on main with `[TODO: cite]` markers and open items (docs/paper/README.md). |
| KAN-127 | To Do | Not on main: live annotation still uses the rule stand-in (`capture.live start --annotate rules`). |
| KAN-128 | To Do | Not on main: no smoke test through the router to a served model (no served model, KAN-50). |
| KAN-129 | To Do | Not done: needs approved real recordings (KAN-101). |
| KAN-134 | To Do | Bypass check blocks; admin step left: since #97 the `router bypass check` job has no `continue-on-error` and fails the PR (proved on a planted bypass, run 43917158319); making it a required check is the repo admin's step (D6). |

## Test run

Run on 16 Nov 2026 from the PR worktree after merging `main` at `2add95d` (the merge only adds this doc on top),
macOS (Darwin 25.3), Python 3.12, Docker 29.2.1. One pytest call per top-level folder, so each folder's result is
separate (`python -m pytest` from the root collects the same 2217 tests; only naming `artifacts/acceptance` and
`evals/integration` together in one call fails at collection, see `docs/KNOWN_MACOS_TEST_FAILURES.md` section 6). `HOME` and `AUTODOCS_SESSIONS` were new `mktemp -d` folders (the
real `~/.autodocs` was not touched), `ROUTER_URL=http://127.0.0.1:9`, and `DOCKER_CONFIG` pointed at the real
`~/.docker` so the Docker sandbox tests find buildx (D10):

```sh
uv venv -p 3.12 .venv && uv pip install -p .venv -r requirements-dev.txt
for f in artifacts capture contracts evals knowledge runtime understanding web; do
  HOME=$(mktemp -d) AUTODOCS_SESSIONS=$(mktemp -d) ROUTER_URL=http://127.0.0.1:9 DOCKER_CONFIG=$REAL_HOME/.docker \
    .venv/bin/python -m pytest -q -rfEs --junitxml=junit-$f.xml $f
done
# total: 2162 passed, 27 skipped, 1 xfailed, 27 failed (all 27 macOS-env)
```

| folder | passed | skipped (incl. xfail) | macOS-env fail |
|---|---|---|---|
| `artifacts/` | 158 | 5 | 5 |
| `capture/` | 354 | 0 | 1 |
| `contracts/` | 240 | 0 | 0 |
| `evals/` | 313 | 8 | 13 |
| `knowledge/` | 447 | 0 | 8 |
| `runtime/` | 372 | 1 | 0 |
| `understanding/` | 211 | 14 | 0 |
| `web/` | 67 | 0 | 0 |

- **macOS-env (27):** exactly the tests listed in `docs/KNOWN_MACOS_TEST_FAILURES.md` (BSD `patch`, bash 3.2 and
  similar). That doc says they pass in CI on Ubuntu. They are not counted as gaps. One caveat: the doc says its group 1
  (`test_patch_refuses_near_miss_context`, `test_dockerfile_patch_refuses_offset`) is a real bug for Mac users.
- **Docker sandbox tests (4): pass.** The first draft reported 4 "Docker-env" failures
  (`test_d2_image_runs_under_the_sandbox_flags`, `test_d3_patch_applies_literally`,
  `test_generated_dockerfile_builds_and_runs_sandboxed`, `test_dockerfile_builds_without_running_recorded_text`).
  The cause was the temp `HOME` hiding `~/.docker/cli-plugins/docker-buildx` (D10, KNOWN_MACOS section 6), not the
  code. With `DOCKER_CONFIG` set they all pass here.
- **`evals/e2e`** (now including the dashboard e2e from #93): 8 passed, 0 skipped.
- **Commands also run on `2add95d`:** `python -m evals.bench --help` (exit 0);
  `python -m evals.retrieval.score --searcher unified --embedder hash --targets --by source` (114 queries,
  recall@10 0.75, MRR 0.58; document recall@5 0.80 / MRR@5 0.65, "met"; `both` 0.50 / 0.60);
  `cd runtime && python -m model_router.check_calls .. --exclude .` ("OK: no model calls bypass the router.");
  `docker compose config -q` (exit 0); `python -m capture.live start --help` (shows `--annotate {rules}`);
  `python -m artifacts.trainrec dataset --help` and `python runtime/bench_latency.py --help` (both exit 0,
  the latter documents `--require-target`).
- Skips that matter for this table: the flywheel F-tests (KAN-66/68), the Whisper and real-clip interviewer tests
  (KAN-59/60), the Model 1 event-XML tests (KAN-38) and `artifacts/acceptance/test_model2.py` (needs torch/peft,
  KAN-50/65). Each skip names its ticket.

## Integration table

One row per story and task, grouped by epic (live Jira parent). The Jira status is live as of 16 Nov, after today's closes. A result in brackets after a test is from the run above.

### KAN-2 · 1.1.9 Live event capture (shell hooks + asciinema importer) (epic: Done)

| key | summary | Jira status | working part on main | test or command that shows it | merged PR(s) | gap |
|---|---|---|---|---|---|---|
| KAN-25 | 1.1.9 · Design + acceptance test for live capture (hooks, event fields, terminal size) | Done | `docs/KAN-2-live-capture.md` | `capture/live/tests/test_capture.py` (17 passed) | #16 | none |
| KAN-26 | 1.1.9 · Hook-based capture writes typed JSON events; importer converts old .cast datasets | Done | `capture/live/hooks/capture.zsh`<br>`capture/live/hooks/capture.bash`<br>`capture/live/importer.py` | `capture/live/tests/test_capture.py` (17 passed) | #16 | none |
| KAN-27 | 1.1.9 · Live capture streams events into tagging and the goal tree | Done | `capture/live/daemon.py`<br>`capture/live/session.py` | `capture/live/tests/test_daemon.py` (21 passed) | #29, #54, #69 | none |
| KAN-28 | 1.1.9 · Integration checks pass on real recordings; handover notes | Done | `docs/handover-capture-and-privacy.md` | `capture/live/tests/test_import_robustness.py` (9 passed) | #28 | Handover notes are on main, but the integration checks on real DocStream recordings have not been run: only synthetic recordings so far (handover doc, item 1). Waits on KAN-101. |

### KAN-3 · #50 File-edit context (diffs of files edited in the terminal) (epic: Done)

| key | summary | Jira status | working part on main | test or command that shows it | merged PR(s) | gap |
|---|---|---|---|---|---|---|
| KAN-29 | #50 · Design + acceptance test for file-edit detection | Done | `capture/fileedit/tests/test_file_edit_acceptance.py`<br>`docs/KAN-3-file-edit.md` | `capture/fileedit/tests/test_file_edit_acceptance.py` (45 passed) | #2 | none |
| KAN-30 | #50 · file_edit events with before/after unified diffs | Done | `capture/fileedit/detect.py`<br>`capture/fileedit/snapshot.py` | `capture/fileedit/tests/test_file_edit_snapshots.py` (25 passed, 1 macOS-env fail) | #15 | none (`test_b1_vim_add_line` fails on macOS only: macOS-env) |
| KAN-31 | #50 · Diffs flow to tagging, Dockerfile templates and get_file_history | Done | `knowledge/sessions/tools.py`<br>`artifacts/generate/core.py` | `knowledge/tests/test_file_history.py` (6 passed) | #30, #75 | none |
| KAN-32 | #50 · Integration checks pass; handover notes | Done | `docs/handover-capture-and-privacy.md` | `capture/fileedit/tests/test_file_edit_acceptance.py` (45 passed) | #28 | Same as KAN-28: notes on main, real-recording checks not run yet (KAN-101). |

### KAN-4 · 1.2.1 Scrubbing at capture time (secrets, IPs, paths) (epic: Done)

| key | summary | Jira status | working part on main | test or command that shows it | merged PR(s) | gap |
|---|---|---|---|---|---|---|
| KAN-33 | 1.2.1 · Design + acceptance test for scrubbing (planted-secret test set) | Done | `capture/scrubbing/planted_set.py` | `capture/scrubbing/tests/test_planted_secrets.py` (86 passed) | #1, #53 | none |
| KAN-34 | 1.2.1 · Scrubber replaces secrets, IPs and paths with consistent placeholders | Done | `capture/scrubbing/core.py`<br>`capture/scrubbing/detect.py` | `capture/scrubbing/tests/test_scrubber.py` (43 passed) | #3, #53, #69 | none |
| KAN-35 | 1.2.1 · Scrubbing runs inside capture and diffs; recording metadata (consent, license, redaction version) | Done | `capture/live/session.py`<br>`capture/live/importer.py` | `capture/live/tests/test_privacy_pipeline.py` (48 passed) | #16 | none |
| KAN-36 | 1.2.1 · Privacy test passes: planted secrets never reach storage, prompts, logs or search | Done | `capture/live/tests/test_privacy_pipeline.py` | `capture/live/tests/test_privacy_pipeline.py` (48 passed) | #17 | none |
| KAN-144 | 1.2.1 · Scrubbing PRs reviewed and merged on main (#53, #16, #17, #60) | Done | `capture/scrubbing/` | gh pr list --state all (#16, #17, #53, #60 all MERGED) | #16, #17, #53, #60 | none |
| KAN-145 | 1.2.1 · Scrubber catches passwords typed inline (SQL, curl -u, docker login -p) | Done | `capture/scrubbing/detect.py` | `capture/scrubbing/tests/test_scrubber.py` (43 passed)<br>`runtime/tests/test_capture_scrubber.py` (21 passed) | #67 | none |
| KAN-146 | 1.2.1 · Scrubber catches secrets shown in full-screen programs (vim, less, htop) | Done | `capture/scrubbing/screen.py`<br>`capture/scrubbing/cast.py` | `capture/scrubbing/tests/test_screen.py` (24 passed) | #68 | none |

### KAN-5 · 1.1.6 AnnotationStandard tagging (goal, tool, result, mistake) (epic: To Do)

| key | summary | Jira status | working part on main | test or command that shows it | merged PR(s) | gap |
|---|---|---|---|---|---|---|
| KAN-37 | 1.1.6 · Extended AnnotationStandard schema + week-1 tagging baseline | Done | `understanding/tagging/schema/annotation_v1.schema.json`<br>`understanding/tagging/baseline.py`<br>`understanding/tagging/results/baseline_v1.json` | `understanding/tagging/tests/test_tagging.py` (25 passed, 7 skipped)<br>`contracts/tests/test_annotation_v1.py` (8 passed) | #7 | none |
| KAN-38 | 1.1.6 · Model 1 outputs goal/tool/result/mistake tags on pilot events | In Progress | `understanding/tagging/model1.py`<br>`understanding/tagging/model1_prompt.py`<br>`understanding/tagging/results/model1_v1.json` | `understanding/tagging/tests/test_model1.py` (8 passed, 1 skipped) | #8, #36 | Code and a recorded result (test macro-F1 0.742) are on main, but the runner needs vLLM + GPU and the event XML (gitignored), so the tests that read events skip here. Jira still In Progress. |
| KAN-39 | 1.1.6 · Tagging runs on live events with human review and correction | Done | `understanding/review/core.py`<br>`web/dashboard/review.py` | `understanding/review/tests/test_review.py` (21 passed) | #31 | none |
| KAN-40 | 1.1.6 · Tag F1 beats the baseline on the held-out set; handover notes | In Progress | `understanding/tagging/compare.py`<br>`understanding/tagging/data/pass_rule_v1.json`<br>`understanding/tagging/results/kan40_v1.json` | `understanding/tagging/tests/test_compare.py` (12 passed, 1 skipped) | #37 | Verdict is provisional: +0.352 over the baseline on only 2 test sessions (needs >= 12), and the 0.10 margin is not signed off. |

### KAN-6 · 1.1.4 Live annotation (streaming Model 1, goal/subgoal tree) (epic: To Do)

| key | summary | Jira status | working part on main | test or command that shows it | merged PR(s) | gap |
|---|---|---|---|---|---|---|
| KAN-41 | 1.1.4 · Design + acceptance test for streaming annotation (past context only) | Done | `docs/KAN-6-streaming-annotation.md`<br>`understanding/streaming/annotator.py` | `understanding/streaming/tests/test_streaming.py` (26 passed) | #21 | none |
| KAN-42 | 1.1.4 · Model 1 annotates each event as soon as Model 0 closes it | Done | `understanding/streaming/annotator.py` | `understanding/streaming/tests/test_streaming.py` (26 passed) | #21 | none (runs on recorded replies / the rule stand-in; the real Model 1 is KAN-127) |
| KAN-43 | 1.1.4 · Goal/subgoal tree updates live during a session | Done | `understanding/streaming/annotator.py`<br>`contracts/annotation_v1.py` | `understanding/streaming/tests/test_streaming.py` (26 passed) | #21 | none |
| KAN-44 | 1.1.4 · Streaming quality within the agreed margin of batch; handover notes | To Do | `evals/bench/rules.py` | `evals/bench/tests/test_rules.py` (42 passed) | - | Only the rule exists (stay within max_drop of batch). No streaming-vs-batch measurement: blocked on the real Model 1 (KAN-127). Acceptance row S8 says 'Not done'. |

### KAN-7 · 1.1.10 Merging repeated runs into canonical procedures (epic: To Do)

| key | summary | Jira status | working part on main | test or command that shows it | merged PR(s) | gap |
|---|---|---|---|---|---|---|
| KAN-45 | 1.1.10 · Design + hand-labeled same-task pairs for merging | Done | `understanding/procedures/data/same_task_v1.json`<br>`understanding/procedures/evaluate.py` | `understanding/procedures/tests/test_evaluate.py` (9 passed) | #58 | none |
| KAN-46 | 1.1.10 · Embed event summaries and align repeated runs | Done | `understanding/procedures/core.py` | `understanding/procedures/tests/test_procedures.py` (10 passed) | #22 | none |
| KAN-47 | 1.1.10 · Canonical procedures feed Dockerfile and automation generation | Done | `artifacts/generate/core.py` | `artifacts/generate/tests/test_generate.py` (75 passed, 5 macOS-env fail) | #25 | none (5 tests in this file fail on macOS only: macOS-env) |
| KAN-48 | 1.1.10 · Same-task precision meets the target; handover notes | To Do | `understanding/procedures/evaluate.py`<br>`understanding/procedures/results/same_task_v1-2026-11-16.json` | `understanding/procedures/tests/test_evaluate.py` (9 passed) | #88 | Evidence rule not met (D3): precision 1.00 at threshold 0.40, but only 4 'same' pairs in the 19 labelled sessions (all 171 pairs labelled); the kept rule (precision >= 0.90 on >= 20 'same' pairs) needs 20. Blocked by KAN-129. |

### KAN-8 · 1.1.8 Model deployment (quantized models, FastAPI, docker-compose) (epic: To Do)

| key | summary | Jira status | working part on main | test or command that shows it | merged PR(s) | gap |
|---|---|---|---|---|---|---|
| KAN-49 | 1.1.8 · Design + measure baseline latency on the agreed lab hardware | Done | `runtime/bench_latency.py`<br>`runtime/eval/results/latency_floor_jack-dev-mac-m5pro_20261105.json`<br>`docs/KAN-8-model-deployment.md` | `runtime/tests/test_bench_latency.py` (18 passed, 1 skipped) | #39 | none |
| KAN-50 | 1.1.8 · Quantized classifier on CPU; Model 1 served behind FastAPI | To Do | (nothing on main) | (none) | - | Not on main: no quantized classifier and no Model 1 FastAPI server (`runtime/model_router/app.py` is the router, not Model 1). `artifacts/acceptance/test_model2.py` skips naming KAN-50. |
| KAN-51 | 1.1.8 · docker-compose deployment replaces Colab/ngrok for the whole pipeline | To Do | `docker-compose.yml`<br>`deploy/Dockerfile`<br>`deploy/healthcheck.py`<br>`deploy/README.md` | `evals/integration/test_compose_file.py` (27 passed)<br>`docker compose config -q` (ran: exit 0) | #91 | Compose stack for router, dashboard and knowledge MCP is on main, but there is no served Model 1 to put in it (KAN-50), so it does not yet cover the whole pipeline. Stays open until KAN-50 (D11). `docker compose up` was not run here (it would mount the real `~/.autodocs`). |
| KAN-52 | 1.1.8 · Speed and quality tests pass on quantized models; handover notes | To Do | `runtime/bench_latency.py` | (none) | - | Not done: depends on KAN-50. `bench_latency.py` has the hook (`--require-target`), but no quantized model to measure. |

### KAN-9 · 2.2.44 Local/cloud LLM router (epic: Done)

| key | summary | Jira status | working part on main | test or command that shows it | merged PR(s) | gap |
|---|---|---|---|---|---|---|
| KAN-53 | 2.2.44 · Design the routing policy (what may leave the machine) + acceptance test | Done | `runtime/model_router/policy.py`<br>`docs/KAN-9-llm-router.md` | `runtime/tests/test_router_acceptance.py` (248 passed)<br>`runtime/tests/test_policy.py` (13 passed) | #9 | none |
| KAN-54 | 2.2.44 · Router sends simple scrubbed events local, complex ones to cloud only if allowed | Done | `runtime/model_router/router.py`<br>`runtime/model_router/classifier.py` | `runtime/tests/test_router.py` (9 passed) | #10 | none |
| KAN-55 | 2.2.44 · All model calls in the pipeline go through the router | Done | `runtime/model_router/integrations/model1.py`<br>`runtime/model_router/check_calls.py` | `runtime/tests/test_pipeline_integration.py` (5 passed)<br>`runtime/tests/test_model1_adapter.py` (4 passed) | #11 | none |
| KAN-56 | 2.2.44 · Test passes: nothing reaches the cloud without approval; handover notes | Done | `runtime/HANDOVER.md`<br>`runtime/eval/route_eval.py` | `runtime/tests/test_privacy.py` (10 passed)<br>`runtime/tests/test_router_acceptance.py` (248 passed) | #12 | none |

### KAN-10 · 2.1.28 AI voice interviewer (Whisper) (epic: To Do)

| key | summary | Jira status | working part on main | test or command that shows it | merged PR(s) | gap |
|---|---|---|---|---|---|---|
| KAN-57 | 2.1.28 · Design + consented clips and transcript fixtures | Done (was In Progress) | `understanding/interview/fixtures.py`<br>`docs/KAN-10-voice-interviewer.md` | `understanding/interview/tests/test_interview_fixtures.py` (24 passed, 2 skipped) | #40 | none (synthetic fixtures; real consented clips are KAN-101) |
| KAN-58 | 2.1.28 · Interviewer asks "why?" about mistake and discovery events (on fixtures) | Done | `understanding/interview/core.py` | `understanding/interview/tests/test_interview.py` (19 passed) | #32, #75 | none |
| KAN-59 | 2.1.28 · Answers attached to events using real Whisper transcription | To Do | (nothing on main) | `understanding/interview/tests/test_interview_acceptance.py` (13 passed, 2 skipped, 1 xfailed) (Whisper test skips: faster_whisper not installed, 'KAN-59') | - | Not on main: no Whisper transcription; the voice path is a skip that names KAN-59. |
| KAN-60 | 2.1.28 · Integration checks pass; handover notes | To Do | (nothing on main) | `understanding/interview/tests/test_interview_acceptance.py` (13 passed, 2 skipped, 1 xfailed) (skips: needs KAN-101 clips + KAN-59) | - | Not done: needs consented clips (KAN-101) and Whisper (KAN-59). |

### KAN-11 · 1.1.7 Benchmark and eval harness (CI gate) (epic: To Do)

| key | summary | Jira status | working part on main | test or command that shows it | merged PR(s) | gap |
|---|---|---|---|---|---|---|
| KAN-61 | 1.1.7 · Reproduce the Model 0/1 baseline scores (M1) | To Do | `evals/bench/candidate.py` | `evals/bench/tests/test_candidate.py` (8 passed) | - | Baseline not reproduced: `model0.windowdiff` is not computed (reported N/A), and there is no run on labelled real sessions. |
| KAN-62 | 1.1.7 · Benchmark suite + description rubric on the labelled test set | Done | `evals/bench/runner.py`<br>`evals/bench/metrics.py` | `evals/bench/tests/test_bench.py` (13 passed) | #23 | none |
| KAN-63 | 1.1.7 · Benchmark wired into CI: quick checks per PR, weekly full run | Done (was In Progress) | `.github/workflows/ci.yml` (job `benchmark`)<br>`evals/bench/__main__.py` | `evals/bench/tests/` (85 passed)<br>`python -m evals.bench --help` (ran: exit 0) | #35, #70 | none for the per-PR gate (weekly full run is KAN-110) |
| KAN-64 | 1.1.7 · Pass rules frozen; candidate models compared on the dev set | In Progress | `evals/rules.json`<br>`evals/bench/rules.py`<br>`evals/bench/compare.py`<br>`docs/KAN-11-pass-rules.md` | `evals/bench/tests/test_rules.py` (42 passed)<br>`evals/bench/tests/test_compare.py` (22 passed) | #41 | Mechanism on main, but per its own doc 'the numbers are not agreed, so the rules are not frozen', and no candidate has been compared on dev yet. |

### KAN-12 · 2.1.27 Data flywheel and distillation (SFT, DPO) (epic: To Do)

| key | summary | Jira status | working part on main | test or command that shows it | merged PR(s) | gap |
|---|---|---|---|---|---|---|
| KAN-65 | 2.1.27 · Check the mentors' correction API; book GPU time; approve teacher models | In Progress | `evals/flywheel/DECISIONS.md`<br>`docs/KAN-12-flywheel.md`<br>`evals/FREEZE.md` | `evals/flywheel/tests/test_flywheel_acceptance.py` (1 passed, 8 skipped) | #42 | Correction API, teacher models, GPU, data permission and trainrec ratification are all still `pending` in DECISIONS.md. |
| KAN-66 | 2.1.27 · Small training run works end to end (by Oct 29) | To Do | (nothing on main) | `evals/flywheel/tests/test_flywheel_acceptance.py` (1 passed, 8 skipped) (F1-F6 skip, naming KAN-66) | - | Not on main: no export/train_sft/predict scripts and no training run. The Oct 29 date has passed. |
| KAN-67 | 2.1.27 · First SFT results recorded; DPO and distillation experiments running | To Do | (nothing on main) | (none) | - | Not on main: no SFT result, no DPO/distillation. `evals/results/flywheel/` holds only `.gitkeep`. See 'First SFT results' below. |
| KAN-68 | 2.1.27 · Experiments finished; one candidate model chosen on dev data | To Do | (nothing on main) | `evals/flywheel/tests/test_flywheel_acceptance.py` (1 passed, 8 skipped) (F8 skips, naming KAN-68) | - | Not done: no candidate chosen (depends on KAN-66/67). |

### KAN-13 · 1.2.16 Retrieval eval set (recall@k, MRR) (epic: Done)

| key | summary | Jira status | working part on main | test or command that shows it | merged PR(s) | gap |
|---|---|---|---|---|---|---|
| KAN-69 | 1.2.16 · Agree the query/answer format with Group 6; first 20 queries | Done | `evals/retrieval/schema.py`<br>`evals/retrieval/README.md` | `evals/retrieval/tests/test_retrieval_queries.py` (30 passed) | #43 | none |
| KAN-70 | 1.2.16 · 100+ queries across sessions and documents with expected record ids | Done | `evals/retrieval/corpus.json`<br>`evals/retrieval/build_corpus.py` | `evals/retrieval/tests/test_retrieval_queries.py` (30 passed) | #43 | none |
| KAN-71 | 1.2.16 · recall@k and MRR reported on the integrated search | Done (was To Do) | `evals/retrieval/score.py`<br>`evals/results/retrieval/2026-11-16-unified-hash-64.json`<br>`evals/results/retrieval/2026-11-16-unified-bge-small.json` | `evals/retrieval/tests/test_retrieval_score.py` (25 passed)<br>`python -m evals.retrieval.score --searcher unified --embedder hash --targets` (ran: recall@10 0.75, MRR 0.58; KAN-88 targets met) | #89, #95 | none |
| KAN-72 | 1.2.16 · Retrieval eval runs in CI; results for the handover | Done (was To Do) | `.github/workflows/ci.yml` (retrieval gate)<br>`evals/retrieval/floors.json` (incl. `by.source.both`, #96) | `evals/retrieval/tests/test_retrieval_gate.py` (13 passed) | #89, #96 | none |

### KAN-14 · 1.1.2 → 2.1.24 Session → Dockerfile → automation scripts (epic: Done)

| key | summary | Jira status | working part on main | test or command that shows it | merged PR(s) | gap |
|---|---|---|---|---|---|---|
| KAN-73 | 1.1.2 · Recover the old Model 2 (Dockerizer); design + acceptance test | Done | `artifacts/acceptance/spec.py`<br>`docs/KAN-14-dockerfile.md` | `artifacts/acceptance/test_acceptance.py` (19 passed, 2 skipped)<br>`artifacts/acceptance/test_model2.py` (1 passed, 3 skipped) | #44, #66 | none (test_model2 skips without torch/peft; the Docker sandbox tests pass with `DOCKER_CONFIG` set, see Test run) |
| KAN-74 | 1.1.2 · Session → Dockerfile on approved data; builds in a sandbox | Done (was To Do) | `artifacts/generate/core.py`<br>`artifacts/acceptance/generators.py` | `artifacts/acceptance/test_acceptance.py` (19 passed, 2 skipped) | #66 (acceptance on the real renderer) | none (Docker sandbox tests pass with `DOCKER_CONFIG` set, see Test run) |
| KAN-75 | 2.1.24 · Extend to automation scripts using file_edit templates and canonical procedures | Done | `artifacts/generate/core.py`<br>`docs/KAN-14-automation.md` | `artifacts/generate/tests/test_generate.py` (75 passed, 5 macOS-env fail) | #25, #69 | none (5 macOS-env failures, see KAN-47) |
| KAN-76 | 2.1.24 · Generated files build and run in sandbox tests; handover notes | Done | `artifacts/generate/core.py` | `artifacts/generate/tests/test_sandbox.py` (2 passed) | #34 | none (the Docker test passes with `DOCKER_CONFIG` set, see Test run) |

### KAN-15 · 1.2.11 Incident post-mortem generator (epic: Done)

| key | summary | Jira status | working part on main | test or command that shows it | merged PR(s) | gap |
|---|---|---|---|---|---|---|
| KAN-77 | 1.2.11 · Design + acceptance test for post-mortems | Done | `docs/KAN-15-postmortems.md`<br>`artifacts/postmortem/core.py` | `artifacts/postmortem/tests/test_postmortem.py` (34 passed) | #19, #69 | none |
| KAN-78 | 1.2.11 · Mistake-tagged event chains → timeline, root cause and fix | Done | `artifacts/postmortem/core.py` | `artifacts/postmortem/tests/test_postmortem.py` (34 passed) | #19 | none |
| KAN-79 | 1.2.11 · Post-mortems available in the Artifact generator screen | Done (was To Do) | `web/dashboard/generator.py` | `web/dashboard/tests/test_review_generate.py` (25 passed) | #71 | none |
| KAN-80 | 1.2.11 · Integration checks pass; handover notes | Done | `evals/integration/test_analysis_integration.py` | `evals/integration/test_analysis_integration.py` (16 passed) | #33 | none |

### KAN-16 · 2.1.26 Training-data factory (agent trajectories) (epic: Done)

| key | summary | Jira status | working part on main | test or command that shows it | merged PR(s) | gap |
|---|---|---|---|---|---|---|
| KAN-81 | 2.1.26 · Design the trajectory export (shared training-record format) | Done | `artifacts/trainrec/core.py`<br>`docs/KAN-16-training-records.md` | `artifacts/trainrec/tests/test_trainrec.py` (14 passed) | #20 | none |
| KAN-82 | 2.1.26 · Export events + tags + diffs as SFT and preference trajectories | Done | `artifacts/trainrec/core.py` | `artifacts/trainrec/tests/test_trainrec.py` (14 passed) | #20 | none |
| KAN-83 | 2.1.26 · Factory output feeds the data flywheel (2.1.27) | Done | `artifacts/trainrec/dataset.py` | `artifacts/trainrec/tests/test_dataset.py` (13 passed) | #26 | none (datasets build; nothing trains on them yet, see KAN-66) |
| KAN-84 | 2.1.26 · Integration checks pass; handover notes | Done | `evals/integration/test_analysis_integration.py` | `evals/integration/test_analysis_integration.py` (16 passed) | #33 | none |

### KAN-17 · 1.2.15 IDR: offline document index over MCP (epic: To Do)

| key | summary | Jira status | working part on main | test or command that shows it | merged PR(s) | gap |
|---|---|---|---|---|---|---|
| KAN-85 | 1.2.15 · Design + acceptance test: Record format, search() API, MCP tool list | Done | `knowledge/search/records.py`<br>`contracts/group6.py` | `knowledge/tests/test_idr.py` (13 passed) | #6 | Design doc not on main: `knowledge/README.md` links `docs/KAN-17-idr.md`, which does not exist. Code and tests are there. |
| KAN-86 | 1.2.15 · Watcher → Docling → SQLite hybrid index; search_documents over MCP | Done | `knowledge/idr/indexer.py`<br>`knowledge/idr/server.py`<br>`knowledge/search/index.py` | `knowledge/tests/test_idr.py` (13 passed)<br>`knowledge/tests/test_index.py` (8 passed) | #6 | none |
| KAN-87 | 1.2.15 · Inclusion/Exclusion Zones + CSV/JSON change tracking (list_recent_changes) | Done | `knowledge/idr/zones.py`<br>`knowledge/idr/watch.py` | `knowledge/tests/test_zones.py` (45 passed, 1 macOS-env fail) | #48 | none (`test_excluding_a_folder_deletes_its_records` fails on macOS only: macOS-env) |
| KAN-88 | 1.2.15 · Retrieval eval passes; handover notes | Done (16 Nov, D1) | `knowledge/idr/eval.py`<br>`evals/results/retrieval/README.md` | `knowledge/tests/test_retrieval.py` (22 passed)<br>`evals/retrieval/tests/test_retrieval_handover.py` (8 passed) | #49, #59, #89, #95 | none: target adopted for this corpus (D1) and met: document recall@5 / MRR@5 0.80 / 0.65 (hash, re-run here) and 0.83 / 0.69 (bge-small, committed result). |

### KAN-18 · 1.2.5 AutoDocs MCP server (search past terminal sessions) (epic: Done)

| key | summary | Jira status | working part on main | test or command that shows it | merged PR(s) | gap |
|---|---|---|---|---|---|---|
| KAN-89 | 1.2.5 · 20–50 mock events with AnnotationStandard tags + acceptance tests | Done | `knowledge/sessions/mock.py` | `knowledge/tests/test_mock_events.py` (12 passed) | #4 | none |
| KAN-90 | 1.2.5 · search_events + how_did_i_fix on mock events | Done | `knowledge/sessions/tools.py` | `knowledge/tests/test_session_tools.py` (34 passed) | #5 | none |
| KAN-91 | 1.2.5 · Adapter to real tagged events; get_file_history on file_edit diffs | Done | `knowledge/sessions/adapter.py` | `knowledge/tests/test_adapter.py` (67 passed)<br>`knowledge/tests/test_file_history.py` (6 passed) | #50, #61 | none |
| KAN-92 | 1.2.5 · generate_runbook + secret-tag filter; integration checks; handover notes | Done | `knowledge/sessions/tools.py`<br>`knowledge/llm.py` | `knowledge/tests/test_integration.py` (16 passed) | #51 | none |

### KAN-19 · 1.2.18 Unified local knowledge agent (sessions + documents) (epic: To Do)

| key | summary | Jira status | working part on main | test or command that shows it | merged PR(s) | gap |
|---|---|---|---|---|---|---|
| KAN-93 | 1.2.18 · Design: merge vs route, provenance format, acceptance test | Done | `knowledge/agent/knowledge.py` | `knowledge/tests/test_agent.py` (13 passed) | #46 | Design doc (merge vs route, provenance) is not on main as a file; the decision is only visible in code and tests. |
| KAN-94 | 1.2.18 · One MCP endpoint with merged results and source labels | Done | `knowledge/agent/server.py`<br>`knowledge/agent/knowledge.py` | `knowledge/tests/test_agent.py` (13 passed) | #46 | none |
| KAN-95 | 1.2.18 · ask tool answers with citations; link file_edit events to indexed files | Done | `knowledge/agent/ask.py` | `knowledge/tests/test_ask.py` (28 passed) | #52 | none |
| KAN-96 | 1.2.18 · Integration checks pass; handover notes | Done (16 Nov, D2) | `knowledge/README.md` ("Connecting a client")<br>`knowledge/tests/test_integration.py` | `knowledge/tests/test_integration.py` (16 passed)<br>`evals/retrieval/tests/test_retrieval_handover.py::test_the_adapter_ranks_what_the_mcp_search_tool_returns` (1 passed) | #57, #89, #96 | none: pass rule per D2 (no numeric target for mixed `both` queries; numbers recorded, hash 0.50 / 0.60, and held by the `both` CI floors from #96). |

### KAN-20 · 2.2.32 Proactive terminal copilot (hint after a repeated failure) (epic: Done)

| key | summary | Jira status | working part on main | test or command that shows it | merged PR(s) | gap |
|---|---|---|---|---|---|---|
| KAN-97 | 2.2.32 · Design + acceptance test: zsh hook, latency target, hint UX | Done | `knowledge/copilot/hooks/autodocs-hints.zsh`<br>`knowledge/copilot/checks.py` | `knowledge/tests/test_copilot.py` (49 passed, 6 macOS-env fail) | #47 | Design doc (`docs/KAN-20-*`) not on main; the hook, latency target and UX are in code, README and tests. |
| KAN-98 | 2.2.32 · precmd hook → local API → one-line hint after a repeated failure | Done | `knowledge/copilot/api.py`<br>`knowledge/copilot/hooks/autodocs-hints.bash` | `knowledge/tests/test_copilot.py` (49 passed, 6 macOS-env fail) | #47 | none (6 `[bash]` cases fail on macOS only: macOS-env) |
| KAN-99 | 2.2.32 · Hints use real events and error text; on/off/quiet controls | Done | `knowledge/copilot/live.py`<br>`knowledge/copilot/hints.py` | `knowledge/tests/test_live_hints.py` (23 passed) | #55, #62 | none |
| KAN-100 | 2.2.32 · Latency and usefulness checks pass; handover notes | Done | `knowledge/copilot/checks.py` | `knowledge/tests/test_checks.py` (5 passed) | #56 | none |

### KAN-21 · Shared contracts and data (M1 foundations) (epic: To Do)

| key | summary | Jira status | working part on main | test or command that shows it | merged PR(s) | gap |
|---|---|---|---|---|---|---|
| KAN-101 | Recordings, audio and model access: inventory + permissions from the mentors | In Progress | (nothing on main) | (none) | - | Not done: no real recordings, audio or permissions in the repo; D-DATA is `pending`. **Update 3 Dec 2026:** the mentors' permission is recorded and D-DATA is decided ([KAN-101](KAN-101-access-request.md)); the recordings stay out of git. This blocks KAN-28/32/60/129 and the real-data side of KAN-40/66. **Update 3 Dec 2026:** the mentors' permission is recorded and D-DATA is decided ([KAN-101](KAN-101-access-request.md)); the recordings stay out of git. |
| KAN-102 | Event schema v1 published (events, file_edit, evidence ids) | Done | `contracts/events.py` | `contracts/tests/test_events.py` (47 passed) | #14 | none |
| KAN-103 | Correction format + one training-record format agreed | Done | `contracts/events.py`<br>`artifacts/trainrec/core.py` | `artifacts/trainrec/tests/test_trainrec.py` (14 passed) | #20 | none (DECISIONS.md still lists trainrec-v1 ratification as `pending`) |
| KAN-104 | Runtime interface agreed (how every group calls models) | Done | `runtime/model_router/client.py`<br>`runtime/README.md` | `runtime/tests/test_app.py` (8 passed) | #11 | none |
| KAN-105 | Pilot labeling: two people label 3–5 excerpts | To Do | `understanding/tagging/data/pilot_packet.py`<br>`understanding/tagging/data/pilot_agreement.py` | `understanding/tagging/tests/test_pilot.py` (44 passed) | #87 | Tools only: the packet and agreement scorer are on main, but two people have not labelled yet (only a SYNTHETIC demo report). |
| KAN-106 | Mock events + recorded model replies shared with every group | Done | `contracts/fixtures/build.py`<br>`contracts/fixtures/replay.py` | `contracts/fixtures/tests/test_contract_fixtures.py` (4 passed) | #18 | none |

### KAN-22 · Testing and CI (epic: To Do)

| key | summary | Jira status | working part on main | test or command that shows it | merged PR(s) | gap |
|---|---|---|---|---|---|---|
| KAN-107 | GitHub Actions: quick checks on every pull request (pytest, Gitleaks) | In Progress | `.github/workflows/ci.yml`<br>`.gitleaks.toml` | `contracts/tests/` (236 passed) (any folder: `python -m pytest <folder>`) | #38, #66, #70, #97 | Bypass check blocks; admin step left: the `router bypass check` job fails the PR since #97, but making checks required on `main` (branch protection) is the repo admin's step (D6). |
| KAN-108 | Contract tests: every component reads/writes the shared event format, even broken recordings | Done | `contracts/events.py` | `contracts/tests/test_contracts.py` (16 passed)<br>`contracts/tests/test_cross_group.py` (5 passed) | #18 | none |
| KAN-109 | Integration tests: golden sessions → expected outputs across groups | Done | `evals/golden/test_golden.py` | `evals/golden/test_golden.py` (11 passed) | #27 | none |
| KAN-110 | Weekly full model run on the mentors' machine (about 8 h) | To Do | `.github/workflows/ci.yml` (job `full-benchmark`) | (none) | - | Job exists but is off (`vars.FULL_BENCH_ENABLED`); it has never run on the mentors' machine and there is no labelled gold set. |
| KAN-122 | Merge train: land all open PR stacks on main | Done | (process ticket, no file) | gh pr list --state all (#1-#99 merged except #92, this PR) | #1-#99 | none |
| KAN-123 | M3 integration check: every ticket's working part on main, gaps listed | To Do | `docs/KAN-123-integration-check.md` | (this file) | #92 (this PR) | This table, verified on `2add95d`; Phuc checks it and closes KAN-123 (D8). |
| KAN-124 | One session store: a finished session is one annotated file every stage can find | Done | `contracts/store.py`<br>`knowledge/sessions/adapter.py` (empty-store fallback, #98) | `contracts/tests/test_store.py` (7 passed)<br>`evals/integration/test_session_store.py` (1 passed)<br>`knowledge/tests/test_adapter.py::test_a_store_with_only_an_empty_live_folder_gives_the_mock_sessions` (1 passed)<br>`knowledge/tests/test_session_reload.py::test_servers_started_on_an_empty_store_switch_to_its_first_session` (2 passed) | #72, #98 | none (follow-up #98: a store with no session files now falls back to the sample sessions, D9a) |
| KAN-125 | Golden test: carry golden sessions through search and Q&A | Done (was In Review) | `evals/golden/test_golden_knowledge.py` | `evals/golden/test_golden_knowledge.py` (4 passed)<br>`evals/golden/test_golden_knowledge.py::test_each_event_is_loaded_once` (1 passed) | #65, #94 | none (#94: the load-once test now checks event ids are distinct, so it can fail, D9b) |
| KAN-126 | Privacy test: extend to search, MCP, hints, Q&A and the dashboard | Done | `knowledge/tests/test_privacy_index.py` | `knowledge/tests/test_privacy_index.py` (99 passed) | #81 | none |
| KAN-127 | Connect real Model 1 to live annotation | To Do | (nothing on main) | (none) | - | Not on main: live annotation still uses the rule stand-in (`capture.live start --annotate rules`). |
| KAN-128 | Real-model smoke test: every model caller through the router to a served model | To Do | (nothing on main) | (none) | - | Not on main: no smoke test through the router to a served model (no served model, KAN-50). |
| KAN-129 | Run approved real recordings through the whole pipeline | To Do | (nothing on main) | (none) | - | Not done: needs approved real recordings (KAN-101). |
| KAN-130 | One CI workflow for every folder, and one command that runs all tests | Done | `.github/workflows/ci.yml`<br>`requirements-dev.txt` | `evals/integration/test_repo_layout.py` (7 passed)<br>`python -m pytest --co -q` from the repo root (ran: 2217 tests collected, the same 2217 the per-folder run below ran) | #73 | none |
| KAN-131 | Router uses capture's scrubber | Done | `runtime/model_router/scrub.py` | `runtime/tests/test_capture_scrubber.py` (21 passed) | #60 | none |
| KAN-132 | Demo smoke test: every Path B command runs on main | Done (was In Review) | `evals/demo/smoke.py` | `evals/demo/tests/test_demo_smoke.py` (7 passed)<br>`evals/demo/tests/test_demo_hermetic.py` (3 passed) | #63 | none |
| KAN-133 | Whole-system config: every setting and port in one place | Done | `.env.example`<br>`docs/KAN-133-settings-and-ports.md` | `evals/integration/test_settings_and_ports.py` (18 passed) | #79 | none |
| KAN-134 | Router bypass check: no false alarms, then make it required | To Do | `.github/workflows/ci.yml` (job `router-bypass-check`)<br>`runtime/model_router/check_calls.py` | `cd runtime && python -m model_router.check_calls .. --exclude .` (ran: "OK: no model calls bypass the router.") | #66, #97 | Bypass check blocks; admin step left: since #97 the job has no `continue-on-error` and fails the PR (a planted bypass failed it in run 43917158319); making it a required check is the repo admin's step (D6). |
| KAN-135 | Capture hooks and hint hooks work together in one shell | Done | `capture/live/hooks/capture.zsh`<br>`knowledge/copilot/hooks/autodocs-hints.zsh` | `evals/integration/test_hooks_together.py` (21 passed, 13 macOS-env fail) | #76 | none (the `test_bash_*` cases fail on macOS only: macOS-env; zsh cases pass) |
| KAN-136 | Sessions finished while servers run become searchable without a restart | Done | `knowledge/sessions/server.py`<br>`knowledge/agent/server.py` | `knowledge/tests/test_session_reload.py` (6 passed) | #77 | none |
| KAN-137 | Contract tests for readers: every reader handles every fixture and damaged file | Done | `contracts/tests/test_readers.py` | `contracts/tests/test_readers.py` (153 passed) | #80 | none |
| KAN-138 | Correction round trip: one review correction shows up in every later stage | Done | `evals/integration/test_correction_round_trip.py` | `evals/integration/test_correction_round_trip.py` (1 passed) | #83 | none |
| KAN-139 | Stage-failure tests: a stopped stage never hangs the shell or loses events | Done | `capture/live/recover.py` | `evals/integration/test_stage_failures.py` (6 passed)<br>`knowledge/tests/test_search_stage_failures.py` (1 passed, 1 macOS-env fail) | #82 | none (one hints case fails on macOS only: macOS-env) |
| KAN-140 | Hostile-recording test: untrusted terminal output through every stage | Done | `evals/integration/test_hostile_recording.py` | `evals/integration/test_hostile_recording.py` (15 passed) | #74 | none (the Docker test passes with `DOCKER_CONFIG` set, see Test run) |
| KAN-141 | Reconcile parallel work: one implementation each, acceptance tests run on real code | Done | `evals/bench/candidate.py`<br>`understanding/interview/mock.py` | `evals/bench/tests/test_candidate.py` (8 passed) | #75 | none |
| KAN-142 | Clean-machine install test: clone to working pipeline from the README | Done | `evals/install/clean_install.sh`<br>`.github/workflows/clean-install.yml` | `evals/install/tests/test_readme_steps.py` (5 passed)<br>`evals/install/tests/test_clean_install.py` (1 passed) | #78 | none |
| KAN-143 | Dashboard end-to-end test: review, correct, generate, ask | Done (was To Do) | `evals/e2e/test_e2e_dashboard.py`<br>`evals/e2e/conftest.py` | `evals/e2e/test_e2e_dashboard.py::test_review_correct_generate_ask_over_http` (1 passed)<br>`evals/e2e/` (8 passed) | #90, #93 | none |

### KAN-23 · Web dashboard (browser screens from the UX prototype) (epic: Done)

| key | summary | Jira status | working part on main | test or command that shows it | merged PR(s) | gap |
|---|---|---|---|---|---|---|
| KAN-111 | Sessions home: list recorded sessions with date and status | Done | `web/dashboard/pages.py`<br>`web/dashboard/server.py` | `web/dashboard/tests/test_dashboard.py` (19 passed) | #24 | none |
| KAN-112 | Session review: goal tree, original terminal output, highlighted mistakes, tag correction | Done (was To Do) | `web/dashboard/review.py` | `web/dashboard/tests/test_review_generate.py` (25 passed) | #71 | none |
| KAN-113 | Artifact generator: pick an output type, preview it, export it | Done (was To Do) | `web/dashboard/generator.py` | `web/dashboard/tests/test_review_generate.py` (25 passed) | #71 | none |
| KAN-114 | Ask / search: questions across sessions with citations back to Session review | Done (was In Review) | `web/dashboard/ask.py` | `web/dashboard/tests/test_dashboard_ask.py` (23 passed) | #64 | none |
| KAN-115 | Privacy & cloud settings: scrubbing rules and what may leave the machine | Done | `web/dashboard/settings.py`<br>`web/dashboard/router_policy.py` | `web/dashboard/tests/test_dashboard.py` (19 passed) | #24 | none |

### KAN-24 · Course deliverables (ethics doc, presentation, handover, final paper) (epic: To Do)

| key | summary | Jira status | working part on main | test or command that shows it | merged PR(s) | gap |
|---|---|---|---|---|---|---|
| KAN-116 | Ethics document: consent, capture and cloud policies, correction provenance, generated-code safety | Done | (nothing on main) | (none) | - | Done in Jira, but the ethics document is not in the repo (the paper says so in section 6). Add it or link where it lives. |
| KAN-117 | Presentation: slides, live demo and backup recording ready | In Progress | `docs/presentation/outline.md`<br>`docs/presentation/demo-script.md`<br>`docs/presentation/rehearsal-checklist.md` | (none) | #45, #85 | Outline and demo script on main; timed run-through, real outputs and the backup recording are unchecked in the rehearsal checklist. |
| KAN-118 | Candidate freeze: experiments done; data, prompts and scorers frozen | To Do | `evals/FREEZE.md` | (none) | - | Not done: `evals/FREEZE.md` is structure only, values `UNSET`; waits on KAN-66/67/68. |
| KAN-119 | Handover rehearsal: a teammate who didn't build it rebuilds the system | To Do | `docs/presentation/rehearsal-checklist.md` | (none) | - | Not done: no handover rehearsal yet. |
| KAN-120 | M4 release + handover package (working software due Dec 3) | To Do | (nothing on main) | (none) | - | Not done: M4 release due Dec 3. |
| KAN-121 | Final paper: problem, approach, architecture, evaluation, limitations, ethics | To Do | `docs/paper/final-paper.md` | (none) | #86 | First draft on main with `[TODO: cite]` markers and open items (docs/paper/README.md). |

### No epic

| key | summary | Jira status | working part on main | test or command that shows it | merged PR(s) | gap |
|---|---|---|---|---|---|---|
| KAN-147 | Resizing the terminal makes the session's information get read again | Done (was To Do) | `capture/live/text.py`<br>`docs/KAN-147-resize-redraw.md` | `capture/live/tests/test_resize_redraw.py` (23 passed) | #84 | none |

## First SFT results

**There are no SFT results. No training run of any size has happened, on `main` or anywhere this check could
find.** The KAN-12 epic's dates (small run by Oct 29, first SFT results by Nov 12) have both passed; the
candidate freeze is Nov 24.

What exists on `main`:

| Piece | Where | State |
|---|---|---|
| Training-record format and export (SFT + preference records) | `artifacts/trainrec/core.py` (KAN-81/82/103) | works; `artifacts/trainrec/tests/test_trainrec.py` passes |
| SFT/DPO dataset builder, split by task | `artifacts/trainrec/dataset.py` (KAN-83), `python -m artifacts.trainrec dataset SESSIONS_DIR -o out_dir` | works; `artifacts/trainrec/tests/test_dataset.py` passes. Nothing trains on its output yet |
| Flywheel design, acceptance test F1-F8 | `docs/KAN-12-flywheel.md`, `evals/flywheel/tests/test_flywheel_acceptance.py` | 1 drift-guard test passes, F1-F8 skip on purpose, each naming KAN-66/68 |
| Training scripts (`export.py`, `train_sft.py`, `predict.py`, DPO, distillation) | `evals/flywheel/README.md` lists them under KAN-66/67 | **not on `main`**, "not started" |
| Results | `evals/results/flywheel/` | **only `.gitkeep`**. The folder rule is that even a failed run writes a results file, so an empty folder means no run |
| Freeze manifest | `evals/FREEZE.md` | "structure only", every value `UNSET` (KAN-118) |
| Decisions the run needs | `evals/flywheel/DECISIONS.md` | D-API (old correction API), D-TEACHER, D-GPU, D-DATA, D-TRAINREC all **`pending`** on 16 Nov (D-DATA decided since, 3 Dec) |

Blockers, in order: no GPU decision (D-GPU; the doc's fallback is a CPU LoRA on a model of 0.5B parameters or
less, "not yet run here"), no approved real data (D-DATA / KAN-101; only 19 gold tag labels, 9 of them dev), and
KAN-66 itself is still To Do (Jack Le). The draft paper says the same ("Fine-tuned candidate (SFT/DPO) and
frozen audit: not started", `docs/paper/final-paper.md`, section 5).

Plain status line for KAN-12: **first SFT results: not recorded; KAN-66 (first run) has not started; the
datasets it would train on can be built from `main` today.** Under D11, if there is no model by 19 Nov, KAN-66/67/68
are reported as "built and tested on fixtures; real run not done" (for KAN-66/67/68 nothing is built yet).

## Known limitations

Recorded, not fixed, per the 16 Nov decisions ([`docs/decisions-2026-11-16.md`](decisions-2026-11-16.md)). None of
these reopens a ticket.

**(a) Review follow-ups left as known limitations (D9).** Only two follow-ups were fixed (#98, empty store falls
back to the samples; #94, the golden test that always passed). These stay as they are:

1. The late-append window at stop (capture).
2. No version marker in the session store layout (`contracts/store.py`).
3. Windows reserved names in `safe_name` (`contracts/store.py`).
4. The bm25 tie-breaker in search.
5. `bind_host_ok` inside a container (`knowledge/agent/server.py`, `web/dashboard/server.py`).
6. "Reviewed" counts any correction.
7. A session is briefly missing from answers during stop.
8. Reload with coarse timestamps.

**(b) Done tickets with a gap, not reopened (D8).**

| key | gap |
|---|---|
| KAN-28 | Handover notes on main; integration checks on real DocStream recordings not run, only synthetic ones (waits on KAN-101). |
| KAN-32 | Same as KAN-28 for file-edit context: notes on main, real-recording checks not run (KAN-101). |
| KAN-85 | Design doc missing: `knowledge/README.md` and several module docstrings link `docs/KAN-17-idr.md`, which does not exist. Code and tests are on main. |
| KAN-93 | No design doc for merge vs route and the provenance format; the decision is only in code and tests (`knowledge/agent/knowledge.py`, `knowledge/tests/test_agent.py`). |
| KAN-97 | No `docs/KAN-20-*` design doc; the hook, latency target and hint UX are only in code, README and tests. |
| KAN-116 | The ethics document is not in the repo (the paper's section 6 says so). |

**(c) KAN-48 evidence rule not met (D3).** Precision 1.00 at threshold 0.40, but only 4 *same* pairs exist in the
19 labelled sessions; the rule written on 5 Nov needs at least 20. The rule is kept, so KAN-48 stays open,
blocked by KAN-129 (real recordings).

**(d) Model, GPU and real-recording tickets (D11).** KAN-38, 40, 44, 50, 52, 59, 60, 61, 66, 67, 68, 110, 127,
128, 129, and KAN-51 (waits on KAN-50) need a trained or served model, a GPU or real recordings. They wait on
KAN-101 / KAN-65. If there is no model by 19 Nov they are reported as **"built and tested on fixtures; real run
not done"** (for the ones with nothing on main yet, nothing is built).

## How this was checked

- Jira: read-only JQL queries on 16 Nov (`project=KAN ORDER BY key`, and the not-Done stories and tasks: 29 open,
  so 94 Done). KAN-88 and KAN-96 are written as Done, closed 16 Nov per D1 / D2. Nothing in Jira was edited.
- PRs: `gh pr list --state all --limit 200`. #1-#99 are merged except #92 (this PR). The PR numbers in each row
  were checked against the PR titles and branches.
- Every path in the "working part" and "test" columns was checked against `git ls-tree -r HEAD` on the merge of
  `2add95d`. The only paths that do not exist are the ones the gap column says are missing (`docs/KAN-17-idr.md`,
  `docs/KAN-20-*`).
- Every pytest file, folder or node named in the table was run in the test run above; the result in brackets is
  from its JUnit XML. Every CLI command named was run (or run with `--help` where a real run would need a model,
  Docker stack or the real session store).
- Where a row says "Design doc not on main", the doc it names or links is missing from `docs/`.
