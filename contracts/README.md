# contracts/

Groups 1 + 2. The shared event format everyone builds against: terminal events, file edits, corrections, training records. Changes need agreement from both the Group 1 and Group 2 owners, announced in the group chat.

**Jira:** KAN-21, incl. KAN-102 (event schema) and KAN-103 (correction/training formats)

## What's here (proposal, needs Group 1 + Group 2 sign-off)

* `events.py`: **event schema v1** (KAN-102). A session is one `*.events.jsonl` file: a `session` header (provenance + redaction), then `command`, `resize`, `file_edit`, `annotation`, `explanation` and `correction` events. Outputs cite events by evidence id `session#event`. `validate_session()` checks a file: field types, times (finite, non-negative, `t_end` after `t`), and that every reference points at the right kind of event (an annotation at a command or edit, a correction at an annotation). It returns errors, never raises, whatever extra fields an event carries.
* **Annotations are Group 2's AnnotationStandard v1.0** (`understanding/tagging/schema/annotation_v1.schema.json`, KAN-37): `goal`, `tool`, `subtools`, `result`, `mistake` (a category, `none` when there is none), `mistake_note`, `secrets`, `summary`, `depth`. The only difference is how the event is named: `target` (an event id) here, `recording_id` + `idx` there. `annotation_v1.py` converts both ways and builds the goal tree from `depth`; it is tested against Group 2's schema when that is in the checkout. `apply_corrections()` applies reviewers' corrections and never produces an invalid annotation.
* `group6.py`: our sessions in Group 6's mock event format (KAN-89), so their search and tools read real captures.
* Corrections and the training-record format (KAN-103): [docs/KAN-16-training-records.md](../docs/KAN-16-training-records.md).
* `fixtures/`: six schema-v1 mock sessions (in `data/samples/schema_v1_sessions/`) and a `ReplayModel` with recorded replies, used as test data by the pipeline. Group 6's mock events for its tools are separate (KAN-89).
* `tests/`: validator tests and contract tests (KAN-108): every producer writes valid v1, even from broken recordings; `test_cross_group.py` runs Group 2's schema, Group 6's loader and the router task mapping against what we write.
