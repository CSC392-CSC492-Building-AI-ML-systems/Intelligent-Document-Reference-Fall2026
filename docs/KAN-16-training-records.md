# Design: corrections and training records (KAN-103, KAN-81, KAN-82)

Jira: correction + training-record format [KAN-103](https://alexsworkspace-43428909.atlassian.net/browse/KAN-103) · trajectory export design [KAN-81](https://alexsworkspace-43428909.atlassian.net/browse/KAN-81) · export [KAN-82](https://alexsworkspace-43428909.atlassian.net/browse/KAN-82)
Code: [`artifacts/trainrec/`](../artifacts/trainrec) · Tests: [`artifacts/trainrec/tests/test_trainrec.py`](../artifacts/trainrec/tests/test_trainrec.py) · Input: event schema v1 ([`contracts/events.py`](../contracts/events.py))
Status: **draft for team sign-off**

## 1. Corrections

A person fixing a model output never edits the annotation. They append a `correction` event to the session:

```json
{"type": "correction", "id": "x19", "target": "a6", "field": "summary",
 "old": "Changed the port but dropped the semicolon.",
 "new": "Changed the port to 8080 but deleted the semicolon at the end of the listen line.",
 "author": "reviewer-1", "t_created": "2026-11-01T12:00:00+00:00"}
```

* `target` is an annotation id and `field` is one AnnotationStandard field (`goal`, `tool`, `subtools`, `result`, `mistake`, `mistake_note`, `secrets`, `summary`, `depth`) or `reviewed`. `new` must be a valid value for that field (`mistake` is a category such as `typo`, not true/false); `new: null` removes an optional field such as `mistake_note`.
* **The latest correction per (target, field) wins**, ordered by `t_created`, then file order. Older corrections stay in the file as history.
* Readers apply corrections with `contracts.events.apply_corrections`, which every consumer shares. A correction whose value would make the annotation invalid is ignored, so a corrected annotation always validates. The originals stay intact, and that's what makes preference pairs possible.
* **Free text is scrubbed before it is stored.** A correction's `goal`, `summary` or `mistake_note` (and its `old` text) goes through the scrubber first, numbered after every placeholder already in the session, so a token pasted into a correction never reaches the file. `tool` and `subtools` are checked too: a tool name can't hold a placeholder, so a correction whose tool name contains a secret is refused. Exports scrub every free-text label again (for files written by older tools), numbered after every placeholder already in the session's events, not only the header's counts, and with one numbering for chosen and rejected labels; a label whose `tool`/`subtools` contain a secret is left out of the export.
* `author` is a reviewer handle, not a real name. The Session review screen (KAN-112) writes these events, and so does the CLI below.
* **Accepting** a label without changing it writes a `correction` with `field: "reviewed", new: true`, so "a person checked this" is recorded rather than assumed. After corrections are applied, an annotation carries `reviewed: true` and `changed_fields` (the fields the person actually changed). Training records label it `human-corrected` (something changed), `human-reviewed` (accepted as is) or the model name.

```bash
python -m understanding.review list    session.events.jsonl --unreviewed --mistakes
python -m understanding.review correct session.events.jsonl a6 --author rev-1 --set summary="..." --set mistake=typo
python -m understanding.review accept  session.events.jsonl a7 a8 --author rev-1
```

The review CLI is `understanding/review` (KAN-39, a later PR in this stack). It also works on a capture daemon's `live.events.jsonl` while the session is running. Input is validated against AnnotationStandard (result and mistake categories, tool names, depth), the corrected annotation as a whole must stay valid, and a bad correction writes nothing.

## 2. One training-record format (`trainrec-v1`)

The same envelope serves SFT and preference (DPO) data, so one loader handles both:

```json
{"schema": "trainrec-v1", "kind": "sft" | "preference", "task": "annotate", "id": "<stable hash>",
 "input": {"session_term": {"cols": 120, "rows": 32},
           "context": [ {"id": "c2", "type": "command", "command": "...", "cwd": "...", "exit_code": 0,
                         "output": "...", "label": {"goal": "...", ...}}, ... ],
           "target":  {"id": "f5", "type": "file_edit", "path": "...", "diff": "...", ...}},
 "output":   {"goal": ..., "tool": ..., "subtools": [...], "result": ..., "mistake": ..., "mistake_note": ...,
              "secrets": [...], "summary": ..., "depth": ...},                                // sft: the full answer
 "chosen":   {...}, "rejected": {...},                                                       // preference
 "provenance": {"session": "...", "evidence": ["<session>#c2", ..., "<session>#f5"], "annotation": "a6",
                "redaction": "scrub-0.3.1", "consent": "...", "license": "...", "source": "...",
                "label_source": "human-corrected" | "<model name>", "correction_authors": ["reviewer-1"]}}
```

* **Input** is the target event plus up to 8 events that were **complete before the target was** (ordered by completion: a command at its end, a file edit at its own end (`t_end`: an edit in a suspended editor is finished only when it is saved) and never before the command that made it, then start time and id: never file order), each with its earlier (corrected) label as goal context. A long command that started first but was still running (a server, a background build) is not context for what ran meanwhile, so its later output and label can't leak in. This is the order the live annotator receives events (KAN-41), so training and serving see the same past.
* **Output is the full AnnotationStandard answer**, every field present (`trainrec.response_labels`). The serving parser (`streaming.parse_labels`) goes through the same function, so the model is trained on exactly the fields it is asked for, including `depth`, which builds the goal tree.
* A session that does not validate against events-v1 is refused, not exported partly.
* Outputs are trimmed to 1000 characters and diffs to 2000, keeping both the head and the tail.
* **`id`** is a hash of the content, so re-exporting gives the same ids and duplicates can be dropped.
* **Provenance** carries everything needed to filter or delete records later: the session and evidence ids (for "remove everything from session X"), the redaction version (to re-export after a scrubber upgrade), consent and license, and whether the label is human-corrected.

## 3. Export rules

| Rule | Why |
|---|---|
| A session without a `redaction` block is refused (`NotScrubbed`) | nothing unscrubbed goes into training data (KAN-35) |
| Consent must be in `{recorded-by-owner, consented, synthetic}` and the license must not be `none`, `all-rights-reserved`, `proprietary` or `unknown` (configurable) | only data people agreed to share |
| SFT: one record per annotation on a command or edit, with labels after corrections | |
| Preference: only annotations with a correction that changed a trained field (`TRAINED_FIELDS`: goal, tool, result, mistake, summary; docs/KAN-12-flywheel.md §2.1 R4). `chosen` = corrected labels, `rejected` = the model's original in those fields; the other fields of `rejected` equal `chosen`, so a correction to `depth` alone makes no pair. | human corrections are the preference signal; bookkeeping fields are not |

```bash
python -m artifacts.trainrec export data/samples/schema_v1_sessions -o records.jsonl [--kind sft|pref|both] [--context 8]
```

## 4. Acceptance test

| # | Check |
|---|---|
| T1 | Every exported record passes `validate_record`. |
| T2 | No record's input contains an event at or after its target, or any text that appears only after the target (compared on decoded strings, so multi-line outputs count). A deliberately leaky exporter must fail it. Events listed out of time order don't change the context. |
| T3 | Corrections: the SFT output uses the corrected value. The preference record has chosen = corrected and rejected = original. A correction to the same value gives no preference record. |
| T4 | Unscrubbed sessions raise an error. Disallowed consent or license is skipped by the CLI with the reason. |
| T5 | Re-exporting gives identical ids and records. |
| T6 | Every provenance evidence id exists in its session. |

## 5. Open questions

1. Do the mentors' correction API records (Jack's old API, KAN-65) map onto `correction` events one to one, or do we need an importer?
2. Should SFT records exclude labels from `mock-model-*` and other unreviewed model output, training only on human-reviewed labels?
3. Is 8 events of context right for Model 1's context window?

