# Candidate freeze

Owner: [KAN-118](https://alexsworkspace-43428909.atlassian.net/browse/KAN-118) · freeze date **2026-11-24** (epic
[KAN-12](https://alexsworkspace-43428909.atlassian.net/browse/KAN-12) due date) · input:
[`results/flywheel/candidate.json`](results/flywheel/candidate.json) from
[KAN-68](https://alexsworkspace-43428909.atlassian.net/browse/KAN-68).

> **Status on 2026-11-19: the freeze tool exists; nothing is frozen.** `evals/flywheel/freeze.py` (KAN-118) writes
> the manifest and section 2, and `--verify` checks them later. Run it with no arguments to see what still stands
> between the repo and a freeze. **Do not fill a value in section 2 by hand** — the point of the manifest is that
> the file and the tree can be checked against each other later. Sections 3 to 6 are filled by a person.

## 1. What a freeze is, and why

After the freeze date, the chosen candidate and everything it is scored against stop moving. The purpose is single:
**so that the one test-split score we are allowed to take is a real held-out score.** Anything tuned after seeing a
test number is no longer held out, and the paper would be reporting a fit rather than a result.

The freeze therefore covers three different kinds of thing, and they are frozen for different reasons:

| Kind | Examples | Frozen because |
|---|---|---|
| **The candidate** | model id / adapter, base model, config hash, dataset hash | it is the thing being measured |
| **The measuring apparatus** | `understanding/tagging/score.py`, `data/split_v1.json`, `labels_v1.jsonl`, `model1_prompt.py`, `evals/rules.json` (KAN-64), the router's routing test set and thresholds | a changed scorer or split silently changes the number |
| **The claim** | the selection rule, the acceptance pass rules F1–F8 | a rule written after the result is not a rule |

## 2. Frozen manifest

Written by `python -m evals.flywheel.freeze --write` to `evals/results/freeze/freeze-2026-11-24.json`, and
summarised in the block below. The block is generated; do not edit it by hand. A test fails when it disagrees
with the manifest, or when it holds a value while no manifest exists.

<!-- freeze-manifest:begin (python -m evals.flywheel.freeze --write) -->
Frozen. Manifest: [`evals/results/freeze/freeze-2026-11-24.json`](../evals/results/freeze/freeze-2026-11-24.json). Outcome: **no candidate chosen**. **The final audit is not allowed:** no candidate is chosen, so there is nothing to score on the test split; evals/rules.json is not frozen, and bench.rules.guard_split refuses the test split without it.

| Item | Value | Source |
|---|---|---|
| Freeze commit | `69ff651a5f7f3e6ef281c4e78f3b19667f88a96b` | git HEAD at freeze time; tree must be clean |
| Git tag | `candidate-freeze-2026-11-24` (created by Jack after the PR merges; this script does not create it) | by hand |
| Freeze timestamp (UTC) | `2026-11-26T02:17:48Z` | `freeze.py` |
| Candidate id | none chosen | `results/flywheel/candidate.json` |
| Base model | none chosen | ditto |
| Adapter location | none chosen | ditto (Hugging Face repo) |
| Training config hash | none chosen | ditto |
| Dataset hash | none chosen | ditto |
| Selection rule version | `selection-v1` | `docs/KAN-12-flywheel.md` section 14, dated **before** the final runs |
| Selection margin (D-MARGIN) | mean 0.1, per field `0` | `rules.json` `tags.mean_macro_f1.margin` and `tags.field_macro_f1.margin` (design section 14.2) |
| Rules file | `rules-v1-draft`, frozen: **no**, content hash `656c1c35ce0b` | `rules.json` |
| Runs compared | `distil_smoke_cpu, distil_v0, dpo_smoke_cpu, dpo_v0, rat_v0, sft_smoke_cpu, sft_v0` | `results/flywheel/candidate.json` |
| Dev score of the candidate | none chosen | ditto |
| Rule-baseline dev floor | `UNSET` | `rules.json` `floor.model1.rule_v1.source` (design section 14.2) |

### Hashed files (content hashes recorded, never edited after the freeze)

Hash: sha256 of the file's bytes with CRLF normalised to LF.

| Path | Hash | Why it is in the manifest |
|---|---|---|
| `understanding/tagging/score.py` | `87ea81e697d144f4c5b68d1986657cef08a08f667d00678f3b0e380fcdfd4a4f` | the scorer |
| `understanding/tagging/data/labels_v1.jsonl` | `93ef142ef4c89655cd1a2f7e44181023f1c634b6ac90ae9eda79c8f45fa60105` | the gold labels |
| `understanding/tagging/data/split_v1.json` | `693c3dc6c16ffc1e23de1a228cb4e25c7d564033b7fcf9d62d1943e246cce659` | dev/test membership |
| `understanding/tagging/model1_prompt.py` | `9204b7402f2214ff1d8752f24c4775dcf4fd0d309597603156452cf06ade1a2d` | train/serve prompt parity |
| `evals/rules.json` | `15bf7c3cf590d7e286a307d2c9b2cc2d41d4de2721345cbfbd6b600cadca832a` | benchmark pass rules (KAN-64) |
| `runtime/eval/routing_test_set.jsonl` | `21c3844e6c89c908927e9b04456880ba8374c5f4a6902a84be6ad3729083799c` | routing evaluation inputs |
| `evals/flywheel/tests/test_flywheel_acceptance.py` | `b68b80bd3176c09b8106e0b36ff9398fe29a672dd57d3ee6486dd976a3c02c0a` | the acceptance rules F1–F8 |
| `understanding/tagging/model1_schema.py` | `7e4d2fab69e8ca487dbd61fe13ac7843ab003861d3fdbbbb6c0bee654bf0c875` | the schema the model's output is constrained to |
| `evals/bench/rules.py` | `8d2c0d9df792b373d55793638fd415f61411e09123f6c28217adccea53f823f5` | the code that applies the pass rules |
| `evals/flywheel/select_candidate.py` | `879b6e8f1f73d6765692f81447089aa2de3db17c0e3c90e94b4df8fe97f17b4e` | the selection rule as code |
| `evals/results/flywheel/candidate.json` | `c7fdd17dfca57b2ecf002608ab6d3751f8ee13e2a3f5a06b15285cbeb057bb32` | the selection record (KAN-68), hashed without its `audit` block, which the final audit updates |
<!-- freeze-manifest:end -->

`python -m evals.flywheel.freeze --verify` recomputes every hash, against the working tree and against the freeze
commit, and fails if one byte changed (line endings aside). That is the whole mechanism; if it passes, the numbers
below were taken against the files listed above.

**No candidate is a valid freeze** (`rules.json` `process.if_no_candidate_passes`, design section 14 S4). It is
recorded on purpose with `--write --record-no-candidate`; the manifest then says the final audit is not allowed, and
sections 3 and 4 stay empty.

## 3. The final audit — runbook

**The test split is scored exactly once, ever.** 10 labels (`1727009556` ×4, `renee_rec2` ×6). There is no second
attempt: a second run after seeing the first turns the test split into a dev split.

- [ ] 1. `python -m evals.flywheel.freeze --verify` passes and the working tree is clean at the freeze commit.
- [ ] 2. `results/flywheel/candidate.json` exists and names exactly one candidate.
- [ ] 3. No file in section 2's hash table has changed.
- [ ] 4. Run the candidate over the **test** split once; write `results/freeze/final_audit.json`.
- [ ] 5. `final_audit.json` records the freeze commit, the candidate id, the split (`test`), the score, and the
      number of labels scored (10).
- [ ] 6. Set `audit.test_split_scored = true`. Acceptance clause **F8** asserts it was `false` until this point.
- [ ] 7. Record the number here in section 4 **with the caveat from section 5**, and do not tune anything afterwards.

Audit owner: `UNSET` (a person, not an agent). Date performed: `UNSET`.

## 4. Result

| Field | Value |
|---|---|
| Candidate | `UNSET` |
| Test macro-F1 (`tool` / `result` / `mistake`) | `UNSET` |
| Labels scored | `UNSET` (expected 10) |
| Dev score at selection | `UNSET` |
| Rule-baseline floor, same split | `UNSET` |

## 5. The caveat that must travel with every number in section 4

The test split is **10 gold labels**. The dev split is **9**. On the dev split, flipping a single `mistake`
prediction moves macro-F1 by between **0.097 and 0.50** (`docs/KAN-12-flywheel.md` section 6.2); the test split is
no better. **A difference of less than roughly 0.1 macro-F1 is not measurable here, and any single number from this
audit has an uncertainty of the same order as the effect anyone would want to claim.**

Write the result as "the pipeline produced a candidate and it scored X on 10 held-out labels", never as "the
fine-tune improved tagging by Y". The fix for this is more labels
([KAN-105](https://alexsworkspace-43428909.atlassian.net/browse/KAN-105),
[KAN-101](https://alexsworkspace-43428909.atlassian.net/browse/KAN-101)), not more compute and not a different
selection rule.

## 6. Post-freeze change log

Anything changed after the freeze goes here, with the date, who changed it, why, and whether the audit number is
still valid. **A change to any file in section 2's hash table invalidates the audit**; say so plainly rather than
re-running it.

| Date | Who | What changed | Audit still valid? |
|---|---|---|---|
| 2026-11-25 | Jack Le | Frozen one day after the planned date (freeze commit `69ff651`, manifest `results/freeze/freeze-2026-11-24.json`, tag `candidate-freeze-2026-11-24`). Between 24 and 25 Nov the only hashed file that changed is `evals/rules.json`, the J1–J7 sign-off (KAN-64, `ab40ed7`, PR #125), recorded before the freeze. The same commit regenerated `results/flywheel/candidate.json` (`select_candidate --write`: four 'unset/open' reasons dropped, rules hash updated, still *no eligible candidate*). Checked with `git log --since=2026-11-23` on every file in the hash table. No candidate, so the final audit is not allowed. | n/a: audit not allowed (no candidate) |
