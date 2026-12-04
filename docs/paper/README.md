# docs/paper/

Final paper for [KAN-121](https://alexsworkspace-43428909.atlassian.net/browse/KAN-121). The draft is
[`final-paper.md`](final-paper.md), updated at commit `0e043fc` (2026-11-16); §3–§6 refreshed at `78a03da`
and §5.10 (Model 0) and §8 drafted at `7cb5eec` (2026-12-02).

No paper template or required structure was found in the repository (searched `docs/` and every README for "paper"
and "final report"; the only hit is `docs/presentation/outline.md` backup slide B2). [TODO: add the course's required
structure, length and format, and restructure the draft to match.]

Rules used: every number cites a committed file; nothing is filled from PR bodies, Jira or memory; anything missing is
a `[TODO: …]`. Run `grep -n 'TODO' docs/paper/final-paper.md` to list the TODOs in place.

## Every number in the draft, with its source

"Synthetic" means generated or invented data in `data/samples/` or produced by test code. "Real" means earlier teams'
recordings held outside git.

| Paper § | Number | Data | Source |
|---|---|---|---|
| 5.2, abstract | 15 recordings, 84 planted values; recall 84/84; 0 changes to `hard_negatives` | synthetic | `docs/KAN-4-scrubbing.md` §5. **Done (#178):** the draft now says 84/84 in 15 recordings. Was stale: on `main` (`78a03da`) `build_cases()` in `capture/scrubbing/planted_set.py` (seed 398) builds 15 recordings (14 with planted values, plus `hard_negatives`) and 84 planted values (KAN-157 added `wifi_keys`, 6 values); KAN-4 §5 says 84/84, and `python -m evals.demo --only B2` printed `84 planted values in 15 recordings, 0 left after scrubbing` on 2026-12-02 |
| 5.2 | 300 seeds, 4,500 recordings, 0 leaks, 0 over-scrubbed | synthetic | `docs/KAN-4-scrubbing.md` §5 (300 × 15). **Done (#178):** the draft now says 4,500 (was 4,200) |
| 5.2 | overdraw fuzzer 300 cases clean; 3 of 2,000 re-scrubs differ | synthetic | `docs/KAN-4-scrubbing.md` §3 |
| 5.2 | ~1.4 s per 1,000 redraw events (120×32) | synthetic | `docs/KAN-4-scrubbing.md` §6 |
| 4.2 | entropy ≥ 3.9 bits/char (≥ 4.2 at 32+ chars), 20+ chars | parameter | `docs/KAN-4-scrubbing.md` §2 |
| 4.1 | hooks ~50–100 ms each; output trimmed to 1,000 + 3,000 chars | parameter / estimate | `docs/KAN-2-live-capture.md` |
| 4.1 | file snapshots ≤ 1 MiB, 3 lines of diff context | parameter | `docs/KAN-3-file-edit.md` §4 |
| 4.3, 5.3 | 19 labels, 4 recordings; dev 2 sessions / 9 events; test 2 sessions / 10 events | real | `understanding/tagging/data/split_v1.json`; `docs/KAN-5-tagging.md` |
| 5.3, abstract | test mean macro-F1: Model 1 0.742 (tool 0.750, result 0.697, mistake 0.778); rule 0.390 (0.303, 0.489, 0.378) | real | `understanding/tagging/results/kan40_v1.json` |
| 5.3 | majority 0.173 (0.048, 0.250, 0.222) | real | `understanding/tagging/results/baseline_v1.json` (`splits.test.majority`) |
| 5.3 | gap +0.352, 95% interval [0.000, 0.434], margin 0.10, verdict provisional | real | `understanding/tagging/results/kan40_v1.json` (`gap`, `margin`, `verdict`) |
| 5.3 | Model 1 accuracies 0.9 / 0.8 / 0.8 on test | real | `kan40_v1.json` (`model.fields.*.accuracy`) |
| 5.3 | Model 1 dev 0.603 (offload) and 0.637 (no offload, 16k) | real | `understanding/tagging/results/model1_v1.json` (`splits.dev`, `dev_no_offload_16k`) |
| 5.3 | rule baseline dev 0.937 | real | `baseline_v1.json` (`splits.dev.rule.mean_macro_f1` = 0.9365) |
| 5.3 | one `mistake` flip moves dev macro-F1 by 0.097–0.50; 5 of 8 classes absent from dev | real | `docs/KAN-12-flywheel.md` §6; `evals/FREEZE.md` §5 |
| 5.3 | ≥ 12 test sessions needed | rule | `understanding/tagging/data/pass_rule_v1.json` |
| 5.3 | `gpt-oss-20b` ≈ 21B vs 16B guidance | — | `docs/KAN-8-model-deployment.md` §2.2 |
| 4.4 | 8 events of past context | parameter | `docs/KAN-6-streaming-annotation.md` §2 |
| 4.6 | weights 0.6 / 0.4; match −0.3, gap −0.4; pair floor 0.35 | parameter | `docs/KAN-7-procedures.md` |
| 5.4 | 26 recordings, 19 labelled, 7 excluded; 4 same / 11 related / 156 different | real | `docs/KAN-7-procedures.md`; labels in `understanding/procedures/data/same_task_v1.json` |
| 5.4 | thr 0.40: P 1.00, R 2/4; thr 0.33: P 1.00, R 3/4; 0 false merges | real | `docs/KAN-7-procedures.md` "Results (Nov 5)" — **no results file committed** |
| 5.4 | top negatives 0.290 / 0.273; missed pair 0.07 (7 vs 46 steps) | real | same |
| 5.4 | target P ≥ 0.90 on ≥ 20 same pairs (proposed) | rule | same |
| 5.4 | imported commands 697 → 455; 55 still screen text | real | same, "Import noise" |
| 5.4 | fixtures: nginx runs 0.69, others ≤ 0.05 | synthetic | `docs/KAN-7-procedures.md` pipeline step 4 |
| 3.5, 5.5 | thresholds sensitivity 0.5, complexity 1.3, confidence floor 0 | parameter | `docs/KAN-9-llm-router.md`; results JSON `thresholds` |
| 5.5, abstract | 69 requests (55 local, 14 cloud); 63 correct (0.913); confusion 54/1/5/9; 0 secrets to cloud; median 1,048.7 ms | synthetic | `runtime/eval/results/routing_test_set_english.json`; `runtime/HANDOVER.md` §6 |
| 5.5 | 20 hand-written; 15 correct (0.75); confusion 12/0/5/3; 0 secrets; median 597.9 ms | synthetic | `runtime/eval/results/handwritten_test_set_english.json` |
| 5.5 | sensitivity 0.39 on the password line; 0.67 on scrubbed text | synthetic | `runtime/HANDOVER.md` §6 |
| 5.5 | rule ablation: routing flag 22, cloud approval 22, local-only pin 20, task scope 12, classifier failure 4, sensitivity 4 failing tests; unchanged policy 0 | synthetic | `runtime/eval/results/rule_ablation_jack-dev-mac-m5pro_20261202.json` (written by `runtime/eval/rule_ablation.py`, 2 Dec, `78a03da`); the 2 Nov counts are in `docs/KAN-9-llm-router.md` "Results (KAN-56)" |
| 5.6, abstract | direct p50 0.412 / p95 0.554 / max 0.661 ms; router 1.545 / 2.359 / 3.057 ms; overhead 1.132 / 1.957 ms; 100 calls, 10 warm-up, 5 prompts | synthetic, no inference, developer laptop | `runtime/eval/results/latency_floor_jack-dev-mac-m5pro_20261105.json` |
| 5.6 | latency target unset | — | `runtime/eval/latency_target.json` |
| 4.7 | old model: 160 MiB LoRA, 4-bit 8B base, 6 training pairs, 5 truncated | — | `docs/KAN-14-dockerfile.md` §2 |
| 4.7 | sandbox flags (`--memory 256m --pids-limit 128` …) | parameter | `docs/KAN-14-automation.md`; `docs/KAN-14-dockerfile.md` §5 |
| 5.7 | D1–D11: 20 passed, 5 skipped (2026-11-05, fixture mode); injected violations fail 5 of 20 | synthetic | `docs/KAN-14-dockerfile.md` §5 |
| 5.8 | fixture rubric 0.86; rule floor result 0.94, mistake 0.94, rubric 0.92 | synthetic | `docs/KAN-11-benchmark.md` |
| 5.9 | 114 queries; corpus 4 sessions / 35 events, 19 docs / 119 chunks | synthetic | `docs/KAN-13-retrieval-eval.md`; `evals/retrieval/corpus.json` |
| 5.9 | keyword-only calibration: MRR 0.63, R@10 0.82; verbatim MRR 0.91 (26 q); semantic 0.37 (40 q); `how_did_i_fix` R@1 0.00 (16 q) | synthetic, **not a result** | `docs/KAN-13-retrieval-eval.md` "Is the set honest?" |
| 5.9 | unified hash: MRR 0.58, R@10 0.75; keyword: MRR 0.70, R@10 0.87; unified bge-small: MRR 0.71, R@10 0.88 | synthetic corpus | `evals/results/retrieval/2026-11-16-*.json` |
| 5.1, 5.10 | 39 recordings, 698 commands; dev 29 / 538, test 10 / 160; layered 5 sessions / 111 commands | real | `runtime/eval/results/model0_groups_task_v8_20261202.json` (`dev`, `test`, `layered`); `runtime/README.md` §4–§6 |
| 5.10 | tasks, test part (34 starts): v7 accuracy 0.919, F1 0.780 (25 said, 23 right); v8 0.950, 0.871 (28 said, 27 right); dev F1 0.674 → 0.723; layered F1 0.605 → 0.571 (13 → 12 right); baseline facts test F1 0.522; majority accuracy 0.788 | real, one AI labeller | `runtime/eval/results/model0_groups_task_v7_20261202.json`, `..._v8_...` |
| 5.10 | step groups, test part (86 starts): v7 0.875 / 0.884; v8 0.875 / 0.885; dev F1 0.861 → 0.871; layered F1 0.901 → 0.891; baseline facts test F1 0.773 | real, one AI labeller | `runtime/eval/results/model0_groups_step_v7_20261202.json`, `..._v8_...` |
| 5.10 | earlier teams' marks, test F1 0.750 → 0.764 | real | `runtime/eval/results/model0_groups_v7_20261202.json`, `..._v8_...` |
| 5.10 | scripted parts, tasks F1 v7 → v8: `held_out` 0.565 → 0.600, `held_out_2` 0.762 → 0.762, `held_out_3` 0.563 → 0.778, `held_out_4` 0.529 → 0.703 (27/9/39 → 39/6/27); step groups 0.891, 0.874 → 0.866, 0.946, 0.934 | synthetic, `counts_as_result: false` | `runtime/eval/results/model0_sessions_SYNTHETIC_held_out{,_2,_3}_v{7,8}_20261202.json`; `model0_sessions_SYNTHETIC_held_out_4_first_score_v{7,8}_20261202.json` |
| 5.10 | end to end on the 39 recordings: 0.699 (light v1, 30 Nov) | real | `runtime/eval/results/model0_whole_20261130.json`. v8's 0.706 and the 0.793 alternative fit are **not committed** and are not reported as results |
| 8 | commits per author (non-merge / all) and Jira assignees | — | `git shortlog -sn` on `main` at `7cb5eec` with spellings combined, as attributed on the course repository (11 commits re-authored and a `.mailmap` added on 29 Nov); Jira project KAN, assigned issues, 2 Dec |

Not used on purpose: the "422 passed" test count in `docs/presentation/outline.md` §1. It was taken on a local
integration branch on 2026-11-05, before CI existed, and is a health check, not a result.

## TODO list

Team must supply:

1. Author list and order; mentor acknowledgement wording (header).
2. Course paper template, length and format (this README).
3. Description of the mentors' recording archive, in approved wording (§1.1).
4. Formal citations for every item in §2, including the earlier repositories, Hugging Face artefacts, the reference
   repository `phintruong/CSC398`, and "Bowyer et al., 2025" (§2, References).
5. ~~The "System Card" cited for §3.5 / §4.3 rules~~ — **done:** `docs/KAN-116-ethics-system-card.md` is on `main` (#100).
6. A short survey of prior work on docs from command histories, shell process mining and log redaction (§2).
7. ~~Session review and Artifact generator screens~~ — on `main` (KAN-112/113); still need screenshots / wording for §4.9 if the paper wants figures.
8. ~~Permission status of the 26 recordings used for same-task labels (§5.1)~~ — **done:** the mentors gave us permission to use all the recordings they gave us (`evals/flywheel/DECISIONS.md`, D-DATA; 25 Nov, restated 3 Dec).
9. Re-run `python -m pytest capture/scrubbing` on the final commit (§5.2).
10. Expanded tag test set results; sign-off of the 0.10 margin; streaming-vs-batch S8 (KAN-105, KAN-101, KAN-44) (§5.3).
11. ~~Commit a results file for the same-task run~~ — `understanding/procedures/results/same_task_v1-2026-11-16.json` (cite in §5.4).
12. ~~Commit the router ablation output as a results file (§5.5)~~ — `runtime/eval/results/rule_ablation_jack-dev-mac-m5pro_20261202.json` (#178).
13. Served-model latency, quantization results, agreed target and machine (KAN-50, KAN-52, KAN-49, KAN-101) (§5.6).
14. Re-run `pytest artifacts/acceptance -rs` and report counts and mode (§5.7).
15. ~~Hybrid and integrated retrieval scores (KAN-71)~~ — `evals/results/retrieval/` + Decision D1/D2; still need prose refresh in §5.9 if numbers moved.
16. ~~KAN-116 ethics document summary (§6.1)~~ — System Card on `main`; paper §6 already points at it.
17. Who consented to the recordings in §5.3–§5.4, and on what terms (§6.1). Terms: the mentors' permission to use them (D-DATA). Still open: who the people in the recordings are.
18. Team contributions (§8): a draft from `git shortlog` and Jira assignees is in place; every member must correct
    their row and confirm the Jira-name-to-git-author matches ("Phuc Truong" / Phineas Truong).
21. Nathan to check §5.10 (Model 0, KAN-153) against `runtime/README.md` §4–§6f and the results files.
19. AI-use statement (§8).
20. Update the abstract once real-recording and frozen-candidate results exist.

## Contradictions found while drafting

These are between repository files, not in the paper. The paper follows the more recent or code-backed source.

1. ~~Planted-secret count: `capture/README.md` and `docs/handover-capture-and-privacy.md` §5 say 52/52;
   `docs/KAN-4-scrubbing.md` §5 says 78/78, and `planted_set.py` builds 78 values.~~ — fixed in this PR:
   `planted_set.py` builds 84 values in 15 recordings, as KAN-4 §5 already says; `capture/README.md`,
   `docs/handover-capture-and-privacy.md` §5 and `docs/presentation/demo-script.md` (which said 52 in 10) now say
   84. The draft now says 84 and 4,500 too (#178).
2. ~~`docs/handover-capture-and-privacy.md` §6.5 says full-screen secrets can slip past and asks for a render-then-scan
   pass; KAN-146 (PR #68) added it (`docs/KAN-4-scrubbing.md` §2).~~ — fixed in this PR: §6.5 now describes the
   KAN-146 pass and lists only the limits KAN-4 §6 still gives.
3. ~~`artifacts/README.md` "Planned sub-packages" lists `postmortem/` and `trainrec/` as not written and names a
   `dockerize/` package; the same file's "What's here" and the tree show `generate/`, `postmortem/`, `trainrec/`, and
   no `dockerize/` exists. `docs/KAN-14-dockerfile.md` also names `artifacts/dockerize/`.~~ — fixed in this PR:
   `artifacts/README.md`, `artifacts/acceptance/README.md` and `docs/KAN-14-dockerfile.md` now say `dockerize/` was
   never written and `generate/` (KAN-75) is the renderer. (`artifacts/acceptance/generators.py` still tries
   `artifacts.dockerize` as a fallback; that is code and was left alone.)
4. ~~`docs/KAN-14-dockerfile.md` §5 reports 20 pass / 5 skip in fixture mode; `artifacts/acceptance/README.md` says the
   default on `main` is now module mode (commit `d9af853`), so the count is not current.~~ — fixed in this PR: re-run
   on 2026-12-02 on `78a03da` (`cd artifacts && python -m pytest acceptance`) gives `mode=module`, 20 passed,
   5 skipped; §5 now gives both runs.
5. ~~`docs/KAN-3-file-edit.md` §5 puts `file_edit` events in a sidecar `<name>.edits.jsonl`; `contracts/events.py` and
   `docs/KAN-2-live-capture.md` put them inline in `*.events.jsonl`.~~ — fixed in this PR: §5, §8 Part B and §9 Q3
   now say inline in `<name>.events.jsonl`.
6. ~~`docs/KAN-17-idr.md` missing~~ — added (with KAN-19 / KAN-20 design docs) on the docs PR.
7. ~~"System Card" missing~~ — `docs/KAN-116-ethics-system-card.md` on `main` (#100).
8. ~~Outline said no CI / undecided dashboard~~ — CI on `main`; dashboard Decision D4 (`web/`). Outline still needs a numbers pass.
9. ~~`docs/KAN-9-llm-router.md` "Open questions" says the router uses a regex placeholder until KAN-34 merges; KAN-131
   made capture's scrubber the default (`runtime/model_router/scrub.py`).~~ — fixed in this PR: the open question and
   the "still open" bullet now say `build_router` uses `CaptureScrubber` (the demo pages still use `RegexScrubber`).
10. ~~`docs/KAN-13-retrieval-eval.md` says "35 mock events plus the 119 document chunks, 119 records"; 35 + 119 = 154.~~
    — already fixed on `main` before this PR: the doc now says 34 non-secret events plus 85 document chunks,
    119 records.
11. ~~`docs/KAN-10-interviewer.md` A5 marks the SQL password case as an expected failure until KAN-145; KAN-145 has
    merged (PR #67), and the test's `xfail` is non-strict, so whether it now passes is unverified. Left open on
    purpose: it belongs to the skip/xfail audit, which decides the marker and the doc together.~~ — checked in
    KAN-172: it still fails, because KAN-145's rule needs a `CREATE`/`ALTER USER`/`ROLE` or `GRANT` statement and
    the password is said in prose. The `xfail` is now strict and A5 says why (`docs/KAN-172-skip-xfail-audit.md`).
12. ~~`docs/KAN-8-model-deployment.md` §3.1 already flags the classifier port mismatch (11435 in `config.py` vs 11436 in
    the handover).~~ — checked in this PR: the code is consistent on 11436 (`runtime/model_router/config.py`,
    `.env.example`, `runtime/.env.example`, the port table in `docs/KAN-133-settings-and-ports.md`), and KAN-8 §3.1
    already says 11436 since KAN-133. The one stale line left, `docs/KAN-22-testing-and-ci.md` calling 11435 an Ollama
    port, is fixed.
