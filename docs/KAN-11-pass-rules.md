# Benchmark pass rules (KAN-64)

Jira: epic [KAN-11](https://alexsworkspace-43428909.atlassian.net/browse/KAN-11) · story
[KAN-64](https://alexsworkspace-43428909.atlassian.net/browse/KAN-64)
Code: [`evals/bench/rules.py`](../evals/bench/rules.py),
[`evals/bench/compare.py`](../evals/bench/compare.py) · Rules file:
[`evals/rules.json`](../evals/rules.json) · Tests: [`evals/bench/tests/`](../evals/bench/tests)
Status: **mechanism written and tested; the numbers are not agreed, so the rules are not frozen.**
Companion page: `docs/KAN-11-benchmark.md` (metrics, runner, baselines - KAN-61). Held-out
tag margin proposal (not the bench file): [`understanding/tagging/data/pass_rule_v1.json`](../understanding/tagging/data/pass_rule_v1.json)
(status **proposed**). Freeze/compare procedure: [`evals/results/dev_compare_proposal.md`](../evals/results/dev_compare_proposal.md).

## 1. Goal

"Pass rules are written down before results are seen, and candidate models are compared on the dev
set." The hard part is not the comparison, it is the *order*: once somebody has seen a candidate's
score, any threshold chosen afterwards is a description of that score rather than a test of it.

This page and `evals/rules.json` were therefore committed **before any candidate dev result exists**
in this repository (`git log --diff-filter=A -- evals/rules.json` against the dates on anything in
`evals/results/`). Nothing in either file is derived from a model score.

## 2. The principle: rules are relative to the no-model floor

From the reference benchmark (`phintruong/CSC398`, `docs/design/benchmark.md`, "The no-model floor"):
a rule-based annotator that uses no model at all scored result macro-F1 0.94, mistake F1 0.94 and
rubric 0.92 on the fixtures and **passed every absolute placeholder threshold**, because fixture exit
codes give the answer away. The same thing shows up in autodocs: Richelle's rule tagger reaches mean
macro-F1 0.9365 on the dev split of `labels_v1.jsonl` and 0.3899 on the test split. An absolute
threshold would have been "passed" by code containing no model.

So every quality rule in `evals/rules.json` is of the form **beat the no-model floor, measured on the
same split of real data, by a named margin**. The margin is a parameter; the threshold is computed at
run time from the recorded floor. Absolute thresholds appear exactly once, for KAN-48's same-task
precision, where the quantity is a precision on a labelled pair set and there is no baseline to beat.

There is one floor per model, not one per project:

| Floor run | Floors | What it is |
|---|---|---|
| `model1.rule_v1` | `tags.*` | Richelle's rule tagger (`understanding/tagging/baseline.py :: rule_tag`) |
| `model0.lines_v1` | `model0.*` | a boundary at every prompt-shaped line |

A floor candidate is exempt from its own floor-relative rules (it cannot beat itself by a margin) and
its row in the comparison carries the verdict `baseline`, never pass or fail.

## 3. What gates and what only gets reported

Gating, on the dev split, before the Nov 24 candidate freeze:

| Metric | Direction | Baseline | Margin parameter |
|---|---|---|---|
| `tags.mean_macro_f1` | higher | floor | `tags.mean_macro_f1.margin` |
| `tags.tool_macro_f1` | higher | floor | `tags.field_macro_f1.margin` |
| `tags.result_macro_f1` | higher | floor | `tags.field_macro_f1.margin` |
| `tags.mistake_macro_f1` | higher | floor | `tags.field_macro_f1.margin` |
| `model0.boundary_f1` | higher | floor | `model0.boundary_f1.margin` |
| `model0.windowdiff` | **lower** | floor | `model0.windowdiff.margin` |

The per-field rules exist so a candidate cannot pass on the mean while collapsing on one field.

Gating once, at the final audit, on the held-out split: `tags.mean_macro_f1` (KAN-40),
`streaming.mean_macro_f1` within the batch run (KAN-44), `same_task.precision` (KAN-48).

Reported, never gating in `rules-v1`:

* `descriptions.rubric_overall` - the reference doc shows the rubric is gamed by a template that
  quotes the command, which is trivially "faithful" and "specific". It must not gate until a
  teaching-value check exists (judge model or human ratings on a sample).
* `tree.attachment_accuracy` - no agreed definition of a correct parent across the two schemas yet.
* `latency.p50_ms` - latency targets belong to KAN-49 / KAN-52, not to this gate.

## 4. The numbers: every one of them is unset, and why

Jira and the handoffs say several of these were "agreed at M1". They are written nowhere - not in a
ticket, not in a PR body, not in a doc (handoffs README §F.6). This ticket does **not** invent them.
Each is a named slot in `evals/rules.json`, documented, with the ticket that owes it; the loader
raises `UnsetThresholdError` and prints the list rather than defaulting.

| Parameter | Means | Owed by | Owner |
|---|---|---|---|
| `tags.mean_macro_f1.margin` | macro-F1 points above the tag floor | KAN-64 sign-off | Jack Le + Richelle Hoang |
| `tags.field_macro_f1.margin` | the same, per scored field | KAN-64 sign-off | Jack Le + Richelle Hoang |
| `model0.boundary_f1.margin` | F1 points above the segmenter floor | KAN-64 sign-off | Jack Le |
| `model0.windowdiff.margin` | WindowDiff points below the floor | KAN-64 sign-off | Jack Le |
| `streaming.mean_macro_f1.max_drop` | how far streaming may fall below batch | KAN-44 | Jack Le |
| `same_task.precision.min` | absolute precision target on labelled pairs | KAN-48 | Jack Le + Richelle Hoang (KAN-45 pairs) |
| `floor.*.source`, `floor.measured_on` | which recorded run and which dataset the floor is | KAN-61 (needs KAN-101) | Jack Le / Nathan Nguyen |

**KAN-40's "margin set at M1" is `tags.mean_macro_f1.margin`, not a second number.** The dev rule and
the audit rule both reference that one parameter, so the two cannot drift; a test asserts it.

A parameter may not carry a value without `agreed_on` and `agreed_by`. A number with no sign-off trail
is indistinguishable from one tuned to a score somebody had already seen, so the loader rejects it.

Also open, and recorded in `rules.json` under `decisions_required`:

1. **`mistake`: enum or binary?** `annotation_v1` has an 8-value cause enum; the reference scorer uses
   a boolean. The gated metric means different things under the two readings. Owner: Richelle + Jack.
2. **WindowDiff unit and k.** Owner: Jack (KAN-61).
3. **Dev is 9 labelled events.** One event moves macro-F1 by roughly 0.1, so any small margin sits
   inside the noise. Either widen dev (KAN-105 / KAN-101) before freezing, or freeze with the
   limitation stated and a bootstrap confidence interval reported next to each number. This is the
   most important of the three: a frozen margin on 9 events is a ritual, not a test. Owner: Groups 2+4.

## 5. Decision to confirm: which scorer is "the benchmark"

Handoffs README §F.5 leaves this open. The choice made here, to be confirmed by the owners:

* **`understanding/tagging/score.py` (Richelle) is canonical for every `tags.*` metric.** It is the
  only definition of the `annotation_v1` tag vocabulary, which decision D1 explicitly preserves. The
  rules file records that source per metric, so a rule and its scorer cannot drift apart.
* **The ported `evals/bench/` is canonical for `model0.*`, `tree.*` and `descriptions.*`**, and owns
  the harness (metrics, runner, rules, comparison).
* **The reference `bench/metrics.py` tagging block is not used.** It assumes a boolean `mistake` and
  would silently drop Richelle's cause enum - a real loss of information dressed up as a metric.

Reason: one definition per quantity, owned by whoever owns that quantity, and no second tag scorer to
keep in sync. Confirm with Richelle (tags), Phuc (reference) and Group 4.

## 6. Freezing, and how a later run proves it used the frozen rules

1. The numbers are agreed and written into `parameters` with `agreed_on` + `agreed_by`.
2. `evals.bench.rules.freeze(doc, at_commit=..., on=..., signed_off_by=[...])` produces the frozen file. It
   refuses while any slot is unset or any decision is open, and refuses without a sign-off list.
3. `freeze.content_hash` is a sha256 over the canonical JSON of the whole file with that one field
   removed - so the margins, the freeze date, the freeze commit and the sign-off list are all covered.
   `evals.bench.rules.load_rules` recomputes it on every load: an in-place edit after the freeze fails with
   `FreezeViolationError`, naming both hashes.
4. `evals.bench.rules.verify_freeze` additionally checks `freeze.at_commit` is an ancestor of `HEAD`. A
   checkout that does not contain the commit reports `ancestry: "unverified"` - never a pass.
5. Every evaluation and every comparison embeds a `rules` provenance block (version, frozen flag,
   freeze commit, content hash). `check_provenance(report["rules"], load_rules(path))` is what proves
   a committed result was produced under the rules now in the file. KAN-118's freeze manifest records
   `rules.version` + `rules.content_hash` beside the chosen candidate and its prediction hash.

After the freeze nobody edits the rules. A change is a new `version`, a new hash, a new sign-off and a
dated note in §9 below saying what moved and why. The old version stays in git history, so a reader
can see that it moved.

## 7. The comparison procedure

```bash
# one candidate file per run, straight from the harness (KAN-141)
python -m evals.bench run --gold DEV --pred runs/model1.rule_v1 \
  --candidate-out runs/model1.rule_v1/dev.json --candidate-id model1.rule_v1 --kind rule-floor
python -m evals.bench compare --rules evals/rules.json \
  --candidate runs/model1.rule_v1/dev.json \
  --candidate runs/model0.lines_v1/dev.json \
  --candidate runs/model1.prompt_r4/dev.json \
  --split dev --out-md evals/results/dev_comparison.md --out-json evals/results/dev_comparison.json
```

`run --candidate-out` (`evals/bench/candidate.py`) writes the metric ids of the catalog: `tags.*` from
`understanding/tagging/score.py` (the canonical tag scorer, with the mistake field as the category enum),
`model0.boundary_f1` from the harness's segmentation F1, and the reported-only `tree.*` and
`descriptions.*`. `model0.windowdiff` is not computed yet (KAN-61), so its rule shows `n/a`, which fails.

Input is metrics only (contract in `evals/results/README.md`); no recording text, no predictions and
no prompts reach the script, which is why its output is safe to commit and to paste into a PR. Rows
are candidates; columns are the gated metrics, each cell carrying the value, the delta from the floor
and - in gate mode - `ok` or `FAIL (needs >= x)`.

Two modes, and the mode is not a preference:

* **`report`** - the rules file is not frozen or still has unset slots. The table shows values and
  floor deltas and *nothing else*: no pass marks, no recommended candidate, and a banner listing what
  is outstanding. Picking a winner off an ungated table is exactly how thresholds end up tuned to
  numbers someone has already seen.
* **`gate`** - frozen, complete rules. Each candidate gets a verdict and one candidate is recommended
  (highest `selection.primary_metric` among those passing every gated rule; a tie inside
  `tie_tolerance` is handed back to the team). If nothing passes, the report says so - a valid freeze
  outcome.

Guards:

* A gated metric a candidate did not produce is `n/a`, which **fails**; it is never a silent skip.
* A missing session fails the candidate (same contract as the runner).
* Two candidates with the same `predictions_sha256` are flagged as the same run.
* Candidates scored on different gold data (`gold_sha256`, or `n_sessions` and `n_events` when a row has no hash) are refused.
* A candidate marked `fixture: true` raises a warning, so hand-written test input cannot be published
  as a result.
* The held-out split is refused unless `--final-audit` is given **and** the rules are frozen; the
  refusal is logged. `evals.bench.rules.guard_split` enforces it, so `compare`, the runner and any future
  caller inherit the same rule.

Exit codes: 0 report written; 1 gating and no candidate passed; 2 refused (split guard, unset
threshold, freeze violation, bad candidate file). Note for CI (KAN-63): the per-PR gate is KAN-61's
`bench run` over the committed synthetic gold, **not** `compare` - a `compare` run with only floor
rows has nothing to recommend and would exit 1 by design.

## 8. Acceptance test

| # | Check | State |
|---|---|---|
| R1 | `rules.json` validates; every rule's metric is in the catalog; a floor-relative rule has exactly one floor | done (tests) |
| R2 | Loading a rules file with an unset threshold fails and names the owing ticket and owner | done (tests) |
| R3 | A threshold cannot be added without `agreed_on` + `agreed_by` | done (tests) |
| R4 | Floor-relative arithmetic: higher-is-better `floor + margin` with `>=`; lower-is-better `floor - margin` with `<=`; reference-relative is a tolerance (`reference - margin`) | done (tests) |
| R5 | Freezing refuses while anything is unset; an edit after the freeze fails; a freeze commit off this history fails; a missing commit reads as unverified | done (tests) |
| R6 | A recorded result proves which rules it used, and detects a later edit | done (tests) |
| R7 | The held-out split cannot be scored without `--final-audit` on frozen rules | done (tests) |
| R8 | Comparison on three hand-written candidates (floor, better, inside-the-margin) marks pass/fail correctly, shows `n/a` for a missing metric family, and flags duplicate prediction hashes | done (tests) |
| R9 | The margins are agreed and recorded with sign-off | **partly done** (2026-11-25): the tag margins and `same_task.precision.min` are recorded and signed by Jack Le; the Model 0 and streaming margins are still unset (§9) |
| R10 | `rules.json` frozen with `frozen_at` on the sign-off commit | **not done** - blocked by R9 |
| R11 | `dev_comparison.{md,json}` covers every available candidate on dev | **not done** - no candidate result exists (KAN-61 + KAN-101 + KAN-67/68/50) |
| R12 | `bench-gate` blocking in CI with the frozen rules | **not done** - the job block is KAN-63; flipping it to blocking requires R10 |

`python -m pytest evals/bench -q` from the repo root - 81 passed (KAN-141: one import root, `evals.bench`).

## 9. Plan and change log

| When | What |
|---|---|
| done (2026-11-05) | Rule mechanism, freeze mechanism, comparison, tests, this page, `rules.json` with every slot unset. Committed before any candidate result exists. |
| next | Sign-off thread for §4's numbers and §4's three open decisions (Group 4 + Group 2, Danny for the router thresholds that read this benchmark). Record each in `rules.json` with `agreed_on` + `agreed_by`. |
| after KAN-61 + KAN-101 | Record the two floor runs; fill `floor.*.source` and `floor.measured_on`. |
| before Nov 24 | Freeze `rules.json` (new `version` `rules-v1`), collect candidate metrics files on **dev only**, run `compare` in gate mode, commit `results/dev_comparison.{md,json}`, hand the chosen candidate id + prediction hash + rules version to KAN-118. |
| at the final audit (KAN-118, M4) | One `--split test --final-audit` run. Once. |
| 2026-11-25 | **Sign-off recorded (KAN-64), by Jack Le.** Set in `evals/rules.json`, each with `agreed_on: 2026-11-25`, `agreed_by: "Jack Le"`: `tags.mean_macro_f1.margin` = **0.10** (proposed 5 Nov in `pass_rule_v1.json`; the 10-20 point detection limit in the system card), `tags.field_macro_f1.margin` = **0** ("no field below the floor"), `same_task.precision.min` = **0.90** (D3, 16 Nov; the rule's >= 20 *same* pairs minimum still applies). Decisions resolved: `mistake-enum-or-binary` (score the 8-value enum), `dev-set-size` (freeze with the limit stated; the `evals/FREEZE.md` §5 caveat travels with every number), `canonical-scorer` (the proposed split, as written). `understanding/tagging/data/pass_rule_v1.json` is now `"status": "agreed"`. Signed by Jack as owner; Richelle Hoang (tag definitions, enum), Group 2 (dev-set size) and Phuc Truong (scorer split) to confirm. **Still unset, on purpose:** `model0.boundary_f1.margin`, `model0.windowdiff.margin`, `streaming.mean_macro_f1.max_drop`, the `windowdiff-unit-and-k` decision and every `floor.*` slot (the floor needs a run on real labelled data, KAN-101). So the file stays `rules-v1-draft` and is **not frozen**. |

No rules version has been frozen yet, so there is nothing to record here as changed.

## 10. Sign-off

| Who | For | State |
|---|---|---|
| Jack Le (Group 4) | the rule mechanism and the margins | author; signed the tag margins, the same-task target and three decisions on 2026-11-25 (§9) |
| Richelle Hoang (Group 2) | `tags.*` definitions, the `mistake` enum question, dev/test split | to confirm Jack's 2026-11-25 values (§9) |
| Phuc Truong | the ported benchmark and the floor argument | not asked yet |
| Danny Helou (Group 3) | router thresholds that depend on these results | not asked yet |
| Nathan Nguyen | labelled data and the weekly run | not asked yet |
