# contracts/

Groups 1 + 2. The shared event format everyone builds against: terminal events, file edits, corrections, training records. Changes need agreement from both the Group 1 and Group 2 owners, announced in the group chat.

**Jira:** KAN-21, incl. KAN-102 (event schema) and KAN-103 (correction/training formats)

## What's here (agreed by Group 1 + Group 2)

* `events.py`: **event schema v1** (KAN-102), the contract ([decision D5, 16 Nov](../docs/decisions-2026-11-16.md)). A session is one `*.events.jsonl` file: a `session` header (provenance + redaction), then `command`, `resize`, `file_edit`, `annotation`, `explanation` and `correction` events. Outputs cite events by evidence id `session#event`. `validate_session()` checks a file: field types, times (finite, non-negative, `t_end` after `t`), and that every reference points at the right kind of event (an annotation at a command or edit, a correction at an annotation). It returns errors, never raises, whatever extra fields an event carries.
* **Annotations are Group 2's AnnotationStandard v1.0** (`understanding/tagging/schema/annotation_v1.schema.json`, KAN-37): `goal`, `tool`, `subtools`, `result`, `mistake` (a category, `none` when there is none), `mistake_note`, `secrets`, `summary`, `depth`. The only difference is how the event is named: `target` (an event id) here, `recording_id` + `idx` there. `annotation_v1.py` converts both ways and builds the goal tree from `depth`; it is tested against Group 2's schema when that is in the checkout. `apply_corrections()` applies reviewers' corrections and never produces an invalid annotation.
* `group6.py`: our sessions in Group 6's mock event format (KAN-89), so their search and tools read real captures.
* Corrections and the training-record format (KAN-103): [docs/KAN-16-training-records.md](../docs/KAN-16-training-records.md).
* `fixtures/`: six schema-v1 mock sessions (in `data/samples/schema_v1_sessions/`) and a `ReplayModel` with recorded replies, used as test data by the pipeline. Group 6's mock events for its tools are separate (KAN-89).
* `tests/`: validator tests and contract tests (KAN-108): every producer writes valid v1, even from broken recordings; `test_cross_group.py` runs Group 2's schema, Group 6's loader and the router task mapping against what we write.

## Session store (KAN-124, agreed by Group 1 + Group 2)

Where a finished session lives, so capture, the dashboard, the artifacts and knowledge find the same files without being told. `store.py` holds the layout; `knowledge/sessions/adapter.py` repeats the default because knowledge/ can't import this package, and `tests/test_store.py` checks the two agree.

```
$AUTODOCS_SESSIONS (default ~/.autodocs/sessions)/
  <session id>.events.jsonl   one finished session: commands, edits, and every annotation,
                              correction and explanation written while it ran
  <session id>.cast           its scrubbed recording, when one was made
  live/<capture>/             a capture still running; removed at stop
    .spool/                   raw data, private (0700), read only by capture's stop
    live.events.jsonl         the scrubbed stream that tagging, review and hints tail
```

* **One file per session.** `capture.live stop` merges the live file's annotations, corrections and explanations into the final file (it always has), then deletes the live file and the capture folder, so each event is on disk once. The name is the session id (`live-<12 hex>`, unique), made file-safe.
* **Same default everywhere.** With no path given: `capture.live start` captures into `<store>/live/<new folder>` and `stop` (which finds it through `$CAPTURE_DIR`) writes `<store>/<id>.events.jsonl`; `capture.live import` without `-o` writes there too. `web.dashboard`, `artifacts.trainrec export|dataset`, `artifacts.postmortem` (a session id, or the newest session) and knowledge's `sessions.server`, `agent.server` and hint API (`copilot`) read the store. Knowledge falls back to its mock sessions only when the store folder doesn't exist.
* **What a reader loads.** Finished sessions are every `*.events.jsonl` under the folder except `live.events.jsonl` and anything in a `.spool` (`store.finished_files`). Readers that want sessions still running (knowledge's hints) also read live streams and keep the final file when both exist for one session id.
* **Explicit paths still work.** `capture.live start --dir runs/s1` writes `runs/s1/session.events.jsonl` next to `live.events.jsonl` as before (add `--store` to send it to a store instead), and every reader's path argument still works. Because readers look in subfolders and skip live streams, a folder of such captures, or one inside the store, is read with each session once.
* **Labels written while `stop` runs.** `stop` first moves the live file to `live.events.jsonl.stopping`, so a review or interview write that starts after that fails with "no such file" (write to the finished file instead). A write that was already under way, or that creates the live file again, is read once the final file is written and merged into it; anything that cannot be merged (an id already taken by a different event) keeps its live file on disk, and `stop` says so. If a live file can't be deleted (Windows, while another program has it open), `stop` still succeeds and names the file it kept.
* **Private.** The store, `live/` and each capture folder are created 0700, and session files are written 0600 (POSIX).
* **One file per session id.** `capture.live import` without `-o` refuses to replace a session already in the store (the id is a hash of the recording) unless `--force`. If a session is copied inside the store (a backup folder), `finished_files` returns one copy, as knowledge does: the store's own `<store>/<id>.events.jsonl` when it exists, else the most recently written copy, so every reader counts it once and reads the same file `find()` returns. A label `stop` drops on purpose (its target is unknown, or its id is taken) is not kept: only labels written after stop read the live file can keep it on disk.
* **One capture per shell.** `start` refuses while `$CAPTURE_DIR` (or `--dir`) names a capture that is still running, and prints the `stop` command.

Tested by `evals/integration/test_session_store.py`: a real capture daemon session (with a streamed annotator, a reviewer correction and an explanation) is stopped, then the dashboard server, the training export and post-mortem CLIs and knowledge's loader each run on the default path and see each event exactly once, next to an older per-folder capture in the same store.
