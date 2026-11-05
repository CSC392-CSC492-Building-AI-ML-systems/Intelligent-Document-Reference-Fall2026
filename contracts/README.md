# contracts/

Groups 1 + 2. The shared event format everyone builds against: terminal events, file edits, corrections, training records. Changes need agreement from both the Group 1 and Group 2 owners, announced in the group chat.

**Jira:** KAN-21, incl. KAN-102 (event schema) and KAN-103 (correction/training formats)

## What's here (proposal, needs Group 1 + Group 2 sign-off)

* `events.py`: **event schema v1** (KAN-102). A session is one `*.events.jsonl` file: a `session` header (provenance + redaction), then `command`, `resize`, `file_edit`, `annotation`, `explanation` and `correction` events. Outputs cite events by evidence id `session#event`. `validate_session()` checks a file.
* Corrections and the training-record format (KAN-103): [docs/KAN-16-training-records.md](../docs/KAN-16-training-records.md).
* `fixtures/`: six schema-v1 mock sessions (in `data/samples/schema_v1_sessions/`) and a `ReplayModel` with recorded replies, used as test data by the pipeline. Group 6's mock events for its tools are separate (KAN-89).
* `tests/`: validator tests and contract tests (KAN-108): every producer writes valid v1, even from broken recordings.
