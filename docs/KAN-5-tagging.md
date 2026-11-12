# KAN-5 · AnnotationStandard tagging (1.1.6)

Group 2, Live Understanding. Stories: KAN-37 (schema and week-1 baseline), KAN-38 (Model 1 outputs the
tags), KAN-39 (live tagging with human review), KAN-40 (beat the baseline on held-out data; handover).
Code: [`understanding/tagging/`](../understanding/tagging/). Handover notes:
[`understanding/tagging/HANDOVER.md`](../understanding/tagging/HANDOVER.md).

## Goal

Model 1 tags every Parser 1 event with `{idx, goal, tool, result, mistake}` instead of only a summary and
a depth. Dockerfiles (Group 5), post-mortems, search (Group 6) and the training-data export all read these
tags, so the schema is a contract and the tags have to be measurably better than simple rules.

## Approach

1. **Schema first.** `annotation_v1.schema.json` (v1.0) was frozen on Nov 1 with Groups 3–6. Any change is
   v1.1 and needs a notice to every group.
2. **Hand labels, split by session.** 19 reviewed events from 4 recordings. Dev (2 sessions, 9 events) is
   used for tuning; test (2 sessions, 10 events) is scored once per frozen prompt.
3. **A bar to beat.** A handwritten rule tagger over the terminal text scores 0.390 mean macro-F1 on test.
4. **Model 1 with constrained decoding.** `gpt-oss-20b` through vLLM, with output forced to the schema.
   The prompt uses 3 synthetic examples and was tuned on dev only (frozen at commit `642b542`).
5. **A paired comparison under a pass rule fixed in advance.** Both taggers are scored on the same events.
   The interval for the gap resamples whole sessions, because events in one session go right or wrong
   together.

## Inputs and outputs

- **In:** Parser 1 event XML for a recording (kept out of git, under `data/private/`).
- **Out:** one JSON record per event, valid against schema v1.0. `summary` and `depth` stay in the
  record so the web app and goal tree keep working. Output fields that hold a private key or access token
  are dropped.

## Acceptance test (KAN-40)

The rule is in `understanding/tagging/data/pass_rule_v1.json` and is **proposed, not yet signed off**.

| Verdict | When |
|---|---|
| pass | The low end of the 95% session-resampled interval of (Model 1 − rule baseline) mean macro-F1 is above the margin, 0.10 |
| fail | The high end of that interval is at or below 0.10 |
| inconclusive | The interval contains 0.10 |
| provisional | The test split has fewer than 12 sessions. Numbers are reported, but no comparison is claimed (System Card 3.5) |

`goal` is free text and isn't scored yet; its 0–2 rubric is unwritten.

## Results (Nov 5)

| Tagger, test split (10 events, 2 sessions) | tool | result | mistake | Mean macro-F1 |
|---|---|---|---|---|
| Rule baseline | 0.303 | 0.489 | 0.378 | 0.390 |
| Model 1, prompt `642b542` | 0.750 | 0.697 | 0.778 | 0.742 |

Model 1 is ahead by +0.352, but the 95% interval by session is [+0.000, +0.434]. With only 2 sessions that
interval says little, so the verdict is **provisional**. Model 1 got 9, 8 and 8 of the 10 events right on
`tool`, `result` and `mistake`. On dev, under the same GPU setup, it scores 0.603. Details are in
`understanding/tagging/results/kan40_v1.json` and `model1_v1.json`.

## Plan by sprint

| Sprint | Story | Delivers |
|---|---|---|
| 1 (Oct 2–15) | KAN-37 | Schema v1.0, 19 labels, session split, scorer, rule and majority baselines |
| 2 (Oct 16–29) | KAN-38 | Model 1 prompt, constrained schema and runner |
| 3 (Oct 30–Nov 12) | KAN-38, KAN-39 | Dev tuning and the one-time test run; live tagging with review (blocked by KAN-27) |
| 4 (by Nov 19) | KAN-40 | Pass rule, paired comparison, provisional result, handover notes; the final verdict needs ≥12 labelled test sessions |

## Open questions

- **Margin and pass rule.** Nobody set the margin at M1. 0.10 is proposed and needs sign-off from Jack and
  Group 4 before any new test labels are scored. After that the rule doesn't change.
- **Interval method.** System Card 3.5 promises a small-sample correction and a more cautious interval
  (Bowyer et al., 2025) on top of the session bootstrap. `compare.py` only does the session bootstrap.
  Decide at sign-off whether to add the correction or to amend the card.
- **Slices.** System Card 4.3 says a pooled score is reported only beside a score for each of the three
  users. Sessions don't carry a user-slice field yet, so `compare.py` can't report slices.
- **Benchmark.** KAN-62 (Group 4) is in review (pyturtle/autodocs#23, `evals/bench/`). Its Model 1 pass
  rules are placeholders (KAN-64); they should take the agreed margin from `pass_rule_v1.json`, or call
  `compare()`.
- **Event schema.** KAN-102 (pyturtle/autodocs#14) proposes event schema v1, and its annotation fields
  still need reconciling with AnnotationStandard v1.0. That needs Group 2's sign-off.
- **Test set size.** 12–20 sessions and 100–200 events are needed, chosen against the coverage floor in
  System Card 4.3 before labelling starts.
