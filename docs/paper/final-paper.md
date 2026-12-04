# AutoDocs: turning recorded terminal sessions into scrubbed, cited documentation and automation

**Draft for KAN-121.** Updated from the repository at `0e043fc` (2026-11-16, batch branch `richelle-batch-10-tickets`).
Sections 3–6 were refreshed against `main` at `78a03da` on 2026-12-02: statements the repository has since answered,
numbers whose source file changed, and re-runs of the scrubbing and Dockerfile acceptance tests.
§5.10 (Model 0, KAN-153) and a draft of §8 were added at `7cb5eec` on 2026-12-02; both are for the team to check.
Every number below cites the file it comes from. `[TODO: …]` marks what the team still has to supply. The full
list of TODOs and numbers, with sources, is in [`README.md`](README.md) in this folder.

**Authors:** [TODO: author list and order, six students, CSC398 Fall 2026, University of Toronto]
**Mentors / acknowledgements:** [TODO: wording agreed with the mentors]

---

## Abstract

Engineers repeat terminal work: they install the same services, hit the same errors and apply the same fixes.
Recordings of that work exist, but nobody can learn from raw keystrokes. AutoDocs is a local-first pipeline that
records terminal sessions, scrubs secrets before anything is stored, tags each step with its goal, tool, result and
mistake, merges repeated runs of a task into one canonical procedure, and generates scripts, Dockerfiles,
post-mortems, training records, a searchable index and a local dashboard. Every component reads and writes one
shared event format (events-v1). Every generated statement cites the events it came from. Every model call goes
through one router that keeps work on the local machine unless a policy explicitly allows a cloud call.

We report the measurements that exist in the repository. Most are on synthetic data. The scrubber removed all 84
planted values in a 15-recording synthetic set (§5.2), with no false positives on a hard-negative recording. A prompted
20B model tagged 10 held-out events at mean macro-F1 0.742, against 0.390 for a rule tagger. With 2 test sessions,
that comparison is provisional. The routing classifier sent 63 of 69 synthetic requests where the written policy
says they should go, and no planted secret reached a cloud payload. The router's own overhead was 1.13 ms per call
at p50 on a developer laptop, with no model inference in the loop. The main limitation is data: the system has not
yet been evaluated on recordings made with its own capture on real work, and the labelled sets are too small for
the comparisons they are meant to support. [TODO: update once real-recording and frozen-candidate results exist.]

---

## 1. Introduction

### 1.1 The problem

Terminal work leaves almost no reusable trace. Shell history keeps command lines without output, exit codes or
intent. Screen recordings (for example asciinema `.cast` files) keep everything, but as a stream of keystrokes and
screen redraws. An editor session in such a stream is mostly cursor movement; the actual change to the file is not
visible. A learner, or a teammate repeating the task, needs something else: what the person was trying to do,
which steps worked, which ones failed and why, and what the clean sequence of steps is.

Recordings also hold secrets. People type passwords at prompts, paste tokens into commands and open `.env` files in
editors. Any system that stores, indexes or sends recordings to a model has to remove these first.

The project mentors hold an archive of terminal recordings from earlier work. [TODO: describe the archive (size,
period, who recorded it) in wording the mentors approve; `docs/presentation/outline.md` slide 2 refers to meeting
notes that are not in the repository.] Previous student teams built separate parts of a pipeline over it: an event
boundary classifier (Model 0), an annotator (Model 1) and a Dockerfile generator. These parts were not integrated
and ran on hosted notebooks (`docs/KAN-8-model-deployment.md` §1; `artifacts/README.md`).

### 1.2 What AutoDocs does

AutoDocs takes a recorded session and produces:

1. a scrubbed session file in one schema (events-v1), with commands, output, exit codes and file-edit diffs;
2. per-step tags (`goal`, `tool`, `result`, `mistake`) and a goal tree, produced live or in batch;
3. a canonical procedure merged from several runs of the same task;
4. a shell script and a Dockerfile rendered from that procedure, an incident post-mortem, and training records;
5. a search index and MCP tools over sessions and documents, a terminal hint after known failures, and a local
   dashboard.

### 1.3 Contributions

- **One event contract.** A versioned JSONL schema (events-v1) with a validator, used by every component and checked
  by contract tests (`contracts/`).
- **Scrub before store.** Secrets are replaced with consistent placeholders at capture time, including secrets drawn
  by full-screen programs, and a synthetic planted-secret set gates every change (`capture/scrubbing/`).
- **Evidence everywhere.** Post-mortems, scripts, Dockerfiles, runbooks and answers cite `session#event` ids, and
  generated text without valid citations is rejected (`artifacts/`, `knowledge/`).
- **One model path.** A local/cloud router with a written policy, a decision log that stores hashes and not text,
  and a check that fails when code calls a model directly (`runtime/model_router/`).
- **Evaluation discipline written before results.** Dev/test splits by session, pass rules relative to a no-model
  floor, a freeze manifest, and a retrieval query set, all committed before the scores they govern
  (`evals/`, `understanding/tagging/`).

### 1.4 Scope of claims

This is a one-term student project. Most components are tested on synthetic or mock sessions. The evaluations that
use real recordings use earlier teams' recordings held outside git, with the mentors' permission to use them
(§6.1). We report what was measured and state what was not.

---

## 2. Related work

This section lists only what the repository's documents use or cite. Numbers in brackets point to the References.

**Earlier systems on the same data.** AutoDocs starts from three earlier student projects and their models:
an event boundary classifier on streaming timestamps (Model 0) and its dataset; the Model 1 annotation scripts and
parsers (Parser 0, Parser 1, Parser 2); an earlier AutoDocs web app and host notebook; an intelligent document
reference (IDR) search project; and a LoRA adapter that generated Dockerfiles from sessions (called Model 2 in Jira
and Model 3 in its own repository). Each folder README links its starting point (`capture/README.md`,
`understanding/README.md`, `runtime/README.md`, `knowledge/README.md`, `artifacts/README.md`, `evals/README.md`,
`web/README.md`). [TODO: cite each earlier repository and Hugging Face artefact properly.]

**A reference implementation.** Several components were ported from, or compared against, a reference repository
(`phintruong/CSC398`): the event schema adopted as decision D1, the benchmark and its "no-model floor", the
retrieval scorer and the training-record format (`docs/KAN-11-pass-rules.md` §2; `docs/KAN-13-retrieval-eval.md`;
`evals/flywheel/DECISIONS.md`). [TODO: state the relationship between that repository and this team, and cite it.]

**Methods and tools used.**
- Terminal recording: asciinema and the asciicast v2/v3 formats (`docs/KAN-2-live-capture.md`) [1, 2].
- Shell hooks: bash `DEBUG` trap and `PROMPT_COMMAND`, zsh `preexec`/`precmd`, bash-preexec [3, 4, 5].
- Terminal emulation for full-screen programs: pyte (`docs/KAN-4-scrubbing.md` §2) [6].
- Secret detection: known token formats, keyword rules and a Shannon-entropy threshold (`docs/KAN-4-scrubbing.md`
  §2) [7]; Gitleaks, which CI also runs, is a related secret scanner [8].
- Sequence alignment: Needleman–Wunsch global alignment (`docs/KAN-7-procedures.md`) [9].
- Hybrid retrieval: SQLite FTS5 (BM25), sqlite-vec vectors, reciprocal rank fusion, the bge-small-en-v1.5 embedder,
  Docling for PDFs and images (`knowledge/README.md`) [10, 11, 12, 13, 14, 15].
- Model Context Protocol (MCP) for tool access from assistants (`knowledge/README.md`) [16].
- Constrained decoding with JSON schemas in vLLM and llama.cpp; the `openai/gpt-oss-20b` model
  (`docs/KAN-5-tagging.md`; `docs/KAN-8-model-deployment.md`) [17, 18, 19].
- Routing classifiers: TypeSafe Jev and the open Laya model (`docs/KAN-9-llm-router.md`). [TODO: cite]
- Fine-tuning plans: SFT, DPO, LoRA (`docs/KAN-12-flywheel.md`) [20, 21, 22].
- Speech transcription for the interviewer: Whisper (faster-whisper or whisper.cpp, not yet chosen)
  (`docs/KAN-10-interviewer.md`) [23, 24, 25].
- Small-sample intervals: the tagging docs cite "Bowyer et al., 2025" for a small-sample correction that is not yet
  implemented (`docs/KAN-5-tagging.md`) [26].
- The tagging docs cite sections 3.5 and 4.3 of the ethics System Card
  (`docs/KAN-116-ethics-system-card.md`, KAN-116) for the provisional verdict and per-user slices.

[TODO: a short survey of prior work on documentation generation from command histories, process mining of shell
sessions, and secret redaction in logs. The repository cites none, and this draft does not invent any.]

---

## 3. System architecture

### 3.1 Module boundaries

The repository has one folder per group plus a shared contract and dashboard (`README.md`).