## 6. Packaging for the flywheel (KAN-83 → 2.1.27)

The `dataset` command arrives with `artifacts/trainrec/dataset.py` (KAN-83, a later PR in this stack); before that, it says it isn't installed.

```bash
python -m artifacts.trainrec dataset data/samples/schema_v1_sessions -o datasets/v1 [--tasks tasks.json] [--dev 0.1 --test 0.1 --salt v1]
```

Writes `sft.{train,dev,test}.jsonl` (chat `messages`: system / user / assistant), `dpo.{train,dev,test}.jsonl` (`prompt` / `chosen` / `rejected`, the shape TRL's DPO trainer expects), `manifest.json` and `splits.lock.json`.

* **Splits are by task, not by record.** A session's task is its **curated** task id (`--tasks tasks.json`, `{"session id": "task id"}`, or a `task` field in the session header). Only curated ids guarantee that one task never straddles train and test. Sessions without one are grouped by the same-task heuristic (same-task score ≥ 0.4 on successful, non-diagnostic steps, so added `ls`/`pwd` don't split a task, [procedures.md](KAN-7-procedures.md)); those groups are listed as `proposed_groups` in the manifest for a person to confirm, because a heuristic can miss. Each session gets exactly one task key before any split is chosen: an unlabelled session joins the curated task its proposed group contains, so a labelled run and an identical unlabelled one never land in different splits; if its group holds two different curated tasks it is held out as a conflict.
* **Splits never move.** `splits.lock.json` records every session's split. The next build keeps them, a new run of a known task joins that task's split, and a new session that would join two tasks already in different splits is held out (`conflicts` in the manifest) until someone assigns its task. A new group's split comes from a hash of the salt and its task key.
* **Train/serve parity:** the user prompt is byte-identical to what the streaming annotator sends live (`streaming.build_prompt`), and a test checks this.
* Records are deduplicated by id. Every row's `meta` carries the session, evidence ids, redaction version, license and label source, so a session can be removed later.
* The manifest lists the sessions per split, each session's task key, the proposed groups, conflicts, the redaction versions and the policy skips. It holds no content.

What the training side (KAN-66 onward) still has to do: run training on these files. That needs GPU time and approved teacher models (KAN-65).
