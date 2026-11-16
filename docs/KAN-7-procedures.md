# Merging repeated runs into canonical procedures (1.1.10): implementation notes

Jira: epic [KAN-7](https://alexsworkspace-43428909.atlassian.net/browse/KAN-7) · embed + align [KAN-46](https://alexsworkspace-43428909.atlassian.net/browse/KAN-46)
Design and hand-labelled same-task pairs: [KAN-45](https://alexsworkspace-43428909.atlassian.net/browse/KAN-45) (Richelle), in [Design and evaluation](#design-and-evaluation-kan-45) below. The precision target is checked in KAN-48.
Code: [`understanding/procedures/`](../understanding/procedures) · Tests: [`understanding/procedures/tests/`](../understanding/procedures/tests)

## Pipeline

1. **Steps:** the commands and file edits of a session, with corrected annotations. An editor command is folded into its edit. Noise (`cd`, `clear`, `exit`) is dropped.
2. **Embedding:** each step has two texts. The *action* is the normalized command (no `sudo`, `<HOST_1>` becomes `<HOST>`, numbers become `N`) or `edit <path>`. The *description* is the annotation's goal and summary. Each text is embedded and the two unit vectors are concatenated with weights √0.6 and √0.4, so cosine similarity = **0.6 · action + 0.4 · description**. That way the fix edit still matches the same edit in a clean run, even though their descriptions differ. The default embedder is a dependency-free hashed bag of words with character trigrams. Any `embed(texts)` (for example a sentence-transformer) can replace it.
3. **Alignment:** Needleman–Wunsch global alignment (match = similarity − 0.3, gap = −0.4). Aligned pairs below 0.35 similarity are reported as two gaps.
4. **Same task?** `same_task_score` = summed matched similarity / length of the longer run. On the fixtures, the two nginx runs score 0.69 and every other pair scores ≤ 0.05. The CLI uses a 0.4 threshold, to be tuned on KAN-45's labelled pairs.
5. **Canonical procedure:** runs are merged one at a time into a growing list of slots, starting from the run with the fewest failures (ties: fewer steps, then session id, so input order doesn't matter). Each run is aligned to all slots so far **after dropping its failed steps**, so a fix lines up with the clean step and the mistake doesn't. A matched step adds its run's support and evidence to the slot; a step no earlier run had becomes a new slot at its aligned place. So a step most runs did is kept even when the reference run skipped it. Each slot that is good (not failed, not just looking around) and appears in at least `min_support` of runs is kept, with evidence ids from every run where it appears and its support level.

```bash
python -m understanding.procedures same-task data/samples/schema_v1_sessions/*.events.jsonl
python -m understanding.procedures merge data/samples/schema_v1_sessions/mock-nginx-port*.events.jsonl
```

The output (`n`, `action`, `command` or `path` + `diff`, `why`, `support`, `evidence`) is what the Dockerfile and automation templates (KAN-47, Group 5) consume.

## Known limits

* With two runs, a step that only one run needed has 50% support and is kept by default. Raise `--min-support` to keep only steps every run did.
* Steps done in a different order across runs align only partially, because global alignment keeps order.
* The bag-of-words embedder only knows surface words. `apt install nginx` and `dnf install nginx` will match, but synonyms in summaries won't. Swapping in a real embedder is the first thing to try if KAN-48 precision is short.
* `same_task_score` divides by the longer run, so a short and a long run of the same task score low (see the results below).

## Design and evaluation (KAN-45)

**Goal of the merge step:** only runs of the *same task* are merged, because one wrong merge puts foreign steps into a procedure that becomes a Dockerfile or script (KAN-47). So precision matters more than recall: a missed merge leaves two procedures, but a false one gives a wrong procedure.

**Unit:** a pair of whole sessions. Each labelled session gets a `task` and, optionally, a `project`. A pair is:

* **same:** the same `task`. Merging them should give one procedure.
* **related:** the same `project` but a different `task`, for example two sessions of the same EFI-boot work that change different files. These are the hard negatives.
* **different:** everything else.

Only *same* is positive, so merging a *related* pair counts as a false merge.

**Labelling rules:** two sessions have the same task if the goal is the same and a clean run of one would do for the other, even if the hosts, package names, order or mistakes differ. A session that only looks around before the real work (for example `1729014604` before `1729016688`) is *related*, not *same*. Sessions with fewer than two real commands are excluded, with the reason recorded.

**Metric:** the pairwise precision and recall of `same_task_score >= threshold`, plus false merges split into related and different. `best_for_target` is the lowest threshold that reaches the target precision.

**Target (agreed 16 Nov for KAN-48, [decision D3](decisions-2026-11-16.md)):** precision ≥ 0.90 on the labelled pairs, with recall reported, measured on at least 20 *same* pairs. It is not met until there are 20 *same* pairs. This is the rule written here on 5 Nov (KAN-45), before the KAN-48 result, kept unchanged; it was not lowered after the result.

```bash
python -m understanding.procedures.evaluate --labels understanding/procedures/data/same_task_v1.json --sessions data/private/procedures/sessions
python -m understanding.procedures.evaluate --labels understanding/procedures/data/same_task_fixtures.json --sessions data/samples/schema_v1_sessions
```

**Data:** [`data/same_task_v1.json`](../understanding/procedures/data/same_task_v1.json) labels the 26 old DocStream `.rec` recordings. Each was imported with `python -m capture.live import <rec> -o data/private/procedures/sessions/<id>.events.jsonl` (gitignored, never committed). 19 are labelled and 7 are excluded. That gives **4 same, 11 related and 156 different** pairs. Most of the recordings are one admin doing different jobs on an FAI server, so real repeats are rare. [`data/same_task_fixtures.json`](../understanding/procedures/data/same_task_fixtures.json) labels the mock sessions, for the tests.

**Import noise:** the importer's bare `# ` prompt pattern also matches comment lines shown by `less`, `cat` or an editor. The importer now keeps a prompt-looking line only if Enter was pressed on it, which cut the imported commands from 697 to 455. 55 are still screen text, because Enter also pages through files in `less` and editors. None of them has a `cwd`, while every real prompt in these recordings has one, so `evaluate.clean_events` drops imported commands without a `cwd`.

**Results (Nov 5, default embedder):**

| Threshold | Precision | Recall | False merges |
|---|---|---|---|
| 0.40 (current CLI default) | 1.00 | 2/4 | 0 |
| 0.33 (lowest reaching 0.90) | 1.00 | 3/4 | 0 |

The highest negatives are a *related* pair at 0.290 and a *different* pair at 0.273, so the margin under 0.33 is small. The missed *same* pair is `1719524529` / `1722165852` at 0.07: the same package-cleanup job, but with 7 and 46 steps and different class names. With 4 positives, these numbers only show the method can work. They can't confirm the target.

**KAN-48 check (Nov 16):** rerun on the same recordings, with the same numbers. At the 0.40 operating threshold precision is 1.00 and recall 2/4. The target is **not met**, because there are 4 *same* pairs and the proposed target needs 20. **Decision D3 (16 Nov):** the rule stays as written. Precision is 1.00, but only 4 *same* pairs exist in the 19 labelled sessions (all 171 pairs labelled), so the evidence part of the rule is not met. KAN-48 stays open, blocked by KAN-129 (real recordings). Results, the reproduce commands and notes are in [`understanding/procedures/README.md`](../understanding/procedures/README.md), and the full output is in [`results/same_task_v1-2026-11-16.json`](../understanding/procedures/results/same_task_v1-2026-11-16.json).

**What to ask the mentors for:** recordings made with the live capture hooks (exact commands and exit codes, no screen scraping), covering 5 tasks with 4 runs each. That gives 6 *same* pairs per task, 30 in total. Good tasks are short and common: install nginx and serve on another port, set up a Python venv and run the tests, add an SSH key and clone a repo, create a user with sudo and a home directory, build and run a Docker image. The runs should vary: different people or days, at least one run with a mistake and its fix, one with the steps in a different order, and one with `sudo` versus a root shell. Each run needs a one-line note saying which task it is.