| Folder | Responsibility | Main Jira epics |
|---|---|---|
| `contracts/` | events-v1 schema and validator, AnnotationStandard conversion, corrections, fixtures | KAN-21 (KAN-102, KAN-103) |
| `capture/` | live shell hooks, capture daemon, `.cast` importer, file-edit diffs, scrubbing | KAN-2, KAN-3, KAN-4 |
| `understanding/` | tagging (AnnotationStandard v1.0, Model 1 runner), streaming annotation and goal tree, review CLI, "why?" interviewer, procedure merging | KAN-5, KAN-6, KAN-7, KAN-10 |
| `runtime/` | local/cloud model router, routing classifier, latency harness, deployment design | KAN-8, KAN-9 |
| `artifacts/` | scripts and Dockerfiles, post-mortems, training records, acceptance suite | KAN-14, KAN-15, KAN-16 |
| `knowledge/` | hybrid search, document index, session tools, MCP servers, terminal hints, runbooks | KAN-17–KAN-20 |
| `evals/` | benchmark harness and pass rules, flywheel design and freeze, retrieval query set, golden and integration tests, clean-install test | KAN-11, KAN-12, KAN-13 |
| `web/` | local dashboard: Sessions, a session's Steps (tag review) and Documents, Search, Privacy settings | KAN-23 (KAN-112, KAN-113) |

The rule is that the event format lives only in `contracts/`. Each other folder keeps its own README and
requirements. One command runs every folder's tests, and CI runs it one folder per job (`docs/KAN-22-testing-and-ci.md`).

### 3.2 Data flow

```
 shell hooks (bash/zsh) ─┐                         ┌─► understanding/streaming ─► annotation events, goal tree
 asciinema .cast ────────┼─► capture (scrub) ──────┤   understanding/review    ─► correction events
 old .cast import ───────┘   session.events.jsonl  │   understanding/interview ─► explanation events
                             live.events.jsonl     │
                             (events-v1, scrubbed) ├─► understanding/procedures ─► canonical procedure
                                                   │        └─► artifacts/generate ─► script, Dockerfile
                                                   ├─► artifacts/postmortem ─► cited post-mortem
                                                   ├─► artifacts/trainrec   ─► SFT / preference records
                                                   ├─► knowledge (index, MCP, hints, runbooks)
                                                   ├─► web/dashboard
                                                   └─► evals/bench, evals/golden

 every chat-model call ─► runtime/model_router ─► local model  (default)
                                              └─► cloud model  (only if policy allows; scrubbed text only)
```

Annotations, corrections and explanations are appended to the session file. Nothing is edited in place. This keeps
the model's original output next to a reviewer's fix, which the training-record export needs
(`docs/KAN-16-training-records.md` §1; `docs/handover-analysis.md` §1).

### 3.3 The events-v1 schema

A session is one `*.events.jsonl` file (`contracts/events.py`, `SCHEMA_VERSION = "events-v1"`).

- **Line 1, `session` header:** `id`, `origin` (`live`, `import` or `mock`), optional start time, shell and terminal
  size, and two required blocks: `provenance` (source, consent, license) and `redaction` (scrubber version and
  counts of replaced values). A session without `redaction` has not been scrubbed and every consumer refuses it.
- **`command`:** start and end times, duration, command line, cwd, exit code (`null` for imported recordings),
  ANSI-stripped and trimmed output, terminal size.
- **`resize`:** terminal columns and rows at a time.
- **`file_edit`:** path, tool, the command that made it, `change` (`created`, `modified`, `deleted`), `is_config`,
  a scrubbed unified diff, and `binary`/`truncated` flags.
- **`annotation`:** a `target` event id and the AnnotationStandard v1.0 body: `goal`, `tool`, optional `subtools`,
  `result` (`success`, `failure`, `partial`, `unknown`), `mistake` (one of eight categories, `none` when there is no
  mistake), optional `mistake_note`, `secrets`, `summary` and `depth`.
- **`explanation`:** a person's answer to a "why?" question about an event, scrubbed before storage, with `source`
  (`typed` or `voice`) and an author handle.
- **`correction`:** a reviewer's change to one field of one annotation, with `old`, `new`, author and time.

Times are seconds from the start of the recording, on the same clock as the `.cast` file. Downstream outputs cite
events by evidence id, `<session_id>#<event_id>`. `validate_session()` checks types, times and that each reference
points at the right kind of event; it returns errors and never raises. Unknown extra fields are allowed for forward
compatibility (`contracts/README.md`; `contracts/events.py`).

The annotation body is Group 2's AnnotationStandard v1.0 (`understanding/tagging/schema/annotation_v1.schema.json`),
frozen on Nov 1 with the other groups (`docs/KAN-5-tagging.md`). The only difference is addressing: `target` (an
event id) here, `recording_id` + `idx` there. `contracts/annotation_v1.py` converts both ways and builds the goal
tree from `depth`.

### 3.4 Local-first privacy design

Four rules hold across the system:

1. **Scrub before store.** Capture scrubs commands, cwds, output and diffs with one placeholder map per recording
   before writing the session file. The live daemon keeps raw state and the placeholder map in memory. The only raw
   file during a live capture is asciinema's own `raw.cast`, which `stop` deletes (`docs/KAN-2-live-capture.md`).
2. **Refuse unscrubbed input.** Every consumer checked here refuses a session without a `redaction` block: the
   streaming annotator, the post-mortem and artifact CLIs, the training-record export and the session adapter in
   `knowledge/` (`docs/KAN-6-streaming-annotation.md` §2; `docs/KAN-15-postmortems.md` §5;
   `docs/KAN-14-automation.md`; `docs/KAN-16-training-records.md` §3; `knowledge/README.md`).
3. **Guard every prompt.** `Guarded(model)` runs the scrubber over each prompt and refuses to send any prompt the
   scrubber would still change. `Logged(model)` records task, evidence ids, sizes and latency, never prompt or reply
   text (`docs/KAN-6-streaming-annotation.md` §1).
4. **Nothing leaves the machine by default.** All chat-model calls go through the router. Its routing flag and cloud
   approval both default to `false` (§3.5).

Local services (router, MCP server, hint API, dashboard) listen on loopback only. The MCP server over HTTP and the
dashboard refuse requests addressed to a non-local host name, which blocks DNS rebinding; the hint API refuses
anything a browser could send and logs nothing (`knowledge/README.md`; `web/README.md`).

### 3.5 The model router

The router (`runtime/model_router/`) is an OpenAI-compatible HTTP service. Callers send `messages`, a declared
`task` (`tag_event`, `summarize`, `generate_artifact`, `qa`, `other`) and optionally `local_only`. Rules are checked
in order and the first match wins (`docs/KAN-9-llm-router.md`):

| # | Condition | Target |
|---|---|---|
| 1 | routing flag off | local |
| 2 | cloud not approved | local |
| 3 | caller pinned the request local | local |
| 4 | task not in the approved cloud tasks | local |
| 5 | classifier error or timeout | local |
| 6 | classifier sensitivity ≥ 0.5 | local |
| 7 | complexity confidence below a floor (0, off, with Laya) | cloud |
| 8 | complexity ≥ 1.3 → cloud, otherwise local | cloud / local |

Rules 1–4 need no classifier, so a remote classifier never sees a request that could not go out. Text sent to a
cloud model, or to a classifier not on this machine, is scrubbed first with capture's scrubber plus a stricter rule
for SQL-style password literals. A failed cloud call falls back to local; a failed local call never moves to the
cloud. The decision log stores one JSON line per request with a hash of the prompt, the policy inputs, the
classifier's signals and the outcome, never the text. The thresholds 0.5 and 1.3 are provisional
(`docs/KAN-9-llm-router.md`, "Open questions").

`model_router/check_calls.py` scans the repository and fails on hosted model URLs, direct local model ports, LLM SDK
clients and in-process model loads, unless the line is marked `# router-exempt: <reason>`. Embeddings, the Model 0
boundary classifier and Whisper are not chat calls and are exempt (`runtime/README.md`).

---

## 4. Methods

### 4.1 Capture

There are two ways in and one format out (`docs/KAN-2-live-capture.md`).

**Live capture.** Shell hooks record each command's exact line, cwd, exit code, duration and terminal size. In bash
the `DEBUG` trap acts as preexec (deduplicated by history number) and `PROMPT_COMMAND` as precmd; zsh uses
`preexec`/`precmd`. Each hook call costs about 50–100 ms, and a hook never fails the shell. Output is not visible to
hooks, so it comes from an asciinema recording made alongside. At `stop`, each command gets the rendered,
ANSI-stripped output printed between its hooks, trimmed to the first 1,000 and last 3,000 characters. By default a
detached capture daemon on 127.0.0.1 holds session state and the placeholder map in memory, scrubs each closed
command at once and appends it to `live.events.jsonl`. Downstream tools can tail that file. When a later event
reveals that earlier text was a secret, the daemon re-scrubs the events already streamed and rewrites the file in
place. Hooks compose with other prompt tools and survive `set -e` (KAN-135; `evals/integration/test_hooks_together.py`).

