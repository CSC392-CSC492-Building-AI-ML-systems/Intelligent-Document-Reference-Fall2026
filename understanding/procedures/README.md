# Procedures: same-task merge (KAN-7)

Design, labelling rules and the earlier results are in [docs/KAN-7-procedures.md](../../docs/KAN-7-procedures.md).
This file holds the handover for the precision check.

## KAN-48 on synthetic mock data (Nov 25, 2026)

**Mock data, not a result.** Decision D13 (25 Nov, Jack Le) closes KAN-48 on synthetic mock data; the run on
real recordings is still not done. These numbers come from `data/samples/SYNTHETIC_v2`, 31 sessions invented by
`make_corpus.py` (README there), labelled by construction in
[`data/same_task_SYNTHETIC_v2.json`](data/same_task_SYNTHETIC_v2.json). They say the tool runs end to end and how
`same_task_score` behaves on the kinds of runs the mock contains; they say nothing about real recordings.

```sh
# from understanding/ (PYTHONPATH=.. so artifacts/ and contracts/ import)
python -m procedures.evaluate --labels procedures/data/same_task_SYNTHETIC_v2.json \
    --sessions ../data/samples/SYNTHETIC_v2/sessions --target 0.9 --min-same 20 \
    --out procedures/results/same_task_SYNTHETIC_v2-2026-11-25.json
python ../data/samples/SYNTHETIC_v2/make_corpus.py --mark-result procedures/results/same_task_SYNTHETIC_v2-2026-11-25.json
```

| On synthetic mock data | Value |
|---|---|
| Pairs | **39 same**, 24 related, 402 different (31 sessions) |
| Operating threshold | 0.40, unchanged, not tuned |
| Precision at 0.40 | **1.00** (15 true merges, 0 false merges) |
| Recall at 0.40 | **0.385** (15 of 39) |
| D3 rule (precision ≥ 0.90 on ≥ 20 same pairs) | **met on mock data** |
| Highest negative | a *related* pair (docker build vs docker compose up, both long runs) at 0.360; highest *different* 0.346 |
| Reported only | lowest threshold reaching 0.90 is 0.360: precision 0.944, recall 0.436 |
| Full result | [`results/same_task_SYNTHETIC_v2-2026-11-25.json`](results/same_task_SYNTHETIC_v2-2026-11-25.json) (`"synthetic": true`, `"counts_as_result": false`) |

**Short vs long runs, as it came out:** every task has a 4-command run and a 32-34-command run. All 9
short-vs-long *same* pairs score 0.095-0.119, so **none of them is merged** at 0.40. Long-vs-medium pairs
(13) score 0.136-0.317, also none merged. Every true merge is short-vs-medium (11 of 13 merged) or
medium-vs-medium (4 of 4). So precision is perfect on the mock but recall is low, and all of the misses are
caused by run length, the weakness already noted below (`same_task_score` divides by the longer run). This
docs change does not touch `same_task_score`.

## KAN-48: same-task precision on the labelled set (Nov 16, 2026)

**Result: the target is not met.** Precision is 1.00 at the operating threshold, but the labelled set
has only 4 *same* pairs and the target needs at least 20. Nothing was tuned to the labelled set.

**Decision D3 (16 Nov, [docs/decisions-2026-11-16.md](../../docs/decisions-2026-11-16.md)):** the rule
written on 5 Nov in KAN-45, before this result (precision ≥ 0.90 with at least 20 *same* pairs), is kept.
It was not lowered after the fact. With 4 *same* pairs in the 19 labelled sessions (all 171 pairs
labelled) the evidence part of the rule is not met, so KAN-48 stays open, blocked by KAN-129 (real
recordings).

| | Value |
|---|---|
| Labelled set | [`data/same_task_v1.json`](data/same_task_v1.json): 19 sessions, **4 same**, 11 related, 156 different pairs |
| Operating threshold | 0.40 (`SAME_TASK_THRESHOLD`, the CLI default, unchanged) |
| Precision at 0.40 | **1.00** (2 true merges, 0 false merges) |
| Recall at 0.40 | **0.50** (2 of 4) |
| Lowest threshold reaching 0.90 | 0.328: precision 1.00, recall 0.75. Reported only. It was picked on this set, so it is not used for the verdict |
| Target (agreed 16 Nov, D3) | precision ≥ 0.90 on at least 20 *same* pairs |
| Met? | **No.** Precision is reached, but 4 < 20 same pairs |
| Full result | [`results/same_task_v1-2026-11-16.json`](results/same_task_v1-2026-11-16.json) |

Notes for whoever picks this up:

* **The target is agreed (D3, 16 Nov)** as the 0.90 / 20-pair rule from KAN-45. These numbers use it as
  `--target 0.9 --min-same 20` (the defaults). `same_task.precision.min` in `evals/rules.json` was
  recorded as 0.90 on 25 Nov (KAN-64 sign-off, Jack Le).
* **The margin is small.** The highest negative is a *related* pair at 0.290 and the highest *different*
  pair at 0.273. The lowest *same* pair that is still merged at 0.40 is at 0.407.
* **The missed pairs.** `1728223151` / `1729709760` scores 0.328 (merged at 0.33, not at 0.40).
  `1719524529` / `1722165852` scores 0.073: the same package cleanup, with 5 and 39 steps.
  `same_task_score` divides by the longer run, so short and long runs of the same task score low.
* **Two labelled sessions had no commands.** `1721655754` (reattach-screen) and `1722118534`
  (git-remote-and-commits) import with 0 commands under the current importer. The labelling rules
  exclude sessions with fewer than two commands, so on 25 Nov they were moved to `excluded` and the real
  set was re-run: [`results/same_task_v1-2026-11-25.json`](results/same_task_v1-2026-11-25.json), 17
  sessions, 4 same / 11 related / 121 different pairs, precision **1.00**, recall **0.50** at 0.40,
  target **not met** (4 < 20 same pairs). They were in no *same* pair, so precision and recall did not
  change. The re-import gave slightly different scores for pairs with `1722165852` (largest change 0.004,
  importer changes since 16 Nov); no pair crossed 0.40. The 16 Nov file is kept next to it.
* **What would let this pass:** more *same* pairs, i.e. the mentor recordings described in
  docs/KAN-7-procedures.md (5 tasks × 4 runs = 30 *same* pairs). The method can't be judged on 4.

### Reproduce

The recordings are the previous team's DocStream `.rec` files, on the `annotations` branch of
`CSC392-CSC492-Building-AI-ML-systems/educational-AI-agent` (commit `f31c7fa`), under
`data/model_0/raw/`. Keep them and their imports in the gitignored `data/private/`. One recording
holds a credential (see docs/KAN-14-dockerfile.md), so never commit them.

```bash
# 1. Import each recording (run with HOME and AUTODOCS_SESSIONS pointed at a temp dir)
python -m capture.live import data/private/procedures/recs/<id>.rec \
    -o data/private/procedures/sessions/<id>.events.jsonl \
    --source educational-AI-agent-annotations --consent previous-team-dataset --license unknown

# 2. Score the labelled pairs and write the results file
python -m understanding.procedures.evaluate \
    --labels understanding/procedures/data/same_task_v1.json \
    --sessions data/private/procedures/sessions \
    --out understanding/procedures/results/same_task_v1-2026-11-16.json
```

`--out` writes sorted JSON with no timestamps or local paths. It records the label file's name and
SHA-256, so the same data gives the same bytes. `target_check` in the output gives the verdict. It is
judged at `--threshold`, never at `best_for_target`, and `met` is false while there are fewer than
`--min-same` *same* pairs.
