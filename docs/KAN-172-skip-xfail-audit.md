# KAN-172: skip and xfail audit

Every `skip`, `skipif`, `xfail`, `importorskip`, `pytest.skip()` and `pytest.xfail()` in the tests on `main`
(`78a03da`): 149 call sites (a site that guards several tests, such as a `pytestmark` or a named `skipif`, is one
row). Found with:

    grep -rnE "pytest\.mark\.(skip|skipif|xfail)|importorskip|pytest\.skip\(|pytest\.xfail\(" --include='*.py' .

Line numbers are those on `main` before this change.

## Result

* **9 removed** (class `stale`): the reason said a file or PR had not landed yet, and it has. Each test was run
  without the marker and passes; none was weakened.
* **2 stale but kept** (class `frozen`): `evals/flywheel/tests/test_flywheel_acceptance.py:225` and `:266` wait for
  run files and `candidate.json` that now exist, so they never fire, but the file is in the KAN-118 freeze manifest
  and `evals/flywheel/tests/test_freeze.py` fails if it changes. Removing them needs a new freeze, which is not
  this ticket's call.
* **1 kept, reason corrected, made strict**: the A5 SQL password case
  (`understanding/interview/tests/test_interview_acceptance.py:111`). KAN-145 (PR #67) merged, but the test still
  fails when the `xfail` is ignored (`pytest --runxfail -k "a5 and postgres"`: `'swordfish-fake' survived into the
  session file`). KAN-145's SQL rule (`capture/scrubbing/detect.py`, `_sql_statement_context`) counts
  `PASSWORD '...'` only inside a `CREATE`/`ALTER USER|ROLE|GROUP|LOGIN` or `GRANT` statement, on purpose, and the
  answer says it in prose. The `xfail` is now `strict=True`, so a scrubber change that closes the gap turns it red.
  `docs/KAN-10-interviewer.md` A5, `data/samples/interview/README.md` and `docs/paper/README.md` item 11 updated.
* **137 hold.** Environmental (host tool, Docker, network, GPU or weights, optional pip package, data not in git)
  or a guard that cannot fire in this repository. Not run when heavy.

Classes: `tool` = bash, zsh, patch, curl, git, a pty or POSIX file modes; `dep` = an optional pip package (all are
in `requirements-dev.txt`; the real-model CI job installs only `pytest httpx`, so its `uvicorn`/`sqlite_vec` skips
fire there); `model` = weights, GPU, Whisper or an `AUTODOCS_*` variable; `checkout` = another group's folder or
its dependencies missing (for partial checkouts; does not fire here); `data` = data kept out of git;
`generator`/`guard` = an earlier step or file missing; `frozen` = stale, but the file is frozen (KAN-118); `pending` = work not done yet.

| # | file:line | marker | class | verdict |
|---|---|---|---|---|
| 1 | `capture/ask_autodocs/tests/test_ask_autodocs_mcp.py:127` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 2 | `capture/ask_autodocs/tests/test_guide.py:72` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 3 | `capture/fileedit/tests/test_file_edit_acceptance.py:14` | importorskip | stale | **Removed.** `capture/fileedit/detect.py` exists (KAN-3); plain import, 45 pass |
| 4 | `capture/live/tests/test_import_typed_lines.py:134` | xfail | xfail | Holds. Strict xfail, still xfails (stream scrubber, Group 1) |
| 5 | `capture/live/tests/test_annotate_model1.py:78` | importorskip | path | Holds. Fires when `knowledge/` is not on sys.path (per-folder `pytest capture`) |
| 6 | `capture/live/tests/test_store_cli.py:116` | skipif | tool | Holds. Host tool / OS |
| 7 | `capture/live/tests/test_capture.py:266` | skipif | tool | Holds. Host tool / OS |
| 8 | `capture/live/tests/test_capture.py:295` | skipif | tool | Holds. Host tool / OS |
| 9 | `capture/live/tests/test_daemon.py:106` | skipif | tool | Holds. Host tool / OS |
| 10 | `capture/scrubbing/tests/test_progress.py:12` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 11 | `capture/scrubbing/tests/test_detect_lines.py:19` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 12 | `artifacts/acceptance/conftest.py:95` | skip() | docker | Holds. Docker daemon |
| 13 | `artifacts/acceptance/conftest.py:112` | skip() | network | Holds. Network access |
| 14 | `artifacts/acceptance/test_acceptance.py:33` | skip() | generator | Holds as a guard |
| 15 | `artifacts/acceptance/test_acceptance.py:194` | skip() | generator | Holds as a guard; does not fire (module mode has a CLI) |
| 16 | `artifacts/acceptance/test_acceptance.py:195` | skip() | pending | Holds, but the reason names `artifacts/tests/test_bad_input.py`, which does not exist: KAN-76's D7 bad-input matrix (`artifacts/tests/`) is still "not written" (`artifacts/README.md`). Fires now (module mode has a CLI, so line 194 passes through); the test has no body, so removing the skip would be an empty pass. Left as is |
| 17 | `artifacts/acceptance/test_acceptance.py:201` | skip() | gpu | Holds. Needs KAN-65 GPU + Model 2 adapter |
| 18 | `artifacts/acceptance/test_acceptance.py:277` | skip() | tool | Holds. Host tool / OS |
| 19 | `artifacts/acceptance/test_acceptance.py:285` | skip() | generator | Holds as a guard; generator renders every procedure in module mode |
| 20 | `artifacts/acceptance/test_model2.py:28` | skip() | model | Holds. Adapter weights not downloaded (AUTODOCS_MODEL2_ADAPTER) |
| 21 | `artifacts/acceptance/test_model2.py:51` | importorskip | model | Holds. Model weights, GPU or env var |
| 22 | `artifacts/acceptance/test_model2.py:52` | importorskip | model | Holds. Model weights, GPU or env var |
| 23 | `artifacts/acceptance/test_model2.py:54` | skip() | model | Holds. Model weights, GPU or env var |
| 24 | `artifacts/acceptance/test_model2.py:56` | skip() | gpu | Holds. After the CUDA check; no GPU here. KAN-74 run not done |
| 25 | `artifacts/acceptance/test_model2.py:62` | skip() | gpu | Holds. Router task `generate_artifact` exists, but D9 still needs KAN-65 GPU + adapter; test has no body |
| 26 | `artifacts/generate/tests/test_generate.py:32` | skipif | tool | Holds. Host tool / OS |
| 27 | `artifacts/generate/tests/test_generate.py:70` | skipif | tool | Holds. Host tool / OS |
| 28 | `artifacts/generate/tests/test_generate.py:83` | skipif | tool | Holds. Host tool / OS |
| 29 | `artifacts/generate/tests/test_generate.py:98` | skipif | tool | Holds. Host tool / OS |
| 30 | `artifacts/generate/tests/test_generate.py:134` | skipif | tool | Holds. Host tool / OS |
| 31 | `artifacts/generate/tests/test_generate.py:155` | skipif | tool | Holds. Host tool / OS |
| 32 | `artifacts/generate/tests/test_generate.py:169` | skipif | tool | Holds. Host tool / OS |
| 33 | `artifacts/generate/tests/test_generate.py:179` | skipif | tool | Holds. Host tool / OS |
| 34 | `artifacts/generate/tests/test_generate.py:210` | skipif | tool | Holds. Host tool / OS |
| 35 | `artifacts/generate/tests/test_generate.py:253` | skipif | tool | Holds. Host tool / OS |
| 36 | `artifacts/generate/tests/test_generate.py:268` | skipif | tool | Holds. Host tool / OS |
| 37 | `artifacts/generate/tests/test_generate.py:291` | skipif | tool | Holds. Host tool / OS |
| 38 | `artifacts/generate/tests/test_generate.py:316` | skipif | tool | Holds. Host tool / OS |
| 39 | `artifacts/generate/tests/test_generate.py:327` | skipif | tool | Holds. Host tool / OS |
| 40 | `artifacts/generate/tests/test_generate.py:362` | skipif | tool | Holds. Host tool / OS |
| 41 | `artifacts/generate/tests/test_generate.py:394` | skipif | tool | Holds. Host tool / OS |
| 42 | `artifacts/generate/tests/test_generate.py:418` | skipif | tool | Holds. Host tool / OS |
| 43 | `artifacts/generate/tests/test_sandbox.py:33` | skipif | docker | Holds. Docker daemon |
| 44 | `artifacts/generate/tests/test_sandbox.py:59` | skip() | network | Holds. Network access |
| 45 | `evals/demo/tests/test_demo_hermetic.py:36` | skipif | dep | Holds. Optional pip package (installed by requirements-dev) |
| 46 | `evals/demo/tests/test_demo_hermetic.py:58` | skipif | dep | Holds. Optional pip package (installed by requirements-dev) |
| 47 | `evals/demo/tests/test_demo_smoke.py:27` | skipif | dep | Holds. Optional pip package (installed by requirements-dev) |
| 48 | `evals/demo/tests/test_demo_smoke.py:56` | skip() | guard | Holds. Guard on an earlier step |
| 49 | `evals/bench/tests/test_compare.py:52` | skip() | tool | Holds. Host tool / OS |
| 50 | `evals/bench/tests/test_rules.py:87` | skip() | tool | Holds. Host tool / OS |
| 51 | `evals/bench/tests/test_rules.py:349` | skip() | tool | Holds. Host tool / OS |
| 52 | `evals/install/tests/test_ci_local.py:62` | skipif | tool | Holds. Host tool / OS |
| 53 | `evals/install/tests/test_clean_install.py:37` | skipif | tool | Holds. Host tool / OS |
| 54 | `evals/integration/test_hostile_recording.py:201` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 55 | `evals/integration/test_hostile_recording.py:333` | skipif | tool | Holds. Host tool / OS |
| 56 | `evals/integration/test_hostile_recording.py:342` | skipif | tool | Holds. Host tool / OS |
| 57 | `evals/integration/test_hostile_recording.py:380` | skip() | docker | Holds. Docker daemon |
| 58 | `evals/integration/test_hostile_recording.py:393` | skip() | network | Holds. Network access |
| 59 | `evals/integration/test_correction_round_trip.py:51` | skip() | checkout | Holds. Partial-checkout guard; does not fire in this repo |
| 60 | `evals/integration/test_correction_round_trip.py:57` | skip() | checkout | Holds. Partial-checkout guard; does not fire in this repo |
| 61 | `evals/integration/test_compose_file.py:21` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 62 | `evals/integration/test_compose_file.py:267` | skip() | docker | Holds. Docker daemon |
| 63 | `evals/integration/test_compose_file.py:269` | skip() | docker | Holds. Docker daemon |
| 64 | `evals/integration/test_stage_failures.py:201` | skip() | tool | Holds. Host tool / OS |
| 65 | `evals/integration/test_live_model1.py:33` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 66 | `evals/integration/test_live_model1.py:161` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 67 | `evals/golden/test_golden_knowledge.py:35` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 68 | `evals/integration/test_hooks_together.py:102` | skip() | network | Holds. Network access |
| 69 | `evals/integration/test_hooks_together.py:196` | skipif | tool | Holds. Host tool / OS |
| 70 | `evals/integration/test_hooks_together.py:208` | skipif | tool | Holds. Host tool / OS |
| 71 | `evals/integration/test_hooks_together.py:230` | skipif | tool | Holds. Host tool / OS |
| 72 | `evals/integration/test_hooks_together.py:244` | skipif | tool | Holds. Host tool / OS |
| 73 | `evals/integration/test_hooks_together.py:257` | skipif | tool | Holds. Host tool / OS |
| 74 | `evals/integration/test_hooks_together.py:267` | skipif | tool | Holds. Host tool / OS |
| 75 | `evals/integration/test_hooks_together.py:284` | skipif | tool | Holds. Host tool / OS |
| 76 | `evals/integration/test_hooks_together.py:294` | skipif | tool | Holds. Host tool / OS |
| 77 | `evals/golden/test_golden.py:119` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 78 | `evals/golden/test_golden.py:122` | skip() | checkout | Holds. Partial-checkout guard; does not fire in this repo |
| 79 | `evals/golden/test_golden.py:128` | skip() | checkout | Holds. Partial-checkout guard; does not fire in this repo |
| 80 | `evals/integration/test_session_store.py:114` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 81 | `evals/retrieval/tests/test_retrieval_score.py:189` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 82 | `evals/retrieval/tests/test_retrieval_handover.py:86` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 83 | `evals/retrieval/tests/test_retrieval_handover.py:114` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 84 | `evals/retrieval/tests/test_retrieval_queries.py:255` | importorskip | stale | **Removed.** `knowledge/idr/chunk.py` is on main (PR #6); plain import, test passes |
| 85 | `evals/retrieval/tests/test_retrieval_queries.py:258` | importorskip | stale | **Removed** (same test, `idr/extract.py` is on main) |
| 86 | `evals/retrieval/tests/test_retrieval_gate.py:29` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 87 | `evals/flywheel/tests/test_flywheel_dpo.py:177` | importorskip | model | Holds. Model weights, GPU or env var |
| 88 | `evals/flywheel/tests/test_flywheel_dpo.py:189` | skipif | model | Holds. Model weights, GPU or env var |
| 89 | `evals/flywheel/tests/test_flywheel_train_sft.py:234` | skipif | model | Holds. Model weights, GPU or env var |
| 90 | `evals/flywheel/tests/test_flywheel_acceptance.py:225` | skip() | frozen | Stale (8 run files are in `evals/results/flywheel/`; does not fire), but kept. Frozen file: listed in the KAN-118 freeze manifest (`evals/results/freeze/freeze-2026-11-24.json`), and `evals/flywheel/tests/test_freeze.py` fails if it changes, so the marker stays. |
| 91 | `evals/flywheel/tests/test_flywheel_acceptance.py:266` | skip() | frozen | Stale (`candidate.json` and `freeze.py` are on main; does not fire; F8 passes), but kept. Frozen file: listed in the KAN-118 freeze manifest (`evals/results/freeze/freeze-2026-11-24.json`), and `evals/flywheel/tests/test_freeze.py` fails if it changes, so the marker stays. |
| 92 | `evals/flywheel/tests/test_flywheel_acceptance.py:287` | skip() | guard | Holds as a guard; `docs/KAN-12-flywheel.md` exists, does not fire |
| 93 | `evals/e2e/conftest.py:154` | skip() | tool | Holds. Host tool / OS |
| 94 | `evals/e2e/conftest.py:157` | skip() | tool | Holds. Host tool / OS |
| 95 | `evals/e2e/test_e2e_knowledge_server.py:19` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 96 | `evals/real_model/tests/test_smoke_stages.py:20` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 97 | `evals/real_model/tests/test_smoke_stages.py:21` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 98 | `web/dashboard/tests/test_typed_into.py:8` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 99 | `web/dashboard/tests/test_explore.py:16` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 100 | `contracts/tests/test_readers.py:136` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 101 | `contracts/tests/test_cross_group.py:25` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 102 | `contracts/tests/test_cross_group.py:27` | skip() | checkout | Holds. Partial-checkout guard; does not fire in this repo |
| 103 | `contracts/tests/test_cross_group.py:32` | skip() | checkout | Holds. Partial-checkout guard; does not fire in this repo |
| 104 | `contracts/tests/test_cross_group.py:73` | skip() | stale | **Removed.** `understanding/tagging/schema/annotation_v1.schema.json` is on main (PR #7); test passes |
| 105 | `contracts/tests/test_cross_group.py:74` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 106 | `contracts/tests/test_cross_group.py:89` | importorskip | stale | **Removed.** `understanding/modelio/router.py` is on main (KAN-41); plain import, test passes |
| 107 | `contracts/tests/test_cross_group.py:94` | skip() | checkout | Holds. Partial-checkout guard; does not fire in this repo |
| 108 | `contracts/tests/test_store.py:56` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 109 | `contracts/tests/test_store.py:61` | skip() | checkout | Holds. Partial-checkout guard; does not fire in this repo |
| 110 | `contracts/tests/test_annotation_v1.py:99` | skip() | stale | **Removed.** schema file is on main (PR #7); test passes |
| 111 | `contracts/tests/test_annotation_v1.py:103` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 112 | `runtime/tests/test_model0_steps.py:312` | importorskip | tool | Holds. Host tool / OS |
| 113 | `runtime/tests/test_model0_steps.py:315` | skip() | tool | Holds. Host tool / OS |
| 114 | `runtime/tests/test_model0_light.py:149` | skipif | data | Holds. Public training file is not in git |
| 115 | `runtime/tests/test_bench_latency.py:37` | skipif | stale | **Removed** (5 uses). `runtime/model_router` is on main (PR #13); the 5 tests pass |
| 116 | `runtime/tests/test_bench_latency.py:240` | skipif | model | Holds. Needs a served model (KAN-50) on lab hardware |
| 117 | `runtime/tests/test_quant_eval.py:36` | skipif | guard | Holds as a guard; the three packages are on main, does not fire |
| 118 | `runtime/tests/test_model0_screens.py:10` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 119 | `understanding/tagging/tests/test_compare.py:114` | skipif | data | Holds. Model 1 test predictions and event XML not in git (not run: test split) |
| 120 | `understanding/tagging/tests/test_model1.py:25` | skipif | data | Holds. Event XML not in git |
| 121 | `understanding/tagging/tests/test_model1.py:66` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 122 | `understanding/tagging/tests/test_tagging.py:18` | skipif | data | Holds. Event XML not in git |
| 123 | `understanding/tagging/tests/test_tagging.py:71` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 124 | `understanding/interview/tests/test_transcribe.py:228` | skip() | tool | Holds. Host tool / OS |
| 125 | `understanding/interview/tests/test_transcribe.py:241` | importorskip | model | Holds. Model weights, GPU or env var |
| 126 | `understanding/interview/tests/test_transcribe.py:243` | skip() | model | Holds. Model weights, GPU or env var |
| 127 | `understanding/interview/tests/test_transcribe.py:260` | skip() | model | Holds. Model weights, GPU or env var |
| 128 | `understanding/interview/tests/test_interview_acceptance.py:111` | xfail | xfail | **Kept, reason fixed, now strict.** Still fails with `--runxfail`: KAN-145's SQL rule (PR #67) fires only inside CREATE/ALTER USER\|ROLE or GRANT, and this is prose. Docs updated |
| 129 | `understanding/interview/tests/test_interview_acceptance.py:187` | skip() | data | Holds. Real consented clips (KAN-101) do not exist |
| 130 | `understanding/interview/tests/test_interview_fixtures.py:282` | skip() | data | Holds. No real clips (KAN-101) |
| 131 | `understanding/interview/tests/test_interview_fixtures.py:286` | skip() | pending | Holds. Only reached once clips exist; checks not written |
| 132 | `understanding/interview/tests/test_interview_integration.py:118` | xfail | xfail | Holds. Strict xfail, still xfails: prose password, no `password=`/`-p` syntax |
| 133 | `understanding/interview/tests/test_interview_integration.py:163` | skipif | tool | Holds. Host tool / OS |
| 134 | `understanding/interview/tests/test_interview_integration.py:189` | importorskip | model | Holds. Model weights, GPU or env var |
| 135 | `understanding/interview/tests/test_interview_integration.py:192` | skip() | model | Holds. Model weights, GPU or env var |
| 136 | `knowledge/tests/test_zones.py:134` | skip() | tool | Holds. Host tool / OS |
| 137 | `knowledge/tests/test_search_stage_failures.py:78` | skipif | tool | Holds. Host tool / OS |
| 138 | `knowledge/tests/test_search_stage_failures.py:144` | importorskip | dep | Holds. Optional pip package (installed by requirements-dev) |
| 139 | `knowledge/tests/test_search_stage_failures.py:147` | skip() | checkout | Holds. Partial-checkout guard; does not fire in this repo |
| 140 | `knowledge/tests/test_privacy_index.py:67` | skipif | checkout | Holds. Already raises instead of skipping in this repo |
| 141 | `knowledge/tests/test_adapter.py:41` | importorskip | stale | **Removed.** `contracts/events.py` is on main; plain import, test passes |
| 142 | `knowledge/tests/test_adapter.py:118` | importorskip | stale | **Removed.** `contracts/annotation_v1.py` is on main; plain import, test passes |
| 143 | `knowledge/tests/test_copilot.py:181` | skipif | tool | Holds. Host tool / OS |
| 144 | `knowledge/tests/test_copilot.py:183` | skipif | tool | Holds. Host tool / OS |
| 145 | `knowledge/tests/test_copilot.py:334` | skipif | tool | Holds. Host tool / OS |
| 146 | `knowledge/tests/test_copilot.py:348` | skipif | tool | Holds. Host tool / OS |
| 147 | `knowledge/tests/test_copilot.py:351` | skipif | tool | Holds. Host tool / OS |
| 148 | `knowledge/tests/test_copilot.py:353` | skipif | tool | Holds. Host tool / OS |
| 149 | `knowledge/tests/test_session_reload.py:44` | skip() | checkout | Holds. Partial-checkout guard; does not fire in this repo |