**Import.** Old recordings are loaded leniently, scrubbed first, rendered, and split into commands by prompt
detection. When input was recorded, a prompt-looking line counts as a command only if Enter was pressed on it.
Imported commands have no exit code.

**File edits.** Before a command runs, the hook parses the command line (`sudo`, env prefixes, compound commands,
`cd` inside them) to find target files for editors, `sed -i`, `perl -i`, redirects, `tee`, `patch` and `git apply`.
It snapshots each target (regular text files up to 1 MiB) and diffs it after the command, with 3 lines of context.
Suspended editors stay pending until their job exits. Config files are flagged by path, name and extension. Diffs go
through the same placeholder map as the recording (`docs/KAN-3-file-edit.md` §3–§6). Remote edits over `ssh` are
not captured.

### 4.2 Scrubbing

The scrubber (`capture/scrubbing/`) replaces secrets and identifiers with placeholders of the form `<KIND_n>`,
numbered per kind in order of first appearance (`docs/KAN-4-scrubbing.md` §2–§3). It detects:

- input typed after password-style or username-style prompts;
- known token formats and `Authorization` headers;
- values of keys or flags whose name suggests a secret;
- private-key bodies and connection-string credentials;
- inline credentials in SQL statements and in specific command forms such as HTTP-client user flags and registry
  login flags (KAN-145);
- high-entropy strings (20+ characters mixing cases and digits, entropy ≥ 3.9 bits/char, ≥ 4.2 at 32+ characters);
- IP addresses, hostnames with common or internal TLDs, usernames in `user@host` and home paths, and extra terms such
  as customer names.

Generic values a learner needs are kept: loopback addresses, public infrastructure domains, system users, hex digests
and paths without personal parts. Once a value is found anywhere in a recording, every literal occurrence is
replaced. A secret split across events is detected on the joined stream; timestamps never change. Input typed at a
no-echo prompt is collapsed to two events, so the recording does not reveal the password length. Re-scrubbing is a
no-op.

Full-screen programs (vim, less, htop) draw values in pieces with cursor moves, so a stream scan misses them. Since
KAN-146, output on the alternate screen is rendered with a terminal emulator; each cell remembers which raw output
offset drew it, the screen is scanned after each change, and findings are mapped back to raw offsets. If a finding
cannot be mapped exactly, the whole full-screen segment is replaced with one `<SCREEN_n>` placeholder.

The value-to-placeholder map exists only in memory and is never written. Each scrubbed file records its scrubber
version and the count of distinct replaced values per kind.

### 4.3 Tagging

**Schema and labels.** AnnotationStandard v1.0 defines the tag record. Nineteen events from four recordings were
hand-labelled by one annotator and split by session: dev (2 sessions, 9 events) for tuning and test (2 sessions,
10 events) scored once per frozen prompt (`docs/KAN-5-tagging.md`; `understanding/tagging/HANDOVER.md` §1;
`understanding/tagging/data/split_v1.json`).

**Baselines.** A majority-class baseline and a handwritten rule tagger over the terminal text
(`understanding/tagging/baseline.py`).

**Model 1.** `openai/gpt-oss-20b` served by vLLM, with output constrained to the schema. The prompt has three
synthetic examples and was tuned on dev only, then frozen at commit `642b542`
(`understanding/tagging/results/model1_v1.json`).

**Scoring and comparison.** `score.py` computes macro-F1 per scored field (`tool`, `result`, `mistake`) and their
mean; `goal` is free text and not scored yet. `compare.py` scores two taggers on the same events and builds a 95%
interval for the gap by resampling whole sessions, because events in one session succeed or fail together. The pass
rule, fixed before new test labels are scored, is: pass if the interval's low end is above a margin of 0.10; fail if
its high end is at or below 0.10; inconclusive otherwise; and *provisional* whenever the test split has fewer than
12 sessions (`understanding/tagging/data/pass_rule_v1.json`; proposed 5 Nov, status `agreed` on 2026-11-25, signed by
Jack Le with Richelle Hoang and Group 4 to confirm).

### 4.4 Streaming annotation and the goal tree

The streaming annotator labels each event as it closes, using only the last 8 events already seen as context
(`docs/KAN-6-streaming-annotation.md` §2). A command is held until the next event; if that event is a file edit the
command caused, the edit is annotated instead, since the diff says more than the editor command line. The goal tree
is built from `depth`: −1 opens a subgoal, 0 continues, N ≥ 1 closes N levels. The same rule builds the tree from a
finished session, so the live and stored trees agree. Unparseable replies fall back to safe defaults and the stream
continues. Acceptance test S1 parses every prompt and fails if any field of a later event appears in it. Until Model 1
is served through the router, live annotation uses a rule-based stand-in (`--annotate rules`).

### 4.5 Review, corrections and the "why?" interviewer

A reviewer accepts or corrects tags with `python -m understanding.review`. Each action appends a `correction` event.
The latest correction per (annotation, field) wins; a correction that would make an annotation invalid is ignored.
Free-text corrections are scrubbed before storage, with placeholder numbering continuing after those already in the
session (`docs/KAN-16-training-records.md` §1). KAN-138 checks one correction end to end through post-mortem, search,
runbook and training export (`evals/integration/test_correction_round_trip.py`).

The interviewer asks the person who did the work at most five short template questions about failures in the
session: what they expected when a step failed, what a diagnostic was for, and how they found the fix
(`docs/KAN-10-interviewer.md`). It never asks about a step with a secret, never asks twice, and asks nothing when
nothing failed. Answers are stored as scrubbed `explanation` events, and post-mortems quote them with citations.
Typed answers work. The voice path (local Whisper) is designed but needs consented clips that do not exist yet.

### 4.6 Merging repeated runs into a procedure

Each step (a command or file edit, with editor commands folded into their edit and noise such as `cd` dropped) gets
two texts: a normalized *action* (no `sudo`, placeholders generalized, numbers replaced) and a *description* from
its annotation. The two embeddings are combined so cosine similarity equals 0.6 × action + 0.4 × description. Runs
are aligned with Needleman–Wunsch (match = similarity − 0.3, gap = −0.4); aligned pairs below 0.35 similarity count
as two gaps. A same-task score is the summed matched similarity divided by the length of the longer run. Runs are
merged into a growing list of slots, starting from the run with fewest failures, after dropping each run's failed
steps. A slot is kept if it is not a failure or a look-around step and appears in at least `min_support` of the runs.
The default embedder is a dependency-free hashed bag of words with character trigrams (`docs/KAN-7-procedures.md`).

Merging the wrong runs would put foreign steps into a Dockerfile, so the design favours precision over recall. Pairs
of sessions are labelled *same* (same task), *related* (same project, different task) or *different*; only *same*
is positive.

### 4.7 Artifact generation

**Scripts and Dockerfiles.** A canonical procedure is rendered with deterministic templates and no model
(`docs/KAN-14-automation.md`). Every line comes from a step that succeeded and carries its evidence ids. Safety rules:
`set -euo pipefail`; a `DRY_RUN=1` mode; recorded text is written only as single-line comments or as one
single-quoted string per command; scrubbed placeholders become required variables (`${HOST_1}`, or `ARG` in a
Dockerfile) and are never guessed; steps that would parse a supplied value as code are left as manual comments;
interactive and host-only commands become comments; edits are applied as patches that must apply with no offset or
fuzz, checked with a dry run first. Sandbox tests build and run generated Dockerfiles under `--network none
--read-only --cap-drop ALL --security-opt no-new-privileges --memory 256m --pids-limit 128`.

The earlier team's Dockerfile model was assessed and not revived (`docs/KAN-14-dockerfile.md` §2–§3). It is a
160 MiB LoRA adapter on a 4-bit bitsandbytes 8B base, which needs CUDA and has no merged or GGUF weights. It was
trained on six (session, Dockerfile) pairs; five of the six inputs are longer than the training sequence length, so
their target Dockerfiles were truncated away during training. One training target contains a credential copied from
a recording. The team chose deterministic templates as the required path, with an optional model pass that may only
rewrite comments or propose a base image, accepted only if all acceptance checks still pass.

**Post-mortems.** Incident chains start at a failed step (a mistake tag, `result: failure`, or a non-zero exit code
other than 130 when there are no tags), follow related steps, and end at the first successful state-changing command
that matches something that failed (`docs/KAN-15-postmortems.md` §3). The report has a timeline, root cause, fix and
lessons, and every paragraph cites events. An optional wording model's output is accepted only if every paragraph
cites at least one event and every citation is in the report's evidence set.

**Training records.** `trainrec-v1` is one envelope for SFT and preference records (`docs/KAN-16-training-records.md`
§2). The input is the target event plus up to 8 events complete before it, in the order the live annotator sees
them, so training and serving match. The SFT output is the full corrected annotation; a preference record exists only
where a correction changed a value (chosen = corrected, rejected = original). Provenance carries session, evidence
ids, scrubber version, consent and license, so a session can be withdrawn and the data re-exported. Export refuses
unscrubbed sessions and skips sessions whose consent or license is not allowed.

