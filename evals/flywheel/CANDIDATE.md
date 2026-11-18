# Flywheel candidate (KAN-68)

Jira: [KAN-68](https://alexsworkspace-43428909.atlassian.net/browse/KAN-68) · candidate freeze 2026-11-24
([KAN-118](https://alexsworkspace-43428909.atlassian.net/browse/KAN-118), [`../FREEZE.md`](../FREEZE.md)).
Rule: `selection-v1`, [`docs/KAN-12-flywheel.md` section 14](../../docs/KAN-12-flywheel.md), written 2026-11-18
before any run that counts was scored. Machine-readable record:
[`../results/flywheel/candidate.json`](../results/flywheel/candidate.json), which KAN-118's freeze manifest copies.

**State on 2026-11-18: no candidate is chosen.** The experiment matrix has three CPU smoke runs
(`counts_as_result: false`, synthetic sessions, a 135M model) and four GPU rows that have not run
(`blocked-no-gpu`, `blocked-no-teacher`). Smoke runs are plumbing checks and are never candidates, and the
`evals/rules.json` dev gate cannot run until its margins and floor are agreed and the file is frozen. The test
split has not been scored.

## Selection result

The block below is generated (`python -m evals.flywheel.select_candidate --write`); do not edit it by hand. A test
fails when it disagrees with the results files.

<!-- candidate-selection:begin (python -m evals.flywheel.select_candidate --write) -->
**Outcome: no eligible candidate.** Rule `selection-v1`, dev split only. Nothing was chosen, and the test split was not scored.

Why:

- none of the 7 results files is eligible (S1); reasons per run below
- evals/rules.json (rules-v1-draft) is not frozen (KAN-64)
- rules.json floor.model1.rule_v1.source is unset (owed by KAN-61)
- rules.json floor.measured_on is unset (owed by KAN-101 (data access) via KAN-61)
- rules.json tags.mean_macro_f1.margin is unset (owed by KAN-64 sign-off (Group 4 + Group 2 + Danny for the router thresholds that depend on this benchmark))
- rules.json tags.field_macro_f1.margin is unset (owed by KAN-64 sign-off)
- rules.json decision mistake-enum-or-binary is open (owner Richelle Hoang + Jack Le)
- rules.json decision dev-set-size is open (owner Group 2 + Group 4)

| run | kind | type | status | counts | dev mean F1 | eligible | reasons |
|---|---|---|---|---|---|---|---|
| `distil_smoke_cpu` | distill | smoke | completed | no | 0.507 | no | cpu-smoke run: a plumbing check, never a candidate; scored on synthetic sessions, not on the real dev split; adapter.hub_repo not set: weights location pending, nothing to hand over; teacher is a stand-in, not an approved teacher |
| `distil_v0` | distill | gpu | blocked-no-teacher | no | — | no | status blocked-no-teacher: D-TEACHER pending: no approved teacher to label train events; D-GPU also pending. distil_smoke_cpu checks the student folder with the rule baseline as a stand-in. |
| `dpo_smoke_cpu` | dpo | smoke | completed | no | 0.481 | no | cpu-smoke run: a plumbing check, never a candidate; scored on synthetic sessions, not on the real dev split; adapter.hub_repo not set: weights location pending, nothing to hand over; DPO pairs are gold-vs-rules bootstrap only (0 human corrections); underpowered: 17 pairs, fewer than 20 |
| `dpo_v0` | dpo | gpu | blocked-no-gpu | no | — | no | status blocked-no-gpu: Needs the sft_v0 adapter (D-GPU pending). No human corrections exist yet (KAN-39/KAN-112), so pairs would be the gold-vs-rules bootstrap. The CPU smoke run of this pipeline is dpo_smoke_cpu. |
| `rat_v0` | sft-rationale | gpu | blocked-no-teacher | no | — | no | status blocked-no-teacher: D-TEACHER pending: rationales.py refuses to call a teacher until a teacher is approved (DECISIONS.md); D-GPU also pending. |
| `sft_smoke_cpu` | sft | smoke | completed | no | 0.507 | no | cpu-smoke run: a plumbing check, never a candidate; scored on synthetic sessions, not on the real dev split; adapter.hub_repo not set: weights location pending, nothing to hand over |
| `sft_v0` | sft | gpu | blocked-no-gpu | no | — | no | status blocked-no-gpu: D-GPU pending: no GPU booked, no base model chosen or pinned; real labelled sessions wait on KAN-101. The CPU smoke run of this pipeline is sft_smoke_cpu. |

Gate: `evals/rules.json` version `rules-v1-draft`, frozen: no, content hash `bcf8699d3614`. Floor `model1.rule_v1` on dev: not recorded in rules.json yet.

Context only (committed dev numbers; the gate does not read them):

- rule tagger, dev mean macro-F1 0.9365 on 9 events (`understanding/tagging/results/baseline_v1.json splits.dev.rule`)
- prompt-only Model 1 (`openai/gpt-oss-20b`), dev mean macro-F1 0.6032 (CPU offload) / 0.6365 (no offload) on 9 events (`understanding/tagging/results/model1_v1.json splits.dev, dev_no_offload_16k`)

Test split scored: no (`evals/results/freeze/final_audit.json` is written once, by the KAN-118 final audit).
<!-- candidate-selection:end -->

## What must happen before a candidate can be chosen

1. **GPU time** (`DECISIONS.md` D-GPU): a booking, a chosen base model with a pinned revision and a checked
   licence. Then `sft_v0` and `dpo_v0` run on real labelled sessions (KAN-101), not the synthetic samples.
2. **Teacher decision** (`DECISIONS.md` D-TEACHER) before `rat_v0` or `distil_v0` can run. Without it they stay
   `blocked-no-teacher`, which is a terminal status for this matrix.
3. **Human corrections** (KAN-39 / KAN-112) for any DPO run to count; bootstrap-only pairs are not eligible.
4. **KAN-64 margins and floor**: `tags.mean_macro_f1.margin` and `tags.field_macro_f1.margin` signed off in
   `evals/rules.json`, the rule-tagger floor run recorded (`floor.model1.rule_v1.source`, KAN-61), the open
   decisions closed and the file frozen. These two margins are the `DECISIONS.md` D-MARGIN row. On 9 dev labels a
   margin under about 0.10 cannot be measured (`docs/KAN-12-flywheel.md` section 6.2).
5. **Weights location**: the adapter pushed to a team-accessible Hugging Face repo and recorded in its results file
   (`adapter.hub_repo`).

Then: `python -m evals.flywheel.select_candidate --write`, commit, and hand `candidate.json` to KAN-118.

## When a candidate is chosen

`candidate.json` `candidate` then holds the run id, base model and revision, adapter repo and hash, config path and
hash, dataset manifest and dev-set hashes, results file hash, training commit and dev scores. Add here by hand:

- **Adapter revision** on Hugging Face (the results file records the repo and the weights hash, not the revision).
- **Reproduce**: the commands in the run's config header (`evals/flywheel/configs/<config>.yaml`):
  `artifacts.trainrec dataset` → `evals.flywheel.train_sft` (or `train_dpo`) → dev score in the results file.
- **Serve**: the KAN-50 serving path and the KAN-52 quantized build for this adapter.
