# Benchmark and eval harness (1.1.7)

Jira: epic [KAN-11](https://alexsworkspace-43428909.atlassian.net/browse/KAN-11) · benchmark suite + description rubric [KAN-62](https://alexsworkspace-43428909.atlassian.net/browse/KAN-62)
Code: [`evals/bench/`](../evals/bench) · Tests: [`evals/bench/tests/test_bench.py`](../evals/bench/tests/test_bench.py)
Status: **harness running on the six synthetic test sessions only.** KAN-62's acceptance (100-200 labelled events from 12-20 sessions, a 0-2 description rubric) is **not met yet**: the labelled set doesn't exist and the rubric below is pass/fail. KAN-61: the **rule floor on fixtures** is reproduced locally (see below); **Model 0 WindowDiff is N/A** (not implemented in `evals/bench/metrics.py`). Real-session baselines wait on KAN-101. The pass-rule loader and candidate comparison are KAN-64 (`evals/bench/rules.py`, `evals/bench/compare.py`, PR #41) in this same package.

## What it measures

| Area | Metric | Notes |
|---|---|---|
| Model 0 (segmentation) | event-boundary precision / recall / F1 | Predicted command start times are matched one to one with gold within ±1 s, using the largest possible matching (not nearest-first greedy, which undercounts). Two events merged into one shows up as a missed boundary. |
| Model 1 (tagging) | `tool` and `result` accuracy, `result` macro F1, "is there a mistake" precision/recall/F1, mistake **category** accuracy (AnnotationStandard), goal word overlap, coverage | Gold labels have **corrections applied** (latest per field), so reviewers' fixes count. Missing or null labels score as wrong, never crash. |
| Goal tree | node-attachment accuracy | the share of gold events placed in the same goal node as gold (same opening event, same parent node), with the tree built from AnnotationStandard `depth` |
| Descriptions | rubric (below) | deterministic, with an optional LLM judge that can only make a check stricter |

Session scores are averaged per session (macro), so one long session can't dominate.

### Description rubric

| Check | Passes when |
|---|---|
| **faithful** | every specific token in the summary (file names, flags, versions, numbers) appears in the event's command, output, diff, path or exit code. This catches invented details, e.g. "PEP 668" when the output never mentions it. |
| **specific** | not a generic phrase ("ran a command"), and it names a concrete token or the tool, or is at least 5 words |
| **concise** | 3–30 words |
| **explains_outcome** | for failures and mistakes, the summary says what went wrong |

A judge passed to `descriptions(..., judge=fn)` returns the same keys and can only turn a pass into a fail. Route it through `understanding.modelio.Guarded` like any other model call.

## Running it

```bash
python -m evals.bench baseline --gold data/samples/schema_v1_sessions --out runs/baseline          # reference predictions (streaming + replay)
python -m evals.bench run --gold data/samples/schema_v1_sessions --pred runs/baseline -o report.json [--rules rules.json]
```

`run` prints a summary and exits **1 when a smoke threshold fails**, so CI can gate on it. CI runs it on every pull request, every push to `main` and weekly: `.github/workflows/ci.yml`, job `benchmark` (KAN-63).

**What is evaluated is chosen up front** (`--tasks`, default `segmentation,tagging,descriptions`), never from what the predictions contain. A model that predicts nothing scores 0 and fails; a missing prediction file is scored as empty and fails the run; a run with no gold sessions, no applicable rule or a rule naming an unknown metric fails. To score Model 1 alone on gold events, use `--tasks tagging,descriptions`.

**Smoke thresholds** (`evals.bench.runner.DEFAULT_RULES`) are what `run` gates on in CI over the synthetic fixtures: segmentation F1 ≥ 0.80, result macro F1 ≥ 0.60, mistake F1 ≥ 0.50, tagging coverage ≥ 0.90, tree attachment ≥ 0.60, description overall ≥ 0.70. Rules for a task that isn't evaluated are left out; rules for an evaluated task always apply. They catch a broken pipeline; they don't decide which model ships.

**Pass rules** are `evals/rules.json` (KAN-64, [KAN-11-pass-rules.md](KAN-11-pass-rules.md)): margins over the no-model floor on the real dev split, still unset. `run --candidate-out FILE --candidate-id ID` writes the run as a candidate metrics file and `python -m evals.bench compare --rules evals/rules.json --candidate FILE ...` applies them (report mode until the rules are frozen). Until KAN-141 the harness and the rules were two halves of one package that never met: the runner gated on its own numbers, `compare` read hand-written files, and the rules half was imported as `bench` from inside `evals/` while the harness was `evals.bench` from the root.

## Current numbers on the fixtures

Both baselines copy the gold commands, so segmentation is 1.0 by construction: it is not measuring a Model 0 yet. The replay baseline matches the fixtures exactly, so tagging is 1.0 too. The rubric scores the fixture summaries at **0.86**. It flags two unsupported claims ("PEP 668", "390% CPU") and a handful of vague summaries ("Config test passes."). That is useful feedback on the fixtures themselves.

## The no-model floor (and what it says about the rules)

`python -m evals.bench baseline --model rules` annotates with `understanding.modelio.rules.RuleAnnotator`, which uses no model: exit codes and error words decide the result, and template summaries quote the command. On the fixtures it gets **result macro F1 0.94, mistake F1 0.94 and description rubric 0.92**, and it passes every placeholder rule.

Two takeaways for KAN-64:

1. **Pass rules must be relative to the rule floor, measured on real data**, e.g. "beat `rules` by ≥ X on the dev set". Absolute thresholds set on the fixtures mean nothing, because exit codes give the answer away there. In imported DocStream recordings exit codes are unknown, so the floor will be much lower.
2. **The description rubric can be gamed by templates.** Quoting the command is trivially faithful and specific. Before it gates anything, add a check for *teaching value* (does the summary say why, not just what?). That check needs either a judge model or human ratings on a sample.

## KAN-61 baseline reproduction (fixtures only, Nov 2026)

Commands (repo root):

```bash
python -m evals.bench baseline --gold data/samples/schema_v1_sessions --out runs/pred-rules --model rules
python -m evals.bench run --gold data/samples/schema_v1_sessions --pred runs/pred-rules -o evals/results/baseline_m1_rule_floor.json
```

Committed report: [`evals/results/baseline_m1_rule_floor.json`](../evals/results/baseline_m1_rule_floor.json).

| Metric | Fixture value | Notes |
|---|---|---|
| `segmentation.f1` | 1.0 | Gold commands copied — not a Model 0 measurement |
| `tagging.result_macro_f1` | 0.9394 | Rule annotator floor (synthetic) |
| `tagging.mistake.f1` | 0.9444 | Same |
| `descriptions.overall` | 0.9249 | Rubric on fixture summaries |
| **`model0.windowdiff`** | **N/A** | Not computed (KAN-61); `compare()` reports `n/a` for that rule |
| Real dev/test splits | — | Blocked on labelled recordings (KAN-101) |