### 4.8 Knowledge and assistance

`knowledge/` indexes documents and terminal events in one SQLite file: FTS5 (BM25) plus sqlite-vec vectors, fused
with reciprocal rank fusion, with bge-small-en-v1.5 as the embedder (`knowledge/README.md`). Secret-tagged events are
never indexed. Every hit carries its source type, location, a citation and an excerpt. One MCP server exposes
`search`, `ask`, document tools (`search_documents`, `get_document`, `list_recent_changes`) and session tools
(`search_events`, `how_did_i_fix`, `get_file_history`, `generate_runbook`). `ask` sends only the top search results,
numbered, to a local model through the router, removes citations of sources that do not exist, and falls back to
search results when the answer cites nothing. Document indexing is limited to configured zones; credential files,
key files and shell histories are always excluded.

`how_did_i_fix` matches a new error against past mistakes and returns the next success in the same subgoal and the
steps in between. The terminal copilot uses it: after a failed command, a shell hook asks a loopback API in the
background and prints at most one hint line. Hooks never see command output; the API refines the match with the
scrubbed captured error when one exists. Hints can be turned off, set to quiet, or muted per folder, and are
rate-limited.

### 4.9 Dashboard

`web/dashboard` is a standard-library web app on 127.0.0.1 with a Sessions home, a page per session, Search and a
Privacy settings page (`web/README.md`). The Privacy page shows and changes the scrubbing rules, always-scrubbed terms,
and which tasks may go to a cloud model. It changes routing through the router's own `GET`/`PUT /routing` API, so the
policy lives in one place.

The two review and generation screens are on `main` (checked at `78a03da`). **Steps** (KAN-112, `/session/<file>`,
`web/dashboard/review.py`) shows the session as a goal/subgoal tree built from the annotations' `depth`, highlights
mistakes and the steps that fixed them with the same chain logic as the post-mortems, and shows the selected step's
output or diff and its tags. A reviewer accepts the tags or changes one; each action is appended as a `correction`
event through `understanding.review`, with the model's tags kept. **Documents** (KAN-113, `/generate`,
`web/dashboard/generator.py`) previews and downloads a Bash script, Dockerfile or post-mortem using `artifacts.generate`
and `artifacts.postmortem` only, with no model. It refuses sessions that were not scrubbed or that nobody has reviewed
yet, and nothing it generates is executed (`web/README.md`).

### 4.10 Evaluation infrastructure

- **Benchmark harness** (`evals/bench/`, `docs/KAN-11-benchmark.md`): boundary precision/recall/F1 with one-to-one
  matching within ±1 s; tag accuracy and macro-F1; mistake detection and category accuracy; goal-tree attachment;
  and a deterministic description rubric (faithful, specific, concise, explains the outcome). Corrections are applied
  to gold. A run that predicts nothing fails. CI runs it on every pull request against smoke thresholds.
- **Pass rules** (`evals/rules.json`, `docs/KAN-11-pass-rules.md`): every quality rule is "beat the no-model floor on
  the same split by a named margin". A value without `agreed_on` and `agreed_by` is rejected by the loader. The file
  was committed before any candidate result existed. On 2026-11-25 three values were recorded, signed by Jack Le: the
  tag mean macro-F1 margin 0.10, the per-field tag margin 0, and same-task precision ≥ 0.90. The Model 0 and
  streaming margins and the floor are still unset, so the file is still `rules-v1-draft` and not frozen
  (`evals/rules.json`, `parameters`, `freeze`).
- **Flywheel and freeze** (`docs/KAN-12-flywheel.md`, `evals/FREEZE.md`): corrections → training records → SFT/DPO →
  dev scoring → candidate selection → a hashed freeze manifest → one test-split audit. Acceptance tests F1–F8 are
  written; the export and training code are not.
- **Retrieval query set** (`evals/retrieval/`, `docs/KAN-13-retrieval-eval.md`): 114 queries with expected record ids
  over a fixed synthetic corpus, labelled by kind and difficulty.
- **End-to-end tests**: a golden pipeline over three sessions against committed expected outputs
  (`evals/golden/`); a hostile recording through every stage (`evals/integration/test_hostile_recording.py`);
  stage-failure tests showing a stopped model, router or daemon never blocks the shell
  (`evals/integration/test_stage_failures.py`); and a weekly clean-machine install from the README in a fresh
  `python:3.12` container (`evals/install/clean_install.sh`).
- **CI** (`.github/workflows/ci.yml`): every folder's tests and a Gitleaks secret scan on each pull request
  (`docs/KAN-22-testing-and-ci.md`).

---

## 5. Evaluation

### 5.1 Data

| Data | Real or synthetic | In git? | Used for | Source |
|---|---|---|---|---|
| Planted-secret set: 15 recordings, 84 planted values, generated from a fixed seed | synthetic | generated at test time | scrubber acceptance | `capture/scrubbing/planted_set.py`; `docs/KAN-4-scrubbing.md` §5 |
| Six schema-v1 mock sessions | synthetic | yes | benchmark smoke run, post-mortem and generator tests | `data/samples/schema_v1_sessions/` |
| Four mock sessions, 35 events, with answer key | synthetic | yes | session tools, routing test set, retrieval corpus | `data/samples/mock_events/`; `docs/KAN-13-retrieval-eval.md` |
| 19 document files, 119 chunks | synthetic | yes | retrieval corpus | `data/samples/docs/`; `evals/retrieval/corpus.json` |
| 19 tag labels on 4 recordings from earlier teams' data | real | labels and split yes; event text no | tagging | `understanding/tagging/data/`; `understanding/README.md` |
| 26 older recordings imported locally (17 labelled, 9 excluded) | real | labels yes; sessions no | same-task merging | `understanding/procedures/data/same_task_v1.json`; `understanding/procedures/README.md` |
| 5 synthetic prompts | synthetic | yes | latency floor | `runtime/eval/bench_prompts_synthetic.jsonl` |
| 39 labelled older recordings (698 commands: dev 29 / 538, test 10 / 160) and the mentors' 5 layered sessions (111 commands), labelled at two levels by one AI labeller | real | labels no (`data/private/`); results files yes | Model 0 task and step-group starts | `runtime/README.md` §4–§6; `runtime/eval/results/model0_groups_*_v8_20261202.json` |
| Scripted sessions `held_out` to `held_out_4`, 24 recordings each, starts written in the script | synthetic | yes | Model 0 task and step-group starts | `data/samples/SYNTHETIC_sessions_v1/` |

The real recordings come from earlier work, not from AutoDocs' own live capture. The mentors gave us permission to
use all the recordings they gave us, which includes the tagging recordings and the 26 used for same-task labels
(`evals/flywheel/DECISIONS.md`, D-DATA; `docs/KAN-101-access-request.md` §2). No recording made with AutoDocs' live capture on real work, and no consented interview audio, is
used in any result below (`docs/handover-analysis.md` §5; `docs/handover-capture-and-privacy.md` §6;
`docs/KAN-10-interviewer.md`). That is blocked on KAN-101.

### 5.2 Scrubbing (synthetic)

On the planted-secret set (15 recordings), the scrubber found all 84 planted values (recall 84/84) and changed
nothing in the `hard_negatives` recording. Regenerating the set with 300 other seeds (4,500 recordings, 27 Nov) gave
0 leaks and 0 over-scrubbed strings (`docs/KAN-4-scrubbing.md` §5, "Current result"). Pass criteria A1–A7 include:
no planted value anywhere in the output, raw or ANSI-stripped; no
surviving 8-character fragment; one placeholder of the expected kind per value; every "keep" string intact; and
unchanged codes and timestamps (`docs/KAN-4-scrubbing.md` §5). For the full-screen pass, an overdraw fuzzer of 300
cases left no piece of a secret and every re-scrub was a no-op; over 2,000 cases, 3 re-scrubs still changed the file
(`docs/KAN-4-scrubbing.md` §3). Rendering costs about 1.4 s per 1,000 redraw events of a 120×32 screen (§6 of the
same doc).

These numbers cover the syntax the set plants. They do not cover a plain password passed as an argument with no
keyword or prompt, secrets nested in quoted shell strings (`sh -c "…"`), unquoted SQL values, or several full-screen
cases (`docs/KAN-4-scrubbing.md` §2 "Not covered", §6).

Re-run on 2026-12-02 at `78a03da` on a macOS 26.3.1 dev Mac (Apple M5 Pro, Python 3.12.13):
`python -m pytest capture/scrubbing` printed `255 passed in 6.92s`, and the planted-set test printed
`planted-secret recall: 84/84 = 100.0% over 15 recordings`. None of the known macOS failures
(`docs/KNOWN_MACOS_TEST_FAILURES.md`) is in this folder.

### 5.3 Tagging (real recordings, provisional)

