# evals/results/

Committed benchmark output. **Numbers, hashes and provenance only** - never
recording text, never predictions, never prompts. `evals/bench/compare.py`
rejects a candidate file that carries any key outside the contract below, so
recording content cannot reach this folder by accident.

## What is here today

| File | Written by | Notes |
|---|---|---|
| [`baseline_m1_rule_floor.json`](baseline_m1_rule_floor.json) | KAN-61 | Rule floor **`run` report** on **synthetic** `schema_v1_sessions` only (Nov 2026). Not the real dev floor. |
| `retrieval/2026-11-16-*.json` | KAN-71 | Hybrid / keyword / bge-small runs — see [`retrieval/README.md`](retrieval/README.md) |
| [`dev_compare_proposal.md`](dev_compare_proposal.md) | KAN-64 | How to freeze and run `compare()` — no invented margins |
| [`flywheel/sft_smoke_cpu.json`](flywheel/sft_smoke_cpu.json) | KAN-66 | CPU smoke run of the SFT pipeline on **synthetic** sessions, 135M model, 8 steps. `counts_as_result: false`; not a model result. Format: `evals/flywheel/results.py` |
| `flywheel/{dpo,distil}_smoke_cpu.json` | KAN-67 | CPU smoke runs of the DPO and distillation paths, same data and model. `counts_as_result: false` |
| `flywheel/{sft_v0,dpo_v0,rat_v0,distil_v0}.json` | KAN-67 | Matrix rows recorded as `blocked-no-gpu` / `blocked-no-teacher` with the decision they wait on; no score. Table: `docs/KAN-12-flywheel.md` §13 |
| [`real_model/smoke_phi-4-mini_rtx3060-laptop_20261119.json`](real_model/smoke_phi-4-mini_rtx3060-laptop_20261119.json) | KAN-128 | `python -m evals.real_model` through the router to a served local model: four stages passed, with timings. The model is **Phi-4-mini, a stand-in for Model 1**, on the synthetic sample session. `counts_as_result: false`. Stage status, counts and seconds only; the replies are not kept. |

Still expected (not committed):

| Expected file | Written by | Blocked on |
|---|---|---|
| `baseline_m1.json` (tag floor + candidates on **real** dev) | KAN-61 | KAN-101 (labelled recordings, model access) |
| `baseline_m0.json` (boundary floor) | KAN-61 | KAN-101, plus the WindowDiff unit decision |
| `dev_comparison.md` / `dev_comparison.json` | KAN-64 (`python -m evals.bench compare`) | the floor runs above, candidate predictions from KAN-67/KAN-68/KAN-50 and Richelle's dev-tuned prompt, and the agreed margins in `evals/rules.json` |

No placeholder comparison is committed on purpose. A file here with invented
numbers in it would be indistinguishable from a measurement a week later.

## Candidate metrics file (input to `evals.bench compare`)

One small JSON per candidate per split. Produced by the candidate's owner, from
`python -m evals.bench run ... --candidate-out FILE --candidate-id ID` (`evals/bench/candidate.py`), or by hand from `tagging.score`.

```json
{
  "candidate_id": "model1.prompt_r4",
  "kind": "prompt | sft | dpo | quantized | rule-floor | fixture",
  "split": "dev",
  "n_sessions": 2,
  "n_events": 9,
  "gold_sha256": "<sha256 of the gold files it was scored on>",
  "predictions_sha256": "<sha256 of the prediction file, which stays private>",
  "missing_sessions": [],
  "provides_baseline": "batch",
  "metrics": {
    "tags": {"mean_macro_f1": 0.0, "tool_macro_f1": 0.0,
             "result_macro_f1": 0.0, "mistake_macro_f1": 0.0},
    "model0": {"boundary_f1": 0.0, "windowdiff": 0.0}
  },
  "provenance": {"model": "...", "prompt_commit": "...", "decoding": "...", "date": "..."},
  "notes": "free text, no recording content"
}
```

* `candidate_id` must match `floor.candidates[].candidate_id` in
  `evals/rules.json` for a floor run; that is how the comparison knows which row
  is the baseline.
* `provides_baseline` is only for a reference run that another rule compares
  against (the batch-mode run for KAN-44's streaming rule).
* `predictions_sha256` ties the row to one specific run. KAN-118's freeze
  manifest records it; two candidates sharing a hash are flagged as the same run.
* `gold_sha256` names the gold data the row was scored on (same scheme as
  `predictions_sha256`, over the gold folder's `*.events.jsonl`). The comparison
  refuses rows scored on different gold, so a candidate can't beat a floor by
  being scored on an easier subset. A row without it (an older or hand-written
  file) must at least match the others' `n_sessions` and `n_events`, and gets a
  warning. Fixture rows are exempt.
* `fixture: true` marks a hand-written test input. The comparison warns about any
  such row so it cannot be published as a result.

## Comparison report (`dev_comparison.json`, read by KAN-118)

```json
{
  "schema": "autodocs-bench-comparison/1",
  "generated_at": "...", "split": "dev", "mode": "gate | report", "final_audit": false,
  "rules": {"path": "...", "version": "rules-v1", "frozen": true,
            "frozen_at": "<sha>", "frozen_on": "...",
            "content_hash": "<sha256>", "recorded_content_hash": "<sha256>"},
  "freeze_readiness": [],
  "floor": {"candidate_ids": ["..."], "missing": [], "resolved": true, "values": {}},
  "gated_metrics": ["..."],
  "candidates": [{"candidate_id": "...", "kind": "...", "is_floor": false,
                  "n_sessions": 0, "n_events": 0, "predictions_sha256": "...",
                  "values": {}, "floor_delta": {},
                  "verdict": "pass | fail | baseline | ungated",
                  "checks": [{"rule_id": "...", "metric": "...", "status": "pass",
                              "value": 0.0, "threshold": 0.0, "op": ">=",
                              "baseline_value": 0.0, "margin": 0.0}]}],
  "duplicate_prediction_hashes": {},
  "recommended_candidate": "... | null",
  "recommendation_reason": "...",
  "warnings": ["..."]
}
```

The `rules` block is how a later reader proves which rules the run used:
`evals.bench.rules.check_provenance(report["rules"], load_rules("evals/rules.json"))`
fails if the rules file has changed since the report was written. KAN-118's
freeze manifest records `rules.version` + `rules.content_hash` next to the chosen
candidate id and its prediction hash.

`mode` matters. `report` means the rules were not frozen, so the table carries
deltas only - no pass marks, no recommended candidate. Only a `gate` run, on a
frozen and complete `rules.json`, decides anything.
