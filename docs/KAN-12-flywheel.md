# KAN-12 · Data flywheel and distillation (SFT, DPO) — design

Epic: [KAN-12](https://alexsworkspace-43428909.atlassian.net/browse/KAN-12) · due 2026-11-24 (candidate freeze)
Tickets: [KAN-65](https://alexsworkspace-43428909.atlassian.net/browse/KAN-65) (this document),
[KAN-66](https://alexsworkspace-43428909.atlassian.net/browse/KAN-66) (export + first SFT run),
[KAN-67](https://alexsworkspace-43428909.atlassian.net/browse/KAN-67) (DPO, rationales, distillation),
[KAN-68](https://alexsworkspace-43428909.atlassian.net/browse/KAN-68) (candidate choice),
[KAN-118](https://alexsworkspace-43428909.atlassian.net/browse/KAN-118) (freeze).

Code: [`evals/flywheel/`](../evals/flywheel) · decisions: [`evals/flywheel/DECISIONS.md`](../evals/flywheel/DECISIONS.md)
· freeze: [`evals/FREEZE.md`](../evals/FREEZE.md)

**Status of this document (2026-11-05): the engineering design is written; three inputs are missing and are
people-blocked, not code-blocked.** They are the old correction API's location (Jack), teacher-model approval
(mentors + ethics doc KAN-116) and GPU time (mentors / budget owner). Each is recorded as an unset row in
`DECISIONS.md` with a decidable checklist, and as an entry in `docs/jira-handoffs/BLOCKERS.md`. Nothing in this
document invents a model, a provider, a budget or a number.

---

## 1. What the flywheel is

```
  recordings ──► Model 1 / rule tagger ──► predictions (annotation_v1 records)
                                               │
                     reviewer (KAN-39 CLI, KAN-112 screen)
                                               │
                                     corrections (append-only)
                                               │
                              apply_corrections ──► corrected labels
                                               │
                        evals/flywheel/export.py (KAN-66)
                                               │
                              training records (trainrec-v1)
                                 │                        │
                        sft.{train,dev,test}.jsonl   dpo.{train,dev,test}.jsonl
                                 │                        │
                        train_sft.py (KAN-66)      train_dpo.py (KAN-67)
                                 │                        │
                                 └──────► predict.py ──► understanding/tagging/score.py
                                                               │
                                              evals/results/flywheel/<run>.json
                                                               │
                                       select_candidate.py (KAN-68) ──► candidate.json
                                                               │
                                                     freeze.py (KAN-118) ──► evals/FREEZE.md
```

Two things make it a flywheel rather than a one-off fine-tune: corrections are **append-only** (the model's original
output survives next to the human's fix, which is the only reason preference pairs exist at all), and every record
carries **provenance** (so a session can be withdrawn later and the dataset re-exported).

## 2. The correction record: review against what the flywheel needs

This is the reviewable half of KAN-65. [KAN-39](https://alexsworkspace-43428909.atlassian.net/browse/KAN-39) (B2) is
defining `contracts/corrections.py` in parallel; the handoff's §4 proposes:

```
Correction(event_id | (recording_id, idx), field, old, new, author, t_created)
apply_corrections(records, corrections) -> records + {reviewed, changed_fields}
```

That is the shape reviewed below. It derives from the reference repo's `correction` **event**
(`/Users/notjackl3/Programming/CSC398@kan-102-event-schema:contracts/events.py`, `correction`: `target`, `field`,
`old`, `new`, `author`, `t_created`; semantics in `docs/design/training-records.md` §1) which decision **D1** adopts
as schema v1. KAN-39 re-keys it from an annotation `id` to `(recording_id, idx)` because that is the key Richelle's
labels and `tagging/score.py` already use.

### 2.1 Requirements the flywheel places on the correction record

Each row is a requirement on `contracts/corrections.py`, with the flywheel consumer that needs it and whether the
KAN-39 proposal satisfies it. "Met" means met by the proposal as written in the KAN-39 handoff, not by merged code.

| # | Requirement | Why the flywheel needs it | Met by KAN-39 proposal? |
|---|---|---|---|
| R1 | **The model's original value is preserved, not overwritten.** `old` must be present on every correction that changes a value, and must be the value the *model* produced, not the previous correction's value. | A DPO pair is `chosen` = corrected, `rejected` = original. If `old` is lost, or is a chain of human edits, there is no `rejected` side and `evals/flywheel/export.py --kind pref` produces nothing. | **Partly.** `old` is in the shape but optional (`("old", False)` in the reference event). The flywheel needs `old` to be **required when `field != "reviewed"`**, and needs the *first* correction per `(key, field)` to be identifiable so `rejected` is the model's value after a second human edit. Requested change: either make `old` required for value changes, or have `apply_corrections` expose `original` alongside `changed_fields`. |
| R2 | **Append-only with a deterministic resolution order.** Latest per `(key, field)` wins, ordered by `t_created` then file order. | F5 (re-export is byte-identical) fails if resolution depends on dict or filesystem order. | **Met.** The handoff ports the reference's latest-wins rule. The flywheel additionally requires that `t_created` be written for every correction (the reference marks it optional) so ordering never falls back to file order across two files. |
| R3 | **One key scheme, in one function.** | The exporter joins corrections to predictions to gold labels. Three key schemes exist in the repo today (see §3). | **Met, conditionally.** `(recording_id, idx)` is the right choice today and KAN-39 §9.2 keeps the key in one function. The flywheel must be re-pointed when KAN-102 evidence ids land in autodocs; `records.py` will keep its own single `key()` helper so only one line changes. |
| R4 | **`field` vocabulary is exactly the scored + trained fields.** | SFT output is `{goal, tool, result, mistake, summary}`; `tagging/score.py` scores `("tool", "result", "mistake")`. A correction to an unscored field (`subtools`, `secrets`, `depth`, `mistake_note`, `meta`) must be exportable but must not create a preference pair. | **Not yet specified.** KAN-39 validates `field` against *all* `annotation_v1` properties. The flywheel needs the record (or the exporter) to distinguish **trained fields** from **bookkeeping fields**. Decided here, so KAN-66 does not have to guess: `TRAINED_FIELDS = (goal, tool, result, mistake, summary)`; a correction to any other field is kept as provenance and produces **no** preference pair. |
| R5 | **"A person checked this" is distinguishable from "a person changed this".** | Provenance `label_source` must take three values: `human-corrected`, `human-reviewed`, `<model name>`. SFT may be filtered to human-touched records only; DPO may only use `human-corrected`. | **Met.** `accept` writing `field: "reviewed", new: true` gives exactly this, and `changed_fields` separates the two. The flywheel requires `changed_fields` to **exclude** `reviewed` (KAN-39 §7 says it does). |
| R6 | **A no-op correction is identifiable.** A correction whose `new == old` must not become a DPO pair. | F3's third clause. `chosen == rejected` is also rejected by `validate_record` (reference `trainrec/core.py:171`). | **Met.** KAN-39 §7 lists "duplicate corrections to the same value (no `changed_fields`)". |
| R7 | **Author handle, never a real name, and it reaches provenance.** | `provenance.correction_authors` is in `trainrec-v1`; the ethics doc (KAN-116) depends on training data carrying no personal names. | **Met.** `^[A-Za-z0-9_.-]{1,40}$`. |
| R8 | **No event text in the correction record.** `old`/`new` carry label values only — never command output, diffs or event XML. | Corrections are the one artefact that may be read outside `data/private/`. Anything carrying raw terminal text must stay behind the scrubber (KAN-34/35). | **Met and important.** KAN-39 §4 states it. Note the exception: `summary` is free text *derived* from a recording, so a corrected `summary` is scrubbed-derived text and the file holding corrections still belongs under `data/private/`. |
| R9 | **The correction set is enumerable per session and per recording.** | "Remove everything from session X" (provenance requirement) and F6 (every evidence id exists in its session). | **Met.** One JSONL per recording. |
| R10 | **Corrections readable while the file is being appended to.** | Not a flywheel requirement — export runs after review. Recorded so KAN-66 does **not** build a tailer. | **Met by KAN-39**, out of scope here. |

Net: **the proposed shape is sufficient for SFT and nearly sufficient for DPO.** The one change the flywheel actually
needs is R1 (a reliable `rejected` side), and the one thing it needs KAN-39 *not* to decide silently is R4. Both are
raised on the KAN-39 branch rather than worked around here.

### 2.2 Field-by-field mapping, correction record → `trainrec-v1`

| `contracts.corrections.Correction` | `trainrec-v1` destination | Notes |
|---|---|---|
| `recording_id`, `idx` (or `event_id`) | `provenance.session`, `provenance.evidence[]` | `evidence_id = "<session>#<event>"` once KAN-102 ids exist; `"<recording_id>#<idx>"` until then. |
| `field` | selects the key in `output` / `chosen` / `rejected` | Only if `field ∈ TRAINED_FIELDS` (R4). |
| `new` | `output[field]` (sft) and `chosen[field]` (preference) | |
| `old` | `rejected[field]` (preference) | **The DPO signal.** Missing `old` ⇒ no preference record for that field (R1). |
| `author` | `provenance.correction_authors[]` | De-duplicated, sorted, so ids stay stable (F5). |
| `t_created` | not exported | Ordering input only. Keeping it out of the record keeps `id` stable across re-export. |
| derived `reviewed` / `changed_fields` | `provenance.label_source` | `human-corrected` if `changed_fields` non-empty, else `human-reviewed`, else the model name. |

## 3. Schema reconciliation (must be settled before KAN-66 writes `export.py`)

Three label identities and two `mistake` types exist in the repo right now:

| Source | Key | `mistake` | Scored by |
|---|---|---|---|
| `understanding/tagging/schema/annotation_v1.schema.json` (Richelle, frozen v1.0, PR #7) | `(recording_id, idx)` | **enum of 8 causes**: `none, typo, wrong_usage, permission, missing_dependency, version_mismatch, environment, other` | `tagging/score.py` macro-F1 |
| reference `contracts/events.py` `annotation` (schema v1, adopted by D1) | annotation `id`, targeting an event `id` | **`bool | null`** | reference `bench/` |
| reference `correction` event | annotation `id` + `field` | inherits whichever `annotation` is used | — |

**Decision taken here (and the one KAN-66 must implement):** the flywheel trains and scores on
**`annotation_v1` field semantics** keyed by **`(recording_id, idx)`**, carried inside the **D1 event envelope**.
Reasons: it is the only label vocabulary with gold data and a scorer in autodocs; `tagging/score.py` is what
"recorded in the benchmark" can mean today; and a boolean `mistake` would make the 19 gold labels unusable
(macro-F1 over an 8-value enum is not comparable to macro-F1 over a boolean). D1 says to keep Richelle's cause enum
by mapping it onto the `annotation` event's open fields, which is exactly this.

Consequence for KAN-66: `records.py` must write `mistake` as the enum string, and any reference code ported from
`trainrec/core.py` must have its `mistake` handling adapted, not copied. `ANN_FIELDS` becomes
`("goal", "tool", "result", "mistake", "summary")` with enum `mistake` — same tuple, different type.

## 4. Training-record format

`trainrec-v1` from the reference (`trainrec/core.py`, `RECORD_SCHEMA = "trainrec-v1"`;
`docs/design/training-records.md` §2) is the **candidate**, adopted for the flywheel's internal work because D1
adopts reference schema v1 and KAN-103 is tracked under Shared contracts and data
([KAN-103](https://alexsworkspace-43428909.atlassian.net/browse/KAN-103), In Review on the strength of the reference
repo only). **The team has not ratified `trainrec-v1` in `pyturtle/autodocs`; `contracts/README.md` still lists
KAN-103 as pending.** Nothing in this epic may claim it is agreed. If KAN-103 lands differently, the parts that move
are `records.py`'s envelope and F1; the acceptance test's other clauses are format-independent.

What the flywheel relies on from that format, and will not give up:

- context is **strictly before** the target event (the streaming setting; no future leakage),
- record `id` is a content hash (stable re-export, de-duplication),
- `provenance` carries `session`, `evidence[]`, `redaction`, `consent`, `license`, `label_source`,
- export refuses a session with no `redaction` block (`NotScrubbed`), and skips sessions whose
  `consent ∉ {recorded-by-owner, consented, synthetic}` or whose licence is in
  `{"", none, all-rights-reserved, proprietary, unknown}` — printing the reason without the content,
- splits are grouped by **task**, not by record, so a near-duplicate session cannot straddle train and test.

## 5. Acceptance test F1–F8

Written before any training run is scored, per the Jira Done-when. Mirrored as
[`evals/flywheel/tests/test_flywheel_acceptance.py`](../evals/flywheel/tests/test_flywheel_acceptance.py), where every
test is currently skipped with the ticket that must provide its input. **The pass rule is the text below; the test
file is the executable copy of it, and the two must not drift.**

| # | Pass rule | Provided by | Skipped until |
|---|---|---|---|
| **F1** | Every exported training record passes `records.validate_record` with zero errors: `schema == "trainrec-v1"`, `kind ∈ {sft, preference}`, an `input` with a `target` and a list `context`, an `output` (sft) or distinct `chosen`/`rejected` (preference), and `provenance` with all of `session, evidence, redaction, consent, license`. | KAN-66 `records.py`, `export.py` | KAN-66 |
| **F2** | No record's `input.context` contains an event at or after its `input.target` in recording order, and no context string appears only in events after the target. Checked by position **and** by text, because a clipped output could reintroduce future text. | KAN-66 `export.py` | KAN-66 |
| **F3** | A correction that changes a value appears in the SFT output as the corrected value; the matching preference record has `chosen[field] == new` and `rejected[field] == old`; a correction whose `new == old` produces **no** preference record; a correction to a field outside `TRAINED_FIELDS` produces no preference record (§2.1 R4). | KAN-66 `export.py` + KAN-39 corrections | KAN-39, KAN-66 |
| **F4** | A session with no `redaction` block raises `NotScrubbed` and writes nothing. A session with disallowed `consent` or `license` is skipped, and the CLI lists it with the reason and **no content**. A test asserts the skip message contains neither command text nor output text. | KAN-66 `export.py` | KAN-66 |
| **F5** | Running the export twice over the same input yields byte-identical files: identical record `id`s, identical order, identical `manifest.json` apart from an explicitly excluded timestamp field. | KAN-66 `export.py`, `dataset.py` | KAN-66 |
| **F6** | Every `provenance.evidence` id resolves to an event that exists in its session, and every `provenance.session` resolves to a session header. No dangling ids. | KAN-66 | KAN-66 |
| **F7** | A small SFT run completes end to end from exported records and writes `evals/results/flywheel/<run>.json` containing the base model, the config hash, the dataset hash, the split used (`dev`), the resulting score and a terminal status. **Beating any baseline is explicitly not required.** A run that fails must still write a record with `status: "failed"` and the reason. | KAN-66 `train_sft.py` | KAN-66, GPU (§6) |
| **F8** | The candidate is chosen on the **dev** split only. `evals/results/flywheel/candidate.json` records which runs were compared and on which split; any run whose results JSON reports a `test` split is disqualified from selection. The test split is scored exactly **once**, at the final audit, and `audit.test_split_scored` stays `false` until `evals/results/freeze/final_audit.json` exists. | KAN-68 `select_candidate.py`, KAN-118 `freeze.py` | KAN-118 (final audit); the KAN-68 half runs |

F1–F6 are adapted from the reference's T1–T6 (`docs/design/training-records.md` §4,
`tests/test_trainrec.py::test_t1_records_validate … test_t6_evidence_exists`); F3's fourth clause, F4's "no content in
the skip message", F7 and F8 are new here. Cite that file in the KAN-66 PR so a reviewer can diff rather than re-read.

## 6. What 9 dev labels can and cannot demonstrate

**This is the hard limit on this epic and it should be stated in every result we publish.** The only gold labels in
`pyturtle/autodocs` are `understanding/tagging/data/labels_v1.jsonl` on `origin/KAN-38-dev-tuning`: **19 labels
total**, split by `data/split_v1.json` into **9 dev** (`1727009412` ×5, `rene.annotated1` ×4) and **10 test**
(`1727009556` ×4, `renee_rec2` ×6).

Measured on those 9 dev labels (counts computed from the file, 2026-11-05):

| Field | Classes present in dev | Classes in the schema | Absent from dev |
|---|---|---|---|
| `mistake` | 3 — `none` ×6, `environment` ×2, `version_mismatch` ×1 | 8 | `typo`, `wrong_usage`, `permission`, `missing_dependency`, `other` |
| `result` | 2 — `success` ×6, `partial` ×3 | 4 | `failure`, `unknown` |
| `tool` | 6 distinct over 9 events | open vocabulary | — |

Consequences, stated plainly:

1. **Five of the eight `mistake` classes have zero dev examples.** A model that can never emit them scores the same
   as one that emits them correctly. Dev macro-F1 on `mistake` is a 3-class number wearing an 8-class name.
2. **Dev macro-F1 has a resolution of about 0.10 and a worst case of 0.50.** Flipping a single one of the 9 dev
   `mistake` predictions away from gold moves macro-F1 from 1.0 to one of
   `{0.903, 0.863, 0.859, 0.778, 0.727, 0.667, 0.641, 0.600, 0.500}` depending on which label and which wrong value.
   **No improvement smaller than ~0.10 macro-F1 is measurable on this split, and a single disagreement can look like
   a 50-point swing.** Richelle's reported dev macro-F1 of 0.637 is within one label flip of several other values.
3. **Therefore F7 is a plumbing test, not a quality claim.** "A small training run works" means the pipeline runs end
   to end and writes a scored result. It does **not** mean the fine-tune helped, and KAN-66/67 results must not be
   reported as if it did.
4. **DPO is worse off than SFT.** A preference pair exists only where a human changed a model value. With 9 dev
   labels, the realistic pair count is single digits — possibly zero until review happens on predictions. KAN-67 must
   report the pair count next to every DPO number, and a DPO run on fewer than ~20 pairs should be labelled
   `status: "underpowered"` rather than compared.
5. **The way out is labels, not compute.** [KAN-105](https://alexsworkspace-43428909.atlassian.net/browse/KAN-105)
   (pilot labels) and [KAN-101](https://alexsworkspace-43428909.atlassian.net/browse/KAN-101) (which recordings may be
   used) are the tickets that change these numbers. No GPU booking fixes a 9-item dev set. If a choice has to be made
   between buying GPU hours and labelling 100 more events, label.
6. **Candidate selection (KAN-68) must say so.** The selection rule must include a clause that if no run beats the
   rule floor by more than the dev split can resolve, the honest outcome is "prompt-only baseline retained", not a
   coin flip between fine-tunes.

## 7. Old correction API — review (KAN-65 (a))

**Finding, 2026-11-05: not recoverable from any source this work could read. It must come from Jack directly.**

What "it" is, from the only written description we have
(`phintruong/CSC398:meetings/02-ideation-followup.md` §1): *"Jack's API definitions: an older API for storing and
retrieving model output and arguing with it, i.e. giving feedback like 'good, but this example would have been
better' that goes back into the training data. It was built before the annotator and never integrated."* It answers
meeting-1 wish-list item 7, *"A way to argue with or correct model output and feed the corrections back into the
training data."*

### 7.1 Search performed

| Where | How | Result |
|---|---|---|
| `pyturtle/autodocs`, all branches | `git ls-tree -r` on `main` and every remote branch | no API, no correction/feedback module |
| reference `phintruong/CSC398@kan-102-event-schema` | full tree read | has a `review/` module of Phuc's own design; no trace of Jack's API |
| the four `CSC392-CSC492-Building-AI-ML-systems` previous-semester repos | recursive tree listings filtered on `api|feedback|correct|argu|openapi|routes|fastapi|flask|schema` | only the Winter-2026 Next.js `auth`/`terminal-sessions` routes and the IDR backend routes; neither stores model-output feedback |
| that GitHub organisation | `gh search code "correction"`, `"feedback"` | hits only in unrelated repos (AgenticMentor, InstructLab, LongCodeArena) |
| Jack's public GitHub (`notjackl3`) | repository names and descriptions | nothing mentioning DocStream, AutoDocs, feedback or correction |
| the local machine, `/Users/notjackl3/Programming` (59 project directories) | directory-name scan for `*correct*`, `*feedback*`, `*docstream*`; content grep for `/corrections?`, `model output … correct|feedback`, `"argue with"` across `*.py`, `*.ts`, `*.js`, `*.json`, `*.yaml`, `*.md` outside `autodocs`/`CSC398` | one unrelated hit (`teb/teb-demo-feedback`, a Next.js marketing site). **Nothing resembling the API.** |

It is most likely in a private repository, a notebook, or a Postman/OpenAPI file shared in chat. Deliberately not
searched: Jack's private repositories and chat history, which an agent cannot read.

### 7.2 What is needed from Jack, and what we will do with it

One of: a repository URL + commit, an OpenAPI/Postman file, or a screenshot of the endpoint list and one stored
record. From that, this section gets a field-by-field mapping table with the same columns as §2.2, and
`DECISIONS.md` row D-API is closed with one of three outcomes:

- **(i) one-to-one** — the old records carry a target, a field, an old value, a new value and an author. Nothing to
  build; the records are importable as corrections directly.
- **(ii) importer needed** — the common case if the old API stored whole re-written outputs rather than per-field
  edits (the "this example would have been better" phrasing suggests exactly that). Then a per-field diff has to be
  reconstructed, and **R1 is at risk**: a whole-output rewrite gives one `rejected` and one `chosen` for the *record*,
  not per field. Follow-up ticket: `evals/flywheel/import_legacy.py`. **Not written here** — writing an importer for
  an API nobody has seen would be invention.
- **(iii) not recoverable** — the flywheel starts from the Session review screen
  ([KAN-112](https://alexsworkspace-43428909.atlassian.net/browse/KAN-112)) and the KAN-39 `review` CLI, which is
  already the design in §1. **This is the assumed outcome as of 2026-11-05, and nothing downstream depends on
  changing it.** The epic is not blocked by the old API; only the "has been reviewed" wording of KAN-65 is.

Reconciliation problem to expect under (ii), recorded now so it is not rediscovered: the old API predates both the
annotator and `annotation_v1`, so its field names will not be `goal/tool/result/mistake/summary`, and its record
identity will not be `(recording_id, idx)`. Any importer must map onto `(recording_id, idx)` per §3 and must drop,
not guess, fields it cannot map — a guessed `mistake` cause would poison the only gold-adjacent labels we have.

## 8. GPU and teacher models (KAN-65 (b))

Both are human decisions that **have not been made**. They are written as decidable checklists in
[`evals/flywheel/DECISIONS.md`](../evals/flywheel/DECISIONS.md) rows D-TEACHER and D-GPU: each has the options, the
evidence behind each option, the question that must be answered, who answers it, and what unblocks when it is
answered. No teacher model is named as approved here, and no provider or budget is assumed.

Two constraints that are already settled and constrain whoever decides:

- **Teacher calls leave the machine only through the router.** `RouterClient().chat(messages, task="other")`
  (`origin/KAN-9-llm-router:runtime/model_router/client.py`). A cloud teacher works only if `other` is in
  `CLOUD_TASKS` *and* [KAN-116](https://alexsworkspace-43428909.atlassian.net/browse/KAN-116) permits sending
  scrubbed event text off-machine. `evals/` must not add a second cloud client; `model_router`'s `check_calls.py`
  would flag it.
- **The mentors' Xeon Phi hardware is inference-only** (llama.cpp port, meeting 1). It is not a training target. Any
  training run needs a rented or borrowed GPU, or a CPU-sized fallback (see `DECISIONS.md` D-GPU option 4).

Given §6, the honest sizing is: **the GPU requirement for this epic is small and short** — a single LoRA run over a
few dozen records does not need an A100-week. Ask for hours, not weeks, and spend the saved effort on labels.

## 9. Plan by sprint

| Ticket | What it delivers | Depends on | Realistic date |
|---|---|---|---|
| KAN-65 (this) | design doc, correction-record review, acceptance test F1–F8, decision rows, `FREEZE.md` skeleton | nothing (done) · old-API review needs Jack | 2026-11-05 for the engineering part |
| KAN-66 | `records.py`, `export.py`, `dataset.py`, `train_sft.py`, `predict.py`; F1–F6 un-skipped; one SFT run | KAN-39 corrections, KAN-103 format, D-GPU, D-TEACHER (only for rationales) | first SFT result by Nov 12 (epic text); the Oct 29 "small training run" date has passed |
| KAN-67 | DPO, teacher rationales, distillation, results table | KAN-66; D-TEACHER for rationales | Nov 12–24 |
| KAN-68 | selection rule applied on dev; `candidate.json`, `CANDIDATE.md` | KAN-66/67 results; the §6.6 clause | Nov 24 |
| KAN-118 | `freeze.py`, `evals/FREEZE.md` filled, `freeze-2026-11-24.json`, audit runbook | KAN-68 `candidate.json`, KAN-64 rules | Nov 24 freeze; audit once, after |

## 10. Security and privacy

- Training data carries **scrubbed text only** (KAN-34 scrubber today, KAN-35 capture-time scrubbing later). Export
  refuses any session without a `redaction` block (F4).
- Prompt dumps and prediction files that contain event XML stay under `data/private/` (gitignored, root `.gitignore`).
  Corrections files live there too, because a corrected `summary` is recording-derived text (§2.1 R8).
- `evals/results/flywheel/` holds **numbers, hashes, model names and statuses only** — never records, prompts or
  completions. This is what makes those files committable.
- Teacher calls go through the router so the decision log records that a call happened without recording its text.
- No weights in git. Adapters go to Hugging Face under the account in `HF_TOKEN`, or stay local.

## 11. Open questions

1. **Where is the old correction API?** (Jack.) §7. Blocks only the wording of KAN-65 (a); assumed outcome (iii).
2. **Which teacher model, and is cloud allowed?** (Mentors + KAN-116.) `DECISIONS.md` D-TEACHER.
3. **Which GPU, whose budget, which dates?** (Mentors / budget owner.) `DECISIONS.md` D-GPU.
4. **Is `trainrec-v1` ratified as KAN-103 in autodocs?** (Contracts owners.) §4. Changes F1 and `records.py` only.
5. **Does `old` become required on value-changing corrections?** (KAN-39 / B2.) §2.1 R1. Without it there is no DPO.
6. **Is `TRAINED_FIELDS` as defined in §2.1 R4 accepted?** (KAN-39 / B2 + Richelle.)
7. **Which recordings may feed training?** ([KAN-101](https://alexsworkspace-43428909.atlassian.net/browse/KAN-101),
   Nathan.) **Answered 3 Dec 2026:** all the recordings the mentors gave us, after scrubbing and never committed
   ([`DECISIONS.md`](../evals/flywheel/DECISIONS.md), D-DATA). Before that: `labels_v1.jsonl` (permission
   "provisional until KAN-101 confirms", PR #7 body) and synthetic sessions only.
8. **Which scorer is "the benchmark"?** `understanding/tagging/score.py` (Richelle) or the reference `bench/` port.
   Decided by [KAN-61](https://alexsworkspace-43428909.atlassian.net/browse/KAN-61) /
   [KAN-64](https://alexsworkspace-43428909.atlassian.net/browse/KAN-64); this epic uses `tagging/score.py` and will
   follow.

## 12. KAN-66: the small training run (17 Nov 2026)

**Built:** `evals/flywheel/train_sft.py` (LoRA SFT on `sft.train.jsonl`, dev scoring, results file), `predict.py`
(serving parser + `understanding.tagging.score`), `config.py`, `results.py` (closed results-file format,
`autodocs-flywheel-run/1`), `configs/sft_small.yaml` (GPU) and `configs/sft_smoke_cpu.yaml`, and
`requirements-train.txt`. Export and dataset packaging were not rewritten: `artifacts.trainrec` (KAN-82/83) already
does them with the consent, licence and scrubbing gates, task-level splits, train/serve prompt parity and enum
`mistake` that §3 asked for, so the run reads its `sft.train.jsonl` / `sft.dev.jsonl` directly. F1–F7 run in CI on
the synthetic sample sessions; F8 stays skipped.

**Run so far: one CPU smoke run, not a result.** `HuggingFaceTB/SmolLM2-135M-Instruct`, 8 steps, CPU, 17 train /
12 dev rows from the six synthetic sample sessions; it completed and wrote
[`evals/results/flywheel/sft_smoke_cpu.json`](../evals/results/flywheel/sft_smoke_cpu.json)
(`run_type: cpu-smoke`, `counts_as_result: false`). Its dev score says the loop works and the adapter learned the
answer format; with 12 synthetic dev rows from one task it says nothing about Model 1 quality (§6).

**What is still open for KAN-66's real run**

| Needed | Why | Owner |
|---|---|---|
| GPU booking | `configs/sft_small.yaml` targets CUDA, bf16, 1.5B base | D-GPU |
| Base model + pinned revision + licence | the config lists candidates; nothing is chosen | D-GPU / mentors |
| Real labelled sessions | the 19 `labels_v1.jsonl` labels are keyed to Parser 1 XML that is not in the repo; they have to become events-v1 sessions with `annotation` events before `artifacts.trainrec dataset` can read them | KAN-101, Group 2 |
| R4 (`TRAINED_FIELDS`) | done in KAN-67: `artifacts.trainrec` makes a preference pair only for a correction to a trained field (section 13.2); F3's last clause passes | open question 6 (the field list itself is still to be confirmed) |

## 13. KAN-67: experiment matrix and results (17 Nov 2026)

**Built:** `evals/flywheel/train_dpo.py` (LoRA DPO, scored on dev like SFT), `rationales.py` (teacher rationales and
teacher labels, router only), `distill.py` (teacher output → a training folder `train_sft` reads),
`results_table.py` (the table below), configs for every matrix row, and the R4 fix in `artifacts.trainrec`.

**What "recorded in the benchmark" means here.** Every matrix row has a file in `evals/results/flywheel/` in the
`autodocs-flywheel-run/1` format (`evals/flywheel/results.py`): config hash, dataset hashes, `split: "dev"`, the
`understanding.tagging.score` macro-F1 on `tool`, `result`, `mistake`, and a status. A row that cannot run yet has a
`blocked-no-gpu` or `blocked-no-teacher` status and the decision it waits on, so no row is silently missing. The
table is generated from those files (`python -m evals.flywheel.results_table --write`), and a test fails when the
two disagree. If KAN-61/KAN-64 adopt another harness, a converter maps these files into it; the metric is not forked.

### 13.1 Matrix

| id | Kind | Base / student | Data | Config | Status today |
|---|---|---|---|---|---|
| `sft_v0` | SFT | Qwen2.5-1.5B-Instruct (candidate) | gold labels, train split | `sft_small.yaml` | blocked-no-gpu |
| `dpo_v0` | DPO from the `sft_v0` adapter | same | corrections + gold-vs-rules bootstrap | `dpo_v0.yaml` | blocked-no-gpu |
| `rat_v0` | SFT, rationale then JSON | same | gold labels + teacher rationales (train rows) | `rat_v0.yaml` | blocked-no-teacher |
| `distil_v0` | distillation | Qwen2.5-0.5B-Instruct (candidate) | teacher labels + rationales (train rows) | `distil_v0.yaml` | blocked-no-teacher |
| `sft_smoke_cpu`, `dpo_smoke_cpu`, `distil_smoke_cpu` | CPU smoke runs | SmolLM2-135M-Instruct | synthetic sample sessions | `*_smoke_cpu.yaml` | completed, `counts_as_result: false` |

`sft_v1` (dev labels + KAN-105 pilot labels + corrections) is the same pipeline with a bigger dataset folder; it gets
a config when those labels exist.

### 13.2 Choices made here

- **DPO without TRL.** The loss is the standard DPO loss on the summed log-probability of the answer tokens, in the
  same plain loop as `train_sft.py`. The reference model is the starting model with the new LoRA switched off (the
  `sft_v0` adapter is merged first), so there is no second copy of the model in memory, and no new dependency.
- **Bootstrap pairs (gold-vs-rules).** No real corrections exist yet (KAN-39/KAN-112), and the sample sessions'
  one correction is in the dev split. So `dpo.pairs: corrections+gold-vs-rules` adds pairs where chosen = the gold
  answer and rejected = the rule baseline's trained fields. Every results file says how many pairs came from where;
  a run on bootstrap pairs is not evidence about human preferences, and KAN-68 must not pick a model on it alone.
- **Teacher text only for train rows.** The handoff said rationales for dev events. Dev is what every run is scored
  on, so training on dev rationales would leak into the score; `rationales.py` sends train rows only and refuses
  dev and test.
- **No teacher, so no rationale or distillation run.** D-TEACHER is pending, so `rationales.py` refuses to start
  (exit 2) and `rat_v0`/`distil_v0` are recorded as `blocked-no-teacher`, as `DECISIONS.md` says. No router or
  local model server was reachable here either. `distil_smoke_cpu` proves the distillation folder trains and scores,
  with the rule baseline standing in for a teacher (`teacher.stand_in: true`); it is not a distillation.
- **R4 (open question 6) is now enforced** in `artifacts.trainrec.core.export_preferences`: a pair exists only if a
  correction changed a field in `TRAINED_FIELDS = (goal, tool, result, mistake, summary)`, and the other fields of
  `rejected` are set to the corrected values, so a pair never teaches `depth`. SFT answers are unchanged (all nine
  fields). F3's last clause passes.

### 13.3 Results

Dev split only. Smoke rows are plumbing checks on synthetic data, not results (section 6).

<!-- flywheel-results-table:begin (python -m evals.flywheel.results_table --write) -->
| run | kind | type | status | counts | base model | data | dev mean F1 | tool | result | mistake | parsed | n dev | steps | note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `distil_smoke_cpu` | distill | smoke | completed | no | `HuggingFaceTB/SmolLM2-135M-Instruct` | 17 train rows, stand-in rules-v2 | 0.507 | 0.500 | 0.210 | 0.809 | 0.833 | 12 | 8 |  |
| `distil_v0` | distill | gpu | blocked-no-teacher | no | `Qwen/Qwen2.5-0.5B-Instruct` | — | — | — | — | — | — | — | — | D-TEACHER pending: no approved teacher to label train events; D-GPU also pending. distil_smoke_cpu checks the student folder with the rule baseline as a stand-in. |
| `dpo_smoke_cpu` | dpo | smoke | completed | no | `HuggingFaceTB/SmolLM2-135M-Instruct` | 17 pairs (0 corrected, 17 gold-vs-rules) | 0.481 | 0.429 | 0.206 | 0.809 | 0.833 | 12 | 8 | Pairs include the gold-vs-rules bootstrap (rejected = the rule baseline), not human preferences. |
| `dpo_v0` | dpo | gpu | blocked-no-gpu | no | `Qwen/Qwen2.5-1.5B-Instruct` | — | — | — | — | — | — | — | — | Needs the sft_v0 adapter (D-GPU pending). No human corrections exist yet (KAN-39/KAN-112), so pairs would be the gold-vs-rules bootstrap. The CPU smoke run of this pipeline is dpo_smoke_cpu. |
| `rat_v0` | sft-rationale | gpu | blocked-no-teacher | no | `Qwen/Qwen2.5-1.5B-Instruct` | — | — | — | — | — | — | — | — | D-TEACHER pending: rationales.py refuses to call a teacher until a teacher is approved (DECISIONS.md); D-GPU also pending. |
| `sft_smoke_cpu` | sft | smoke | completed | no | `HuggingFaceTB/SmolLM2-135M-Instruct` | 17 train rows | 0.507 | 0.500 | 0.210 | 0.809 | 1.000 | 12 | 8 | CPU smoke run on the six synthetic sample sessions (data/samples/schema_v1_sessions). Plumbing check only: not a result about Model 1. |
| `sft_v0` | sft | gpu | blocked-no-gpu | no | `Qwen/Qwen2.5-1.5B-Instruct` | — | — | — | — | — | — | — | — | D-GPU pending: no GPU booked, no base model chosen or pinned; real labelled sessions wait on KAN-101. The CPU smoke run of this pipeline is sft_smoke_cpu. |
<!-- flywheel-results-table:end -->

## 14. KAN-68: candidate selection rule (written 18 Nov 2026)

**Rule version `selection-v1`, written on 2026-11-18, before any matrix run that can count has been scored.** On
that date the only scored files in `evals/results/flywheel/` are the three CPU smoke runs
(`counts_as_result: false`); the four GPU rows are `blocked-no-gpu` or `blocked-no-teacher` (section 13.3). The
rule is applied by `python -m evals.flywheel.select_candidate`, which writes
[`evals/results/flywheel/candidate.json`](../evals/results/flywheel/candidate.json) and the generated part of
[`evals/flywheel/CANDIDATE.md`](../evals/flywheel/CANDIDATE.md). Changing this section after a real run is scored
makes a new rule version, with the date and the reason in section 14.4.

### 14.1 The rule

**S1. Which runs may be chosen.** A results file is eligible only if every line below holds. The script lists each
line that fails, for every run, so "not chosen" always comes with its reasons.

1. It is a valid `autodocs-flywheel-run/1` file whose `run_id` matches its file name (`results.validate`). That
   check already refuses any split other than `dev`, so a run scored on test is disqualified here (F8).
2. `status: "completed"`. Blocked and failed rows are shown with their reason and are never eligible.
3. `run_type` is not `cpu-smoke` and `counts_as_result` is `true`. **A smoke run is a plumbing check and is never a
   candidate, whatever its score.**
4. Its config is in `evals/flywheel/configs/` and its `config_sha256` matches that file today, so the settings that
   produced it are the ones saved for the handover.
5. The base model revision is pinned, and `training.total_params` is at most 16B (the mentors' limit, KAN-8 epic
   text; `DECISIONS.md` T5).
6. It was scored by the canonical tag scorer, `understanding.tagging.score` (`rules.json` `decisions_required`
   `canonical-scorer`), with all three per-field macro-F1 values present.
7. It was not scored on synthetic sessions (`dataset.redaction_versions` does not contain `synthetic`).
8. It was trained from a clean tree (`git.dirty: false`) with a recorded commit.
9. Its adapter has a team-accessible location (`adapter.hub_repo` set). Without one there is nothing to hand over.
10. DPO: at least one human-corrected pair (`pairs.n_human_corrected > 0`). A run on gold-vs-rules bootstrap pairs
    only is not evidence about human preferences (section 13.2), so it is not chosen on that alone. DPO with fewer
    than 20 pairs is underpowered (section 6, point 4) and is not compared.
11. Rationale and distillation runs: the teacher is a real, approved teacher (`teacher.stand_in: false`).

All eligible runs must have been scored on the same dev data (`dataset.dev_sha256`); if they differ, nothing is
chosen until they are re-scored on one dev set.

**S2. The gate.** An eligible run must pass the dev rules of `evals/rules.json` (KAN-64) for the tag metrics:
`tags.mean_macro_f1.dev` and the three per-field rules, i.e. beat the rule-tagger floor `model1.rule_v1` on the
same dev split by `tags.mean_macro_f1.margin` on the mean and by `tags.field_macro_f1.margin` on each field. The
thresholds are computed by `evals.bench.rules`, not copied. The gate runs only when `rules.json` is frozen, both
margins are set with a sign-off, and the floor run is recorded (`floor.model1.rule_v1.source`). Until then the
script names no candidate, as `evals.bench.compare` does in report mode.

**S3. Ranking and ties.** Among runs that pass, the highest `tags.mean_macro_f1` is the candidate (`rules.json`
`selection.primary_metric`). If the top two are within `selection.tie_tolerance`, the script exits 1 and names no
candidate; the team decides and records it in `DECISIONS.md`.

**S4. No candidate is a valid outcome.** If no run passes, `candidate.json` says `no-eligible-candidate` with the
reasons, and the freeze records that (`rules.json` `process.if_no_candidate_passes`). Section 6 point 6: if no run
beats the floor by more than the dev split can resolve, nothing is chosen. A margin is never lowered after a result
is seen except as a new `rules.json` version, before the freeze.

**S5. Never the test split.** The script reads dev scores only, never runs a model and never scores anything.
`candidate.json` carries `audit.test_split_scored`, which is `false` until `evals/results/freeze/final_audit.json`
exists (KAN-118). Acceptance F8 checks it.

### 14.2 Where this differs from the KAN-68 plan, and why

The 5 Nov plan for this ticket proposed a rule. Where it disagrees with what the repo says now, the repo wins:

| Plan (5 Nov) | Repo now | Rule above |
|---|---|---|
| Margin in `DECISIONS.md` D-MARGIN | `rules.json` already has the one margin, `tags.mean_macro_f1.margin`, which the dev gate and the held-out audit both read (`docs/KAN-11-pass-rules.md` section 4: "not a second number") | D-MARGIN **is** `tags.mean_macro_f1.margin` plus `tags.field_macro_f1.margin`; set them in `rules.json` |
| Floor recomputed here into `rules_floor_dev.json` | The floor is a KAN-61 slot in `rules.json` (`floor.model1.rule_v1.source`); `python -m tagging.baseline` scores dev **and test**, so running it here would score the held-out split | Read the floor from `rules.json`; no new floor file |
| Fallback: the prompt-only Model 1 (dev 0.637) is the candidate when no adapter beats it | Every rule is relative to the rule-tagger floor, and the floor is above the prompt-only Model 1 on dev (0.9365 vs 0.603/0.637, `understanding/tagging/results/`). Prompt-only Model 1 is `openai/gpt-oss-20b`, above the 16B limit | No automatic fallback. Prompt-only Model 1 is shown as context only; no candidate is a valid outcome (S4) |
| Tie-break: smaller model, fewer training tokens, more human labels | `rules.json` `selection`: one primary metric, a tie tolerance, and a tie goes to the team | S3 as in `rules.json` |
| Bootstrap-only DPO allowed if it is the only run that passes, flagged | Section 13.2: "KAN-68 must not pick a model on it alone" | Not eligible (S1.10) |
| Eligible only with the frozen prompt hash | The results file has no prompt-hash field | Not checkable per run today; KAN-118's freeze manifest hashes `model1_prompt.py` |

The `rules.json` dev rules for `model0.*` are left out of S2: a Model 1 tag adapter produces no segmentation
metrics, so those rules would fail every flywheel run as `n/a`.

### 14.3 What must happen before a candidate can be chosen

As of 18 Nov 2026 the script reports **no eligible candidate**. In order:

1. **GPU booked** (`DECISIONS.md` D-GPU) and a base model chosen, pinned and licence-checked; then `sft_v0` and
   `dpo_v0` run on real labelled sessions (KAN-101) and write results files that count.
2. **Teacher decision** (`DECISIONS.md` D-TEACHER) before `rat_v0` or `distil_v0` can run; otherwise they stay
   blocked and are left out of the matrix with that reason.
3. **Human corrections** (KAN-39/KAN-112) for any DPO run to be eligible.
4. **KAN-64 margins and floor:** `tags.mean_macro_f1.margin` and `tags.field_macro_f1.margin` agreed and signed
   off, the floor run recorded (KAN-61), the open decisions in `rules.json` closed and the file frozen. Section 6:
   a margin under about 0.10 cannot be resolved on 9 dev labels.
5. An adapter pushed to a team-accessible Hugging Face repo, recorded in its results file.

Then run `python -m evals.flywheel.select_candidate --write` and commit the result.

### 14.4 Rule change log

| Date | Version | Change |
|---|---|---|
| 2026-11-18 | `selection-v1` | First version, written before any counting run was scored. |