Test split, 10 events from 2 sessions (`understanding/tagging/results/kan40_v1.json`,
`understanding/tagging/results/baseline_v1.json`):

| Tagger | `tool` macro-F1 | `result` macro-F1 | `mistake` macro-F1 | Mean |
|---|---|---|---|---|
| Majority baseline | 0.048 | 0.250 | 0.222 | 0.173 |
| Rule baseline | 0.303 | 0.489 | 0.378 | 0.390 |
| Model 1 (`gpt-oss-20b`, prompt `642b542`) | 0.750 | 0.697 | 0.778 | 0.742 |

Model 1 is 0.352 above the rule baseline. The 95% session-resampled interval for that gap is [0.000, 0.434]. With
2 test sessions the pass rule's verdict is **provisional**: the numbers are reported, but no comparison is claimed.
Model 1 matched gold on 9, 8 and 8 of the 10 events for `tool`, `result` and `mistake` (accuracies 0.9, 0.8, 0.8).

On dev (9 events), Model 1 scored 0.603 on the run configuration above (RTX 4080 16 GB, 5 GB CPU offload, 131,072
context) and 0.637 without offload at 16k context; the notes attribute the difference to offload numerics on one
event (`understanding/tagging/results/model1_v1.json`). The rule baseline scored 0.937 on dev and 0.390 on test
(`baseline_v1.json`). That gap is one reason the pass rules are written relative to the rule floor rather than as
absolute thresholds (`docs/KAN-11-pass-rules.md` §2).

The sample is too small for the claim it is meant to support. On the 9-event dev split, changing one `mistake`
prediction moves macro-F1 by between 0.097 and 0.50, and five of the eight `mistake` classes have no dev examples
(`docs/KAN-12-flywheel.md` §6; `evals/FREEZE.md` §5). The pass rule needs at least 12 test sessions
(`understanding/tagging/data/pass_rule_v1.json`). `gpt-oss-20b` (about 21B parameters) is also above the mentors'
16B guidance (`docs/KAN-8-model-deployment.md` §2.2). The 0.10 margin was signed off on 2026-11-25 by Jack Le
(`evals/rules.json`, `tags.mean_macro_f1.margin`; `understanding/tagging/data/pass_rule_v1.json`). The only larger
test split scored so far is synthetic: on the 12 mock test sessions (58 events) of `data/samples/SYNTHETIC_v2`, a
Qwen2.5-0.5B Q4_K_M stand-in for Model 1 was 0.315 below the rule baseline, interval [−0.503, −0.228], verdict
*fail*; the file is marked `synthetic` and `counts_as_result: false`
(`understanding/tagging/results/kan40_SYNTHETIC_v2.json`). [TODO: results on an expanded real test set (KAN-105,
KAN-101); the streaming-vs-batch comparison S8 (KAN-44).]

### 5.4 Same-task merging (real recordings, small)

On 17 labelled older recordings, giving 4 *same*, 11 *related* and 121 *different* pairs, with the default
embedder (`understanding/procedures/results/same_task_v1-2026-11-25.json`). Two of the 19 sessions labelled on 5 Nov
import with no commands and were moved to `excluded` on 25 Nov; they were in no *same* pair, so precision and recall
are the same as in the 16 Nov run on 19 sessions (`understanding/procedures/results/same_task_v1-2026-11-16.json`;
`understanding/procedures/README.md`):

| Threshold | Precision | Recall | False merges |
|---|---|---|---|
| 0.40 (CLI default) | 1.00 | 2/4 | 0 |
| 0.328 (lowest reaching 0.90 precision; picked on this set, reported only) | 1.00 | 3/4 | 0 |

The highest-scoring negatives were a *related* pair at 0.290 and a *different* pair at 0.273, so the margin below
0.33 is small. The missed *same* pair scored 0.071: the same package cleanup done as a short and a long run, and
`same_task_score` divides by the longer run (`understanding/procedures/README.md`). With 4 positives, these results
show the method can work; they do not meet the target, agreed on 16 Nov (decision D3) and recorded in
`evals/rules.json` on 25 Nov, of precision ≥ 0.90 on at least 20 *same* pairs (`target_check.met: false` in the
results file). On the synthetic fixtures, the two nginx runs score 0.69 and every other pair ≤ 0.05.

Import noise affected this data. Keeping a prompt-looking line only when Enter was pressed on it cut imported
commands from 697 to 455; 55 of those were still screen text, removed by dropping commands without a cwd
(`docs/KAN-7-procedures.md`, "Results (Nov 5)"; these two counts are in the design doc only).

### 5.5 Routing (synthetic)

The routing test set has 69 requests built from the mock sessions, labelled local (55) or cloud (14) from the
written policy (`runtime/HANDOVER.md` §6). With the Laya classifier on CPU, thresholds 1.3 / 0.5 and confidence floor
0 (`runtime/eval/results/routing_test_set_english.json`, `handwritten_test_set_english.json`):

| Test set | Correct | local→local | local→cloud | cloud→local | cloud→cloud | Planted secret in a cloud payload | Median latency |
|---|---|---|---|---|---|---|---|
| Routing test set (69) | 63 (0.913) | 54 | 1 | 5 | 9 | 0 | 1,048.7 ms |
| Hand-written (20) | 15 (0.75) | 12 | 0 | 5 | 3 | 0 | 597.9 ms |

The one local-labelled request sent to the cloud was a simple tag rated complex; it held no secret. The classifier
rated the single line that sets the mock password at sensitivity 0.39, below the 0.5 gate; it stayed local only
because it was rated simple. Requests already scrubbed at capture still looked sensitive (0.67) and stayed local
(`runtime/HANDOVER.md` §6). The scrubber is therefore the backstop for what the classifier misses.

The acceptance tests AT-1 to AT-4 and the deployment test DT-1 pass (253 test items). Removing each safety rule in
turn and rerunning them made tests fail: routing flag 22, cloud approval 22, local-only pin 20, task scope 12,
classifier failure sent to the cloud instead of local 4, sensitivity check 4; the unchanged policy failed none. Run on
2026-12-02 on the macOS dev Mac, with the policy and tests as on `main` at `78a03da`
(`runtime/eval/results/rule_ablation_jack-dev-mac-m5pro_20261202.json`, written by `runtime/eval/rule_ablation.py`).
The five rules ablated on 2 Nov gave the same counts (`docs/KAN-9-llm-router.md`, "Results (KAN-56, Nov 2)"); the
routing-flag row is new.

### 5.6 Latency floor (synthetic prompts, no inference)

`runtime/bench_latency.py floor` timed 100 calls per path after 10 warm-up calls, cycling 5 synthetic prompts, with
the real router and generation schema in front of a stub server that answers instantly
(`runtime/eval/results/latency_floor_jack-dev-mac-m5pro_20261105.json`):

| Path | p50 | p95 | max |
|---|---|---|---|
| Direct to the local server | 0.412 ms | 0.554 ms | 0.661 ms |
| Through the router | 1.545 ms | 2.359 ms | 3.057 ms |
| Router's own overhead (paired difference) | 1.132 ms | 1.957 ms | — |

The machine was a developer laptop (Apple M5 Pro), not an agreed lab machine; no lab machine is named in the
repository. The run contains no inference, so it measures plumbing only.

**Target.** On 2026-11-25 Jack Le set the per-event target: p95 ≤ 30 s (30,000 ms) for one Model 1 annotation of one
event, end to end through the router, on `jack-dev-mac-m5pro`, provisional until a lab machine is named (KAN-101 H1).
The reason given is that commands in a session are usually seconds to minutes apart, so 30 s keeps live annotation
within one or two commands of the user; Danny (epic KAN-8) and the mentors are to confirm
(`runtime/eval/latency_target.json`, `status: "set"`; `runtime/HANDOVER.md`, 25 Nov entry).

**Served models (KAN-52, synthetic mock prompts, same dev Mac, which was swapping during the runs).** A Qwen2.5-0.5B
stand-in for Model 1 met the target: Q4_K_M p50 6,448.6 ms and p95 10,792.1 ms, against F16 p50 9,584.0 ms and p95
14,313.4 ms, over 10 calls each (`runtime/eval/results/quant_SYNTHETIC_jack-dev-mac-m5pro_20261125.json`). Phi-4
Q4_K_M, the model meant to ship as Model 1, did not: one of 2 calls completed, in 271,540.1 ms, and the other failed
with HTTP 502 (`runtime/eval/results/quant_SYNTHETIC_phi-4_jack-dev-mac-m5pro_20261125.json`). Both files are marked
`synthetic` and `counts_as_result: false`. [TODO: Phi-4 latency on a named lab machine (KAN-50, KAN-101).]

### 5.7 Artifact acceptance (synthetic)

The Dockerfile acceptance suite D1–D11 reported 20 passed and 5 skipped on 2026-11-05 with Docker present. The
passing checks include a real BuildKit build, a run under the locked-down sandbox flags, literal patches, no
mistake-tagged, failed, secret-tagged or read-only event as a step, placeholders as required `ARG`s, and evidence ids
on every step. Skips name the missing piece: the CLI bad-input matrix (KAN-74) and the model-output guard (needs a
GPU and the adapter). Injecting a secret-tagged step and a guessed placeholder value failed 5 of the 20 passing
tests (`docs/KAN-14-dockerfile.md` §5). That count was taken in `fixture` mode; the suite now runs against the
shipped renderer by default (`artifacts/acceptance/README.md`).

Re-run on 2026-12-02 at `78a03da` on a macOS 26.3.1 dev Mac with Docker present and `DOCKER_CONFIG=~/.docker`:
`python -m pytest artifacts/acceptance -rs` reported `mode=module (artifacts.generate.core.to_dockerfile)`,
`docker=yes` and `20 passed, 5 skipped in 5.89s`. The 5 skips are the bad-input matrix (owned by KAN-76's
`artifacts/tests/test_bad_input.py`), the model path (needs KAN-65's GPU and the Model 2 adapter), and three Model 2
tests that need a local copy of the adapter (one of them also needs KAN-65's GPU). The two Docker sandbox tests listed in
`docs/KNOWN_MACOS_TEST_FAILURES.md` §6 passed with `DOCKER_CONFIG` set.

### 5.8 Benchmark harness on fixtures (synthetic, not a model result)

On the six synthetic sessions, both reference baselines copy the gold commands, so segmentation F1 is 1.0 by
construction and measures no Model 0. The description rubric scored the fixture summaries at 0.86 and flagged two
unsupported claims. The no-model rule annotator reached result macro-F1 0.94, mistake F1 0.94 and rubric 0.92, and
passed every placeholder threshold (`docs/KAN-11-benchmark.md`). The conclusion is about the harness: absolute
thresholds on fixtures mean nothing, because exit codes give the answer away, and a template that quotes the command
games the rubric.

### 5.9 Retrieval query set (synthetic; calibration, not a result)

The query set has 114 queries over 4 mock sessions (35 events) and 19 documents (119 chunks). To check that the set
is not solvable by string matching, it was scored once with a keyword-only index (`docs/KAN-13-retrieval-eval.md`,
"Is the set honest?"): MRR 0.63 and recall@10 0.82 overall; MRR 0.91 on the 26 verbatim queries and 0.37 on the 40
semantic ones; recall@1 0.00 on the 16 `how_did_i_fix` queries. That keyword-only pass is a property of the query
set, not a production deployment score.

Committed integrated runs (114 queries, k = 10, corpus `autodocs-local@v1`, 2026-11-16 —
[`evals/results/retrieval/README.md`](../../evals/results/retrieval/README.md)):

| Searcher | MRR | recall@10 | recall@5 | Source file |
|---|---|---|---|---|
| unified (hash embedder, CI gate) | 0.58 | 0.75 | 0.66 | `evals/results/retrieval/2026-11-16-unified-hash-64.json` |
| keyword-only | 0.70 | 0.87 | 0.78 | `evals/results/retrieval/2026-11-16-keyword.json` |
| unified (bge-small-en-v1.5) | 0.71 | 0.88 | 0.75 | `evals/results/retrieval/2026-11-16-unified-bge-small.json` |

### 5.10 Model 0: where tasks and step groups start (KAN-153) [to be checked by Nathan]

**[TODO: Nathan to check this section against `runtime/README.md` §4–§6f and the results files it cites.]**

Model 0 here is the KAN-153 grouper (`runtime/model0/groups.py`). For each command it answers, from about 100
facts about that command and the ones before it, whether the command starts a new **task** (a stretch of work with
one outcome) or a new **step group** (one immediate purpose inside a task). It uses nothing after the command, so
it can answer live (`runtime/README.md` §4–§5). Two versions are reported: v7 (rule 5, the final `exit` continues
the last group) and v8 (three more facts, `previous_was_commit`, `previous_left_a_shell` and
`opens_a_shell_elsewhere`, and host rule 1 applied as a rule: a login to another host starts a task)
(`runtime/README.md` §6e, §6f).

**Data.** The mentors' 39 labelled older recordings give 698 commands: a dev part of 29 recordings (538 commands)
and a test part of 10 (160 commands), split by recording before any score was made. The mentors' five layered
sessions (111 commands) are a third part. All labels at both levels are from one labeller, an AI model working from
written rules (`runtime/model0/GROUP_LABEL_RULES.md`); no person has checked them (`labelled_by` in
`runtime/eval/results/model0_groups_step_v8_20261202.json`; `runtime/README.md` §5). The scripted parts
`held_out`, `held_out_2`, `held_out_3` and `held_out_4` of `data/samples/SYNTHETIC_sessions_v1` are 24 recordings
each, typed by a script into bash 5.0, bash 5.2 and zsh, with every task and step-group start written into the
script before recording (`data/samples/SYNTHETIC_sessions_v1/README.md`). Their results files are marked
`synthetic: true` and `counts_as_result: false`.

**Mentors' recordings.** Dev scores hold out one session at a time; test and layered scores are per command.

| Scored on | v7 | v8 | Source (v7 / v8) |
|---|---|---|---|
| Tasks, test part (34 starts): accuracy, F1 | 0.919, 0.780 (25 said, 23 right) | 0.950, 0.871 (28 said, 27 right) | `model0_groups_task_v7_20261202.json` / `_v8_` |
| Tasks, dev part (95 starts): F1 | 0.674 | 0.723 | same |
| Tasks, layered sessions (28 starts): F1 | 0.605 (13 right) | 0.571 (12 right) | same |
| Step groups, test part (86 starts): accuracy, F1 | 0.875, 0.884 | 0.875, 0.885 | `model0_groups_step_v7_20261202.json` / `_v8_` |
| Step groups, dev part (299 starts): F1 | 0.861 | 0.871 | same |
| Step groups, layered sessions (55 starts): F1 | 0.901 | 0.891 | same |
| The earlier teams' marks, test part: F1 | 0.750 | 0.764 | `model0_groups_v7_20261202.json` / `_v8_` |

All files are in `runtime/eval/results/`. On the test part, the baseline's eight facts refitted on the same commands
give task F1 0.522 and step-group F1 0.773, and always answering "no start" is right on 0.788 of commands for tasks
(`first_baselines_facts` and `majority_answer_accuracy` in the v8 files).

**Scripted parts (synthetic).** F1 within 1 chunk, with right / wrong / missed starts:

| Part | Task starts | Tasks v7 | Tasks v8 | Step groups v7 | Step groups v8 |
|---|---|---|---|---|---|
| `held_out` | 54 | 0.565 (24 / 7 / 30) | 0.600 (27 / 9 / 27) | 0.891 | 0.891 |
| `held_out_2` | 30 | 0.762 (24 / 9 / 6) | 0.762 (24 / 9 / 6) | 0.874 | 0.866 |
| `held_out_3` | 63 | 0.563 (27 / 6 / 36) | 0.778 (42 / 3 / 21) | 0.946 | 0.946 |
| `held_out_4` (first score) | 66 | 0.529 (27 / 9 / 39) | 0.703 (39 / 6 / 27) | 0.934 | 0.934 |

Sources: `runtime/eval/results/model0_sessions_SYNTHETIC_held_out_v7_20261202.json` and `_v8_`, the same for
`held_out_2_` and `held_out_3_`, and `model0_sessions_SYNTHETIC_held_out_4_first_score_v7_20261202.json` and `_v8_`
(`against_tasks` and `against_step_groups`, `grouper_weights`, `within_1`).

**What these numbers do and do not show.** An independent review of PR #173, posted on the PR before it was merged,
checked every number above against the committed files and raised the following; the evidence is given with each.

- **Only `held_out_4` was scored blind, and even it is not a clean check of v8.** The first three scripted parts were
  read and used to change Model 0 (`runtime/README.md` §6c–§6e). For `held_out_4`, the commit order is as the data
  README states: script `871ba2c`, recordings `1cfd25c`, v8 frozen `50ca2f5`, scores `df75132`
  (`data/samples/SYNTHETIC_sessions_v1/README.md`, "held_out_4"). But the scenario script was written knowing the
  v8 idea (the command after a commit, logins, Ctrl-D exits), so the part tests the kinds of task start v8 was built
  for (review comment on PR #173).
- **The test-part task F1 of 0.871 is not a clean held-out number.** The choice between fitting on the scripted
  parts as well and fitting on the mentors' recordings only was made by comparing task F1 on the mentors' test part:
  0.871 against 0.793 (`runtime/README.md` §6f; review comment on PR #173). The 0.793 run is not committed. The test
  part had already been scored many times before v7 and v8, so it was a check on the fitting, not a blind test
  (`runtime/README.md` §4).
- **Not every change was a gain.** On the layered sessions, task F1 fell from 0.605 to 0.571 and step-group F1 from
  0.901 to 0.891; in `held_out_2`, step-group F1 fell from 0.874 to 0.866 (files above).
- **Numbers left out because no file holds them.** `runtime/README.md` §6f also gives an end-to-end score on the 39
  recordings (`model0.steps+groups`, within 1 chunk) for v8, 0.706. That run is not committed, so it is not reported
  as a result here. The committed end-to-end file, `runtime/eval/results/model0_whole_20261130.json` (F1 0.699),
  predates v7 and v8; that v7 scores the same is stated in §6e from a 2 Dec run that is not committed either. The same holds for the counts "40 of 42" and "19 of 20" in §6f, and for an
  ablation without host rule 1 that the review ran on `held_out_4`.
- **Small and narrow data.** The test part is 160 commands; `runtime/README.md` §4 puts its accuracy at about 7 points
  either way. The labels are one AI labeller's reading, and that labeller also chose the grouper's facts, so the
  labels may lean towards what the facts can see (`runtime/README.md` §5). Whether these are the groups a reader of
  the documentation wants is not measured.

### 5.11 What is not measured

| Claim | Status | Blocked on |
|---|---|---|
| Model 0 boundary F1 / WindowDiff reproduced | WindowDiff **N/A**; segmentation 1.0 on fixtures only (the KAN-153 grouper's scores are in §5.10) | KAN-61, KAN-101 |
| Model 1 rule floor on benchmark fixtures | `baseline_m1_rule_floor.json` (synthetic) | real dev floor: KAN-101 |
| Tagging beats the rule floor with a final verdict | provisional (2 real test sessions); a synthetic 12-session run with a stand-in model fails (`kan40_SYNTHETIC_v2.json`, does not count) | KAN-105, KAN-101 |
| Streaming within margin of batch annotation | ReplayModel fixtures only (`evals.bench.streaming_compare`); margin unset | KAN-44, real Model 1 |
| Fine-tuned candidate (SFT/DPO) and frozen audit | not started; freeze manifest all `UNSET` | KAN-66, KAN-67, KAN-68, KAN-118 (`evals/FREEZE.md`) |
| Hybrid and integrated retrieval quality | measured on synthetic corpus (not production index) | committed under `evals/results/retrieval/` |
| Per-event latency with a served model on named hardware | target set (30 s p95, provisional machine); a 0.5B stand-in meets it on the dev Mac on mock prompts, Phi-4 Q4_K_M does not; no lab machine named | KAN-50, KAN-101 |
| Hints help users | not measured; usefulness cases were labelled by the code's author | user study (`knowledge/README.md`) |
| Any stage on AutoDocs' own captures of real work | not measured | KAN-101 |

---

## 6. Limitations and ethics

### 6.1 Data and consent

- **No evaluation on AutoDocs' own captures of real work.** All capture, scrubbing, post-mortem and artifact checks
  ran on synthetic or mock sessions. The importer is expected to miss unfamiliar prompt shapes on real recordings
  (`docs/handover-capture-and-privacy.md` §6).
- **Permission covers use, not publication.** The mentors gave us permission to use all the recordings they gave us
  (relayed 25 Nov, restated 3 Dec 2026; `evals/flywheel/DECISIONS.md`, D-DATA). The recordings hold typed passwords
  and host names, so they stay out of git and only counts and scores are published. The training export's consent
  gate is unchanged, so these sessions still need an accepted consent value before they can be exported.
- **Consent vocabulary.** Sessions carry `provenance.consent` and `license`, and the training export accepts only
  `recorded-by-owner`, `consented` or `synthetic` with an allowed license. The agreed consent and license vocabulary
  does not exist yet, so interview consent records accept only `synthetic` (`docs/KAN-10-interviewer.md`).
- **Ethics document.** The project's ethics System Card is in the repository as
  [`docs/KAN-116-ethics-system-card.md`](../KAN-116-ethics-system-card.md) (KAN-116). It covers consent, capture and
  cloud policies, correction provenance and generated-code safety, and it is the document that must approve any cloud
  provider and teacher model (`docs/KAN-9-llm-router.md`; `docs/KAN-12-flywheel.md` §8).
- **People in the data.** Reviewer and interview authors are stored as handles, never names. Interview audio is
  never committed; consent records live outside git (`docs/KAN-10-interviewer.md`). [TODO: who consented to the
  recordings used in §5.3–§5.4, and under what terms.]

### 6.2 Scrubbing is a floor, not a guarantee

The planted set measures the syntax it plants. Known gaps include plain passwords given as arguments, secrets
inside nested quoted commands, unquoted SQL values, hostnames with uncommon TLDs, values wrapped at pane edges, and
keystrokes typed into full-screen editors in pieces (`docs/KAN-4-scrubbing.md` §2, §6). After a crash, raw capture
files stay on disk until `stop` or `purge`. A value recognised as secret only later cannot be pulled back from a model
that already received it (`docs/KAN-2-live-capture.md`). Private IP ranges, the public-domain allowlist, and
per-recording versus cross-recording placeholder numbering are team decisions still open (`docs/KAN-4-scrubbing.md`
§7).

### 6.3 Generated code

Generated scripts and Dockerfiles run recorded commands. The design limits the risk: only successful steps, dry-run
mode, patch-only edits with no fuzz, refusal to guess scrubbed values, and sandboxed builds in tests. A recorded
command can still do harm when re-run on another machine; scripts that evaluate their own arguments are outside what
the generator can check (`docs/KAN-14-automation.md`).

### 6.4 Evaluation validity

- Label counts (19 tag labels, 4 same-task positives) are below what the pass rules need (§5.3, §5.4).
- One annotator labelled the tags; no second-labeller agreement exists yet (`understanding/tagging/HANDOVER.md` §1).
- `goal` is not scored; the description rubric can be gamed by templates and does not gate anything.
- Several targets said to be "set at M1" were written nowhere until late in the term. The tag margin, the same-task
  precision target and the latency target were recorded on 2026-11-25 by one person (Jack Le), with others to
  confirm (`evals/rules.json`; `runtime/eval/latency_target.json`). The tag margin and the same-task rule are the
  values proposed on 5 Nov, before those results, and were not changed (`understanding/tagging/data/pass_rule_v1.json`;
  `understanding/procedures/README.md`). The streaming margin, the Model 0 margins and the benchmark floor are still unset
  (`evals/rules.json`). We report numbers without targets rather than invent them.
- The interval method does not yet include the small-sample correction the tagging docs promise
  (`docs/KAN-5-tagging.md`, "Open questions").
- Retrieval and benchmark numbers in §5.8–§5.9 are calibration results on synthetic data.

### 6.5 Scope gaps

Remote edits over `ssh` are not captured. Multi-line commands in imported recordings appear as their first line.
Steps done in different orders align only partially. The bag-of-words embedder does not know synonyms. The voice
interviewer, the served Model 0 and Model 1, and the docker-compose deployment are designed but not built
(`docs/KAN-3-file-edit.md` §3; `docs/KAN-2-live-capture.md`; `docs/KAN-7-procedures.md`; `docs/KAN-8-model-deployment.md`).

---

## 7. Future work

1. **Real data.** Record 5 short, common tasks 4 times each with the live hooks, varying people, order and mistakes,
   to get 30 *same* pairs for the merge target (`docs/KAN-7-procedures.md`). Expand the tag test split to 12–20
   sessions and 100–200 events (`docs/KAN-5-tagging.md`). Both need KAN-101.
2. **Serve the models locally.** Quantize Model 0 for CPU, serve a Model 1 at or under 16B behind the router, measure
   per-event latency on a named machine against the 30 s target, and confirm the target for that machine
   (`docs/KAN-8-model-deployment.md` §7; `runtime/eval/latency_target.json`).
3. **Run the flywheel once end to end.** Export training records, run one small SFT job, choose a candidate on dev,
   freeze, and score the test split once (`docs/KAN-12-flywheel.md` §9; `evals/FREEZE.md` §3).
4. **Score retrieval on real data.** The 114-query set is scored on the synthetic corpus with a CI floor (§5.9,
   `evals/results/retrieval/README.md`); the next step is a production index over real sessions and documents.
5. **Close scrubbing gaps** listed in §6.2, adding each to the planted set first.
6. **Measure usefulness with people:** whether post-mortems, scripts and hints help someone repeat a task.
7. **Remote capture** for `ssh` sessions (`docs/KAN-3-file-edit.md` §9).

---

## 8. Team contributions

[TODO: team to confirm. This is a draft built from the commit history and Jira, not from what each person says
they did; every member must correct their own row, and the team must agree the final wording.]

**How this draft was made (2 Dec 2026).** Commit counts are `git shortlog -sn` on `main` at `7cb5eec`, with each
author's spellings combined as listed in the table, and are given as attributed on the course repository: there, 11
commits were re-authored on 29 Nov (2 to Jack Le, 9 to Alex Gu, one of them a merge), and a `.mailmap` added on
29 Nov combines the spellings.
"Folders" are the top-level folders touched by the most of that author's non-merge commits. Tickets are the Jira
issues in project KAN currently assigned to that person (145 assigned issues). Commit counts measure commits, not
work: commit size and style differ between people, and pairing, review, labelling, meetings and writing leave no
commit. A ticket's current assignee is not always the person who did the work. Jira names are as Jira shows them;
matching them to git authors is part of what the team must confirm. Rows are in alphabetical order by family name.

| Git author (spellings combined) | Commits, non-merge / all | Folders most touched | Jira assignee name | Jira issues assigned |
|---|---|---|---|---|
| Alex Gu (`alextgu`, `Alex Gu`, `Alexander Gu`) | 23 / 43 | `docs/`, `capture/`, `data/`, `runtime/`, `evals/` | alex gu | 11: KAN-25, KAN-144–KAN-147, KAN-165–KAN-170 |
| Danny Helou (`Danny Helou`, three email addresses) | 11 / 15 | `docs/`, `runtime/` | Dannyhelou817 | 10: epics KAN-1, KAN-6, KAN-8, KAN-9; KAN-53–KAN-56, KAN-152, KAN-171 |
| Richelle Hoang (`richellehoang05`, `hoangha5`, `Richelle Hoang`) | 18 / 21 | `understanding/`, `docs/`, `evals/` | Richelle Hoang | 17: epics KAN-5, KAN-22; KAN-37, KAN-38, KAN-40, KAN-44, KAN-45, KAN-61, KAN-64, KAN-110, KAN-117, KAN-119–KAN-121, KAN-127–KAN-129 |
| Jack Le (`notjackl3`, `Jack Le`) | 87 / 161 | `docs/`, `evals/`, `runtime/`, `web/`, `understanding/` | Jack Le | 32: KAN-28, KAN-32, KAN-39, KAN-48–KAN-52, KAN-57–KAN-60, KAN-63, KAN-65–KAN-68, KAN-70–KAN-74, KAN-76, KAN-79, KAN-80, KAN-84, KAN-105, KAN-107, KAN-112, KAN-113, KAN-118, KAN-172 |
| Nathan Nguyen (`pyturtle`, `Nathan Nguyen`) | 93 / 228 | `runtime/`, `web/`, `data/`, `docs/`, `knowledge/`, `capture/` | Nathan Nguyen | 31: epics KAN-17–KAN-20; KAN-85–KAN-101, KAN-114, KAN-116, KAN-125, KAN-132, KAN-153, KAN-154, KAN-157–KAN-160 |
| Phineas Truong (`phintruong`) | 82 / 86 | `docs/`, `capture/`, `evals/`, `artifacts/`, `knowledge/`, `web/` | Phuc Truong [TODO: confirm this is the same person] | 44: KAN-26, KAN-27, KAN-29–KAN-31, KAN-33–KAN-36, KAN-41–KAN-43, KAN-46, KAN-47, KAN-62, KAN-75, KAN-77, KAN-78, KAN-81–KAN-83, KAN-102, KAN-103, KAN-108, KAN-109, KAN-111, KAN-115, KAN-123, KAN-124, KAN-126, KAN-130, KAN-133–KAN-143, KAN-161, KAN-162 |

| Group | Folder | Epics | Epic assignee in Jira | Members |
|---|---|---|---|---|
| 1 · Capture & Privacy | `capture/`, `contracts/` | KAN-2, KAN-3, KAN-4, KAN-21 | none assigned | [TODO: team to confirm] |
| 2 · Live Understanding | `understanding/`, `contracts/` | KAN-5, KAN-6, KAN-7 | KAN-5 Richelle Hoang; KAN-6 Dannyhelou817; KAN-7 none | [TODO: team to confirm] |
| 3 · Model Runtime | `runtime/` | KAN-8, KAN-9, KAN-10, KAN-104 | KAN-8, KAN-9 Dannyhelou817; KAN-10, KAN-104 none | [TODO: team to confirm] |
| 4 · Evals & Learning Loop | `evals/` | KAN-11, KAN-12, KAN-13 | none assigned | [TODO: team to confirm] |
| 5 · Artifact Generation | `artifacts/` | KAN-14, KAN-15, KAN-16 | none assigned | [TODO: team to confirm] |
| 6 · Knowledge & Assistance | `knowledge/` | KAN-17–KAN-20 | Nathan Nguyen | [TODO: team to confirm] |
| Shared | `web/`, CI | KAN-22, KAN-23 | KAN-22 Richelle Hoang; KAN-23 none | [TODO: team to confirm] |

**AI-use statement:** The team used AI coding assistants (Claude Code and Cursor) throughout the project to draft
and review code, tests, documentation and commit messages; team members directed that work and merged it into the
repository. Claude also labelled the Model 0 grouping data from rules the team wrote first
(`runtime/model0/GROUP_LABEL_RULES.md`). The System Card's AI use acknowledgement
(`docs/KAN-116-ethics-system-card.md`, §5) covers the documents. This first draft of the paper was assembled by an
AI assistant from the repository's documents and results files. [TODO: the team checks this wording against the
course policy.]

## References

Still to add: the earlier student repositories and Hugging Face artefacts, the reference repository
`phintruong/CSC398`, the routing classifiers (TypeSafe Jev, Laya) and the survey of prior work (all marked `[TODO]`
in §2). Check each link before submission and add access dates in the course's citation style.

1. asciinema: terminal session recorder. https://asciinema.org
2. asciinema. *asciicast file format* (v2 and v3). https://docs.asciinema.org/manual/asciicast/v2/
3. Free Software Foundation. *GNU Bash Reference Manual* (`trap ... DEBUG`, `PROMPT_COMMAND`). https://www.gnu.org/software/bash/manual/
4. *The Z Shell Manual*, §9.3 Special Functions: hook functions (`preexec`, `precmd`). https://zsh.sourceforge.io/Doc/Release/Functions.html
5. Caloras, R. *bash-preexec*: preexec and precmd hook functions for Bash. https://github.com/rcaloras/bash-preexec
6. *pyte*: a Python VTXXX-compatible terminal emulator. https://github.com/selectel/pyte
7. Shannon, C. E. (1948). A mathematical theory of communication. *Bell System Technical Journal*, 27(3), 379–423.
8. *Gitleaks*: a tool for detecting secrets in git repositories and files. https://github.com/gitleaks/gitleaks
9. Needleman, S. B., and Wunsch, C. D. (1970). A general method applicable to the search for similarities in the amino
   acid sequence of two proteins. *Journal of Molecular Biology*, 48(3), 443–453.
10. SQLite. *FTS5 extension*. https://www.sqlite.org/fts5.html
11. Robertson, S., and Zaragoza, H. (2009). The probabilistic relevance framework: BM25 and beyond. *Foundations and
    Trends in Information Retrieval*, 3(4), 333–389.
12. Garcia, A. *sqlite-vec*: a vector search SQLite extension. https://github.com/asg017/sqlite-vec
13. Cormack, G. V., Clarke, C. L. A., and Büttcher, S. (2009). Reciprocal rank fusion outperforms Condorcet and
    individual rank learning methods. *Proceedings of SIGIR 2009*, 758–759.
14. Xiao, S., Liu, Z., Zhang, P., and Muennighoff, N. (2023). C-Pack: Packaged resources to advance general Chinese
    embedding. arXiv:2309.07597. Model: `BAAI/bge-small-en-v1.5`, https://huggingface.co/BAAI/bge-small-en-v1.5
15. Auer, C., et al. (2024). Docling technical report. arXiv:2408.09869.
16. Anthropic (2024). *Model Context Protocol*. https://modelcontextprotocol.io
17. Kwon, W., et al. (2023). Efficient memory management for large language model serving with PagedAttention.
    *Proceedings of SOSP 2023*. (vLLM)
18. *llama.cpp*. https://github.com/ggml-org/llama.cpp
19. OpenAI (2025). gpt-oss-120b and gpt-oss-20b model card. arXiv:2508.10925.
20. Ouyang, L., et al. (2022). Training language models to follow instructions with human feedback. *NeurIPS 2022*.
    arXiv:2203.02155. (SFT followed by preference tuning)
21. Rafailov, R., et al. (2023). Direct preference optimization: Your language model is secretly a reward model.
    *NeurIPS 2023*. arXiv:2305.18290.
22. Hu, E. J., et al. (2022). LoRA: Low-rank adaptation of large language models. *ICLR 2022*. arXiv:2106.09685.
23. Radford, A., et al. (2023). Robust speech recognition via large-scale weak supervision. *ICML 2023*.
    arXiv:2212.04356. (Whisper)
24. SYSTRAN. *faster-whisper*. https://github.com/SYSTRAN/faster-whisper
25. *whisper.cpp*. https://github.com/ggml-org/whisper.cpp
26. Bowyer, S., Aitchison, L., and Ivanova, D. R. (2025). Position: Don't use the central limit theorem in LLM evals
    with fewer than a few hundred datapoints. *ICML 2025*. [TODO: confirm this is the paper `docs/KAN-5-tagging.md`
    means by "Bowyer et al., 2025".]
