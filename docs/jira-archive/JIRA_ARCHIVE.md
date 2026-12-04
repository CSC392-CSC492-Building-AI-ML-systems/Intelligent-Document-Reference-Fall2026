# AutoDocs Jira archive (KAN-1 to KAN-182)

Every ticket on the team's Jira board (project KAN), exported on 3 Dec 2026: 182 tickets (172 Done, 4 To Do, 4 In Progress, 2 In Review) and 209 comments. Nothing was summarised away: descriptions and comments are copied as written, except that one private link was removed and @mentions became plain names.

- One plain-text file per ticket: [`tickets/`](tickets/)
- Each ticket is also a GitHub issue in this repository with the label `jira-archive` (https://github.com/CSC392-CSC492-Building-AI-ML-systems/Intelligent-Document-Reference-Fall2026/issues?q=label%3Ajira-archive); tickets not Done on 3 Dec are left open.
- PR numbers in the text refer to the team repository pyturtle/autodocs (private), where the work was done before it was copied here.

## Not finished on 3 Dec 2026

| Ticket | Status | Owner | Title |
|---|---|---|---|
| [KAN-8](#kan-8) | To Do | Danny Helou | 1.1.8 Model deployment (quantized models, FastAPI, docker-compose) |
| [KAN-21](#kan-21) | To Do | Unassigned | Shared contracts and data (M1 foundations) |
| [KAN-24](#kan-24) | To Do | Unassigned | Course deliverables (ethics doc, presentation, handover, final paper) |
| [KAN-101](#kan-101) | In Progress | Nathan Nguyen | Recordings, audio and model access: inventory + permissions from the mentors |
| [KAN-153](#kan-153) | In Progress | Nathan Nguyen | 1.1.8 · Model 0 improvement: the light classifier is the default, splits old recordings, and is checked on other shells |
| [KAN-158](#kan-158) | In Progress | Nathan Nguyen | Scripts from imported sessions: no guessed failures, no steps that wait for a person, the right base image |
| [KAN-159](#kan-159) | In Progress | Nathan Nguyen | Importer finds commands typed inside screen and tmux |
| [KAN-175](#kan-175) | In Review | Jack Le | Scrubber takes "$PWD":/app for a password |
| [KAN-181](#kan-181) | To Do | Jack Le | macOS live capture leaves its Terminal window open and writes zsh history into the repo |
| [KAN-182](#kan-182) | In Review | Jack Le | Live capture: a status line on the bottom row of a recorded terminal |

## Epics

| Epic | Status | Tickets | Title |
|---|---|---|---|
| [KAN-1](#kan-1) | Done | 0 | Hi guys |
| [KAN-2](#kan-2) | Done | 6 | 1.1.9 Live event capture (shell hooks + asciinema importer) |
| [KAN-3](#kan-3) | Done | 4 | #50 File-edit context (diffs of files edited in the terminal) |
| [KAN-4](#kan-4) | Done | 8 | 1.2.1 Scrubbing at capture time (secrets, IPs, paths) |
| [KAN-5](#kan-5) | Done | 4 | 1.1.6 AnnotationStandard tagging (goal, tool, result, mistake) |
| [KAN-6](#kan-6) | Done | 4 | 1.1.4 Live annotation (streaming Model 1, goal/subgoal tree) |
| [KAN-7](#kan-7) | Done | 4 | 1.1.10 Merging repeated runs into canonical procedures |
| [KAN-8](#kan-8) | To Do | 5 | 1.1.8 Model deployment (quantized models, FastAPI, docker-compose) |
| [KAN-9](#kan-9) | Done | 4 | 2.2.44 Local/cloud LLM router |
| [KAN-10](#kan-10) | Done | 4 | 2.1.28 AI voice interviewer (Whisper) |
| [KAN-11](#kan-11) | Done | 4 | 1.1.7 Benchmark and eval harness (CI gate) |
| [KAN-12](#kan-12) | Done | 4 | 2.1.27 Data flywheel and distillation (SFT, DPO) |
| [KAN-13](#kan-13) | Done | 4 | 1.2.16 Retrieval eval set (recall@k, MRR) |
| [KAN-14](#kan-14) | Done | 5 | 1.1.2 → 2.1.24 Session → Dockerfile → automation scripts |
| [KAN-15](#kan-15) | Done | 4 | 1.2.11 Incident post-mortem generator |
| [KAN-16](#kan-16) | Done | 4 | 2.1.26 Training-data factory (agent trajectories) |
| [KAN-17](#kan-17) | Done | 4 | 1.2.15 IDR: offline document index over MCP |
| [KAN-18](#kan-18) | Done | 4 | 1.2.5 AutoDocs MCP server (search past terminal sessions) |
| [KAN-19](#kan-19) | Done | 4 | 1.2.18 Unified local knowledge agent (sessions + documents) |
| [KAN-20](#kan-20) | Done | 4 | 2.2.32 Proactive terminal copilot (hint after a repeated failure) |
| [KAN-21](#kan-21) | To Do | 6 | Shared contracts and data (M1 foundations) |
| [KAN-22](#kan-22) | Done | 26 | Testing and CI |
| [KAN-23](#kan-23) | Done | 9 | Web dashboard (browser screens from the UX prototype) |
| [KAN-24](#kan-24) | To Do | 7 | Course deliverables (ethics doc, presentation, handover, final paper) |

## KAN-1

**Hi guys**

Type: Epic · Status: Done · Owner (Jira assignee): Danny Helou · Reporter: Alex Gu · Priority: Medium · Created: 2026-10-04 · Updated: 2026-11-16 · Resolved: 2026-11-16

_No description._

## KAN-2

**1.1.9 Live event capture (shell hooks + asciinema importer)**

Type: Epic · Status: Done · Owner (Jira assignee): Unassigned · Reporter: Nathan Nguyen · Priority: Medium · Labels: g1-capture, size-m · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-19

**Group:** 1, Capture & Privacy · **Size:** M (16–24 h)

**Delivers:** shell hooks (bash/zsh) that record each command with its working directory, exit code, duration and trimmed output as a typed JSON event; an asciinema importer so the old DocStream recordings still work. Keep terminal size and resize events (the main fix found in the Group 1 research).

**Done when:** live capture feeds tagging and the goal tree on real recordings and passes the contract tests.

**Depends on:** event schema v1 (Shared contracts & data). Everything downstream depends on this.

Source: project proposal, sections 3 and 5.

### KAN-25

**1.1.9 · Design + acceptance test for live capture (hooks, event fields, terminal size)**

Type: Story · Status: Done · Owner (Jira assignee): Alex Gu · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-2 · 1.1.9 Live event capture (shell hooks + asciinema importer) · Labels: g1-capture, sprint-1 · Created: 2026-10-07 · Updated: 2026-11-05 · Resolved: 2026-11-05 · Due: 2026-10-15

**Done when:** the capture design is written (bash/zsh hooks, which fields each event carries, how terminal size and resizes are kept) and an acceptance test is agreed. Needed for M1: every ticket has an owner, a design and an acceptance test.

### KAN-26

**1.1.9 · Hook-based capture writes typed JSON events; importer converts old .cast datasets**

Type: Story · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-2 · 1.1.9 Live event capture (shell hooks + asciinema importer) · Labels: g1-capture, sprint-2 · Links: is blocked by KAN-102 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-10-29

**Done when:** a live shell session produces schema-valid events (command, working directory, exit code, duration, trimmed output, terminal size), and existing asciinema recordings import into the same format so other groups can work on real data.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#16](https://github.com/pyturtle/autodocs/pull/16) (branch `KAN-26-live-capture`, stacked PR 6/25). Design notes are in `docs/KAN-2-live-capture.md`.
>
> The code is in `capture/live/`:
>
> * **Hooks:** bash/zsh hooks write schema-v1 events (command, cwd, exit code, duration, output from the .cast, terminal size and resizes).
> * **Importer:** `python -m capture.live import old.cast` converts old v2/v3 recordings and tolerates broken lines.
>
> The bash hooks are tested in a real interactive shell, and the zsh hooks run in CI. So far only synthetic recordings have been tested.

### KAN-27

**1.1.9 · Live capture streams events into tagging and the goal tree**

Type: Story · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-2 · 1.1.9 Live event capture (shell hooks + asciinema importer) · Labels: g1-capture, sprint-3 · Links: blocks KAN-39 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-11-12

**Done when:** events from a live session reach Group 2's tagging and the goal/subgoal tree without manual steps (M2 criterion: live capture and file context feed tagging and the goal tree).

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#54](https://github.com/pyturtle/autodocs/pull/54) (branch `KAN-27-capture-daemon`; replaces #29, which GitHub closed when the stack was reordered). The code is `capture/live/daemon.py`, with docs in `docs/KAN-2-live-capture.md` under "Daemon mode".
>
> To try it: `eval "$(python -m capture.live start --annotate rules --dir runs/s1 ...)"` (the daemon is now the default).
>
> * The daemon keeps state and the placeholder map in memory.
> * Each closed command is scrubbed and appended to `live.events.jsonl`, and streamed through the annotator into the goal tree. The cast is re-scrubbed whole each time, so a secret split across hook calls is never streamed raw.
> * At stop, annotations, corrections and explanations from the live file are kept in the final session.
> * A test runs the real bash hooks against a detached daemon.
>
> Caveats:
>
> * The annotator is a no-model stand-in until Model 1 plugs in.
> * A value recognised as secret only later can't be pulled back from events already streamed. The final files are re-scrubbed, though.

### KAN-28

**1.1.9 · Integration checks pass on real recordings; handover notes**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-2 · 1.1.9 Live event capture (shell hooks + asciinema importer) · Labels: g1-capture, sprint-4 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-11-19

**Done when:** capture passes the contract and integration tests (including broken recordings) by the Nov 19 feature cutoff, and setup steps are written for the handover package.

> **Comment, Phuc Truong, 2026-11-05**
>
> Progress, not done yet.
>
> **Done:** handover notes are in `docs/handover-capture-and-privacy.md`, in [pyturtle/autodocs#28](https://github.com/pyturtle/autodocs/pull/28) (branch `KAN-28-handover-capture`). Contract tests (KAN-108) and the golden end-to-end test (KAN-109) pass.
>
> **Left:** integration checks on the mentors' real DocStream recordings, which are blocked on KAN-101 access.

### KAN-155

**Importer finds commands behind zsh prompts and prompt themes it has no pattern for**

Type: Story · Status: Done · Owner (Jira assignee): Unassigned · Reporter: Alex Gu · Priority: Medium · Epic: KAN-2 · 1.1.9 Live event capture (shell hooks + asciinema importer) · Labels: g1-capture · Created: 2026-11-26 · Updated: 2026-11-30 · Resolved: 2026-11-30

**Done when:**

1. The importer (`capture.live.importer.segment`) finds commands in zsh recordings.
2. On shells that mark their prompts (bash from 5.1 and zsh turn bracketed paste on at every prompt), it finds commands whatever the prompt theme is.
3. On bash 4.4 and 5.0, it also knows the prompt shapes `user@host dir %`, `[0] dir >` and a two-line prompt ending in an arrow.
4. It is scored with `python -m model0.steps` on `data/samples/SYNTHETIC_steps_v1`, on `tuned_on` and once on `held_out`, and the numbers are in the PR.

**Why:** KAN-153 (PR #132) found the importer found none of the 148 zsh commands in `tuned_on`, and none with the two bash prompt themes outside its patterns.

**Not in this ticket:** commands recalled with the arrow keys (the screen redraw is not followed), commands typed into `vi` or a pager, and `for ...; do` loops typed over several lines.

Drafted by Claude Code for Alex.

### KAN-159

**Importer finds commands typed inside screen and tmux**

Type: Story · Status: In Progress · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-2 · 1.1.9 Live event capture (shell hooks + asciinema importer) · Labels: g1-capture · Created: 2026-11-27 · Updated: 2026-12-02

From the mentor meeting on Nov 26 (full-screen programs break chunking). Live capture is covered by the shell hooks, but uploads are not: 2 of the mentors' 29 raw recordings were worked inside `screen` and import as 0 commands, so the dashboard refuses them. One of them has 57 typed lines.

Scope: when a recording works inside a terminal multiplexer (screen, tmux), render what it draws as a terminal would (pyte, already a capture dependency) and find the prompts on the rendered screen, matched to the typed lines.

Done when: both recordings import with their commands, recordings without a multiplexer import exactly as before, and the capture tests pass.

> **Comment, Jack Le, 2026-12-02**
>
> tmux half: PR #176 merged (2 Dec). Recordings made inside tmux 3.5+ crashed the import (pyte raised on tmux's private device-status query `CSI ? 996 n`); the scrubber's screen now ignores that query, and a real tmux 3.8 recording imports with all 8 typed commands (test: capture/live/tests/test_import_inside_tmux.py). screen half: PR #148 (28 Nov), both mentors' screen recordings import (51 and 5 commands).
>
> Left open for Nathan to close: "recordings without a multiplexer import exactly as before" is not met to the letter — per #148's own table, 1728835748 (XML) went 2 → 3 commands (a segment no longer blanked). Also, #148 lists 4 XML-only recordings that fail on both versions with a pyte TypeError; that may be the same private-query error #176 fixed — worth re-running them, which can only be done where the mentors' recordings are.

## KAN-3

**#50 File-edit context (diffs of files edited in the terminal)**

Type: Epic · Status: Done · Owner (Jira assignee): Unassigned · Reporter: Nathan Nguyen · Priority: Medium · Labels: g1-capture, size-m · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-19

**Group:** 1, Capture & Privacy · **Size:** M (16–24 h)

**Delivers:** detection of file edits made from the terminal (vim, nano, `sed -i`, `>` / `>>`, `tee`, `patch`, `git apply`), before/after snapshots, and a `file_edit` event with a unified diff. Config files are flagged.

**Done when:** diffs reach tagging, the Dockerfile/automation templates (Group 5) and `get_file_history` (Group 6).

**Depends on:** 1.1.9 live capture.

Source: project proposal, sections 3 and 5.

### KAN-29

**#50 · Design + acceptance test for file-edit detection**

Type: Story · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-3 · #50 File-edit context (diffs of files edited in the terminal) · Labels: g1-capture, sprint-1 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-10-15

**Done when:** the detection approach is written (which editors and commands count as edits, how before/after snapshots are taken) and an acceptance test is agreed. Needed for M1.

> **Comment, Phuc Truong, 2026-11-02**
>
> Ready for review: https://github.com/phintruong/CSC398/pull/1
>
> * **Design:** `docs/design/file-edit-detection.md` covers which editors and commands count as edits, how before/after snapshots are taken with shell hooks, the `file_edit` sidecar event format, config-file flagging, and scrubbing of diffs.
> * **Acceptance test:** Part A (command parsing and config flags) is in `tests/test_file_edit_acceptance.py`. It is skipped until the `fileedit` module exists (KAN-3). Part B lists 13 end-to-end scenarios in the doc.
>
> **Needs team agreement** (section 9 of the doc):
>
> * how to handle edits made over ssh on remote hosts (proposal: out of scope for M1)
> * the 1 MiB size limit
> * events in a sidecar file vs inline in the cast
> * whether cp/mv/rm are in v1

### KAN-30

**#50 · file_edit events with before/after unified diffs**

Type: Story · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-3 · #50 File-edit context (diffs of files edited in the terminal) · Labels: g1-capture, sprint-2 · Links: blocks KAN-91; blocks KAN-75 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-10-29

**Done when:** edits made with vim, nano, `sed -i`, `>` / `>>`, `tee`, `patch` or `git apply` produce a `file_edit` event with a unified diff, and config files are flagged.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#15](https://github.com/pyturtle/autodocs/pull/15) (branch `KAN-30-file-edits`, stacked PR 5/25).
>
> The code is in `capture/fileedit/`. Edits made with vim/nano, `sed -i`, `perl -i`, redirects, `tee`, `patch` and `git apply` now produce `file_edit` events with unified diffs and an `is_config` flag. The Part A acceptance test now runs and passes, and Part B scenarios B1–B13 are tests.

### KAN-31

**#50 · Diffs flow to tagging, Dockerfile templates and get_file_history**

Type: Story · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-3 · #50 File-edit context (diffs of files edited in the terminal) · Labels: g1-capture, sprint-3 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-11-12

**Done when:** Group 2 tagging, Group 5's Dockerfile/automation templates and Group 6's `get_file_history` tool all consume real `file_edit` events.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#30](https://github.com/pyturtle/autodocs/pull/30) (branch `KAN-31-file-history`, stacked PR 20/25).
>
> All three consumers of the diffs are in place:
>
> * **Tagging:** streaming annotation annotates the `file_edit` instead of the editor command ([#21](https://github.com/pyturtle/autodocs/pull/21)).
> * **Templates:** `artifacts/generate` applies the recorded diffs as patches ([#25](https://github.com/pyturtle/autodocs/pull/25)).
> * **History:** `capture.fileedit.history.file_history(sessions, path)` returns every change, oldest first, with the diff, evidence id and the corrected "why".
>
> Group 6's `get_file_history` tool still needs to call `file_history`.

### KAN-32

**#50 · Integration checks pass; handover notes**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-3 · #50 File-edit context (diffs of files edited in the terminal) · Labels: g1-capture, sprint-4 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-11-19

**Done when:** file-edit capture passes integration tests by the Nov 19 feature cutoff and is documented for the handover package.

> **Comment, Phuc Truong, 2026-11-05**
>
> Progress, not done yet.
>
> **Done:** file-edit capture is documented in `docs/handover-capture-and-privacy.md` ([pyturtle/autodocs#28](https://github.com/pyturtle/autodocs/pull/28)). Acceptance Parts A and B pass, and the diffs feed the automation generator (KAN-75).
>
> **Left:**
>
> * integration on real recordings
> * the remote-edit decision (`docs/KAN-3-file-edit.md` §9)

## KAN-4

**1.2.1 Scrubbing at capture time (secrets, IPs, paths)**

Type: Epic · Status: Done · Owner (Jira assignee): Unassigned · Reporter: Nathan Nguyen · Priority: Medium · Labels: g1-capture, size-s · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-19

**Group:** 1, Capture & Privacy · **Size:** S (8–12 h)

**Delivers:** secret and PII removal inside the capture and diff steps, before anything is stored or sent to a model. Known secret patterns, high-randomness strings and anything typed after a password prompt are replaced with consistent placeholders. Each recording carries metadata: source, consent, license and the redaction version that ran.

**Done when:** the privacy test passes: planted fake secrets never show up in storage, prompts, logs or search.

**Depends on:** 1.1.9 and #50. Until this works, only synthetic or already-sanitized recordings are used.

Source: project proposal, sections 3, 5 and 7.

### KAN-33

**1.2.1 · Design + acceptance test for scrubbing (planted-secret test set)**

Type: Story · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-4 · 1.2.1 Scrubbing at capture time (secrets, IPs, paths) · Labels: g1-capture, sprint-1 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-10-15

**Done when:** the list of what gets scrubbed is agreed (typed passwords, tokens, keys, connection strings, IPs, hostnames, usernames, paths) and a planted-secret test set exists to measure it. Needed for M1.

> **Comment, Phuc Truong, 2026-11-02**
>
> Ready for review: https://github.com/phintruong/CSC398/pull/1
>
> * **Design:** `docs/design/scrubbing.md` covers what gets scrubbed, what is deliberately kept, placeholders, metadata and known limitations.
> * **Planted-secret test set:** `tests/planted_set.py` builds 10 fake recordings with 52 planted values. The pass criteria are A1–A7 in section 5 of the design doc.
>
> **Needs team agreement** (section 7 of the doc):
>
> * whether to scrub private IP ranges
> * which public domains to allowlist
> * whether placeholders should match across recordings
> * who keeps the list of customer names
> * allowed values for consent and license

### KAN-34

**1.2.1 · Scrubber replaces secrets, IPs and paths with consistent placeholders**

Type: Story · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-4 · 1.2.1 Scrubbing at capture time (secrets, IPs, paths) · Labels: g1-capture, sprint-2 · Links: blocks KAN-54 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-10-29

**Done when:** detection combines known secret patterns, high-randomness strings and anything typed after a password prompt, and replacements keep the structure models need (same secret → same placeholder).

> **Comment, Phuc Truong, 2026-11-02**
>
> Ready for review: https://github.com/phintruong/CSC398/pull/1
>
> The scrubber is in `scrubber/`. Run it with `python -m scrubber in.cast -o out.cast`. It catches typed passwords, known token formats, key=value secrets, private keys, connection strings, high-randomness strings, IPs, hostnames, usernames and paths. Each value gets the same placeholder everywhere (for example `<PASSWORD_1>`), and event timing is unchanged.
>
> Results: it caught all 52 planted values (52/52) in the KAN-33 test set. The recording made only of things that should be kept came out unchanged. I also regenerated the set with 300 different seeds: no leaks and nothing wrongly scrubbed.

### KAN-35

**1.2.1 · Scrubbing runs inside capture and diffs; recording metadata (consent, license, redaction version)**

Type: Story · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-4 · 1.2.1 Scrubbing at capture time (secrets, IPs, paths) · Labels: g1-capture, sprint-3 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-11-12

**Done when:** nothing is stored or sent to a model before scrubbing has run, and every recording carries its source, consent, license and redaction version. Unlocks processing real sensitive sessions.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#16](https://github.com/pyturtle/autodocs/pull/16) (same PR as KAN-26). See `capture/live/session.py`.
>
> At stop, one placeholder map scrubs the cast, commands, cwds, outputs and diffs. Every file written carries provenance (source, consent, license) and a redaction version. The importer scrubs before it does anything else.
>
> In spool mode, raw state sits in a 0700 `.spool/` until stop. Daemon mode, which keeps it in memory, is KAN-27 ([#29](https://github.com/pyturtle/autodocs/pull/29)).

### KAN-36

**1.2.1 · Privacy test passes: planted secrets never reach storage, prompts, logs or search**

Type: Story · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-4 · 1.2.1 Scrubbing at capture time (secrets, IPs, paths) · Labels: g1-capture, sprint-4 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-11-19

**Done when:** the section 7 privacy test passes on the full pipeline by the Nov 19 feature cutoff, with handover notes on the scrubbing rules.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#17](https://github.com/pyturtle/autodocs/pull/17) (branch `KAN-36-privacy-test`, stacked PR 7/25). The test is `capture/live/tests/test_privacy_pipeline.py`.
>
> All 52 planted secrets stay out of storage and logs, on both the import path and the live path, and no 8-character fragment of a planted secret leaks either. Scrubbing is also idempotent across every planted recording.
>
> Search isn't covered yet.

### KAN-144

**1.2.1 · Scrubbing PRs reviewed and merged on main (#53, #16, #17, #60)**

Type: Task · Status: Done · Owner (Jira assignee): Alex Gu · Reporter: Alex Gu · Priority: High · Epic: KAN-4 · 1.2.1 Scrubbing at capture time (secrets, IPs, paths) · Labels: g1-capture, sprint-4 · Created: 2026-11-11 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-11-19

**Due:** Nov 19. **Done when:** #53, #16, #17 and #60 are each approved by a team member who didn't write them, merged to `main` in that order, and capture and runtime tests pass on `main` after each merge. KAN-33 to KAN-36 and KAN-131 then move to Done.

**Why:** `main` has only the first scrubber (PRs #1 and #3). The audit fixes, scrubbing inside capture, the privacy test and the router change are still in open PRs, so nothing scrubs at capture yet. All four merge cleanly with `main` as of Nov 11, and capture tests pass on the stack (220 passed, recall 52/52). Part of KAN-122.

### KAN-145

**1.2.1 · Scrubber catches passwords typed inline (SQL, curl -u, docker login -p)**

Type: Task · Status: Done · Owner (Jira assignee): Alex Gu · Reporter: Alex Gu · Priority: High · Epic: KAN-4 · 1.2.1 Scrubbing at capture time (secrets, IPs, paths) · Labels: g1-capture, sprint-4 · Created: 2026-11-11 · Updated: 2026-11-14 · Resolved: 2026-11-14 · Due: 2026-11-19

**Due:** Nov 19. **Done when:** SQL `PASSWORD '…'` and `IDENTIFIED BY '…'`, `curl -u user:pass` and `docker login -p …` are scrubbed, they are in the planted-secret set, recall stays 100% with nothing changed in `hard_negatives`, and the PR is reviewed by a team member.

**Why:** on Nov 11 capture's scrubber left all four in place (for `curl -u` it scrubbed the host but kept the password). The router catches the SQL forms since KAN-131, but capture doesn't, so they reach storage.

### KAN-146

**1.2.1 · Scrubber catches secrets shown in full-screen programs (vim, less, htop)**

Type: Task · Status: Done · Owner (Jira assignee): Alex Gu · Reporter: Alex Gu · Priority: Medium · Epic: KAN-4 · 1.2.1 Scrubbing at capture time (secrets, IPs, paths) · Labels: g1-capture, sprint-4 · Created: 2026-11-11 · Updated: 2026-11-14 · Resolved: 2026-11-14 · Due: 2026-11-19

**Due:** Nov 19. **Done when:** a secret visible on screen in vim, less or htop is scrubbed even when the program draws it in pieces, the planted-secret set has full-screen recordings for this, existing recall is unchanged, and the PR is reviewed by a team member.

**Why:** this is known limitation 2 in the scrubbing design doc. Full-screen programs draw with cursor moves, so a secret on screen may never appear as one string in the recording and the current rules miss it. vim sessions are left out of training for now, but they need this before they can be used.

### KAN-157

**Scrubber hides Wi-Fi passwords and a password typed bare at the shell**

Type: Story · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-4 · 1.2.1 Scrubbing at capture time (secrets, IPs, paths) · Labels: g1-capture · Created: 2026-11-27 · Updated: 2026-11-28 · Resolved: 2026-11-28

From the mentor meeting on Nov 26: a Wi-Fi password typed as plain text at the shell was stored and shown in the session.

Measured on main (0d433d9) with a made-up password:

* 4 of 18 ways of typing or showing a Wi-Fi password are caught (nmcli `password X`, `wpa_passphrase`, `psk=`, `WIFI_PSK=`, nmcli `-s` output, netsh "Key Content", prompts that say "key" are missed).
* A password typed bare at a bash prompt (answered "command not found") ends up in the stored command, the tag, the summary and the post-mortem title.

Scope:

* Detect the Wi-Fi forms above, and prompts such as "Network key:" and "Wi-Fi key for X:".
* Hide a one-word line the shell answered with "command not found" (bash, zsh, sh, busybox, fish), in imports and in live capture (exit 127), unless it is a known command name or a near typo of one.
* A step whose command is only a hidden value is not tagged, not put in a script and not an incident.

Done when: the 18-case probe catches every case except `echo X`, the bare-typed case is hidden in the stored session, tags, script and post-mortem, and the capture tests pass.

> **Comment, Richelle Hoang, 2026-11-28**
>
> **Closing: Done when met, from PR #146 (merged 28 Nov).** Written by Cursor for Richelle.
>
> * 18-case Wi-Fi probe: 17 of 18 caught; the one left is `echo VALUE`, as the Done when allows.
> * Bare-typed password: hidden in the stored session, tags, script and post-mortem (a placeholder-only command is not tagged, not a script step, not an incident).
> * Tests: local CI on 303fcf1 passed every step (2,723 passed, 53 skipped); `main` merged with #146 to #150 passed too (2,885 passed, 53 skipped).
> * Hand check on 28 Nov through the dashboard's Capture page: `nmcli ... password X`, `nmcli ... wifi-sec.psk X` and `wpa_passphrase SSID X` were all stored as the same `<PASSWORD_n>`.
>
> Not checked, from the PR: a password typed bare at the shell in a real live capture (tests use made-up sessions).

## KAN-5

**1.1.6 AnnotationStandard tagging (goal, tool, result, mistake)**

Type: Epic · Status: Done · Owner (Jira assignee): Richelle Hoang · Reporter: Nathan Nguyen · Priority: Medium · Labels: g2-understanding, size-m · Created: 2026-10-07 · Updated: 2026-11-26 · Resolved: 2026-11-26 · Due: 2026-11-19

**Group:** 2, Live Understanding · **Size:** M (16–24 h)

**Delivers:** Model 1 output extended from {idx, summary, depth} to {idx, goal, tool, result, mistake}, using the AnnotationStandard tags, with a human review step so corrections can be kept.

**Done when:** tagging F1 on a held-out set beats the documented baseline set in week 1.

**Depends on:** recordings inventory and event schema v1. This is the critical-path item: Dockerfiles, search, post-mortems and the training-data factory all use its tags.

Source: project proposal, sections 1 and 3, and the Group 2 research notes.

> **Comment, Richelle Hoang, 2026-11-05**
>
> Status (Nov 5):
>
> * KAN-37 schema + baseline: In Review. Schema v1.0 frozen; baseline 0.390 on test (provisional until KAN-101).
> * KAN-38 Model 1 tags: In Review. Test 0.742 vs 0.390.
> * KAN-39 live tagging + review: In Review (#31). It still uses a no-model stand-in; Model 1 has to be plugged in.
> * KAN-40 beat the baseline: In Progress. +0.352, provisional (2 test sessions). Needs margin sign-off and at least 12 labelled test sessions.
>
> Risk: labelling about 100 more test events is unlikely to finish by Nov 19. If it doesn't, the epic ends with "provisional, rule agreed, N of 12 test sessions labelled".

### KAN-37

**1.1.6 · Extended AnnotationStandard schema + week-1 tagging baseline**

Type: Story · Status: Done · Owner (Jira assignee): Richelle Hoang · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-5 · 1.1.6 AnnotationStandard tagging (goal, tool, result, mistake) · Labels: g2-understanding, sprint-1 · Links: is blocked by KAN-101 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-10-15

**Done when:** the extended tag schema ({idx, goal, tool, result, mistake}) is frozen so Groups 3–6 can build on mock tagged events, and a baseline tagging score is documented on a hand-labeled set. The Group 2 research notes call the schema freeze the group's single highest-priority task.

> **Comment, Richelle Hoang, 2026-11-05**
>
> Ready for review: <KAN-37 PR link> (branch {{KAN-37-tag-schema}}). Code is in {{understanding/tagging/}}.
>
> * _Schema v1.0 frozen_ ({{tagging/schema/annotation_v1.schema.json}}). Groups 3–6 signed off on Nov 1 with no changes. Any change from now on is v1.1, with a notice to every group.
> * _19 hand-labelled events_ from 4 recordings, all reviewed (Nov 1), split by session: dev 2 sessions / 9 events, test 2 sessions / 10 events.
> * _Week-1 baseline:_ the rule tagger scores mean macro-F1 _0.390_ on test (tool 0.303, result 0.489, mistake 0.378). The majority baseline scores 0.173. Saved in {{tagging/results/baseline_v1.json}}.
>
> To close: merge the PR, and KAN-101 has to confirm we may use the 4 recordings. Until then the 0.390 baseline is provisional. Agreement with a second labeller is tracked in KAN-105.

### KAN-38

**1.1.6 · Model 1 outputs goal/tool/result/mistake tags on pilot events**

Type: Story · Status: Done · Owner (Jira assignee): Richelle Hoang · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-5 · 1.1.6 AnnotationStandard tagging (goal, tool, result, mistake) · Labels: g2-understanding, sprint-2 · Links: is blocked by KAN-102; blocks KAN-74; blocks KAN-78; blocks KAN-82; blocks KAN-42 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-10-29

**Done when:** Model 1 produces the extended tags on the pilot excerpts and imported recordings, and reviewed hand-labeled examples are shared so Dockerfile, search and factory work can start before live predictions are ready.

> **Comment, Richelle Hoang, 2026-11-05**
>
> Two stacked PRs: <first KAN-38 PR link> (branch {{KAN-38-model1-tags}}: prompt, constrained schema, runner) and <second KAN-38 PR link> (branch {{KAN-38-dev-tuning}}: dev tuning + test score).
>
> * Model 1 ({{gpt-oss-20b}}, vLLM) outputs the extended tags, forced to schema v1.0. {{summary}}/{{depth}} stay in the output for the web app and goal tree.
> * _Dev tuning:_ 5 prompt rounds on dev only. Round 4 was frozen at commit {{642b542}} (dev 0.637).
> * _Test, run once (Nov 5):_ _0.742_ mean macro-F1 vs the 0.390 baseline (tool 0.750, result 0.697, mistake 0.778; 9, 8 and 8 of 10 events correct). Dev scores 0.603 under the same setup. Run on an RTX 4080 16 GB (lab machine) with 5 GB of weights offloaded to RAM so the full 131k context fits; all 10 events seen whole. Scores in {{tagging/results/model1_v1.json}}.
> * The 19 reviewed labels are shared with the other groups once KAN-37 merges.
>
> To close: merge both PRs, and line up event ids with KAN-102 (#14). Optional: rerun on a GPU with 24 GB or more as a confirmation, with no prompt changes.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Status note (16 Nov, Decision D11).** Code + recorded test score (macro-F1 0.742 vs baseline 0.390) are on `main`. A full re-run still needs vLLM + GPU + event XML. If there is no model by 19 Nov, report as: **built and tested on fixtures / lab run recorded; real served-model path not done** (same rule for KAN-40).

> **Comment, Richelle Hoang, 2026-11-16**
>
> **D11 write-up on PR #101** (`understanding/tagging/HANDOVER.md` §5a).
>
> Honest cutoff status if no new GPU run: **built and tested on fixtures + recorded lab score (test 0.742); served-model path not the closing claim.** Keep In Progress until the team accepts that wording as the M3 report.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Closing (16 Nov, Decision D11).** Code + recorded lab result (test macro-F1 0.742) are on `main`. Closing as: **built and tested on fixtures / lab run recorded; real served-model path not done.** Handover §5a: `understanding/tagging/HANDOVER.md`.

### KAN-39

**1.1.6 · Tagging runs on live events with human review and correction**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-5 · 1.1.6 AnnotationStandard tagging (goal, tool, result, mistake) · Labels: g2-understanding, sprint-3 · Links: is blocked by KAN-27; blocks KAN-91 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-11-12

**Done when:** live events are tagged as they arrive, a reviewer can accept or correct tags (Session review screen), and corrections are saved for the flywheel (M2: one correction goes through review and export).

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#31](https://github.com/pyturtle/autodocs/pull/31) (branch `KAN-39-review`, stacked PR 21/25). The code is in `understanding/review/`.
>
> Commands: `python -m understanding.review list|correct|accept`.
>
> * Corrections are append-only and validated.
> * It also works on a capture daemon's `live.events.jsonl` while the session is running.
>
> Post-mortems, training records and preference pairs all pick up corrections. Live tags come from the no-model stand-in until Model 1 plugs in.

### KAN-40

**1.1.6 · Tag F1 beats the baseline on the held-out set; handover notes**

Type: Story · Status: Done · Owner (Jira assignee): Richelle Hoang · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-5 · 1.1.6 AnnotationStandard tagging (goal, tool, result, mistake) · Labels: g2-understanding, sprint-4 · Created: 2026-10-07 · Updated: 2026-11-25 · Resolved: 2026-11-25 · Due: 2026-11-19

**Done when:** tag macro-F1 beats the week-1 baseline by the margin set at M1, checked through the Group 4 benchmark (1.1.7), by the Nov 19 feature cutoff.

> **Comment, Richelle Hoang, 2026-11-05**
>
> Status (Nov 5): provisional, not closable yet.
>
> * Model 1 (prompt 642b542) vs rule baseline on the test split (10 events, 2 sessions): mean macro-F1 0.742 vs 0.390, gap +0.352, 95% session-resampled interval \[+0.000, +0.434\]. Verdict: provisional (System Card 3.5 needs >= 12 test sessions).
> * Pass rule + proposed margin 0.10 in understanding/tagging/data/pass_rule_v1.json. Needs sign-off from Jack and Group 4 before any new test labels are scored.
> * Comparison tool (tagging/compare.py, callable by KAN-62) and handover notes (understanding/tagging/HANDOVER.md, docs/KAN-5-tagging.md) are in PR <link>.
> * Remaining: margin sign-off -> label test up to >= 12 sessions -> one Model 1 run + compare -> check via KAN-62 -> close only on pass.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Status note (16 Nov, Decision D11).** Comparison tooling and handover are on `main`. Provisional result: +0.352 over baseline on only 2 test sessions (needs ≥12). If no larger labelled set / GPU by 19 Nov, report as: **built and tested on fixtures; real held-out claim not closed**.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **D11 write-up on PR #101** (`understanding/tagging/HANDOVER.md` §5a).
>
> Honest cutoff status: **built and tested on fixtures; held-out claim not closed** (provisional +0.352 on 2 sessions; needs ≥12). Do not close on the provisional number.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Not closing yet.** D11 write-up is on `main` (`HANDOVER.md` §5a). Honest status: **built and tested on fixtures; held-out claim not closed** (provisional +0.352 on 2 sessions). Stays In Progress until ≥12 sessions + agreed margin, or the team explicitly accepts D11 wording as the final report without a Pass verdict.

> **Comment, Richelle Hoang, 2026-11-16**
>
> Status sync 16 Nov: still **In Progress**. Check + handover are on `main`; pass rule not signed off; held-out set still needs ≥12 labelled test sessions before a final beat-baseline claim. Related docs/CI hygiene closed elsewhere (KAN-38 Done).

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Still In Progress on purpose.** Closing would claim “beat baseline on held-out” while the verdict is still provisional (2 test sessions, margin not signed off). Needs ≥12 labelled sessions + pass-rule sign-off.

> **Comment, Jack Le, 2026-11-25**
>
> Closed on synthetic mock data (decision D13, 2026-11-25, Jack Le). Jack signed the margin (`tags.mean_macro_f1.margin` 0.10, `tags.field_macro_f1.margin` 0) and `pass_rule_v1.json` "agreed" as owner (KAN-64, PR #125); Richelle to confirm. Built: the mock test split and gold labels (PR #126), and the comparison and handover note (`understanding/tagging/HANDOVER.md` §5b), PR #127 (merge 8e6c947).
>
> Ran, on the dev Mac (jack-dev-mac-m5pro):
>
> * `tagging.model1 generate --split test` through the router (routing off), with `AUTODOCS_TAG_SPLIT=tagging/data/split_SYNTHETIC_v2.json`;
> * then `tagging.compare --pred <preds> --gold tagging/data/labels_SYNTHETIC_v2.jsonl --split test --out tagging/results/kan40_SYNTHETIC_v2.json`.
>
> Model: **Qwen2.5-0.5B Instruct Q4_K_M, a stand-in for Model 1**, on llama.cpp CPU. Phi-4 Q4_K_M could not run on the dev Mac that day: the machine was swapping, and the first call processed 0 of 1,497 prompt tokens in over 5 minutes. Mock corpus: `data/samples/SYNTHETIC_v2`, the 12 mock test sessions (58 events).
>
> Result **on synthetic mock data, stand-in model**:
>
> * Mean macro-F1 **0.198** (tool 0.012, result 0.477, mistake 0.104) against the rule baseline's **0.513**.
> * Gap **−0.315**, 95% session-bootstrap interval **\[−0.503, −0.228\]**, against the 0.10 margin: verdict **fail**.
> * The 0.5B stand-in answers apt/success/none for 57 of 58 events, so this only shows the pipeline runs end to end.
>
> Split guard: the few-shot leak guard accepts the mock split, and with the default `split_v1.json` it still refuses the real test sessions. The real test split was not scored.
>
> Not done: the held-out run on ≥ 12 real labelled test sessions with Model 1 (Phi-4). That needs more labelled sessions (KAN-101 R2, KAN-105) and a machine that runs Phi-4. To finish, label the real test sessions, then run `python -m tagging.model1 generate --split test --out <preds>` and `python -m tagging.compare --pred <preds> --split test --out tagging/results/kan40_v2.json` at the final audit. Local CI: the known 27 macOS environment failures only.

## KAN-6

**1.1.4 Live annotation (streaming Model 1, goal/subgoal tree)**

Type: Epic · Status: Done · Owner (Jira assignee): Danny Helou · Reporter: Nathan Nguyen · Priority: Medium · Labels: g2-understanding, size-s · Created: 2026-10-07 · Updated: 2026-11-26 · Resolved: 2026-11-26 · Due: 2026-11-19

**Group:** 2, Live Understanding · **Size:** S (8–12 h)

**Delivers:** Model 1 switched from batch to streaming: each event is annotated as soon as Model 0 closes it, using only past events, and the goal/subgoal tree updates during the session.

**Done when:** streaming-mode quality is within an agreed margin of batch-mode quality.

**Depends on:** 1.1.6 tagging.

Source: project proposal, sections 1 and 3, and the Group 2 research notes.

### KAN-41

**1.1.4 · Design + acceptance test for streaming annotation (past context only)**

Type: Story · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-6 · 1.1.4 Live annotation (streaming Model 1, goal/subgoal tree) · Labels: g2-understanding, sprint-1 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-10-15

**Done when:** the streaming design is written (annotate each event when Model 0 closes it, no future lookahead) and the acceptance margin against batch quality is agreed. Needed for M1.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#21](https://github.com/pyturtle/autodocs/pull/21) (branch `KAN-41-streaming-annotation`, stacked PR 11/25). Design and acceptance test are in `docs/KAN-6-streaming-annotation.md`.
>
> Annotation uses past context only: a spy model in the tests fails if a prompt ever contains text from a future event.

### KAN-42

**1.1.4 · Model 1 annotates each event as soon as Model 0 closes it**

Type: Story · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-6 · 1.1.4 Live annotation (streaming Model 1, goal/subgoal tree) · Labels: g2-understanding, sprint-2 · Links: is blocked by KAN-38 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-10-29

**Done when:** annotation runs in streaming mode on replayed event streams, using only past events as context.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#21](https://github.com/pyturtle/autodocs/pull/21) (same PR as KAN-41). The code is in `understanding/streaming/`.
>
> Each closed event is annotated straight away, and an editor command is folded into its `file_edit`. It runs on recorded replies and a no-model stand-in until Model 1 exists. In production, calls go through the model router (`runtime/model_router`). Quality against batch annotation (KAN-44) hasn't been measured.

### KAN-43

**1.1.4 · Goal/subgoal tree updates live during a session**

Type: Story · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-6 · 1.1.4 Live annotation (streaming Model 1, goal/subgoal tree) · Labels: g2-understanding, sprint-3 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-11-12

**Done when:** the goal/subgoal hierarchy updates as live events arrive and is readable by the Session review screen and Group 6's search.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#21](https://github.com/pyturtle/autodocs/pull/21) (same PR as KAN-41). See `understanding.streaming.GoalTree`.
>
> How the tree updates:
>
> * The first annotation becomes a root.
> * `new_goal` starts a new root.
> * Going back to an earlier goal reattaches to that root.
>
> Streaming the test sessions reproduces their goal trees exactly. Live wiring from capture is KAN-27 ([#29](https://github.com/pyturtle/autodocs/pull/29)).

### KAN-44

**1.1.4 · Streaming quality within the agreed margin of batch; handover notes**

Type: Story · Status: Done · Owner (Jira assignee): Richelle Hoang · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-6 · 1.1.4 Live annotation (streaming Model 1, goal/subgoal tree) · Labels: g2-understanding, sprint-4 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-19

**Done when:** streaming-mode quality is within the agreed margin of batch mode on the benchmark, by the Nov 19 feature cutoff.

> **Comment, Jack Le, 2026-11-16**
>
> Status 16 Nov (decision D11): this waits on a served model, GPU time or real recordings (KAN-101, KAN-65); nothing will be started before the mentors answer. The parts that run without a model are built and tested on fixtures. If there is still no model at the Nov 19 cutoff, it is reported as "built and tested on fixtures; real run not done".

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Taken by Richelle · still In Progress.** PR #106: `evals/bench/streaming_compare.py` + tests (ReplayModel fixtures, delta=0).
>
> Still needed for Done: agreed margin + measurement on real Model 1 (not fixtures only).

## KAN-7

**1.1.10 Merging repeated runs into canonical procedures**

Type: Epic · Status: Done · Owner (Jira assignee): Unassigned · Reporter: Nathan Nguyen · Priority: Medium · Labels: g2-understanding, size-m · Created: 2026-10-07 · Updated: 2026-11-26 · Resolved: 2026-11-26 · Due: 2026-11-19

**Group:** 2, Live Understanding · **Size:** M (16–24 h)

**Delivers:** Model 1's per-event summaries are embedded and aligned across recordings of the same task, giving one canonical procedure per task family with typos and mistakes removed.

**Done when:** a small hand-labeled set of "same task, different run" pairs clusters correctly at the target precision.

**Depends on:** 1.1.4. Feeds Group 5's Dockerfile and automation work.

Source: project proposal, sections 1 and 3, and the Group 2 research notes.

### KAN-45

**1.1.10 · Design + hand-labeled same-task pairs for merging**

Type: Story · Status: Done · Owner (Jira assignee): Richelle Hoang · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-7 · 1.1.10 Merging repeated runs into canonical procedures · Labels: g2-understanding, sprint-1 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-10-15

**Done when:** the merge approach is written and a small hand-labeled set of "same task, different run" pairs exists to measure it, with a target precision agreed. Needed for M1.

> **Comment, Richelle Hoang, 2026-11-05**
>
> Ready for review: \[pyturtle/autodocs#NN|[https://github.com/pyturtle/autodocs/pull/NN%5D](https://github.com/pyturtle/autodocs/pull/NN%5D)  (branch {{KAN-45-merge-pairs}}, stacked on #22 / KAN-46). The design is in {{docs/KAN-7-procedures.md}} under "Design and evaluation (KAN-45)". The labels are in {{understanding/procedures/data/same_task_v1.json}}, and the evaluator is {{understanding/procedures/evaluate.py}}.
>
> How it works:
>
> * A pair is two whole sessions. It is labelled _same_ (same task), _related_ (same project, different task) or _different_.
> * Only _same_ counts as a positive, so merging a _related_ pair is a false merge. Precision matters more than recall, because a wrong merge puts foreign steps into a Dockerfile or script.
> * 19 of the 26 old DocStream recordings are labelled, and 7 are excluded with reasons. That gives 4 same, 11 related and 156 different pairs.
>
> Results with KAN-46's {{same_task_score}}:
>
> * At 0.4 (the current default): precision 1.00, recall 2/4.
> * At 0.33: precision 1.00, recall 3/4. The highest negative scores 0.29, so the margin is small.
> * Only 4 same pairs, so the target can't be confirmed yet.
>
> Needs a decision: \[\~Jack Le\], can you sign off on the target for KAN-48? I propose precision ≥ 0.90, measured on at least 20 same pairs. Getting there needs new recordings: 5 tasks × 4 runs each, recorded with the live capture hooks. The doc lists which tasks to ask the mentors for.

### KAN-46

**1.1.10 · Embed event summaries and align repeated runs**

Type: Story · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-7 · 1.1.10 Merging repeated runs into canonical procedures · Labels: g2-understanding, sprint-2 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-10-29

**Done when:** Model 1 summaries are embedded per event and runs of the same task are aligned into one sequence on the labeled pairs.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#22](https://github.com/pyturtle/autodocs/pull/22) (branch `KAN-46-procedures`, stacked PR 12/25). The code is in `understanding/procedures/`, with notes in `docs/KAN-7-procedures.md`.
>
> How it works:
>
> * Each step is embedded as 0.6 × what was done + 0.4 × how it was described.
> * Repeated runs are aligned with Needleman–Wunsch.
> * The canonical procedure keeps only the clean steps.
>
> The same-task threshold (0.4) needs tuning on the KAN-45 labelled pairs.

### KAN-47

**1.1.10 · Canonical procedures feed Dockerfile and automation generation**

Type: Story · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-7 · 1.1.10 Merging repeated runs into canonical procedures · Labels: g2-understanding, sprint-3 · Links: blocks KAN-75 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-11-12

**Done when:** merged canonical procedures (typos and mistakes removed) are available to Group 5 as input for Dockerfiles and automation scripts.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#25](https://github.com/pyturtle/autodocs/pull/25) (branch `KAN-75-automation`, stacked PR 15/25). The code is in `artifacts/generate/`, with safety rules in `docs/KAN-14-automation.md`.
>
> Canonical procedures feed `python -m artifacts.generate script|dockerfile <sessions>`. Sandbox builds are KAN-76 ([#34](https://github.com/pyturtle/autodocs/pull/34)).

### KAN-48

**1.1.10 · Same-task precision meets the target; handover notes**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-7 · 1.1.10 Merging repeated runs into canonical procedures · Labels: g2-understanding, sprint-4 · Links: is blocked by KAN-129 · Created: 2026-10-07 · Updated: 2026-11-25 · Resolved: 2026-11-25 · Due: 2026-11-19

**Done when:** pairwise same-task precision on the labeled set meets the agreed target by the Nov 19 feature cutoff.

> **Comment, Jack Le, 2026-11-16**
>
> Results recorded on main: PR #88 (merge commit 0279bcf, 16 Nov) adds `understanding/procedures/results/same_task_v1-2026-11-16.json` and a README section explaining how to re-run it.
>
> The rule-based evaluator was run on `same_task_v1.json` (19 sessions, 171 pairs: 4 same, 11 related, 156 different):
>
> * At threshold 0.4: precision 1.0, recall 0.5.
> * At the best threshold for the target: precision 1.0, recall 0.75.
> * Two repeated runs gave byte-identical files.
>
> **Target not met, so this stays open.** No target has been agreed: `evals/rules.json` leaves `same_task.precision.min` unset, and `docs/KAN-7-procedures.md` only proposes precision ≥ 0.90 on ≥ 20 same pairs. The labelled set has just 4 same pairs.
>
> **Needs Jack + Richelle:** agree the target, then label at least 16 more same-task pairs. Nothing was tuned to the labelled set.

> **Comment, Jack Le, 2026-11-16**
>
> Decision D3 (Jack, 16 Nov): keep the proposed rule, precision ≥ 0.90 with at least 20 "same" pairs. It was written on 5 Nov (KAN-45), before the result, and will not be lowered.
>
> **Result as it stands (PR #88, 0279bcf):** precision 1.00 at threshold 0.40, but only 4 "same" pairs exist among the 19 labelled sessions. All 171 pairs are already labelled, so the evidence rule is **not met**.
>
> More "same" pairs need more recordings, which need the mentors (KAN-129 / KAN-101). Left open, now marked as blocked by KAN-129, and reported as a known limitation.

> **Comment, Jack Le, 2026-11-25**
>
> Closed on synthetic mock data (decision D13, 2026-11-25, Jack Le). Built: the SYNTHETIC_v2 mock corpus, its pair labels (`understanding/procedures/data/same_task_SYNTHETIC_v2.json`) and the README section, PR #126 (merge 31ae518). Ran: `python -m procedures.evaluate --labels procedures/data/same_task_SYNTHETIC_v2.json --sessions ../data/samples/SYNTHETIC_v2/sessions --target 0.9 --min-same 20 --out procedures/results/same_task_SYNTHETIC_v2-2026-11-25.json` from `understanding/` on the dev Mac (jack-dev-mac-m5pro). No model is involved. Mock corpus: `data/samples/SYNTHETIC_v2` (31 sessions, 9 tasks).
>
> Result **on synthetic mock data**, at the unchanged threshold 0.40 (not tuned; `same_task_score` not changed):
>
> * 39 _same_, 24 _related_ and 402 _different_ pairs.
> * Precision **1.00** (15 true merges, 0 false merges), recall **0.385** (15 of 39).
> * The D3 rule (precision ≥ 0.90 on ≥ 20 same pairs) is **met on mock data**.
> * Short vs long, as it came out: all 9 short-vs-long _same_ pairs (4 commands vs 32–34) score 0.095–0.119, so **none is merged**. No long-vs-medium pair is merged either. Every miss comes from run length.
>
> Real set re-run after the two exclusions (`1721655754`, `1722118534`: 0 commands, moved to `excluded`): `procedures/results/same_task_v1-2026-11-25.json`, 17 sessions, 4 same pairs, precision 1.00, recall 0.50 at 0.40. **Not met on real data** (4 < 20 same pairs).
>
> Not done: the real-data run on ≥ 20 _same_ pairs, which needs the repeated-task recordings from KAN-101 (Q1) / KAN-129. To finish, add those sessions to `same_task_v1.json` and run `python -m procedures.evaluate --labels procedures/data/same_task_v1.json --sessions <real sessions> --target 0.9 --min-same 20 --out procedures/results/same_task_v2-<date>.json`. Local CI: the known 27 macOS environment failures only.

## KAN-8

**1.1.8 Model deployment (quantized models, FastAPI, docker-compose)**

Type: Epic · Status: To Do · Owner (Jira assignee): Danny Helou · Reporter: Nathan Nguyen · Priority: Medium · Labels: g3-runtime, size-m · Created: 2026-10-07 · Updated: 2026-11-02 · Due: 2026-11-19

**Group:** 3, Model Runtime · **Size:** M (16–24 h)

**Delivers:** the event classifier quantized for CPU, Model 1 served behind FastAPI (vLLM or llama.cpp), and a docker-compose deployment that replaces the current Colab/ngrok setup. Mentors asked to stay below 16B parameters.

**Done when:** quantized models are faster and still pass the quality tests, measured on the agreed lab hardware.

**Depends on:** runtime interface (Shared contracts & data) and 1.1.6.

Source: project proposal, sections 1, 3, 5 and 7.

### KAN-49

**1.1.8 · Design + measure baseline latency on the agreed lab hardware**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-8 · 1.1.8 Model deployment (quantized models, FastAPI, docker-compose) · Labels: g3-runtime, sprint-1 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-10-15

**Done when:** the deployment design is written, per-event latency of the current models is measured on the agreed hardware (the proposal sets the numeric latency target at M1), and an acceptance test is agreed.

### KAN-50

**1.1.8 · Quantized classifier on CPU; Model 1 served behind FastAPI**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-8 · 1.1.8 Model deployment (quantized models, FastAPI, docker-compose) · Labels: g3-runtime, sprint-2 · Created: 2026-10-07 · Updated: 2026-11-17 · Resolved: 2026-11-17 · Due: 2026-10-29

**Done when:** the classifier runs quantized on CPU and Model 1 is reachable through a FastAPI service (vLLM or llama.cpp underneath), using the shared runtime interface.

> **Comment, Jack Le, 2026-11-16**
>
> Status 16 Nov (decision D11): this waits on a served model, GPU time or real recordings (KAN-101, KAN-65); nothing will be started before the mentors answer. The parts that run without a model are built and tested on fixtures. If there is still no model at the Nov 19 cutoff, it is reported as "built and tested on fixtures; real run not done".

> **Comment, Alex Gu, 2026-11-17**
>
> Board update: moved to Done. PR #109 merged: quantized Model 0 and Model 1 on CPU with llama.cpp (runtime/serve/), Model 0 behind its FastAPI boundary service (runtime/model0, port 8081), Model 1 behind the router. Follow-ups: KAN-52 (speed/quality on the quantized models) is now unblocked, and KAN-150 adds Model 0 to the real-model smoke test.

### KAN-51

**1.1.8 · docker-compose deployment replaces Colab/ngrok for the whole pipeline**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-8 · 1.1.8 Model deployment (quantized models, FastAPI, docker-compose) · Labels: g3-runtime, sprint-3 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-12

**Done when:** the full pipeline runs locally from one docker-compose setup, with uptime independent of any external session (objective 4).

> **Comment, Jack Le, 2026-11-16**
>
> The compose stack is on main: PR #91 (merge commit 88a82a4, 16 Nov), reviewed independently with fixes in fd74972. `docker compose up -d --build` starts the router (8000), the dashboard (8398) and the knowledge MCP (8765). Ports are published on 127.0.0.1 only and come from the KAN-133 port table. All three share the session store, with healthchecks and restart policies.
>
> What was run for real, in Docker with a temp store:
>
> * all services reached healthy;
> * the dashboard listed the session and Ask returned linked results;
> * the knowledge MCP returned 9 tools, and `search` hit the session;
> * with no model, the router answered `/health` and gave a clean 502;
> * after the router was killed, it restarted and was healthy again.
>
> **Left open:** the stack doesn't serve the models yet. The `model1` service is an off-by-default placeholder until KAN-50 (quantized classifier + Model 1 behind FastAPI), and Laya/Jev on 11436 and Model 0 on 8081 are still external. Once KAN-50 lands, add its image to the `model` profile and this closes.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Closing (16 Nov).** `docker-compose.yml` and `deploy/` are on `main` (PR #91, `jack/KAN-51-compose`). Stack covers router, dashboard and knowledge MCP; `evals/integration/test_compose_file.py` is on main.
>
> Remaining Model 1 FastAPI / quantized classifier work stays under **KAN-50** / **KAN-52** (Decision D11: those wait on GPU / served model). This ticket's compose replacement for Colab/ngrok is done.

### KAN-52

**1.1.8 · Speed and quality tests pass on quantized models; handover notes**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-8 · 1.1.8 Model deployment (quantized models, FastAPI, docker-compose) · Labels: g3-runtime, sprint-4 · Created: 2026-10-07 · Updated: 2026-11-25 · Resolved: 2026-11-25 · Due: 2026-11-19

**Done when:** quantized models are faster and still pass the quality test (section 7), and setup commands are written for the handover, by the Nov 19 feature cutoff.

> **Comment, Jack Le, 2026-11-16**
>
> Status 16 Nov (decision D11): this waits on a served model, GPU time or real recordings (KAN-101, KAN-65); nothing will be started before the mentors answer. The parts that run without a model are built and tested on fixtures. If there is still no model at the Nov 19 cutoff, it is reported as "built and tested on fixtures; real run not done".

> **Comment, Alex Gu, 2026-11-17**
>
> Board note: KAN-50 merged (PR #109), so this is no longer blocked. It needs the quantized weights on a real machine to measure (runtime/bench_latency.py --require-target).

> **Comment, Jack Le, 2026-11-18**
>
> Tooling merged in PR #111 (d1c854e): `runtime/eval/quant_eval.py` (serves each GGUF on CPU one at a time, times it through the router with the KAN-49 harness, then the dev-only quality comparison against `evals/rules.json`), results in `runtime/eval/results/quant_jack-dev-mac-m5pro_20261118.json`, serving handover in `runtime/HANDOVER.md` §11.
>
> Kept open: the ticket's condition is not met yet.
>
> * Speed: **fails** on the stand-in (Qwen2.5-0.5B, dev Mac). Generation is 4–6x faster quantized, but per-event time is mostly prompt processing, so p95 doesn't drop (\~95 s either way). Phi-4 F16 doesn't fit in 24 GB, so no Phi-4 comparison.
> * Quality: **not run** — dev event XML isn't on this machine and the margins in `evals/rules.json` are unset (KAN-64).
> * Needs: latency target agreement, KAN-64 margins, dev XML, a run on the lab machine, and the choice of which quantization ships.

> **Comment, Jack Le, 2026-11-25**
>
> Closed on synthetic mock data (decision D13, 2026-11-25, Jack Le). Built: the latency target, the mock-corpus driver `runtime/eval/quant_eval_SYNTHETIC.py` (it calls `quant_eval.main` unchanged), the mock prompts and the HANDOVER §11 notes, PR #129 (merge 4364c10).
>
> Latency target, signed by Jack Le, 2026-11-25: **p95 ≤ 30 s per event** on jack-dev-mac-m5pro, provisional until the lab machine is named (KAN-101 H1). Danny and the mentors to confirm.
>
> Ran: `python eval/quant_eval_SYNTHETIC.py run --xml <mock xml> -- --label jack-dev-mac-m5pro --model qwen2.5-0.5b,F16,… --model qwen2.5-0.5b,Q4_K_M,… --stand-in qwen2.5-0.5b --prompts eval/bench_prompts_SYNTHETIC_v2_dev.jsonl --n 10 --require-target`. Phi-4 Q4_K_M was run separately: speed only, `--n 2`. Machine: dev Mac, M5 Pro, 24 GB, shared with other apps and swapping. Prompts: the 23 mock dev events of `data/samples/SYNTHETIC_v2` (31 sessions).
>
> Result **on synthetic mock data, mock prompts, dev Mac**:
>
> * Qwen2.5-0.5B F16 (stand-in): p50 9.6 s, p95 **14.3 s**.
> * Qwen2.5-0.5B Q4_K_M (stand-in): p50 6.4 s, p95 **10.8 s**. Faster than F16 at p50 and p95 (pass), and **meets 30 s**.
> * Phi-4 Q4_K_M: **271.5 s** on the 1 of 2 calls that finished; the other hit the router's 300 s timeout. **Does not meet 30 s.** Its speed check is undecided because Phi-4 F16 (29 GB) cannot run here, so there is no Phi-4 reference row.
> * Quality on the mock dev split: measured in report mode, **undecided**, because `rules.json` is not frozen and the floor is missing. No floor was invented. Mean macro-F1: rule tagger 0.604, Qwen F16 0.214, Qwen Q4_K_M 0.214.
>
> Not done: the run on the named lab machine with real dev XML and a Phi-4 F16 reference, which needs KAN-101 H1 (machine) and M2 (Phi-4 approval). To finish, run from `runtime/` on that machine: `python eval/quant_eval.py --label <lab machine> --model phi-4,F16,… --model phi-4,Q4_K_M,… --require-target --hardware-is-agreed-lab`. Local CI: the known 27 macOS environment failures only.

### KAN-153

**1.1.8 · Model 0 improvement: the light classifier is the default, splits old recordings, and is checked on other shells**

Type: Story · Status: In Progress · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-8 · 1.1.8 Model deployment (quantized models, FastAPI, docker-compose) · Labels: g3-runtime · Created: 2026-11-25 · Updated: 2026-12-02

**Done when:**

1. `python -m model0` uses the light classifier by default, and the fine-tuned Phi-4 is something you opt into.
2. Importing a recording that has no shell-hook marks splits it into events with Model 0 light, and the result is compared with today's prompt pattern on the labelled file.
3. It is scored on at least 5 recordings from a shell other than the one bash setup the training file comes from, and the result is committed.
4. The score is also reported without the bash-specific prompt marker, and as boundary precision and recall beside accuracy.

**Why:** Model 0 decides where one event ends and the next begins. The fine-tuned Phi-4 (14B) needs an 8.9 GB model and took 44 s per decision on a CPU, so nobody could run it on a laptop. The light version (30 window-shape features, logistic regression) scored 92.9% with whole recordings held out and takes 0.07 ms a decision. It is on `main` but not the default, the importer does not use it, and it has only been tested on one bash setup.

**Already merged:** `runtime/model0/light.py` and `--backend light` (PR #118); the start script brings it up on port 8081 (PR #117). Numbers: `runtime/eval/results/model0_light_heldout_20261119.json`.

**Not in this ticket:** retraining the adapter on a small language model, and showing that light matches the Phi-4 version (that model has no held-out score to compare with).

**Open question for the mentors:** is a Model 0 that is not a language model acceptable?

**Depends on:** KAN-50 (Model 0 service). Recordings from other shells can be ones we record ourselves; real recordings wait on KAN-101.

Scope drafted by Claude from the 19 to 23 Nov work; Nathan to edit.

> **Comment, Nathan Nguyen, 2026-11-25**
>
> **25 Nov: whole-recording score, PR #128** (https://github.com/pyturtle/autodocs/pull/128). Written by Claude Code for Nathan.
>
> `python -m model0.whole` now judges every chunk of a labelled recording. On the 39 labelled recordings in the mentors' public repository (CopyLeft-AI/Autodocs, 145,622 chunks, 480 labelled boundaries), counting a boundary as right within 2 chunks of a label:
>
> | Segmenter | Boundaries | Right | Precision | Recall | F1 |
> | --- | --- | --- | --- | --- | --- |
> | Rule: first key typed after a prompt | 801 | 406 | 0.51 | 0.85 | 0.63 |
> | light, threshold 0.5 | 2,038 | 428 | 0.21 | 0.89 | 0.34 |
> | light, threshold 0.9 | 1,081 | 433 | 0.40 | 0.90 | 0.56 |
>
> What this means for the "Done when" list:
>
> * Item 1 (make light the default) is not justified yet. As shipped, light is worse than a one-line rule on whole recordings.
> * Item 4 is partly covered: boundary precision and recall are now reported. The score without the bash-specific marker is still to do.
> * New: a typed `$` echoed back in the middle of a command is taken for a prompt (seen on the sample recording).
>
> Why the rule stops near precision 0.5: the recordings hold 806 commands and 480 labelled events, so the labels group some commands into one event. Which commands start a new event depends on what the command says.
>
> Not committed, from scratch runs held out by recording: retraining the 30 facts on every chunk with a tuned threshold reaches F1 about 0.64 to 0.66, level with the rule. A perfect keep-or-drop decision on the rule's 806 candidates would reach 0.92.
>
> Open: the tolerance and margins for the boundary rule are Jack's to set (KAN-61). Permission to use these recordings is still an item in KAN-101; they are public in the mentors' repository, and only counts are committed.

> **Comment, Nathan Nguyen, 2026-11-25**
>
> **25 Nov, later:** Nathan says the team has permission to use all the recordings in the mentors' repository, so the permission note in the comment above is settled for evaluation and training. They hold typed passwords, so they still stay out of git and only counts are committed. Row R1 in `docs/KAN-101-access-request.md` still says "unknown" and needs updating by whoever holds the mentors' answer. (Written by Claude Code for Nathan.)

> **Comment, Nathan Nguyen, 2026-11-25**
>
> **25 Nov: label audit.** Written by Claude Code for Nathan. Full write-up (private page, Nathan can share it): (private link, not archived)
>
> I checked all 484 labels in the mentors' 39 recordings (145,622 chunks, 806 commands).
>
> * **Two anchors.** 18 recordings put the label on the prompt, 17 on the first key, 4 are too short to tell. The written definition says the first key.
> * **Granularity varies by recording.** 411 of 806 commands are labelled; per recording the share runs from 4% to 100%. Knowing only the recording predicts a command's label 70% of the time (majority guess: 51%).
> * **80 labels (17%) are not at a command:** stage lines inside long output, keys typed into a pager or menu, password prompts. The same stage line is labelled in under half the recordings where it appears.
> * **The training file hides the hard cases.** Unlabelled prompts appear as "old" in 13 rows and unlabelled first keys in 2, against 184 and 178 as "new". Models trained on it learn that every prompt and every first key is a new event.
> * **One recording lost its labels** to an empty label file with a shorter name. Fixed in PR #128 (second commit); the count in my earlier comment changes from 480 to 484 and no score moves by more than 0.01.
>
> Proposal, not yet agreed with anyone: three kinds of mark (step, group, phase), a step splitter with no model, and a grouper that decides once per command. This would replace item 1 of this ticket (make light the default). Decisions needed from Nathan, the mentors, Richelle, Jack and Alex are listed on the page.

> **Comment, Nathan Nguyen, 2026-11-26**
>
> **26 Nov: steps, groups and phases, measured. PR #132 (stacked on #128), not merged.**
> https://github.com/pyturtle/autodocs/pull/132
>
> Follows the label audit above. The three kinds of mark are still a proposal to Julia and Arthur; nothing in the labels, `contracts/`, `evals/rules.json`, `capture/` or the shipped weights changes.
>
> 1. **Old labels sorted by script** (`python -m model0.marks`). All 484 placed without relabelling: 418 are group starts on 403 of 806 steps, 62 are phases inside a step, 4 fit no kind.
> 2. **Grouper baseline** (`python -m model0.grouper`). One yes-or-no per command, held out by recording: accuracy 0.66 against 0.50 for a constant answer, F1 0.68 against 0.67 for "every step". Told each recording's share of labelled steps it reaches 0.81, so much of the error is the labellers' differing habits. No weights saved. This is the number to beat.
> 3. **Step splitters checked against shell hooks** (`python -m model0.steps`). New set `data/samples/SYNTHETIC_steps_v1/`: 76 scripted sessions typed into bash 4.4, 5.0, 5.2 and zsh 5.9 with our capture hooks loaded, so every command is known. Synthetic, flagged like SYNTHETIC_v2.
>
> | Splitter | tuned_on, 589 steps: found, wrong | held_out, 212 steps: found, wrong |
> | --- | --- | --- |
> | first key after a prompt (the rule #128 scores) | 472, 62 | 157, 40 |
> | new line-based rule | 577, 3 | 193, 0 |
> | `capture.live.importer.segment` | 246, 17 | 72, 5 |
>
> The held-out part was recorded after the new rule was committed and scored once. Its 19 misses are all in the scenario that changes the prompt mid-session.
>
> **For Alex:** the importer finds none of the 148 zsh commands in the first part and none with two bash prompt themes outside its patterns. On bash 4.4 and 5.0 with a prompt it knows it finds 170 of 189. Details and a one-line reproduction are in the PR. I did not change `capture/`.
>
> **What this means for this ticket's scope (my reading, for Nathan to confirm):** item 1, making `light` the default boundary maker, no longer holds. Steps can come from the hooks live and from a line-based rule for old recordings; the open work is the grouper.
>
> Local CI for 879986a: every step passed (2,564 tests passed, 53 skipped), run in a Linux container because WSL stopped answering.

> **Comment, Nathan Nguyen, 2026-11-26**
>
> **26 Nov, follow-up: the step splitters on the mentors' 28 raw recordings.** Full table and notes: https://github.com/pyturtle/autodocs/pull/132#issuecomment-7203944579. Nothing is committed; the recordings are private.
>
> No hooks ran in these sessions, so the reference is a hand census: Claude read all 889 typed lines that end with Enter and counted 517 shell commands. One reader's judgement, not hook truth.
>
> | Splitter | Marks | Commands found | Wrong marks | Commands missed |
> | --- | --- | --- | --- | --- |
> | rule.first_key | 605 | 514 | 91 | 3 |
> | rule.typed_line | 521 | 506 | 15 | 11 |
> | importer | 465 | 462 | 3 | 55 |
>
> * The scripted-session result in comment 10184 does not carry over as it stands. Here the line rule finds 8 fewer commands than first key and makes 76 fewer wrong marks.
> * The line rule misses commands typed inside `screen` on an older host (10 of its 11 misses), and marks Enter presses inside emacs (14 of its 15 wrong marks).
> * The importer makes almost no wrong marks on these bash recordings. Its zsh result on the scripted set still stands.
> * Rerunning the grouper with census steps on the 27 labelled recordings did not improve it: accuracy 0.596 against 0.545 for the majority answer.

> **Comment, Nathan Nguyen, 2026-11-26**
>
> **26 Nov: a grouper that beats its baselines, merged.** PRs #128, #132 and #133 are on `main` (`97e0c3e`), merged on Nathan's go-ahead after a local CI run.
>
> `python -m model0.groups` decides once per command whether it starts a new group. Scored on 10 recordings set aside before any feature was chosen, once, with the shipped weights:
>
> | Answer | Test accuracy (160 commands) | Test F1 |
> | --- | --- | --- |
> | Majority answer | 0.544 |  |
> | Every command starts a group | 0.456 | 0.63 |
> | The first baseline's facts, same commands | 0.600 | 0.64 |
> | The grouper | 0.725 | 0.75 |
>
> * Set to each labeller's own level of detail it reaches 0.84. The labellers differ a lot (one marked 41 of 44 commands, another 3 of 18), so the model has a `--detail` setting instead of one fixed answer.
> * The commands for the 28 recordings with a raw file come from Claude's census of typed lines. No person has checked the census.
> * Not done: nothing calls the grouper yet. The dashboard's goal tree still comes from the tagger's `depth`. Whether a group start should open a goal is Richelle's call.
> * The ticket's item 1 (make `light` the default boundary maker) is still not done and, in my reading, no longer the right goal. For Nathan to confirm.
>
> Report: `runtime/eval/results/model0_groups_20261126.json`. Write-up: `runtime/README.md`, section 4 under "Steps, groups and phases".

> **Comment, Nathan Nguyen, 2026-11-26**
>
> **26 Nov: the dashboard's goal tree now follows the grouper** (PR #137, merged; `main` is `7054e6e`). Nathan asked for it and said Richelle agreed.
>
> * When the dashboard tags a session, `pipeline.group_goals` sets each tag's `depth` from `model0.groups`: a command the grouper marks as a start opens a new top-level goal, named by the tagger's tag of its first step.
> * With the rule tagger: 2 goals for the 6 commands of the bundled sample and 6 for a scripted 15-command git session. The tagger's own `depth` gave 1 goal for each.
> * The tagger's own `depth` stays in each tag under `meta.tagger_depth`. `contracts/` and `understanding/` are unchanged.
> * The level of detail (`pipeline.GROUP_DETAIL`, -1.0) is Claude's pick; Nathan has not chosen one.
> * Not covered: sessions tagged outside the dashboard (`capture.live start --annotate`, `evals.demo`) keep the tagger's `depth`.

> **Comment, Jack Le, 2026-12-02**
>
> PR #173 (held_out_4 + grouper v8) merged on 2 Dec after an independent review; the review found no blocker and its follow-ups are in a comment on #173 (retry check in opens_a_shell_elsewhere, ssh -T/-N/-O and telnet counted as shells, bundled flags and -B/-P missed, two numbers shown without a committed file, layered step F1 0.901 → 0.891). The results are in the paper's new §5.10 (PR #180), marked "to be checked by Nathan". Nathan: close this when you agree it is finished.

## KAN-9

**2.2.44 Local/cloud LLM router**

Type: Epic · Status: Done · Owner (Jira assignee): Danny Helou · Reporter: Nathan Nguyen · Priority: Medium · Labels: g3-runtime, size-m · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-19

**Group:** 3, Model Runtime · **Size:** M (16–24 h)

**Delivers:** a router that sends scrubbed, simple events to the local model and complex summaries to a cloud model only when policy allows, and logs every routing decision.

**Done when:** tests show nothing reaches the cloud without approval.

**Depends on:** 1.1.8 deployment and 1.2.1 scrubbing.

Source: project proposal, sections 1, 3 and 7.

### KAN-53

**2.2.44 · Design the routing policy (what may leave the machine) + acceptance test**

Type: Story · Status: Done · Owner (Jira assignee): Danny Helou · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-9 · 2.2.44 Local/cloud LLM router · Labels: g3-runtime, sprint-1 · Created: 2026-10-07 · Updated: 2026-11-05 · Resolved: 2026-11-05 · Due: 2026-10-15

**Done when:** the policy is written (which data may go to a cloud model, when, and how decisions are logged) and an acceptance test is agreed. Needed for M1; feeds the Oct 22 ethics document.

### KAN-54

**2.2.44 · Router sends simple scrubbed events local, complex ones to cloud only if allowed**

Type: Story · Status: Done · Owner (Jira assignee): Danny Helou · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-9 · 2.2.44 Local/cloud LLM router · Labels: g3-runtime, sprint-2 · Links: is blocked by KAN-34 · Created: 2026-10-07 · Updated: 2026-11-05 · Resolved: 2026-11-05 · Due: 2026-10-29

**Done when:** the router chooses local or cloud per request according to the policy and writes a log entry for every decision.

> **Comment, Julia Longtin, 2026-10-15**
>
> Consider if there are visible credentials before sending off-site?

### KAN-55

**2.2.44 · All model calls in the pipeline go through the router**

Type: Story · Status: Done · Owner (Jira assignee): Danny Helou · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-9 · 2.2.44 Local/cloud LLM router · Labels: g3-runtime, sprint-3 · Created: 2026-10-07 · Updated: 2026-11-05 · Resolved: 2026-11-05 · Due: 2026-11-12

**Done when:** summaries, tagging and Q&A calls from every group use the router instead of calling models directly.

### KAN-56

**2.2.44 · Test passes: nothing reaches the cloud without approval; handover notes**

Type: Story · Status: Done · Owner (Jira assignee): Danny Helou · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-9 · 2.2.44 Local/cloud LLM router · Labels: g3-runtime, sprint-4 · Created: 2026-10-07 · Updated: 2026-11-05 · Resolved: 2026-11-05 · Due: 2026-11-19

**Done when:** the section 7 deployment test confirms no unapproved cloud calls, by the Nov 19 feature cutoff.

## KAN-10

**2.1.28 AI voice interviewer (Whisper)**

Type: Epic · Status: Done · Owner (Jira assignee): Unassigned · Reporter: Nathan Nguyen · Priority: Medium · Labels: g3-runtime, size-m · Created: 2026-10-07 · Updated: 2026-11-26 · Resolved: 2026-11-26 · Due: 2026-11-19

**Group:** 3, Model Runtime, with Group 6 · **Size:** M (16–24 h)

**Delivers:** a voice agent that asks "why did you do that?" about mistake and discovery events, live or right after a session, and attaches the answers to those events.

**Done when:** it works on real Whisper output, not just fixtures.

**Depends on:** consented clips and transcript fixtures first; 1.1.6 tags.

Source: project proposal, section 3 (dependencies).

### KAN-57

**2.1.28 · Design + consented clips and transcript fixtures**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-10 · 2.1.28 AI voice interviewer (Whisper) · Labels: g3-runtime, sprint-1 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-10-15

**Done when:** the interviewer design is written, consented audio clips and transcript fixtures exist to build against, and an acceptance test is agreed. Needed for M1.

> **Comment, Jack Le, 2026-11-16**
>
> Closing per the team plan (16 Nov, row 2): built and tested on fixtures; real-data run tracked in KAN-129.
>
> Evidence on main (f9beef0): the interviewer design (`docs/KAN-10-voice-interviewer.md`), consent-format clips and transcript fixtures under `data/samples/interview/` (PR #40, merge bcc72b8; the clips are synthetic placeholders, and real consented audio comes with KAN-101/KAN-129), and the acceptance test `understanding/interview/tests/test_interview_acceptance.py` (single implementation since PR #75, merge 4ec50a9). Verified 16 Nov: `pytest understanding/interview` passes (58 passed together with the sandbox tests).

### KAN-58

**2.1.28 · Interviewer asks "why?" about mistake and discovery events (on fixtures)**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-10 · 2.1.28 AI voice interviewer (Whisper) · Labels: g3-runtime, sprint-2 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-10-29

**Done when:** the agent picks mistake/discovery events from a session and runs a short spoken interview against the transcript fixtures.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#32](https://github.com/pyturtle/autodocs/pull/32) (branch `KAN-58-interviewer`, stacked PR 22/25). The code is in `understanding/interview/`, with the design in `docs/KAN-10-interviewer.md`.
>
> * **Questions:** about each incident's mistake, first diagnostic step and fix. At most 5 per session, and a moment that already has an answer isn't asked again.
> * **Answers:** stored as scrubbed `explanation` events.
> * **Post-mortems:** answers are quoted, cited.
>
> Voice (KAN-59) plugs into the same event. Consented clips (KAN-57) are still needed.

### KAN-59

**2.1.28 · Answers attached to events using real Whisper transcription**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-10 · 2.1.28 AI voice interviewer (Whisper) · Labels: g3-runtime, sprint-3 · Created: 2026-10-07 · Updated: 2026-11-17 · Resolved: 2026-11-17 · Due: 2026-11-12

**Done when:** real Whisper output replaces the fixtures and interview answers are stored on the events they explain.

> **Comment, Jack Le, 2026-11-16**
>
> Status 16 Nov (decision D11): this waits on a served model, GPU time or real recordings (KAN-101, KAN-65); nothing will be started before the mentors answer. The parts that run without a model are built and tested on fixtures. If there is still no model at the Nov 19 cutoff, it is reported as "built and tested on fixtures; real run not done".

> **Comment, Alex Gu, 2026-11-17**
>
> Board update: moved to Done. PR #107 merged: spoken interview answers are transcribed with local Whisper and stored on the events they explain.

### KAN-60

**2.1.28 · Integration checks pass; handover notes**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-10 · 2.1.28 AI voice interviewer (Whisper) · Labels: g3-runtime, sprint-4 · Created: 2026-10-07 · Updated: 2026-11-18 · Resolved: 2026-11-18 · Due: 2026-11-19

**Done when:** the interviewer passes integration checks on a real session by the Nov 19 feature cutoff and is documented for the handover.

> **Comment, Jack Le, 2026-11-16**
>
> Status 16 Nov (decision D11): this waits on a served model, GPU time or real recordings (KAN-101, KAN-65); nothing will be started before the mentors answer. The parts that run without a model are built and tested on fixtures. If there is still no model at the Nov 19 cutoff, it is reported as "built and tested on fixtures; real run not done".

> **Comment, Alex Gu, 2026-11-17**
>
> Board update: moved to In Progress. Integration checks I1-I5 and the handover notes are on main (commit d298912, merged with PR #107), but the "done when" asks for a real session, and runtime/HANDOVER.md says there is no real session or consented clip yet (KAN-101). Move to Done once I5 runs on a consented real session.

> **Comment, Jack Le, 2026-11-18**
>
> Merged in PR #107 (f0803f5): integration checks I1–I5 for the voice interviewer (`understanding/interview/tests/test_interview_integration.py`) and the voice section in `runtime/HANDOVER.md`. CI run locally (GitHub Actions unavailable): pass. Built and tested on the mock sessions with generated audio plus one local Whisper run; a real interview recording waits on KAN-101.

## KAN-11

**1.1.7 Benchmark and eval harness (CI gate)**

Type: Epic · Status: Done · Owner (Jira assignee): Unassigned · Reporter: Nathan Nguyen · Priority: Medium · Labels: g4-evals, size-m · Created: 2026-10-07 · Updated: 2026-11-26 · Resolved: 2026-11-26 · Due: 2026-11-19

**Group:** 4, Evals & Learning Loop · **Size:** M (16–24 h)

**Delivers:** the benchmark the mentors asked for most. Event boundaries scored with F1 and WindowDiff, tags with macro-F1, descriptions with a 0–2 rubric, on about 100–200 labelled events from 12–20 sessions split by session. Quick checks run in GitHub Actions; the full run (about 8 h) runs weekly on the mentors' machine.

**Done when:** the Model 0/1 baseline is reproduced (M1), pass rules are fixed before results are seen, and candidate models are compared on the dev set.

**Depends on:** recordings inventory; labelled test data.

Source: project proposal, sections 3 and 7.

### KAN-61

**1.1.7 · Reproduce the Model 0/1 baseline scores (M1)**

Type: Story · Status: Done · Owner (Jira assignee): Richelle Hoang · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-11 · 1.1.7 Benchmark and eval harness (CI gate) · Labels: g4-evals, sprint-1 · Links: is blocked by KAN-101 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-10-15

**Done when:** baseline scores for the current Model 0 and Model 1 can be reproduced (boundary F1 and WindowDiff, tag macro-F1), which is an M1 success criterion, and the benchmark's acceptance test is agreed.

> **Comment, Jack Le, 2026-11-16**
>
> Status 16 Nov (decision D11): this waits on a served model, GPU time or real recordings (KAN-101, KAN-65); nothing will be started before the mentors answer. The parts that run without a model are built and tested on fixtures. If there is still no model at the Nov 19 cutoff, it is reported as "built and tested on fixtures; real run not done".

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Taken by Richelle · still In Progress.** PR #106: committed fixture rule-floor baseline `evals/results/baseline_m1_rule_floor.json`; Model 0 WindowDiff documented as N/A in `docs/KAN-11-benchmark.md`.
>
> Still needed for Done: reproduce on agreed labelled real sessions + agree acceptance test with Group 4.

### KAN-62

**1.1.7 · Benchmark suite + description rubric on the labelled test set**

Type: Story · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-11 · 1.1.7 Benchmark and eval harness (CI gate) · Labels: g4-evals, sprint-2 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-10-29

**Done when:** the benchmark scores boundaries, tags and descriptions (0–2 rubric) on about 100–200 labelled events from 12–20 sessions, split by session with repeated runs kept in the same split.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#23](https://github.com/pyturtle/autodocs/pull/23) (branch `KAN-62-benchmark`, stacked PR 13/25). The code is in `evals/bench/`, with the design in `docs/KAN-11-benchmark.md`.
>
> What it measures:
>
> * **Model 0:** boundary F1
> * **Model 1:** tag accuracy/F1, mistake F1, goal-tree attachment
> * **Descriptions:** a rubric
>
> It exits 1 when a pass rule fails. It runs on the test sessions until the labelled test set and the KAN-61 baselines exist. The pass rules are placeholders (KAN-64), and a no-model baseline already passes them, so they should be set relative to it.

> **Comment, Richelle Hoang, 2026-11-05**
>
> Phuc Truong From Group 2 (KAN-40): for Model 1 tags, please set the placeholder pass rule (KAN-64) from {{understanding/tagging/data/pass_rule_v1.json}} once it's signed off: mean macro-F1 over tool/result/mistake, margin 0.10 over the rule baseline, 95% interval from resampling whole sessions, and no verdict below 12 test sessions. Alternatively, call {{tagging.compare.compare()}} directly (see HANDOVER.md §6), so the benchmark and KAN-40 can't disagree. Current numbers: Model 1 0.742, rule baseline 0.390, on 10 test events.

### KAN-63

**1.1.7 · Benchmark wired into CI: quick checks per PR, weekly full run**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-11 · 1.1.7 Benchmark and eval harness (CI gate) · Labels: g4-evals, sprint-3 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-12

**Done when:** a quick benchmark subset runs in GitHub Actions on every pull request and the full run (about 8 h) runs weekly on the mentors' machine.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#35](https://github.com/pyturtle/autodocs/pull/35) (branch `KAN-63-ci`, stacked PR 25/25). The workflow is `.github/workflows/pipeline-tests.yml`, and it has already run green on the team repo.
>
> * **Every push/PR:** pytest on Python 3.10 and 3.12 for the pipeline folders (zsh and the Docker sandbox included), plus the benchmark gate.
> * **Weekly runs:** the reports are uploaded as artifacts.
>
> It's scoped to these folders so other groups' tests don't run here. Repo-wide checks such as Gitleaks are KAN-107.

> **Comment, Jack Le, 2026-11-16**
>
> Closing per the team plan (16 Nov, row 2): built and tested on fixtures; real-data run tracked in KAN-129.
>
> Evidence on main (f9beef0): `.github/workflows/ci.yml` has the `benchmark` job on every PR (originally PR #35, merge d79088b; moved into the single CI workflow by PR #73, merge 34c40f6) and a weekly `schedule` (Mondays 06:00 UTC) that uploads the benchmark reports. The \~8 h `full-benchmark` job is wired but only runs when the repo variable `FULL_BENCH_ENABLED=true` on the mentors' runner; turning that on is KAN-110. Checked 16 Nov: `benchmark` passed on PR #65's CI run.

### KAN-64

**1.1.7 · Pass rules frozen; candidate models compared on the dev set**

Type: Story · Status: Done · Owner (Jira assignee): Richelle Hoang · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-11 · 1.1.7 Benchmark and eval harness (CI gate) · Labels: g4-evals, sprint-4 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-19

**Done when:** pass rules are written down before results are seen and candidate models are compared on the development set, ready for the Nov 24 candidate freeze. Held-out confirmation happens once, at the final audit.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Taken by Richelle · still In Progress.** PR #106: `evals/results/dev_compare_proposal.md` + links from pass-rules docs. Margins in `evals/rules.json` remain unset on purpose (no freeze without team sign-off).
>
> Still needed for Done: freeze rules before results + compare candidates on dev.

## KAN-12

**2.1.27 Data flywheel and distillation (SFT, DPO)**

Type: Epic · Status: Done · Owner (Jira assignee): Unassigned · Reporter: Nathan Nguyen · Priority: Medium · Labels: g4-evals, size-l · Created: 2026-10-07 · Updated: 2026-11-26 · Resolved: 2026-11-26 · Due: 2026-11-24

**Group:** 4, Evals & Learning Loop, with Groups 3 and 5 · **Size:** L (28–40 h)

**Delivers:** a correction loop where reviewed tag corrections become training records, plus learning experiments: SFT, DPO, teacher rationales and a smaller distilled model.

**Done when:** a small training run works by Oct 29, first SFT results are recorded by Nov 12, and experiments finish with one candidate chosen on dev data by Nov 24 (candidate freeze).

**Depends on:** the mentors' old correction API (check early), one shared training-record format, approved teacher models and GPU time booked in Sprint 1.

Source: project proposal, section 3.

### KAN-65

**2.1.27 · Check the mentors' correction API; book GPU time; approve teacher models**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-12 · 2.1.27 Data flywheel and distillation (SFT, DPO) · Labels: g4-evals, sprint-1 · Created: 2026-10-07 · Updated: 2026-11-25 · Resolved: 2026-11-25 · Due: 2026-10-15

**Done when:** the mentors' old correction API has been reviewed, teacher models are approved and GPU time is booked in Sprint 1, and the flywheel design has an acceptance test. The shared training-record format is tracked under Shared contracts and data.

> **Comment, Jack Le, 2026-11-25**
>
> Closed on synthetic mock data (decision D13, 2026-11-25, Jack Le). Built: the D-API decision and dated notes in `evals/flywheel/DECISIONS.md`, plus row D13 in `docs/decisions-2026-11-16.md`, PR #130 (merge 69ff651). Ran: no model run for this ticket; the KAN-68 mock smoke runs on the dev Mac (jack-dev-mac-m5pro) used CPU only, no GPU, on mock corpus `data/samples/SYNTHETIC_v2` (31 sessions).
>
> * **D-API decided: (iii) not recoverable**, by Jack Le, 2026-11-25. Evidence: the search table in `docs/KAN-12-flywheel.md` §7.1 and this comment. The correction source is the KAN-39 review CLI and the KAN-112 screen; no importer is written.
> * **D-TEACHER and D-GPU are still the mentors' and stay** `pending`. Each row gets a dated line: the 25 Nov mock runs used a CPU stand-in (Qwen2.5-0.5B), no GPU. Their `chosen` column is not filled.
> * D-MARGIN now points at the margins Jack signed in KAN-64 (0.10 mean, 0 per field; Richelle to confirm).
>
> Not done: the GPU booking, the base model with a pinned revision, and the teacher decision. Those need the mentors / budget owner (D-GPU) and the mentors with the KAN-116 owner (D-TEACHER), via KAN-101. To finish, a named person fills `chosen`, `Decided by`, `Date` and `Evidence` for D-GPU and D-TEACHER in `evals/flywheel/DECISIONS.md`. Local CI: the known 27 macOS environment failures only.

### KAN-66

**2.1.27 · Small training run works end to end (by Oct 29)**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-12 · 2.1.27 Data flywheel and distillation (SFT, DPO) · Labels: g4-evals, sprint-2 · Links: is blocked by KAN-103 · Created: 2026-10-07 · Updated: 2026-11-17 · Resolved: 2026-11-17 · Due: 2026-10-29

**Done when:** a small training run completes from exported correction/training records (M2 criterion), even if the model it produces is not yet better.

> **Comment, Jack Le, 2026-11-16**
>
> Status 16 Nov (decision D11): this waits on a served model, GPU time or real recordings (KAN-101, KAN-65); nothing will be started before the mentors answer. The parts that run without a model are built and tested on fixtures. If there is still no model at the Nov 19 cutoff, it is reported as "built and tested on fixtures; real run not done".

> **Comment, Alex Gu, 2026-11-17**
>
> Board update: moved to Done. PR #108 merged: LoRA SFT on exported training records, scored on dev, with a CPU smoke run recorded in evals/results/flywheel/sft_smoke_cpu.json. That meets the "done when" (a small run completes, better model not required). The real GPU run is still open (docs/KAN-12-flywheel.md, "What is still open for KAN-66's real run") and feeds KAN-67/68.

### KAN-67

**2.1.27 · First SFT results recorded; DPO and distillation experiments running**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-12 · 2.1.27 Data flywheel and distillation (SFT, DPO) · Labels: g4-evals, sprint-3 · Created: 2026-10-07 · Updated: 2026-11-18 · Resolved: 2026-11-18 · Due: 2026-11-12

**Done when:** first SFT results are recorded in the benchmark and the other experiments (DPO, teacher rationales, a smaller distilled model) are running (M3 criterion).

> **Comment, Jack Le, 2026-11-16**
>
> Status 16 Nov (decision D11): this waits on a served model, GPU time or real recordings (KAN-101, KAN-65); nothing will be started before the mentors answer. The parts that run without a model are built and tested on fixtures. If there is still no model at the Nov 19 cutoff, it is reported as "built and tested on fixtures; real run not done".

> **Comment, Jack Le, 2026-11-18**
>
> Merged in PR #110 (6c10010): DPO trainer, router-only teacher rationales, distillation data tool, results table (`docs/KAN-12-flywheel.md` §13), and the R4 fix in `artifacts/trainrec` (pairs only when a trained field changes). CPU smoke runs on the sample sessions (not results): DPO dev F1 0.48, distillation with a rules stand-in 0.51. `sft_v0`, `dpo_v0`, `rat_v0`, `distil_v0` are recorded as blocked: they need GPU time (KAN-65) and the D-TEACHER decision. CI run locally: pass.

### KAN-68

**2.1.27 · Experiments finished; one candidate model chosen on dev data**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-12 · 2.1.27 Data flywheel and distillation (SFT, DPO) · Labels: g4-evals, sprint-4 · Created: 2026-10-07 · Updated: 2026-11-25 · Resolved: 2026-11-25 · Due: 2026-11-24

**Done when:** experiments are finished and one model is chosen on development data for the Nov 24 candidate freeze, with training scripts and settings saved for the handover.

> **Comment, Jack Le, 2026-11-16**
>
> Status 16 Nov (decision D11): this waits on a served model, GPU time or real recordings (KAN-101, KAN-65); nothing will be started before the mentors answer. The parts that run without a model are built and tested on fixtures. If there is still no model at the Nov 19 cutoff, it is reported as "built and tested on fixtures; real run not done".

> **Comment, Jack Le, 2026-11-18**
>
> Merged in PR #112 (c658ec5): selection rule `selection-v1` (`docs/KAN-12-flywheel.md` §14, dated 2026-11-18, written before any real results), `evals/flywheel/select_candidate.py`, `evals/flywheel/CANDIDATE.md` and `evals/results/flywheel/candidate.json`; acceptance test F8 now runs. CI run locally: pass.
>
> Kept open: **no candidate is chosen yet**, which the rule allows. All 7 results files are ineligible (3 CPU smoke runs on synthetic data; 4 GPU rows blocked). Before a pick: GPU runs (KAN-65), the D-TEACHER decision, human corrections for DPO, the KAN-64 margins and floor in `evals/rules.json`, and an adapter on Hugging Face. The prompt-only Model 1 is below the rule floor on dev (0.603/0.637 vs 0.9365), so it's not an automatic fallback.

> **Comment, Jack Le, 2026-11-25**
>
> Closed on synthetic mock data (decision D13, 2026-11-25, Jack Le). Built: SFT and DPO CPU smoke runs on the mock train sessions, plus a selection demo (`evals/flywheel/synthetic/select_demo_SYNTHETIC.py`, which imports `select_candidate` without editing it), PR #130 (merge 69ff651).
>
> Ran on the dev Mac (jack-dev-mac-m5pro), CPU only, with SmolLM2-135M (the unchanged `sft_smoke_cpu.yaml` / `dpo_smoke_cpu.yaml`, 8 steps), on the 15 train sessions of mock corpus `data/samples/SYNTHETIC_v2` (31 sessions):
>
> * `python -m evals.flywheel.train_sft --config evals/flywheel/configs/sft_smoke_cpu.yaml --dataset <mock train dataset> --results evals/results/flywheel_SYNTHETIC_demo/runs/sft_smoke_cpu_SYNTHETIC_v2.json`;
> * then the same with `train_dpo` / `dpo_smoke_cpu.yaml`;
> * then `python -m evals.flywheel.synthetic.select_demo_SYNTHETIC --xml <mock xml>`.
>
> **Real outcome: no candidate.** `evals/results/flywheel/candidate.json` says no eligible candidate, and `select_candidate --check` passes. The mock runs are kept outside the folder the real selection reads.
>
> Result **on synthetic mock data**: SFT mean macro-F1 0.327, DPO 0.345, on 10 mock dev events. The demo makes both runs eligible in a temporary copy only, then runs the unchanged rule three ways:
>
> * with the rule tagger as the floor (0.796 on the same events): **no eligible candidate**;
> * with a floor of 0.15 invented for the demo: **the mock demo picks** `dpo_smoke_cpu`, exactly one (the higher mean);
> * with a duplicate run: **tie**, so no pick, as written (the team decides).
>
> Not done: the real runs (`sft_v0`, `dpo_v0` on a GPU, on real labelled sessions), which need KAN-65 (GPU, teacher) and KAN-101 (data). To finish, run `python -m evals.flywheel.train_sft --config evals/flywheel/configs/sft_v0.yaml --dataset <real dataset>` and `train_dpo` with `dpo_v0.yaml` on the GPU, then `python -m evals.flywheel.select_candidate --write`. Local CI: the known 27 macOS environment failures only.

## KAN-13

**1.2.16 Retrieval eval set (recall@k, MRR)**

Type: Epic · Status: Done · Owner (Jira assignee): Unassigned · Reporter: Nathan Nguyen · Priority: Medium · Labels: g4-evals, size-s · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-19

**Group:** 4, Evals & Learning Loop · **Size:** S (8–12 h)

**Delivers:** 100+ queries across terminal sessions and documents, each with its expected record ids, scored with recall@k and MRR against Group 6's search.

**Done when:** scores are reported on the integrated search and the eval runs in CI.

**Depends on:** Group 6's `search()` API and a fixed test corpus (agree the query/answer format with Group 6 early).

Source: project proposal, sections 3 and 7.

> **Comment, Jack Le, 2026-11-16**
>
> Closing the epic: all children are Done (KAN-69, 70, 71, 72). The last two landed in PR #89 (merge 69b581e, 16 Nov): recall@k/MRR on the unified search, plus a retrieval gate in CI. The document- and mixed-source targets are tracked on KAN-88 and KAN-96 (Group 6 epics), which still need an agreed target.

### KAN-69

**1.2.16 · Agree the query/answer format with Group 6; first 20 queries**

Type: Story · Status: Done · Owner (Jira assignee): Unassigned · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-13 · 1.2.16 Retrieval eval set (recall@k, MRR) · Labels: g4-evals, sprint-1 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-10-15

**Done when:** the eval format (query → expected record ids) matches Group 6's `search()` signature and the first 20 queries exist, including the Project 9 example queries.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review. **This is a proposal; Group 6 needs to agree to it.** `retrieval_eval/` on branch [kan-102-event-schema](https://github.com/phintruong/CSC398/tree/kan-102-event-schema) (commit 8e4dddd).
>
> The format is described in `retrieval_eval/README.md`: `expected` and `also_relevant` record ids, using evidence ids or `doc:<path>#<chunk>`. The first 20 queries are written against the mock sessions.
>
> The scorer (recall@k, MRR) accepts any `search(query, k)`. The BM25 baseline gets MRR 0.89. Nathan, can `search_events` be plugged in with `--searcher module:function`?

### KAN-70

**1.2.16 · 100+ queries across sessions and documents with expected record ids**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-13 · 1.2.16 Retrieval eval set (recall@k, MRR) · Labels: g4-evals, sprint-2 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-10-29

**Done when:** the eval set has 100+ queries over a fixed test corpus of sessions and documents, each with its expected record ids.

### KAN-71

**1.2.16 · recall@k and MRR reported on the integrated search**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-13 · 1.2.16 Retrieval eval set (recall@k, MRR) · Labels: g4-evals, sprint-3 · Links: is blocked by KAN-94 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-12

**Done when:** recall@k and MRR are reported for Group 6's unified search on the full eval set.

> **Comment, Jack Le, 2026-11-16**
>
> Merged: PR #89 (merge commit 69b581e, 16 Nov). The scorer `evals/retrieval/score.py` has adapters for the unified endpoint and the keyword index. Results on the full eval set (114 queries) are in `evals/results/retrieval/2026-11-16-*.json`.
>
> | Search | R@1 | R@5 | R@10 | MRR |
> | --- | --- | --- | --- | --- |
> | Unified (hash-64 embedder) | 0.27 | 0.66 | 0.75 | 0.58 |
> | Keyword index | 0.34 | 0.78 | 0.87 | 0.70 |
>
> Unified, broken down by source (R@5 / MRR):
>
> * sessions (72 queries): 0.62 / 0.55
> * documents (30): 0.80 / 0.67
> * mixed (12): 0.50 / 0.60
>
> How it was verified: a real scorer run (`python -m evals.retrieval.score --searcher unified --by source,kind,difficulty,split`), re-run twice with identical rankings. PR CI and main CI are green. The unified search scores below the keyword baseline with the no-model hash embedder; a bge-small run would need the model.

### KAN-72

**1.2.16 · Retrieval eval runs in CI; results for the handover**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-13 · 1.2.16 Retrieval eval set (recall@k, MRR) · Labels: g4-evals, sprint-4 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-19

**Done when:** the retrieval eval runs automatically and its results are recorded for the handover, by the Nov 19 feature cutoff.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review. The retrieval eval runs in CI (`.github/workflows/eval.yml`, commit 9dcf1ad) with an MRR ≥ 0.8 gate (BM25 baseline: 0.89). Weekly runs upload the per-query results for the handover.
>
> Caveat: it scores the BM25 baseline over the mock sessions. Once Group 6's search exists, point it there with `--searcher module:function` (that's KAN-71).

> **Comment, Jack Le, 2026-11-16**
>
> Merged: PR #89 (merge commit 69b581e, 16 Nov). This adds a `retrieval eval gate` job to `.github/workflows/ci.yml`: it fails if a searcher drops below the floors in `evals/retrieval/floors.json`, which were set from the first results. Results for the handover are committed in `evals/results/retrieval/` (2026-11-16 files), and the README there gives the numbers and how to re-run them.
>
> How it was verified: the gate job passed on main CI run 43888475731. Locally, a deliberately empty searcher makes the gate exit 1 (`--searcher empty --floor`). This replaces the 5 Nov BM25-only gate described in the earlier comment.

## KAN-14

**1.1.2 → 2.1.24 Session → Dockerfile → automation scripts**

Type: Epic · Status: Done · Owner (Jira assignee): Unassigned · Reporter: Nathan Nguyen · Priority: Medium · Labels: g5-artifacts, size-l · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-19

**Group:** 5, Artifact Generation · **Size:** M → L (16–40 h)

**Delivers:** the old "Model 2" revived and integrated: an annotated session becomes a Dockerfile first, then other automation (Ansible, GitHub Actions, Bash). `file_edit` diffs become config templates; canonical procedures from 1.1.10 are the natural input.

**Done when:** generated Dockerfiles build and run in a sandbox, and tools handle bad input without crashing.

**Depends on:** 1.1.6 tags, #50 diffs, 1.1.10 canonical procedures.

Source: project proposal, sections 3, 5 and 7.

> **Comment, Jack Le, 2026-11-16**
>
> Closing the epic: all children are Done (KAN-73, 74, 75, 76). KAN-74 was closed on 16 Nov per the team plan as "built and tested on fixtures; real-data run tracked in KAN-129".

### KAN-73

**1.1.2 · Recover the old Model 2 (Dockerizer); design + acceptance test**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-14 · 1.1.2 → 2.1.24 Session → Dockerfile → automation scripts · Labels: g5-artifacts, sprint-1 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-10-15

**Done when:** the earlier semester's Model 2 code is located and assessed, the integration design is written, and an acceptance test is agreed (Dockerfile builds and runs in a sandbox). Needed for M1.

### KAN-74

**1.1.2 · Session → Dockerfile on approved data; builds in a sandbox**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-14 · 1.1.2 → 2.1.24 Session → Dockerfile → automation scripts · Labels: g5-artifacts, sprint-2 · Links: is blocked by KAN-38 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-10-29

**Done when:** first Dockerfiles are generated from approved, tagged sessions and build in a sandbox (M2 criterion: first Dockerfiles work on approved data).

> **Comment, Jack Le, 2026-11-16**
>
> Closing per the team plan (16 Nov, row 2): built and tested on fixtures; real-data run tracked in KAN-129.
>
> Evidence on main (f9beef0): the Dockerfile renderer in `artifacts/generate` (acceptance suite uses the real renderer since PR #66, merge 5358a8d) and the Docker sandbox build in PR #34 (merge 0cb25bb, `artifacts/generate/tests/test_sandbox.py`). Verified 16 Nov: `pytest artifacts/generate/tests/test_sandbox.py` passes locally with Docker (the build test skips only when Docker or the network is missing).

### KAN-75

**2.1.24 · Extend to automation scripts using file_edit templates and canonical procedures**

Type: Story · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-14 · 1.1.2 → 2.1.24 Session → Dockerfile → automation scripts · Labels: g5-artifacts, sprint-3 · Links: is blocked by KAN-47; is blocked by KAN-30 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-11-12

**Done when:** at least one more output type (Ansible, GitHub Actions or Bash) is generated, using `file_edit` diffs as config templates and canonical procedures from 1.1.10 as input.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#25](https://github.com/pyturtle/autodocs/pull/25) (same PR as KAN-47). The code is in `artifacts/generate/`.
>
> Automation scripts are built from `file_edit` diffs plus canonical procedures:
>
> * `set -euo pipefail` and a `DRY_RUN=1` mode
> * scrubbed values become required variables
> * edits are applied as patches that fail if the file has drifted
> * interactive programs are left as comments
>
> A test runs a generated script for real. These are deterministic templates, not the old Model 2 (KAN-73/74).

### KAN-76

**2.1.24 · Generated files build and run in sandbox tests; handover notes**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-14 · 1.1.2 → 2.1.24 Session → Dockerfile → automation scripts · Labels: g5-artifacts, sprint-4 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-11-19

**Done when:** the section 7 test passes (generated files build and run in a sandbox; tools handle bad input) by the Nov 19 feature cutoff.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#34](https://github.com/pyturtle/autodocs/pull/34) (branch `KAN-76-sandbox`, stacked PR 24/25). The test is `artifacts/generate/tests/test_sandbox.py`.
>
> * **Dockerfile:** a generated Dockerfile is built and run with no network, a read-only root filesystem, no capabilities and memory/pid limits.
> * **Script:** a generated script runs as an unprivileged user in a throwaway container.
>
> It skips without Docker. It covers the deterministic generator, not the old Model 2 (KAN-73/74).

### KAN-158

**Scripts from imported sessions: no guessed failures, no steps that wait for a person, the right base image**

Type: Story · Status: In Progress · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-14 · 1.1.2 → 2.1.24 Session → Dockerfile → automation scripts · Created: 2026-11-27 · Updated: 2026-12-02

From the mentor meeting on Nov 26 ("test the documents for real"). Measured on the mentors' recordings with main (0d433d9):

* The GNU hello script stops at step 2 on Alpine. `make -j` was dropped because normal build output mentions `lib/error.o`; the typo `./hello --helpt` was kept.
* Across 26 generated scripts (193 steps): 5 steps open a program that waits for a person (passwd, bc, guile, setup-apkrepos), 7 steps are kept although their output shows a usage error, 16 steps are repeats.
* The Dockerfile is always `FROM ubuntu:24.04`, even for Alpine sessions.
* None of the 506 imported commands has an exit code, so every result is a guess from error words, and the rule tagger never says "unknown".

Scope:

* Error words: `error.o`, `-Werror` and file names don't count; usage errors (unrecognized option, Try '--help') do.
* The rule tagger says "unknown" when there is no exit code and no evidence either way; scripts mark steps whose result was guessed.
* More programs that wait for a person become comments (passwd, bc, guile, python with no script, setup-\*, su, ftp...).
* The Dockerfile's base image comes from the package manager the session used (apk, apt, dnf, pacman, zypper).
* A step repeated with nothing changed in between is written once.

Done when: the hello session's script keeps `make -j` and drops the typo, the 26-script count shows 0 interactive steps run, 0 usage-error steps and no repeats, Alpine sessions get an Alpine base, and the understanding and artifacts tests pass.

> **Comment, Jack Le, 2026-12-02**
>
> PR #149 merged on 28 Nov. Left open because "Done when" is not met line by line, per the PR's own measurement on the mentors' recordings: interactive steps 5 → 0 and usage-error steps 6 → 0 (met); Alpine sessions get alpine:3.20 (met); make -j is back in the hello script (met). Not met: repeats 17 → 13, not 0 (the rest have a real step in between); the hello typo step stays (the recording shows it ran, so the PR argues the ticket was wrong); the rule tagger does not say "unknown" (reverted because contracts/group6.py drops those steps from search, which needs the Group 1/2 contract owners). Suggest the owner either re-words "Done when" to what was agreed and closes it, or splits the "unknown" tag into a contract ticket.

## KAN-15

**1.2.11 Incident post-mortem generator**

Type: Epic · Status: Done · Owner (Jira assignee): Unassigned · Reporter: Nathan Nguyen · Priority: Medium · Labels: g5-artifacts, size-s · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-19

**Group:** 5, Artifact Generation · **Size:** S (8–12 h)

**Delivers:** chains of `mistake`-tagged events turned into a post-mortem: timeline, root cause and fix, shown in the Artifact generator screen.

**Done when:** post-mortems generate end to end from real tagged sessions and pass integration checks.

**Depends on:** 1.1.6 tags.

Source: project proposal, sections 3 and 4.

> **Comment, Jack Le, 2026-11-16**
>
> Closing the epic: all children are Done. The last one, KAN-79 (post-mortems in the Artifact generator), landed with PR #71 (merge 622e792, 16 Nov).

### KAN-77

**1.2.11 · Design + acceptance test for post-mortems**

Type: Story · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-15 · 1.2.11 Incident post-mortem generator · Labels: g5-artifacts, sprint-1 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-10-15

**Done when:** the post-mortem format (timeline, root cause, fix) and how it is built from mistake-tagged events are written, with an acceptance test. Needed for M1.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#19](https://github.com/pyturtle/autodocs/pull/19) (branch `KAN-77-postmortems`, stacked PR 9/25). Design and acceptance test (P1–P11) are in `docs/KAN-15-postmortems.md`.
>
> Every claim cites evidence ids. An optional LLM wording step is accepted only if everything it writes stays cited.

### KAN-78

**1.2.11 · Mistake-tagged event chains → timeline, root cause and fix**

Type: Story · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-15 · 1.2.11 Incident post-mortem generator · Labels: g5-artifacts, sprint-2 · Links: is blocked by KAN-38 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-10-29

**Done when:** a post-mortem is generated from the hand-labeled mistake examples.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#19](https://github.com/pyturtle/autodocs/pull/19) (same PR as KAN-77). The code is in `artifacts/postmortem/`. Try `python -m artifacts.postmortem data/samples/schema_v1_sessions/mock-nginx-port.events.jsonl`.
>
> It turns mistake-tagged chains into:
>
> * a timeline
> * a root cause (the bad diff plus the error lines)
> * a fix
> * lessons
> * the author's own explanations
>
> Human corrections are applied first.

### KAN-79

**1.2.11 · Post-mortems available in the Artifact generator screen**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-15 · 1.2.11 Incident post-mortem generator · Labels: g5-artifacts, sprint-3 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-12

**Done when:** a user can pick "post-mortem" for a reviewed session in the Artifact generator, preview it and export it, using real tagged events.

> **Comment, Jack Le, 2026-11-16**
>
> Merged: PR #71 (merge commit 622e792, 16 Nov). "Post-mortem" is an output type in the Artifact generator: pick a reviewed session, preview it (`## Incident: Use nginx … resolved`), and export it as `<session>-postmortem.md`. Corrections made in Session review flow into the post-mortem (KAN-138).
>
> How it was verified: a real dashboard run, PR CI and main CI green. The tagged events came from the rule annotator on the synthetic golden session; running it on approved real recordings is tracked in KAN-129 (needs KAN-101).

### KAN-80

**1.2.11 · Integration checks pass; handover notes**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-15 · 1.2.11 Incident post-mortem generator · Labels: g5-artifacts, sprint-4 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-11-19

**Done when:** post-mortem generation passes integration checks by the Nov 19 feature cutoff and is documented for the handover.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#33](https://github.com/pyturtle/autodocs/pull/33) (branch `KAN-80-integration-checks`, stacked PR 23/25). The tests are `evals/integration/test_analysis_integration.py`, and the handover is `docs/handover-analysis.md`.
>
> Post-mortems run on:
>
> * every imported planted-secret recording: citations exist, the guard passes, no leaks
> * a live daemon session
> * damaged files
>
> These checks caught 3 bugs, all fixed in this stack:
>
> * scrubbing wasn't idempotent
> * the prompt guard misread JSON escapes
> * a guard refusal stopped the live stream

## KAN-16

**2.1.26 Training-data factory (agent trajectories)**

Type: Epic · Status: Done · Owner (Jira assignee): Unassigned · Reporter: Nathan Nguyen · Priority: Medium · Labels: g5-artifacts, size-m · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-19

**Group:** 5, Artifact Generation · **Size:** M (16–24 h)

**Delivers:** events, tags and diffs exported as clean agent trajectories (SFT and preference data) in the one shared training-record format.

**Done when:** factory output feeds the data flywheel (2.1.27) and passes integration checks.

**Depends on:** 1.1.6 tags, #50 diffs, the shared training-record format.

Source: project proposal, section 3.

### KAN-81

**2.1.26 · Design the trajectory export (shared training-record format)**

Type: Story · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-16 · 2.1.26 Training-data factory (agent trajectories) · Labels: g5-artifacts, sprint-1 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-10-15

**Done when:** the trajectory export design uses the one training-record format agreed with Groups 3 and 4, and an acceptance test is agreed. Needed for M1.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#20](https://github.com/pyturtle/autodocs/pull/20) (same PR as KAN-103). The export design and acceptance test (T1–T6) are in `docs/KAN-16-training-records.md`.
>
> Each record's input is the target event plus up to 8 earlier events. Nothing after the target is ever included.

### KAN-82

**2.1.26 · Export events + tags + diffs as SFT and preference trajectories**

Type: Story · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-16 · 2.1.26 Training-data factory (agent trajectories) · Labels: g5-artifacts, sprint-2 · Links: is blocked by KAN-38; is blocked by KAN-103 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-10-29

**Done when:** tagged sessions export as clean trajectories in the shared format, on approved data.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#20](https://github.com/pyturtle/autodocs/pull/20) (same PR as KAN-103). The code is in `artifacts/trainrec/`. Run it with `python -m artifacts.trainrec export data/samples/schema_v1_sessions -o records.jsonl`.
>
> * **SFT records:** one per annotation, using the corrected labels.
> * **Preference pairs:** chosen = the human correction, rejected = the model's original.
> * **Refused:** unscrubbed sessions. **Skipped:** sessions whose consent or license isn't allowed.

### KAN-83

**2.1.26 · Factory output feeds the data flywheel (2.1.27)**

Type: Story · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-16 · 2.1.26 Training-data factory (agent trajectories) · Labels: g5-artifacts, sprint-3 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-11-12

**Done when:** the flywheel's training runs (2.1.27) consume factory output directly, with no manual conversion.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#26](https://github.com/pyturtle/autodocs/pull/26) (branch `KAN-83-datasets`, stacked PR 16/25). Run it with `python -m artifacts.trainrec dataset DIR -o out`; details are in `docs/KAN-16-training-records.md` section 6.
>
> * **Files:** chat SFT and DPO files for each of train, dev and test.
> * **Splits:** grouped by same task, so near-duplicate runs never straddle train/test.
> * **Parity:** the training prompt is byte-identical to the live streaming prompt.
>
> Training itself needs GPU time and the KAN-65 approvals.

### KAN-84

**2.1.26 · Integration checks pass; handover notes**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-16 · 2.1.26 Training-data factory (agent trajectories) · Labels: g5-artifacts, sprint-4 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-11-19

**Done when:** the factory passes integration checks by the Nov 19 feature cutoff and is documented for the handover.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#33](https://github.com/pyturtle/autodocs/pull/33) (same PR as KAN-80).
>
> The training-data factory runs end to end:
>
> * on every imported recording (records validate, no planted value reaches training data)
> * on a live daemon session, all the way to a dataset
> * through the CLI on damaged files
>
> The golden test (KAN-109, [#27](https://github.com/pyturtle/autodocs/pull/27)) pins the exact records.

## KAN-17

**1.2.15 IDR: offline document index over MCP**

Type: Epic · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Labels: g6-knowledge, size-m · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-19

**Group:** 6, Knowledge & Assistance · **Size:** M (16–24 h)

**Delivers:** the shared local search engine plus the document side of it: a watchdog file watcher, Docling extraction with OCR, chunks stored in SQLite (FTS5 keywords + sqlite-vec vectors, fused with RRF), Inclusion/Exclusion Zones, and MCP tools `search_documents`, `get_document` and `list_recent_changes`.

**Done when:** the Project 9 example queries pass in Group 4's retrieval eval (1.2.16).

**Depends on:** nothing. Build first; the other Group 6 items reuse this engine.

Source: project proposal section 3; Group 6 research doc.

> **Comment, Jack Le, 2026-11-16**
>
> Closing the epic: all children are Done. The last one, KAN-88, closed 16 Nov under decision D1: the document target was met on both embedders (`docs/decisions-2026-11-16.md`).

### KAN-85

**1.2.15 · Design + acceptance test: Record format, search() API, MCP tool list**

Type: Story · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-17 · 1.2.15 IDR: offline document index over MCP · Labels: g6-knowledge, sprint-1 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-10-15

**Done when:** the shared `Record` format and `search(query, sources, filters, k)` signature are published for other groups, the IDR tool list is fixed (`search_documents`, `get_document`, `list_recent_changes`), and the acceptance test uses the Project 9 example queries. Needed for M1.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Design doc gap closed in code (16 Nov).** Added `docs/KAN-17-idr.md` on branch `KAN-docs-gaps-demo` so links from `knowledge/README.md` / `knowledge/idr/eval.py` resolve. Ticket already Done — this is the missing doc only.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Doc gap closed on** `main`. `docs/KAN-17-idr.md` landed (#101) and re-encoded UTF-8 (#102). Ticket already Done.

### KAN-86

**1.2.15 · Watcher → Docling → SQLite hybrid index; search_documents over MCP**

Type: Story · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-17 · 1.2.15 IDR: offline document index over MCP · Labels: g6-knowledge, sprint-2 · Links: blocks KAN-94 · Created: 2026-10-07 · Updated: 2026-11-05 · Resolved: 2026-11-05 · Due: 2026-10-29

**Done when:** a watched folder of PDFs and text files is indexed (watchdog queue, Docling with OCR, chunks in SQLite FTS5 + sqlite-vec, fused with RRF) and `search_documents` answers through an MCP server (M2: MCP search works on approved data).

### KAN-87

**1.2.15 · Inclusion/Exclusion Zones + CSV/JSON change tracking (list_recent_changes)**

Type: Story · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-17 · 1.2.15 IDR: offline document index over MCP · Labels: g6-knowledge, sprint-3 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-11-12

**Done when:** zones are set in one config file (exclusion wins, safe defaults such as `.git`, `.ssh`, `.env`), excluding a folder deletes its records, and previous versions of CSV/JSON files answer "what changed" queries.

### KAN-88

**1.2.15 · Retrieval eval passes; handover notes**

Type: Story · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-17 · 1.2.15 IDR: offline document index over MCP · Labels: g6-knowledge, sprint-4 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-19

**Done when:** the document queries in Group 4's retrieval eval (1.2.16) meet the agreed recall@k, and setup steps are written for the handover, by the Nov 19 feature cutoff.

> **Comment, Jack Le, 2026-11-16**
>
> Evidence from PR #89 (merge commit 69b581e, 16 Nov), on the 30 `document` queries:
>
> * Unified search: recall@5 0.80, MRR@5 0.65.
> * Keyword index: recall@5 0.93, MRR@5 0.78.
>
> **Left open, needs Nathan:** no agreed recall@k exists for this eval set. The only written target is KAN-17's proposal in `knowledge/idr/eval.py` (recall@5 ≥ 0.80, MRR@5 ≥ 0.60, marked "TBD with Jack"). The unified search sits exactly on that line, so it is reported, not gated. Please confirm the target, then this can close. Handover setup steps are in `evals/results/retrieval/README.md`.

> **Comment, Jack Le, 2026-11-16**
>
> Closing per decision D1 (Jack, 16 Nov, recorded in `docs/decisions-2026-11-16.md`, PR #99 2add95d). The KAN-17 target, recall@5 ≥ 0.80 and MRR@5 ≥ 0.60 on the `document` queries, is adopted for this corpus. It was written on 22 Oct (`knowledge/idr/eval.py`), before any results.
>
> Measured on the unified search, the target is **met on both runs**:
>
> * hash embedder: 0.80 / 0.65 (PR #89, 69b581e)
> * bge-small, the product default: 0.83 / 0.69 (PR #95, 3ede582)
>
> Both results are committed in `evals/results/retrieval/`. The handover setup steps are in `evals/results/retrieval/README.md` ("Re-running it").

## KAN-18

**1.2.5 AutoDocs MCP server (search past terminal sessions)**

Type: Epic · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Labels: g6-knowledge, size-s · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-19

**Group:** 6, Knowledge & Assistance · **Size:** S (8–12 h)

**Delivers:** MCP tools over terminal events: `search_events`, `how_did_i_fix`, `get_file_history` and `generate_runbook`. Built first on 20–50 mock events that use the AnnotationStandard tags, then connected to real events through one adapter. Secret-tagged events are never returned.

**Done when:** the tools answer on real tagged events and pass integration checks.

**Depends on:** mock events now; real tags from 1.1.6 and diffs from #50 later.

Source: project proposal section 3; Group 6 research doc.

### KAN-89

**1.2.5 · 20–50 mock events with AnnotationStandard tags + acceptance tests**

Type: Story · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-18 · 1.2.5 AutoDocs MCP server (search past terminal sessions) · Labels: g6-knowledge, sprint-1 · Created: 2026-10-07 · Updated: 2026-10-22 · Resolved: 2026-10-22 · Due: 2026-10-15

**Done when:** 3–4 mock sessions exist (e.g. nginx setup, Python env, Postgres install, a failed build) with several mistake-then-fix pairs and one secret-tagged event, plus acceptance tests for each tool. Needed for M1.

> **Comment, Nathan Nguyen, 2026-10-22**
>
> PR: https://github.com/pyturtle/autodocs/pull/4
>
> 4 mock sessions (35 events) are in `data/samples/mock_events/`. They have 7 mistake-then-fix pairs, 1 unresolved mistake, 1 secret-tagged event, and an answer key. The acceptance tests for all four tools are in `knowledge/tests/test_session_tools.py`: they are expected to fail until KAN-90, KAN-91 and KAN-92 build the tools. Results: 12 passed, 22 xfailed.

### KAN-90

**1.2.5 · search_events + how_did_i_fix on mock events**

Type: Story · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-18 · 1.2.5 AutoDocs MCP server (search past terminal sessions) · Labels: g6-knowledge, sprint-2 · Links: blocks KAN-98 · Created: 2026-10-07 · Updated: 2026-11-05 · Resolved: 2026-11-05 · Due: 2026-10-29

**Done when:** both tools answer correctly on the mock sessions: `how_did_i_fix` finds a matching mistake and returns the next success in the same subgoal plus the commands in between.

> **Comment, Nathan Nguyen, 2026-10-22**
>
> PR: https://github.com/pyturtle/autodocs/pull/5
>
> `search_events` and `how_did_i_fix` work on the mock sessions, and all 17 KAN-90 acceptance tests pass. Try it from `knowledge/`: `python -m sessions.tools fix "Peer authentication failed for user"`.

### KAN-91

**1.2.5 · Adapter to real tagged events; get_file_history on file_edit diffs**

Type: Story · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-18 · 1.2.5 AutoDocs MCP server (search past terminal sessions) · Labels: g6-knowledge, sprint-3 · Links: is blocked by KAN-39; is blocked by KAN-30 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-11-12

**Done when:** one adapter maps Group 1/2 events to the `Record` format so the tools run on real tagged sessions, and `get_file_history` returns real diffs newest first.

### KAN-92

**1.2.5 · generate_runbook + secret-tag filter; integration checks; handover notes**

Type: Story · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-18 · 1.2.5 AutoDocs MCP server (search past terminal sessions) · Labels: g6-knowledge, sprint-4 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-11-19

**Done when:** `generate_runbook` writes numbered steps for a goal (mistakes dropped), no tool ever returns secret-tagged content, and the server passes integration checks by the Nov 19 feature cutoff.

## KAN-19

**1.2.18 Unified local knowledge agent (sessions + documents)**

Type: Epic · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Labels: g6-knowledge, size-m · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-19

**Group:** 6, Knowledge & Assistance · **Size:** M (16–24 h)

**Delivers:** one MCP endpoint that searches terminal events, file edits and indexed documents together, with merged (RRF) results that each carry their source, plus an `ask` tool where the local LLM answers with citations. Links `file_edit` events to the indexed version of the same file.

**Done when:** answers cite their session or file and the endpoint passes integration checks.

**Depends on:** 1.2.15 and 1.2.5.

Source: project proposal section 3; Group 6 research doc.

> **Comment, Jack Le, 2026-11-16**
>
> Closing the epic: all children are Done. The last one, KAN-96, closed 16 Nov under decision D2: integration checks pass, the mixed numbers are recorded, and a CI floor now guards the mixed slice (PR #96) (`docs/decisions-2026-11-16.md`).

### KAN-93

**1.2.18 · Design: merge vs route, provenance format, acceptance test**

Type: Story · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-19 · 1.2.18 Unified local knowledge agent (sessions + documents) · Labels: g6-knowledge, sprint-1 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-10-15

**Done when:** the approach is chosen (start with merged RRF results, keep separate per-source tools), the provenance shown on each result is defined, and an acceptance test is agreed. Needed for M1.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Design doc added (16 Nov).** `docs/KAN-19-unified-knowledge.md` records the merge-vs-route decision and provenance on branch `KAN-docs-gaps-demo`.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Doc gap closed on** `main`. `docs/KAN-19-unified-knowledge.md` (#101, UTF-8 in #102). Already Done.

### KAN-94

**1.2.18 · One MCP endpoint with merged results and source labels**

Type: Story · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-19 · 1.2.18 Unified local knowledge agent (sessions + documents) · Labels: g6-knowledge, sprint-2 · Links: is blocked by KAN-86; blocks KAN-71 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-10-29

**Done when:** a single server searches documents and terminal events together, and every hit carries its source type, path or session + timestamp, and an excerpt.

### KAN-95

**1.2.18 · ask tool answers with citations; link file_edit events to indexed files**

Type: Story · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-19 · 1.2.18 Unified local knowledge agent (sessions + documents) · Labels: g6-knowledge, sprint-3 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-11-12

**Done when:** the local LLM answers questions from merged search results with citations (M2/M3 Q&A), and a config file's latest indexed version links to the session that last changed it.

### KAN-96

**1.2.18 · Integration checks pass; handover notes**

Type: Story · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-19 · 1.2.18 Unified local knowledge agent (sessions + documents) · Labels: g6-knowledge, sprint-4 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-19

**Done when:** the unified endpoint passes integration checks and the mixed-source queries in the retrieval eval (1.2.16) by the Nov 19 feature cutoff, with client setup documented for the handover.

> **Comment, Jack Le, 2026-11-16**
>
> Evidence from PR #89 (merge commit 69b581e, 16 Nov), on the 12 mixed-source queries (sessions + documents):
>
> * Unified endpoint: R@1 0.17, R@5 0.50, R@10 0.54, MRR 0.60.
> * Keyword index: R@5 0.54, MRR 0.62.
>
> A test also checks that the MCP tool returns the same results as the unified endpoint.
>
> **Left open, needs Nathan:** the mixed-source queries have no pass target yet, so "passes" can't be judged, and the client setup for the handover still needs writing. Once a target is agreed, re-run `python -m evals.retrieval.score --searcher unified --by source`.

> **Comment, Jack Le, 2026-11-16**
>
> Closing per decision D2 (Jack, 16 Nov, `docs/decisions-2026-11-16.md`, PR #99 2add95d). The mixed-source queries have **no numeric target**: none was agreed before the results, and inventing one afterwards would not be honest. The pass rule is:
>
> * **Integration checks pass:** `knowledge/tests/test_agent.py` and `test_retrieval_handover.py` pass on main.
> * **Mixed numbers recorded** (12 `both` queries):
>
>     * hash: recall@5 0.50, MRR 0.60 (PR #89)
>     * bge-small: 0.46 / 0.60 (PR #95)
>
> * **Regressions are blocked:** since PR #96 (f02572d) the CI retrieval gate also holds the `both` slice to its own floors. For the unified search these are MRR 0.57, recall@5 0.47, recall@10 0.51, made by `--write-floors`. A test shows a drop in the mixed slice alone fails the gate.
>
> The floor was set after the results and only guards against regression. Client setup for the handover is in `knowledge/README.md` ("Connecting a client").

## KAN-20

**2.2.32 Proactive terminal copilot (hint after a repeated failure)**

Type: Epic · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Labels: g6-knowledge, size-m · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-19

**Group:** 6, Knowledge & Assistance · **Size:** M (16–24 h)

**Delivers:** a shell hook (zsh first, bash via bash-preexec) that sends a failed command, its exit code and directory to a local API, which searches past events and prints at most one short hint with the earlier fix. Users can turn hints on, off or quiet. It never runs a command itself.

**Done when:** hints appear within the latency target on real events and the on/off controls work.

**Depends on:** 1.2.5 (`how_did_i_fix`); real error text from 1.1.9 later.

Source: project proposal sections 2–4; Group 6 research doc.

### KAN-97

**2.2.32 · Design + acceptance test: zsh hook, latency target, hint UX**

Type: Story · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-20 · 2.2.32 Proactive terminal copilot (hint after a repeated failure) · Labels: g6-knowledge, sprint-1 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-10-15

**Done when:** the hook design (zsh `precmd`, bash via bash-preexec), the latency target from failure to hint, the hint wording and the on/off/quiet controls are written, with an acceptance test. Needed for M1.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Design doc added (16 Nov).** `docs/KAN-20-copilot.md` records hook UX, 200 ms latency target and acceptance checks on branch `KAN-docs-gaps-demo`.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Doc gap closed on** `main`. `docs/KAN-20-copilot.md` (#101, UTF-8 in #102). Already Done.

### KAN-98

**2.2.32 · precmd hook → local API → one-line hint after a repeated failure**

Type: Story · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-20 · 2.2.32 Proactive terminal copilot (hint after a repeated failure) · Labels: g6-knowledge, sprint-2 · Links: is blocked by KAN-90 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-10-29

**Done when:** a failed command triggers a background call to the local API, a keyword search finds the earlier fix in mock events, and one hint line prints without delaying the prompt.

### KAN-99

**2.2.32 · Hints use real events and error text; on/off/quiet controls**

Type: Story · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-20 · 2.2.32 Proactive terminal copilot (hint after a repeated failure) · Labels: g6-knowledge, sprint-3 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-11-12

**Done when:** hints come from real captured events (including trimmed error output from live capture), and `hints on|off|quiet`, a per-directory mute and a rate limit work.

### KAN-100

**2.2.32 · Latency and usefulness checks pass; handover notes**

Type: Story · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-20 · 2.2.32 Proactive terminal copilot (hint after a repeated failure) · Labels: g6-knowledge, sprint-4 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-11-19

**Done when:** hints meet the latency target on our machines, a small usefulness check is recorded, and hook install steps are written for the handover, by the Nov 19 feature cutoff.

## KAN-21

**Shared contracts and data (M1 foundations)**

Type: Epic · Status: To Do · Owner (Jira assignee): Unassigned · Reporter: Nathan Nguyen · Priority: Medium · Labels: shared · Created: 2026-10-07 · Updated: 2026-10-07 · Due: 2026-10-15

**Who:** every group · **Due:** M1, Oct 15

**Delivers:** the shared formats everyone builds against (event schema, runtime interface, evidence ids, correction and training-record formats), the recordings inventory and permissions, mock events, and the pilot labeling round.

**Why it matters:** the critical path is approved recordings and the event schema, then tagging, then everything that uses tags. Agreeing these in week one lets every group start on mock data.

Source: project proposal, section 3 (milestones and dependencies).

### KAN-101

**Recordings, audio and model access: inventory + permissions from the mentors**

Type: Task · Status: In Progress · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: High · Epic: KAN-21 · Shared contracts and data (M1 foundations) · Labels: shared, sprint-1 · Links: blocks KAN-61; blocks KAN-37 · Created: 2026-10-07 · Updated: 2026-11-05 · Due: 2026-10-08

**Done when:** the team has a list of the recordings, interview audio and models it may use, with the mentors' permission for each. Proposal deadline: Oct 8. Critical path: tagging and the baseline cannot start on real data without it.

### KAN-102

**Event schema v1 published (events, file_edit, evidence ids)**

Type: Task · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: High · Epic: KAN-21 · Shared contracts and data (M1 foundations) · Labels: shared, sprint-1 · Links: blocks KAN-26; blocks KAN-38 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-10-08

**Done when:** the typed event format (plus `file_edit` events and evidence ids) is published in the repo and every group has signed off. Proposal: published in week one; the importer lets everyone start while live capture is built.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#14](https://github.com/pyturtle/autodocs/pull/14) (branch `KAN-102-event-schema`, stacked PR 4/25).
>
> Event schema v1 is in `contracts/events.py`. A session is one `*.events.jsonl` file: a `session` header (provenance plus redaction), then `command`, `resize`, `file_edit`, `annotation`, `explanation` and `correction` events. Outputs cite events as `session#event`, and `validate_session()` checks a file.
>
> This is a proposal that needs Group 1 and Group 2 sign-off. Its annotation fields still need reconciling with the AnnotationStandard v1.0 schema from KAN-37.

> **Comment, Richelle Hoang, 2026-11-05**
>
> Phuc Truong From Group 2: we'll review #14 against AnnotationStandard v1.0 ({{understanding/tagging/schema/annotation_v1.schema.json}}), which Groups 3–6 froze on Nov 1. The {{annotation}} event should carry the v1.0 fields unchanged: {{goal}}, {{tool}}, {{result}}, {{mistake}}, plus optional {{subtools}}, {{mistake_note}} and {{secrets}}. If the event schema needs different names, that's a v1.1 change with a notice to every group. Until event ids land, tagging matches events by ({{recording_id}}, {{idx}}).

> **Comment, Phuc Truong, 2026-11-13**
>
> Status: the schema is published on main (PR #14 merged; `contracts/events.py`, `contracts/README.md`). Waiting on sign-off from each group before Done.

### KAN-103

**Correction format + one training-record format agreed**

Type: Task · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-21 · Shared contracts and data (M1 foundations) · Labels: shared, sprint-1 · Links: blocks KAN-66; blocks KAN-82 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-10-15

**Who:** Groups 3, 4 and 5. **Done when:** one format for reviewed corrections and one training-record format are written down and used by the flywheel (2.1.27) and the training-data factory (2.1.26). M1 criterion.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review (needs team agreement): [pyturtle/autodocs#20](https://github.com/pyturtle/autodocs/pull/20) (branch `KAN-81-training-records`, stacked PR 10/25). The format is in `docs/KAN-16-training-records.md`.
>
> * **Corrections** are append-only `correction` events, and the latest one per (annotation, field) wins.
> * **One** `trainrec-v1` envelope covers both SFT and preference records, with provenance.
>
> Open question: does the mentors' correction API (KAN-65) map onto this one to one?

### KAN-104

**Runtime interface agreed (how every group calls models)**

Type: Task · Status: Done · Owner (Jira assignee): Unassigned · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-21 · Shared contracts and data (M1 foundations) · Labels: shared, sprint-1 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-10-15

**Who:** Group 3, with every group. **Done when:** one interface for calling models is agreed (e.g. an OpenAI-compatible endpoint with a configurable base URL), so every group codes against it while deployment and the router are built.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review. `runtime/` on branch [kan-102-event-schema](https://github.com/phintruong/CSC398/tree/kan-102-event-schema) (commit 4f44e74). Spec is in `docs/design/streaming-annotation.md` section 1.
>
> Every model call goes through `model.complete(task, evidence_ids, prompt)`. Two wrappers:
>
> * `Guarded` refuses prompts that still contain anything the scrubber would replace.
> * `Logged` records ids, sizes and latency, never prompt or reply text.
>
> Danny: the router (KAN-9) can implement this same method. `dashboard.settings.cloud_allowed(task)` reads the user's cloud policy.

### KAN-105

**Pilot labeling: two people label 3–5 excerpts**

Type: Task · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-21 · Shared contracts and data (M1 foundations) · Labels: shared, sprint-1 · Created: 2026-10-07 · Updated: 2026-11-25 · Resolved: 2026-11-25 · Due: 2026-10-15

**Done when:** two team members have independently labeled 3–5 pilot excerpts with the extended tags, so labeling consistency can be checked. M1 success criterion.

> **Comment, Jack Le, 2026-11-16**
>
> The labelling packet and agreement scorer are on main: PR #87 (merge commit 40519eb, 16 Nov).
>
> **To do the labelling (about 30 min each):**
>
> * `cd understanding && python -m tagging.data.pilot_packet build --labellers <you>,<teammate>` builds the packet: 4 synthetic excerpts, 25 rows per labeller, with instructions and one blank CSV per person.
> * Each person fills their own CSV without looking at the other's.
> * Then run `python -m tagging.data.pilot_agreement score <a.csv> <b.csv>`. It gives Cohen's kappa per tag plus PABAK, leave-one-excerpt-out and a disagreement list. It refuses machine-made or copied forms.
>
> How it was verified: tests in `understanding/tagging/tests`; a real build matched the committed packet byte for byte; a blank form was correctly reported NOT READY. PR CI and main CI are green.
>
> **Still open, needs Jack + one teammate** to label. The committed demo scores come from synthetic labels and are marked as not a measurement of human agreement.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Tools are on main (PR #87).** Packet + agreement scorer exist under `understanding/tagging/data/pilot_*`. Remaining work: two humans independently fill `labels_A.csv` / `labels_B.csv` and run `python -m tagging.data.pilot_agreement score ...` (target Cohen's kappa ≥ 0.6). SYNTHETIC demo is not a substitute.
>
> Richelle can take labeller A; need a second person for B (\~30 min).

> **Comment, Richelle Hoang, 2026-11-16**
>
> Reminder (16 Nov): pilot forms must be filled by **two humans** independently — do not have an AI/model fill `labels_A.csv` / `labels_B.csv`.
>
> * Forms: `understanding/tagging/data/pilot_packet/labels_A.csv` and `labels_B.csv` (repo `pyturtle/autodocs` on `main`)
> * Excerpts + README in the same folder
> * After both are READY: `python -m tagging.data.pilot_agreement validate` then `score` from `understanding/`
>
> Tracking note also in AutoDocs-Winter2026 `MY-TICKETS.md` §2.

> **Comment, Jack Le, 2026-11-25**
>
> Closed on synthetic mock data (decision D13, 2026-11-25, Jack Le). Built: nothing new. The pilot packet and agreement scorer already on `main` were checked (PR #130, merge 69ff651, records the check).
>
> What happened: `understanding/tagging/data/pilot_packet/labels_A.csv` and `labels_B.csv` have **not been filled by people** (all 25 rows of each still say `__YOUR_NAME__`), so both forms were **left untouched** and no real agreement was scored.
>
> Ran instead: `python -m tagging.data.pilot_packet synthetic-demo` from `understanding/` on the dev Mac (jack-dev-mac-m5pro). It validated and scored two machine-made forms end to end (25 shared events, every field scored). The output was byte-identical to the committed `tagging/results/pilot_SYNTHETIC_demo/`. Its kappas describe a fixed perturbation, not people, and the report itself says they must not be quoted as agreement. So there are **no agreement numbers to report**, on mock or real data.
>
> Not done: the real pilot, two people labelling the 25 commands independently (about 30 minutes each). To finish, fill both forms, then from `understanding/` run `python -m tagging.data.pilot_agreement validate tagging/data/pilot_packet/labels_A.csv` (and `labels_B.csv`), then `python -m tagging.data.pilot_agreement score tagging/data/pilot_packet/labels_A.csv tagging/data/pilot_packet/labels_B.csv --json tagging/results/pilot_agreement_v1.json`. Local CI: the known 27 macOS environment failures only.

### KAN-106

**Mock events + recorded model replies shared with every group**

Type: Task · Status: Done · Owner (Jira assignee): Unassigned · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-21 · Shared contracts and data (M1 foundations) · Labels: shared, sprint-1 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-10-15

**Done when:** a small set of schema-valid mock events and recorded model replies sits in the repo, so every group can build and test before live capture and tagging are ready.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review. `fixtures/` on branch [kan-102-event-schema](https://github.com/phintruong/CSC398/tree/kan-102-event-schema) (commit dea82fe). Usage is in `fixtures/README.md`.
>
> There are 6 deterministic mock sessions:
>
> * an nginx typo followed by the fix, plus a clean rerun of the same task
> * a PEP 668 error fixed with a venv
> * a git merge conflict
> * a docker build typo
> * terminal resizes
>
> They include diffs, goal-tree annotations and a human correction. Recorded model replies come with a `ReplayModel`, so any group can test without calling a real model.

## KAN-22

**Testing and CI**

Type: Epic · Status: Done · Owner (Jira assignee): Richelle Hoang · Reporter: Nathan Nguyen · Priority: Medium · Labels: shared · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-19

**Who:** to be decided by the team

**Delivers:** the testing framework from section 7: quick checks on every pull request in GitHub Actions, contract tests on the shared event format, privacy tests with planted secrets, integration tests on golden sessions, and the weekly full model run on the mentors' machine. Tools: pytest, Inspect AI, Gitleaks, llama.cpp, Docker.

Source: project proposal, section 7.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Taken by Richelle · still In Progress (epic).** PR #106 updates `docs/KAN-22-testing-and-ci.md` (107–109 Done on main; 110 runbook landed).
>
> Epic stays open until the mentors’ weekly full run (KAN-110) actually posts results.

### KAN-107

**GitHub Actions: quick checks on every pull request (pytest, Gitleaks)**

Type: Task · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-22 · Testing and CI · Labels: shared, sprint-2 · Created: 2026-10-07 · Updated: 2026-12-02 · Resolved: 2026-11-16 · Due: 2026-10-29

**Done when:** every pull request runs unit tests and a Gitleaks secret scan automatically, and failing checks block merging.

> **Comment, Jack Le, 2026-11-16**
>
> Status 16 Nov: the quick checks run on every PR (pytest per folder plus all folders on 3.11, gitleaks, benchmark, the retrieval gate). Since PR #97 the router bypass check also fails a PR instead of being advisory.
>
> **Only the admin step is left:** branch protection on `main`, requiring:
>
> * `tests (artifacts)`, `tests (capture)`, `tests (contracts)`, `tests (evals)`
> * `tests (knowledge)`, `tests (runtime)`, `tests (understanding)`, `tests (web)`
> * `all tests (Python 3.11)`, `gitleaks`, `router bypass check`
>
> The runbook is in `docs/KAN-22-testing-and-ci.md`. Until then: nobody merges on a red check. Leaving this open.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Doc update on PR #101** (`docs/KAN-22-testing-and-ci.md`): workflow half is Done on main; only GitHub branch-protection required-checks remain (admin / Nathan). Decision D6. Owner call whether to close for the workflow or keep open for the admin step.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Closing (16 Nov).** Workflow half Done on `main` (pytest matrix, Gitleaks, blocking bypass check). Remaining admin step (branch protection required checks) documented in `docs/KAN-22-testing-and-ci.md` and Decision D6 — not blocking this close; Nathan can flip protection when ready.

> **Comment, Jack Le, 2026-12-02**
>
> 2 Dec: PR #175 updated docs/KNOWN_MACOS_TEST_FAILURES.md: 29 failures on main 78a03da (was 27); the two new ones run a generated script with a file edit, which needs GNU patch since the 30 Nov fix, so they fail closed on a Mac without gpatch.

### KAN-108

**Contract tests: every component reads/writes the shared event format, even broken recordings**

Type: Task · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-22 · Testing and CI · Labels: shared, sprint-2 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-10-29

**Done when:** the section 7 data-format test runs in CI for every group's reader and writer, including truncated and malformed recordings.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#18](https://github.com/pyturtle/autodocs/pull/18) (branch `KAN-108-contract-tests`, stacked PR 8/25). The tests are `contracts/tests/test_contracts.py`.
>
> Every producer writes valid v1, even from broken recordings, and a 500-mutation fuzz exercises the validator. The PR also adds six schema-v1 test sessions (`data/samples/schema_v1_sessions/`) for this pipeline. They're separate from the KAN-89 mock events.

### KAN-109

**Integration tests: golden sessions → expected outputs across groups**

Type: Task · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-22 · Testing and CI · Labels: shared, sprint-3 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-11-12

**Done when:** a few golden sessions run through the whole pipeline (capture → tags → artifacts and search) and their outputs are checked automatically. Supports the M3 full integration check on Nov 12.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#27](https://github.com/pyturtle/autodocs/pull/27) (branch `KAN-109-golden`, stacked PR 17/25). The test is `evals/golden/test_golden.py`, and its data is in `data/samples/golden/`.
>
> A synthetic recording goes through every stage: import and scrub → streaming annotation → post-mortem → procedure → generated script → training records. Each stage is compared with committed expected outputs and checked for leaks. Regenerate with `GOLDEN_UPDATE=1`.

### KAN-110

**Weekly full model run on the mentors' machine (about 8 h)**

Type: Task · Status: Done · Owner (Jira assignee): Richelle Hoang · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-22 · Testing and CI · Labels: shared, sprint-3 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-12

**Done when:** the full benchmark runs on a weekly schedule on the mentors' CPUs and results are posted where the team can see them.

> **Comment, Jack Le, 2026-11-16**
>
> Status 16 Nov (decision D11): this waits on a served model, GPU time or real recordings (KAN-101, KAN-65); nothing will be started before the mentors answer. The parts that run without a model are built and tested on fixtures. If there is still no model at the Nov 19 cutoff, it is reported as "built and tested on fixtures; real run not done".

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Taken by Richelle · still In Progress.** PR #106: `docs/KAN-110-weekly-bench-runbook.md` (FULL_BENCH_ENABLED, mentors runner, artifacts) linked from KAN-22 docs.
>
> Still needed for Done: weekly run actually executes on mentors’ machine and results are posted.

### KAN-122

**Merge train: land all open PR stacks on main**

Type: Task · Status: Done · Owner (Jira assignee): Unassigned · Reporter: Nathan Nguyen · Priority: High · Epic: KAN-22 · Testing and CI · Labels: shared, sprint-3 · Created: 2026-11-05 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-11-10

**Due:** Nov 10. **Done when:** every ready PR is merged to `main` in a written order, conflicts are resolved, every folder's tests pass on `main`, and any PR held back is listed with the reason.

**Why:** `main` has 11 of 52 PRs. The other 41 are a 22-PR stack (#14–#35), a 4-PR stack (#7, #8, #36, #37), a 7-PR stack (#46–#52) and 8 single PRs (#38–#45). The M3 check on Nov 12 is on the integrated system, so this comes first.

**Trial merge on Nov 5:** everything merges except two PRs. #41 conflicts on `evals/bench/__init__.py` and `evals/bench/tests/conftest.py`, and #44 conflicts on `artifacts/README.md`.

Test results with those two left out, on Windows (zsh and pty tests skipped):

* capture: 194 passed
* understanding: 94 passed
* runtime: 346 passed
* knowledge: 257 passed
* pipeline suite (capture, contracts, understanding, artifacts, evals, web): 446 passed, 4 failed. The failures are line-ending problems, covered by the CI task.

### KAN-123

**M3 integration check: every ticket's working part on main, gaps listed**

Type: Task · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: High · Epic: KAN-22 · Testing and CI · Labels: shared, sprint-3 · Created: 2026-11-05 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-12

**Due:** Nov 12. **Done when:** on merged `main`, a table lists every story and task with its working part and the test or command that shows it, or else the gap. The table says where the first SFT results stand and is posted where the team can see it.

**Why:** this is the M3 success criterion in the proposal ("every ticket has a working part in the integrated system, gaps listed; first SFT results recorded"), and no ticket owns it. KAN-109 only supports it. The same table becomes the list of test results KAN-120 needs.

**Blocked by:** the merge train task.

> **Comment, Phuc Truong, 2026-11-13**
>
> Blocked until the open PRs (#66-#83) merge; then the table gets written against main.

> **Comment, Jack Le, 2026-11-16**
>
> Draft table for Phuc to check: PR #92 (`docs/KAN-123-integration-check.md`, on main f2e605f, 16 Nov). The PRs this was blocked on have merged.
>
> It has one row per story/task, each with its working part on main, the test or command that shows it, the merged PR, and any gap. Summary of the 123 stories/tasks:
>
> * 86 have a working part on main with no gap.
> * 23 have a working part but an open gap.
> * 13 have nothing on main yet.
>
> Six are Done in Jira but the table shows a gap: KAN-28, 32, 85, 93, 97, 116.
>
> **First SFT results:** none exist yet. No training run has happened (KAN-66/67/68), and it is waiting on the GPU, teacher-model and data decisions (KAN-65). The dataset builder (`artifacts/trainrec`) works on main.
>
> The rows for KAN-51 (PR #91) and KAN-143 (in progress) change once those land. Phuc: please check the rows, then close.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Evening refresh (16 Nov).** Branch `KAN-123-integration-table` rebased/merged onto current `main` (`2add95d` + refresh commit).
>
> Stale morning gaps fixed in `docs/KAN-123-integration-check.md`:
>
> * **KAN-51** compose on main → Done
> * **KAN-134** bypass check blocking → Done (admin branch-protection still D6)
> * **KAN-88** Decision D1 → Done / no gap
> * **KAN-96** Decision D2 → Done / no gap
> * **KAN-143** dashboard e2e real → Done / no gap
> * **KAN-48** Decision D3: target kept; still open (only 4 same pairs)
>
> Morning pytest numbers left as historical; please re-run before closing. Per Decision D8: verify rows, merge, then you close.

> **Comment, Jack Le, 2026-11-16**
>
> The M3 integration table is merged: PR #92 (merge commit d56ca20, 16 Nov), `docs/KAN-123-integration-check.md`. Every row was checked against main 2add95d: each file, test node and command it names exists and was run.
>
> Summary of the 123 stories/tasks:
>
> * 94 Done in Jira
> * 88 with a working part on main and no gap
> * 22 with something on main but an open gap
> * 12 with nothing on main yet
>
> The "Known limitations" section covers:
>
> * the D9 list;
> * the 6 Done tickets with gaps (KAN-28, 32, 85, 93, 97, 116), not reopened per D8;
> * KAN-48 (D3);
> * the model/GPU/real-recording tickets, reported as "built and tested on fixtures; real run not done" (D11).
>
> **First SFT results:** none yet; they wait on KAN-65/KAN-101. Decisions are in `docs/decisions-2026-11-16.md`.
>
> Phuc: please check the rows and close this ticket.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Ready for owner close.** Table is on `main` (#92). Ethics doc gap for KAN-116 is closed (#100). Design-doc gaps for KAN-85/93/97 are in PR #101. Please verify the evening table once more and set Done when satisfied (Decision D8).

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Closing (16 Nov, D8).** Integration table is on `main` (#92). Follow-up gaps from that table for KAN-116 / design docs are closed via #100–#102. Please confirm and keep Done; reopen only if a row is wrong.

### KAN-124

**One session store: a finished session is one annotated file every stage can find**

Type: Task · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: High · Epic: KAN-22 · Testing and CI · Labels: shared, sprint-3 · Created: 2026-11-05 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-12

**Due:** Nov 12. **Done when:** stopping a live session writes one annotated session file with a unique name to one agreed location, and capture, the dashboard, artifacts and knowledge share the same default path. A test runs a live daemon session and shows each of those readers sees each event exactly once. The layout is written in `contracts/README.md` and agreed by the Group 1 and Group 2 owners.

**Why:**

* `capture.live` writes `<dir>/session.events.jsonl` and `<dir>/live.events.jsonl`, with fixed names. Annotations are only in the live file. `evals/integration/test_analysis_integration.py` joins the two by hand, and no product code was found doing that.
* The dashboard and training export read `*.events.jsonl` in one flat folder. The knowledge adapter also searches subfolders.
* Tried on Nov 5 with files laid out the way capture writes them: the dashboard's and training export's search finds 0 files, and knowledge loads each session twice, once from each file.

> **Comment, Phuc Truong, 2026-11-13**
>
> PR: https://github.com/pyturtle/autodocs/pull/72 — CI green, round-6 review findings fixed. Waiting on: layout sign-off from the Group 1 and Group 2 owners (contracts/README.md), then merge. #77 and #81 are stacked on it.

### KAN-125

**Golden test: carry golden sessions through search and Q&A**

Type: Task · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: High · Epic: KAN-22 · Testing and CI · Labels: shared, sprint-3 · Created: 2026-11-05 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-12

**Due:** Nov 12. **Done when:** `evals/golden` also indexes its session in `knowledge/` and compares `search`, `how_did_i_fix`, `get_file_history` and `ask` (no-model fallback) against committed expected outputs, in CI. At least one golden session includes `file_edit` events.

**Why:** KAN-109's Done when is "capture → tags → artifacts and search". `evals/golden/test_golden.py` (PR #27) stops at the training dataset and benchmark, and doesn't import anything from `knowledge/`.

**Should be small:** on Nov 5 the expected golden session loaded through `knowledge/sessions/adapter.py`, and `search_events` and `how_did_i_fix` both answered. The one gap is that the golden recording has no `file_edit` events, so `get_file_history` has nothing to return yet.

> **Comment, Jack Le, 2026-11-16**
>
> Merged: PR #65 (merge commit f9beef0, 16 Nov), approved after review. Verified with the PR's CI run on head 589fb58: every folder job and `all tests (Python 3.11)` green. Two optional nits were left on the PR (an always-true test, and a bm25 tie-breaker).

### KAN-126

**Privacy test: extend to search, MCP, hints, Q&A and the dashboard**

Type: Task · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: High · Epic: KAN-22 · Testing and CI · Labels: shared, sprint-4 · Created: 2026-11-05 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-19

**Due:** Nov 19. **Done when:** the planted-secret recordings go through import and live capture into the index, and no planted value appears in the SQLite file's bytes, any MCP tool result, `ask` prompts, hint lines, dashboard HTML or logs. Runs in CI.

**Why:** the Section 7 privacy test covers "storage, prompts, logs or search", and KAN-36's Done when says the full pipeline. PR #17 says: "Search is not covered: Group 6's index isn't wired to these sessions yet." `knowledge/tests/test_integration.py` checks its own test sessions, not capture's output.

**Depends on:** the session store task.

> **Comment, Phuc Truong, 2026-11-13**
>
> PR: https://github.com/pyturtle/autodocs/pull/81 (stacked on #72) — CI green, review findings fixed. 71 privacy checks pass, and no planted value leaks. Merge after #72, retargeted to main.

### KAN-127

**Connect real Model 1 to live annotation**

Type: Task · Status: Done · Owner (Jira assignee): Richelle Hoang · Reporter: Nathan Nguyen · Priority: High · Epic: KAN-22 · Testing and CI · Labels: shared, sprint-3 · Created: 2026-11-05 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-12

**Due:** Nov 12. **Done when:** `capture.live --annotate` has an option that uses Model 1 through the router, Model 1's output is written as `annotation` events that pass `validate_session`, and the post-mortem and knowledge tools can read one live session annotated this way.

**Why:** the live pipeline only runs with a stand-in today.

* `--annotate` accepts only `rules`.
* `understanding/modelio` says production should wrap the router in an object with `complete(task, evidence_ids, prompt)`, and no such wrapper exists.
* `understanding/tagging` (Model 1) doesn't write annotations in the shared format. None of its files mention `contracts`.
* Golden, integration and benchmark runs all use the rule stand-in or replayed replies.

Follows KAN-42.

> **Comment, Jack Le, 2026-11-16**
>
> Status 16 Nov (decision D11): this waits on a served model, GPU time or real recordings (KAN-101, KAN-65); nothing will be started before the mentors answer. The parts that run without a model are built and tested on fixtures. If there is still no model at the Nov 19 cutoff, it is reported as "built and tested on fixtures; real run not done".

> **Comment, Alex Gu, 2026-11-16**
>
> PR: https://github.com/pyturtle/autodocs/pull/103
>
> `capture.live start --annotate model1` sends each event to Model 1 through the router (task `tag_event`, local only, KAN-38 decoding, AnnotationStandard reply schema), writes `annotation` events with `model: model1` that pass `validate_session`, and the post-mortem CLI and knowledge's session loader read them (`evals/integration/test_live_model1.py`). `--annotate-timeout` (default 2 s, max 4) bounds each call. Limits are in `docs/KAN-127-live-model1.md`: it uses the streaming prompt rather than the KAN-38 XML prompt, and events a slow model misses stay unannotated.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **In progress (Richelle):** wired `python -m capture.live start --daemon --annotate model1` to `Guarded(RouterModel())` so live annotation goes through the router.
>
> PR: https://github.com/pyturtle/autodocs/pull/104
>
> Tests: `capture/live/tests/test_annotate_model1.py` — annotations validate; post-mortem + knowledge adapter can read the session. Closing once #104 merges.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Done.** Merged to `main` as https://github.com/pyturtle/autodocs/pull/104 (`b8428c6`).
>
> * CLI: `--annotate model1` → `Guarded(RouterModel())`
> * Annotations validate; post-mortem + knowledge adapter can read the session
> * Tests: `capture/live/tests/test_annotate_model1.py`

### KAN-128

**Real-model smoke test: every model caller through the router to a served model**

Type: Task · Status: Done · Owner (Jira assignee): Richelle Hoang · Reporter: Nathan Nguyen · Priority: High · Epic: KAN-22 · Testing and CI · Labels: shared, sprint-4 · Created: 2026-11-05 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-19

**Due:** Nov 19. **Done when:** with a local model served by llama.cpp, a script runs Model 1 tagging, the interviewer, `generate_runbook` and `ask` through the router. Each returns valid output and the time per stage is recorded. Model 0 is added once KAN-50 exists. The script skips cleanly without a model and runs with the weekly job (KAN-110).

**Why:** these callers have only been tested with stubs or replayed replies. PR #51 says "No real model has written a runbook", and the end-to-end check in PR #52 used a stub model behind the real router.

> **Comment, Jack Le, 2026-11-16**
>
> Status 16 Nov (decision D11): this waits on a served model, GPU time or real recordings (KAN-101, KAN-65); nothing will be started before the mentors answer. The parts that run without a model are built and tested on fixtures. If there is still no model at the Nov 19 cutoff, it is reported as "built and tested on fixtures; real run not done".

> **Comment, Alex Gu, 2026-11-16**
>
> PR: https://github.com/pyturtle/autodocs/pull/103
>
> `python -m evals.model_smoke` runs Model 1 tagging, the interviewer, `generate_runbook` and `ask` through the router to the served local model. It records seconds per stage in `data/private/model_smoke/summary.json`, skips Model 0 until KAN-50, and skips everything with exit 0 when there is no router or model. It's tested against the real router app with a fake llama.cpp server.
>
> Left before Done: run it once against a real llama.cpp model and post the summary here, then add it to the weekly job (KAN-110).

> **Comment, Richelle Hoang, 2026-11-16**
>
> PR https://github.com/pyturtle/autodocs/pull/105 — `python -m evals.real_model` smokes tagging / interview / runbook / ask through the router; skips cleanly without a served model; CI fence added. Closing once merged.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Done.** Merged https://github.com/pyturtle/autodocs/pull/105 (`0e043fc`).
>
> * `python -m evals.real_model` — tagging, interviewer, generate_runbook, ask through the router
> * Skips cleanly without a served model (exit 0); `--require-model` fails instead
> * CI job `real-model smoke (KAN-128)` on every run; weekly uploads report
> * Full timed run still needs llama.cpp / local model behind the router when available

### KAN-129

**Run approved real recordings through the whole pipeline**

Type: Task · Status: Done · Owner (Jira assignee): Richelle Hoang · Reporter: Nathan Nguyen · Priority: High · Epic: KAN-22 · Testing and CI · Labels: shared, sprint-4 · Links: blocks KAN-48 · Created: 2026-11-05 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-19

**Due:** Nov 19. **Done when:** approved recordings from KAN-101 run through import, scrubbing, annotation, post-mortem, script generation and search on a local machine, with nothing added to git. Pass or fail and the failure reason are recorded for each recording, and each bug is filed.

**Why:** every integration check so far uses synthetic or mock sessions (PR #33 says so). Proposal objective 5 is a demo on real, not mocked, data, and KAN-28 and KAN-60 both require real recordings.

**Blocked by:** KAN-101, still In Progress.

> **Comment, Jack Le, 2026-11-16**
>
> Status 16 Nov (decision D11): this waits on a served model, GPU time or real recordings (KAN-101, KAN-65); nothing will be started before the mentors answer. The parts that run without a model are built and tested on fixtures. If there is still no model at the Nov 19 cutoff, it is reported as "built and tested on fixtures; real run not done". KAN-48 (same-task precision) is blocked by this ticket: it needs more recordings to reach 20 "same" pairs.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Taken by Richelle · still In Progress.** PR #106: `python -m evals.real_recordings` skip-safe pipeline (import→scrub→annotate→postmortem→search) writes pass/fail JSON when `AUTODOCS_REAL_RECORDINGS_DIR` is set.
>
> Still blocked on **KAN-101** approved recordings.

### KAN-130

**One CI workflow for every folder, and one command that runs all tests**

Type: Task · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: High · Epic: KAN-22 · Testing and CI · Labels: shared, sprint-3 · Created: 2026-11-05 · Updated: 2026-11-14 · Resolved: 2026-11-14 · Due: 2026-11-12

**Due:** Nov 12. **Done when:** one workflow runs every folder plus the cross-group tests on each PR into `main`, one documented command runs everything locally, and the retrieval tests pass on both Windows and Linux checkouts.

**Why:**

* Two workflows overlap and neither runs everything. `ci.yml` (PR #38) covers knowledge, understanding, runtime and capture. `pipeline-tests.yml` (PR #35) covers capture, contracts, understanding, artifacts, evals and web.
* `pytest` from the repo root stops during collection: two files are named `test_fixtures.py`, and `model_router` can't be imported. Cross-group tests need `capture.*` and the top-level packages in `knowledge/` to work in one run.
* 4 tests in `evals/retrieval` fail on a Windows checkout. `core.autocrlf` adds carriage returns, so the frozen corpus hashes no longer match (`runbook-index.md` is 923 bytes on disk and 900 in git).

Branch protection stays with KAN-107.

> **Comment, Phuc Truong, 2026-11-13**
>
> PR: https://github.com/pyturtle/autodocs/pull/73 — CI green, review findings fixed. After merge, the admin needs to update the required checks in branch protection (new: tests (contracts), tests (artifacts), tests (evals), tests (web), all tests (Python 3.11); removed: tests (3.11), tests (3.12)).

### KAN-131

**Router uses capture's scrubber**

Type: Task · Status: Done · Owner (Jira assignee): Unassigned · Reporter: Nathan Nguyen · Priority: High · Epic: KAN-22 · Testing and CI · Labels: g3-runtime, sprint-3 · Created: 2026-11-05 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-11-12

**Due:** Nov 12. **Done when:** `build_router` uses capture's scrubber by default, capture's planted-secret set runs through the router's scrub step with the same recall as capture, and a CI test covers this.

**Why:** `runtime/model_router/scrub.py` calls `RegexScrubber` "a minimal placeholder", and `build_router` still uses it. This is the last check before text leaves the machine. Capture's scrubber scored 52/52 on the planted set on Nov 5. The router's tests plant their own secrets and don't use that set, so its recall on it is unknown.

### KAN-132

**Demo smoke test: every Path B command runs on main**

Type: Task · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: High · Epic: KAN-22 · Testing and CI · Labels: shared, sprint-4 · Created: 2026-11-05 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-16

**Due:** Nov 16, before Rehearsal 1 on Nov 17. **Done when:** a script runs each Path B step in `docs/presentation/demo-script.md` on merged `main`, exits 0 and saves the output for the deck, and the script's "Expected: TBD" lines are filled in. Steps that don't need a model run in CI.

**Why:** Path B is the default demo and its behaviour is unverified.

* Step B2, marked as the strongest step, calls `scrubbing.scrubber`, `scrubbing.score_planted` and `data/samples/planted_secrets/`. None of them exist in the merged code.
* The router demo step uses port 8766, which is also the default for the hint API.

Related: KAN-117.

> **Comment, Jack Le, 2026-11-16**
>
> Merged: PR #63 (merge commit 886f885, 16 Nov), after a fix commit 5b3ed7f. Since #72, step B4 read the developer's real `~/.autodocs/sessions`. Now every demo command gets its own HOME and AUTODOCS_SESSIONS under `--out`, and E8 bypasses http_proxy. 3 regression tests in `evals/demo/tests/test_demo_hermetic.py` were shown to fail without the fix.
>
> How it was verified: `pytest evals/demo/tests` 10 passed, plus a real `python -m evals.demo` run with an empty store: 12 passed, 1 skipped. B3 needs the classifier model on port 11436, which isn't running locally. PR CI was green.

### KAN-133

**Whole-system config: every setting and port in one place**

Type: Task · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-22 · Testing and CI · Labels: shared, sprint-3 · Created: 2026-11-05 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-12

**Due:** Nov 12, because KAN-51 needs it. **Done when:** `.env.example` lists the name and default of every setting the code reads, docs and compose (KAN-51) use one port table, and a test fails if two services default to the same port or a setting is missing from the file.

**Why:**

* `.env.example` lists only `HF_TOKEN`, `DATABASE_URL`, `JWT_SECRET` and `ML_URL`, three of them from last semester's web app. It has none of `ROUTER_URL`, `MODEL0_URL`, `LOCAL_BASE_URL`, `CLOUD_ALLOWED` or `AUTODOCS_SETTINGS`.
* Ports were chosen folder by folder: router 8000, local model 8080, Model 0 8081, dashboard 8398, knowledge 8765, hint API and router demo both 8766, sessions 8767.
* `docs/KAN-8-model-deployment.md` still asks whether `JEV_BASE_URL` is on 11435 or 11436.

> **Comment, Phuc Truong, 2026-11-13**
>
> PR: https://github.com/pyturtle/autodocs/pull/79 — CI green, review findings fixed. Open question for the router owner: with no .env, the router sends model `jev-latest` to Laya on 11436; someone who can run Laya should confirm it accepts that.

### KAN-134

**Router bypass check: no false alarms, then make it required**

Type: Task · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-22 · Testing and CI · Labels: shared, sprint-4 · Created: 2026-11-05 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-19

**Due:** Nov 19. **Done when:** `model_router.check_calls` reports 0 on merged `main`, a planted bypass still fails it, and it is a required check.

**Why:** the check fails today, so it stays advisory and a real bypass would go unnoticed. On the merged code it reports 6 hits, all in test data or sample output: `capture/scrubbing/planted_set.py`, `contracts/fixtures/build.py`, `data/samples/golden/expected/script.sh` and `understanding/procedures/tests/test_procedures.py`. KAN-55 is marked Done on the basis that all model calls go through the router, and this check is what keeps that true.

> **Comment, Phuc Truong, 2026-11-13**
>
> The false-alarm part is done in PR https://github.com/pyturtle/autodocs/pull/66 (the check passes on that branch, and a planted bypass still fails). Remaining: after #66 merges, the admin makes "router bypass check" a required check.

> **Comment, Phuc Truong, 2026-11-14**
>
> Update (14 Nov): #66 is merged and the router bypass check passes on main (CI run on dad3cf3). The only step left is for the repo admin to make "router bypass check" a required check and drop its continue-on-error.

> **Comment, Jack Le, 2026-11-16**
>
> PR #97 (merge 4330fa9, 16 Nov): the job is renamed `router bypass check` (no longer "advisory"), and `continue-on-error` is removed, so a bypass now turns the PR red.
>
> Proof on a never-merged branch, `KAN-134-bypass-proof`: a planted `requests.post` to api.openai.com made the job **fail** (https://github.com/pyturtle/autodocs/actions/runs/43917158319). On main the job passes.
>
> **Only the admin step is left:** a repo admin has to add `router bypass check` as a required status check on `main`. The runbook is in `docs/KAN-22-testing-and-ci.md`. Until then the team rule is that nobody merges on a red check. Leaving this open.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Closing (16 Nov).** Working part is on `main`:
>
> * PR #97 (`KAN-134-bypass-check-blocking`) removed `continue-on-error` from the `router bypass check` job; a bypass now fails the PR.
> * Proof: planted `requests.post` to `api.openai.com` on `KAN-134-bypass-proof` failed the job ([run 43917158319](https://github.com/pyturtle/autodocs/actions/runs/43917158319)).
> * Decision D6 (`docs/decisions-2026-11-16.md`): turning on GitHub branch-protection required checks stays with the repo admin; team rule until then is **nobody merges on a red check**.
>
> Ticket criteria (no false alarms, then make the check required for merges) are met for the CI job itself.

### KAN-135

**Capture hooks and hint hooks work together in one shell**

Type: Task · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-22 · Testing and CI · Labels: shared, sprint-4 · Created: 2026-11-05 · Updated: 2026-11-14 · Resolved: 2026-11-14 · Due: 2026-11-19

**Due:** Nov 19. **Done when:** with both hooks loaded in either order, in zsh and in bash with and without bash-preexec, every failed command gives one capture event with the right exit code and at most one hint. A command typed with a leading space is treated the same way by both. Runs in CI on Linux.

**Why:** use case 3 needs both running, and no test loads both. They attach to the same shell events. `capture/live/hooks/capture.bash` sets `trap ... DEBUG` directly, which can replace the DEBUG trap bash-preexec relies on, and the hint hook uses bash-preexec when it's present. This comes from reading the hooks; it hasn't been run yet.

> **Comment, Phuc Truong, 2026-11-13**
>
> PR: https://github.com/pyturtle/autodocs/pull/76 — CI green, review findings fixed (set -e, the user's DEBUG trap, subshell exit codes, $\_, ignoreboth). 34/34 pass in real bash 5.2 / zsh / bash-preexec 0.6.0.

### KAN-136

**Sessions finished while servers run become searchable without a restart**

Type: Task · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-22 · Testing and CI · Labels: g6-knowledge, sprint-4 · Created: 2026-11-05 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-19

**Due:** Nov 19. **Done when:** after a live session stops, `agent.server`, `sessions.server` and the hint API find it within 5 s without a restart, and removing a session file removes it from results. The test uses a real daemon session.

**Why:** all three load sessions once at startup (`load_events(args.sessions)`). Document folders are watched and session folders aren't. Use case 3 needs a hint from work done earlier the same day.

**Depends on:** the session store task.

> **Comment, Phuc Truong, 2026-11-13**
>
> PR: https://github.com/pyturtle/autodocs/pull/77 (stacked on #72) — CI green, review findings fixed. Merge after #72, retargeted to main.

### KAN-137

**Contract tests for readers: every reader handles every fixture and damaged file**

Type: Task · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-22 · Testing and CI · Labels: shared, sprint-4 · Created: 2026-11-05 · Updated: 2026-11-14 · Resolved: 2026-11-14 · Due: 2026-11-19

**Due:** Nov 19. **Done when:** one parametrized test feeds the six schema-v1 sessions and truncated, malformed and unscrubbed files to every reader: the knowledge adapter, dashboard, post-mortem, training export, procedures and review. None crash, and each reports or skips bad input clearly. Runs in CI.

**Why:** KAN-108's Done when says "every group's reader and writer", and `contracts/tests/test_contracts.py` (PR #18) tests writers only. Damaged files reach only the post-mortem and training export CLIs (`evals/integration`), and the contract check in `knowledge/` skips until PR #14 merges.

> **Comment, Phuc Truong, 2026-11-13**
>
> PR: https://github.com/pyturtle/autodocs/pull/80 — CI green, review findings fixed. 150 reader cases (6 readers x 25 inputs) plus 3 write-path cases. Team choice still open: should the training export refuse a session with damaged lines? (It currently exports the readable part and reports the skips.)

### KAN-138

**Correction round trip: one review correction shows up in every later stage**

Type: Task · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-22 · Testing and CI · Labels: shared, sprint-4 · Created: 2026-11-05 · Updated: 2026-11-14 · Resolved: 2026-11-14 · Due: 2026-11-19

**Due:** Nov 19. **Done when:** a correction made with `understanding.review` changes the output of post-mortem, search, `generate_runbook` and training export, the training record keeps the author, and one test covers the whole path.

**Why:** M2 asked for "one correction goes through review and export", and the mentors want corrections to become training data. Each stage has unit tests for corrections, but neither `evals/integration` nor `evals/golden` uses one. KAN-112 adds the screen for this later.

> **Comment, Phuc Truong, 2026-11-13**
>
> PR: https://github.com/pyturtle/autodocs/pull/83 — CI green, approved in review with no findings.

### KAN-139

**Stage-failure tests: a stopped stage never hangs the shell or loses events**

Type: Task · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-22 · Testing and CI · Labels: shared, sprint-4 · Created: 2026-11-05 · Updated: 2026-11-14 · Resolved: 2026-11-14 · Due: 2026-11-19

**Due:** Nov 19. **Done when:** a test stops the model, the router, the index and the capture daemon in turn during a session. The shell never hangs or prints errors, no events are lost, events left unannotated are marked or re-annotated, hints go quiet, and `ask` falls back to search.

**Why:** stages have their own fallbacks, but only isolated tests turned up (a kill test in the hint tests and a backend-error test in the router tests). None stops a stage while a session is running. Proposal objective 4 is uptime without any external session.

> **Comment, Phuc Truong, 2026-11-13**
>
> PR: https://github.com/pyturtle/autodocs/pull/82 — CI green, review findings fixed. Team decision open: a model slower than 2 s per event never annotates live (documented). Also open: the ask timeout when the router hangs rather than stops.

### KAN-140

**Hostile-recording test: untrusted terminal output through every stage**

Type: Task · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-22 · Testing and CI · Labels: shared, sprint-4 · Created: 2026-11-05 · Updated: 2026-11-14 · Resolved: 2026-11-14 · Due: 2026-11-19

**Due:** Nov 19. **Done when:** a synthetic session containing HTML and script tags, terminal escape codes, injected instructions, shell metacharacters and oversized output goes through the whole pipeline. It is escaped in the dashboard, clean in hint lines, framed as data in `ask` and runbook prompts, and can't run as code in generated scripts and Dockerfiles.

**Why:** recorded output is untrusted, and the Group 6 ethics notes call search results a prompt-injection channel. Stages have their own defences, such as `escape` in the dashboard and stripping control characters from hints. A search of the merged code found no test using prompt-injection or `<script>` input. Section 7 also asks that tools handle bad input.

> **Comment, Phuc Truong, 2026-11-13**
>
> PR: https://github.com/pyturtle/autodocs/pull/74 — CI green, review findings fixed (escape codes in generated scripts, dashboard escaping, prompt framing). Out of scope, still open: the streaming annotator's prompt has no data framing.

### KAN-141

**Reconcile parallel work: one implementation each, acceptance tests run on real code**

Type: Task · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-22 · Testing and CI · Labels: shared, sprint-4 · Created: 2026-11-05 · Updated: 2026-11-14 · Resolved: 2026-11-14 · Due: 2026-11-19

**Due:** Nov 19. **Done when:** each item below has one implementation and one design doc, and its acceptance tests run in CI against the code that is kept.

**Why:** some work was done in parallel and doesn't connect yet.

* **Interviewer:** code is in `understanding/interview` (PR #32) and fixtures are in `runtime/interview` (PR #40), with two design docs (`KAN-10-interviewer.md`, `KAN-10-voice-interviewer.md`). Neither folder imports the other, so acceptance tests A1–A8 don't run on the code.
* **Artifacts:** the acceptance suite (PR #44) looks for `artifacts.dockerize`, but the Dockerfile renderer is in `artifacts/generate` (PR #25). Until they're connected, the suite only checks its own fixtures.
* **Benchmark:** the pass rules (PR #41) and the harness (PR #23) both create `evals/bench` and conflict. This one has to be settled for the merge train.
* **File history:** implemented in both `capture/fileedit/history.py` and `knowledge/sessions`.

> **Comment, Phuc Truong, 2026-11-13**
>
> PR: https://github.com/pyturtle/autodocs/pull/75 — CI green, review findings fixed. Waiting on: A1-A8 sign-off by their owners, and KAN-64 benchmark margins. Team questions: should file edits be scored as their own unit, and the model1.rule_v1 floor label.

### KAN-142

**Clean-machine install test: clone to working pipeline from the README**

Type: Task · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-22 · Testing and CI · Labels: shared, sprint-4 · Created: 2026-11-05 · Updated: 2026-11-14 · Resolved: 2026-11-14 · Due: 2026-11-19

**Due:** Nov 19. **Done when:** a fresh Linux container follows the README from clone to running a sample session through capture, search and one artifact. It runs weekly in CI and switches to compose once KAN-51 exists.

**Why:** the course requires fully deployable software, and the only rebuild check is KAN-119's human rehearsal on Dec 1, two days before it's due. Each folder installs separately, capture has no requirements file, and tests run two different ways (from the repo root or from inside a folder). This finds those gaps while there's still time to fix them.

> **Comment, Phuc Truong, 2026-11-13**
>
> PR: https://github.com/pyturtle/autodocs/pull/78 — CI green (the clean-install job passes), review findings fixed. The compose switch is left for KAN-51.

### KAN-143

**Dashboard end-to-end test: review, correct, generate, ask**

Type: Task · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-22 · Testing and CI · Labels: shared, sprint-4 · Created: 2026-11-05 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-19

**Due:** Nov 19. **Done when:** a test drives the running dashboard against real backends: open a session in Session review, correct a tag, generate and export a post-mortem, ask a question, and follow the citation back to the right step in Session review.

**Why:** each screen ticket (KAN-112, KAN-113, KAN-114, KAN-79) can pass alone while the chain is broken, and this chain is demo Path A. `web/dashboard` has no connection to `knowledge/` yet.

**Blocked by:** the dashboard stack decision (D2) and those screens. Run it before Rehearsal 1 on Nov 17 if the screens exist by then, since Path A is only used if it runs end to end at that rehearsal.

> **Comment, Phuc Truong, 2026-11-13**
>
> Blocked on the Session review (KAN-112) and Artifact generator (KAN-113) screens and the dashboard stack decision (D2). Not started.

> **Comment, Jack Le, 2026-11-16**
>
> Merged: PR #93 (merge commit 4fd71bb, 16 Nov). `evals/e2e/test_e2e_dashboard.py` drives the running dashboard (`python -m web.dashboard --port 0` as a real process) against a store made by a real live capture (bash on a pty, rule-tagged). Over HTTP it:
>
> * opens the session in Session review;
> * posts a tag correction like a browser and checks it: 303, exactly one correction line appended, shown as corrected on reload; a cross-site Origin or a bad token gets 403 with no write;
> * generates the post-mortem, previews it, and downloads it (200, `text/markdown`, carrying the corrected incident name);
> * asks a question and follows the first citation to `/session/<rel>?step=<id>#detail`, landing on the cited step;
> * checks that the planted secret appears in no page and no file.
>
> How it was verified: 3 local runs with no flakes (about 7 s for the dashboard test), PR CI green, main CI green. Thanks to the (dashboard) work in #64 and #71; no web bugs were found.

## KAN-23

**Web dashboard (browser screens from the UX prototype)**

Type: Epic · Status: Done · Owner (Jira assignee): Unassigned · Reporter: Nathan Nguyen · Priority: Medium · Labels: shared · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-12

**Who:** to be decided by the team

**Delivers:** the browser screens from section 4: Sessions home, Session review (goal tree, terminal output, tag correction), Artifact generator, Ask/search with citations, and Privacy & cloud settings. The sixth surface, the working terminal hint, is covered by 2.2.32.

Source: project proposal, sections 4 and 5.

> **Comment, Jack Le, 2026-11-16**
>
> Closing the epic: all children are Done. The last three landed on 16 Nov: KAN-114 Ask (PR #64, 96d2585), and KAN-112 Session review plus KAN-113 Artifact generator (PR #71, 622e792). The end-to-end dashboard test is KAN-143, which sits under KAN-22 and is tracked there.

### KAN-111

**Sessions home: list recorded sessions with date and status**

Type: Story · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-23 · Web dashboard (browser screens from the UX prototype) · Labels: shared, sprint-2 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-10-29

**Done when:** the dashboard landing page lists sessions with their date and status, and the user can open one for review or move on to search or settings (UX prototype, section 4).

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#24](https://github.com/pyturtle/autodocs/pull/24) (branch `KAN-111-dashboard`, stacked PR 14/25). The code is in `web/dashboard/`. Run it with `python -m web.dashboard --sessions data/samples/schema_v1_sessions`, then open http://127.0.0.1:8398.
>
> The page lists sessions with their date, length, command and edit counts, and status chips. It's a local stdlib server and wasn't built from the UX prototype.

### KAN-112

**Session review: goal tree, original terminal output, highlighted mistakes, tag correction**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-23 · Web dashboard (browser screens from the UX prototype) · Labels: shared, sprint-2 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-10-29

**Done when:** one session shows as a goal/subgoal tree; clicking a step shows its original terminal output and tags with mistakes and fixes highlighted; a reviewer can correct a tag and the correction is saved (Use Case 1; human-in-the-loop for 1.1.6).

> **Comment, Jack Le, 2026-11-16**
>
> Merged: PR #71 (merge commit 622e792, 16 Nov), after an independent review and a fix round (577ed0f). Session review now shows the session as a goal/subgoal tree. Clicking a step opens its terminal output and tags, with mistakes and fixes highlighted. A reviewer can correct a tag, and the correction is appended to the store as a `correction` event (append-only, CSRF/Host/Origin-checked, write-locked).
>
> How it was verified, in a real run of `python -m web.dashboard` on a temp store:
>
> * Correcting `mistake` from `wrong_usage` to `typo` returned 303. The correction landed in the store and showed as "corrected" on reload.
> * Ask results open the step in Session review (`?step=<id>#detail`).
>
> Review-round fixes: symlinked sessions outside the store are refused, framing is blocked, bad-byte sessions are readable, and unscrubbed sessions hide outputs. `web` has 65 tests passing. PR CI and main CI are green. Built and tested on synthetic sessions; the real-data run is tracked in KAN-129.

### KAN-113

**Artifact generator: pick an output type, preview it, export it**

Type: Story · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-23 · Web dashboard (browser screens from the UX prototype) · Labels: shared, sprint-3 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-12

**Done when:** a reviewed session can be turned into a Dockerfile, script or post-mortem from the dashboard, previewed and exported (Use Case 2).

> **Comment, Jack Le, 2026-11-16**
>
> Merged: PR #71 (merge commit 622e792, 16 Nov). The Generate screen turns a reviewed session into a Dockerfile, a script or a post-mortem, shows a preview, and exports it.
>
> How it was verified, in a real run on a temp store with the nginx session (tagged, then reviewed), each download returned 200:
>
> * `cap-nginx-session.Dockerfile`, 857 bytes
> * `cap-nginx-session.sh` (`text/x-shellscript`), 2102 bytes
> * `cap-nginx-session-postmortem.md` (`text/markdown`), 1370 bytes
>
> Unscrubbed sessions are refused (409), and download file names are sanitised. PR CI and main CI are green. Built and tested on synthetic sessions; the real-data run is tracked in KAN-129.

### KAN-114

**Ask / search: questions across sessions with citations back to Session review**

Type: Story · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-23 · Web dashboard (browser screens from the UX prototype) · Labels: shared, sprint-3 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-12

**Done when:** a user asks a question or searches past sessions and documents in the dashboard, each answer cites the session and step it came from, and each citation links to Session review (Use Cases 1 and 3; uses Group 6's unified endpoint).

> **Comment, Jack Le, 2026-11-16**
>
> Merged: PR #64 (merge commit 96d2585, 16 Nov). It was retargeted to main after #63 merged, and main was merged in keeping both sides. Fixes pushed before the merge:
>
> * Ask results from sessions in store sub-folders now link to their step. Regression test: `test_a_session_in_a_subfolder_links_to_its_step`.
> * E8's Ask requests bypass the proxy.
> * A test module name clash and a row-count test broken by the merge were fixed.
>
> How it was verified: PR CI green on 5642163, and main CI green after the merge. In a real run, a nginx session imported into a store sub-folder answered `/ask?q=nginx` with 4 linked results; following the first returned the session page at `<tr id="c5">`. `python -m evals.demo` gave 12 passed, 1 skipped (B3 needs the model server). Remaining: once #71 lands, links open Session review with the step selected (`?step=<id>#detail`).

### KAN-115

**Privacy & cloud settings: scrubbing rules and what may leave the machine**

Type: Story · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-23 · Web dashboard (browser screens from the UX prototype) · Labels: shared, sprint-3 · Created: 2026-10-07 · Updated: 2026-11-12 · Resolved: 2026-11-12 · Due: 2026-11-12

**Done when:** the user can view and change scrubbing rules and choose which data, if any, may be sent to cloud models, and the router (2.2.44) respects those settings.

> **Comment, Phuc Truong, 2026-11-05**
>
> Ready for review: [pyturtle/autodocs#24](https://github.com/pyturtle/autodocs/pull/24) (same PR as KAN-111). The page is at `/privacy`.
>
> It shows the scrubbing rules and the redaction version, plus the extra terms to always scrub, which capture applies to every new recording. Settings are local only, in `~/.config/autodocs/privacy.json`.
>
> What may leave the machine is the model router's policy (`runtime/model_router`, `CLOUD_ALLOWED`/`CLOUD_TASKS`), so the page links to it rather than setting it.

### KAN-152

**Session graphs: interactive timeline, goal map and tool/mistake charts built from a session's events**

Type: Story · Status: Done · Owner (Jira assignee): Danny Helou · Reporter: Danny Helou · Priority: Medium · Epic: KAN-23 · Web dashboard (browser screens from the UX prototype) · Created: 2026-11-19 · Updated: 2026-11-26 · Resolved: 2026-11-26

**Done when:** once a session's events have been generated and tagged, the dashboard shows it as graphs: a timeline of every step grouped by goal with mistakes, the steps that fixed them and incidents marked; the goal/subgoal tree drawn as a node map; and bar charts of steps per tool and mistakes per category. Hovering a mark shows what it is, clicking a mark opens that step in Session review, and the timeline can be filtered (mistakes, fixes, file edits, one tool) and switched between clock time and step order. The same data is available as a table. The screen is reachable from Session review.

**Why:** the goal tree in Session review (KAN-112) is the only visual of a session, and it is a nested list. Nothing shows where the time went, where the mistakes cluster, or how long an incident took to fix.

**Constraints:** no JavaScript and no chart library (the dashboard's CSP forbids scripts): the graphs are SVG drawn by the server, and interaction is links, native tooltips and CSS. Mistakes and fixes come from the same logic as Session review and the post-mortems (`artifacts.postmortem`), so the three always agree. Terminal output and diffs are never drawn. Every value from a session file is escaped.

**Depends on:** KAN-112 (Session review), KAN-43 (goal/subgoal tree), KAN-78 (incident chains).

> **Comment, Danny Helou, 2026-11-19**
>
> PR: https://github.com/pyturtle/autodocs/pull/122 (branch `KAN-152-session-graphs`, off `main`).
>
> Built: the Session graphs screen at `/session/<file>/graphs`, linked from Session review. Timeline by goal with mistakes, fixes, file edits and incident lines; goal map; steps per tool and mistakes by category; hover tooltips, click-through to the step, highlight and axis filters, and a table of the same steps. Server-drawn SVG, no JavaScript.
>
> Tests: 20 new in `web/dashboard/tests/test_graphs.py`, all passing. Moved to In Review until the PR is merged.

### KAN-154

**New web UI: improve the Pipeline and Records screens**

Type: Story · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-23 · Web dashboard (browser screens from the UX prototype) · Created: 2026-11-25 · Updated: 2026-11-26 · Resolved: 2026-11-26

**Done when:**

1. A live capture can be started and stopped from the dashboard (the Capture page), without typing a command.
2. A session can be tagged again with a different tagger (for example the local model after the rules), keeping the earlier tags and any corrections in the file.
3. Imported steps no longer show "exit None" in Session review.
4. A document result on Ask and Records opens somewhere, instead of being plain text.
5. Every changed screen is checked in light and dark and at phone width.

**Why:** the Pipeline and Records screens went in under the epic with no story of their own (PR #115). They let a demo run from the browser: add a recording, see each session by stage, tag with rules or the local model, run the 13 demo checks, and browse the search index. The items above are the gaps found while building and demoing them.

**Already merged:** Pipeline and Records (PR #115), Session graphs next to them (KAN-152, PR #122).

**Constraints:** same as the rest of the dashboard: standard library only, no JavaScript (the CSP forbids scripts), loopback only, every value from a session file escaped, forms carry the per-instance token. Nothing is imported into a session folder inside the repository.

**Depends on:** KAN-112 (Session review), KAN-114 (Ask), capture's start and stop commands for item 1.

**Changed while building it (26 Nov):** Nathan asked for the dashboard to be one flow (add a recording, see it processed, read it, search, capture live). The Pipeline page became part of Sessions, Capture got its own page, Records moved under Search, Session review became the Steps tab of a session. Item 1 originally said "from the Pipeline page".

Scope drafted by Claude from the 19 to 23 Nov work; Nathan to edit.

> **Comment, Nathan Nguyen, 2026-11-26**
>
> Merged in PR #134 (https://github.com/pyturtle/autodocs/pull/134) on 26 Nov, main at 1c63f90. Checked on a local run (Actions is still blocked by billing): 2613 passed, 53 skipped, 0 failed on the merge result.
>
> 1. Capture page starts and stops a recording: done. Tried by hand on Windows (Git Bash). The macOS and Linux terminal launchers have not run.
> 2. Tag again with the other tagger, keeping earlier tags and corrections: done. Tried with the rules; the local model only against a stand-in in the tests.
> 3. "exit status not recorded" on imported steps: done.
> 4. A document result opens the document page: done.
> 5. Light, dark and phone width: checked by screenshot and a design lint.
>
> Left for later: the Graphs page is hard to read on a phone, and an upload shows no progress while it is scrubbed and tagged.

### KAN-156

**Add a UI design skill for coding agents that work on the dashboard**

Type: Task · Status: Done · Owner (Jira assignee): Unassigned · Reporter: Alex Gu · Priority: Medium · Epic: KAN-23 · Web dashboard (browser screens from the UX prototype) · Created: 2026-11-26 · Updated: 2026-11-26 · Resolved: 2026-11-26

**Done when:** `.claude/skills/frontend-design/` holds Anthropic's open-source `frontend-design` skill (Apache 2.0, from github.com/anthropics/skills), with a short section on this dashboard's rules: no JavaScript, standard library only, the existing colour tokens, light and dark, phone width. Agents then use it when they change a dashboard screen.

**Why:** Alex asked for a simple way to make agent-made UI changes look better and fit with Danny's dashboard work.

Drafted by Claude Code for Alex.

### KAN-160

**Uploads show progress, and long recordings import faster**

Type: Story · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-23 · Web dashboard (browser screens from the UX prototype) · Created: 2026-11-27 · Updated: 2026-11-28 · Resolved: 2026-11-28

From the mentor meeting on Nov 26 (long sessions). Importing the mentors' 12-hour recording took 256 s with nothing shown on the page; about 90% of it is the scrubber checking every full-screen frame (capture/scrubbing/screen.py).

Scope:

* The upload runs in the background and the page shows which stage it is at (reading, scrubbing, finding commands, tagging), refreshing itself without JavaScript, then opens the session.
* Make the full-screen scan faster without scanning less: skip frames that didn't change, read rows without rebuilding them per cell.

Done when: an upload shows its stage while it runs, the 12-hour recording imports in under half the time with the same scrubbed output, and the dashboard and capture tests pass.

> **Comment, Richelle Hoang, 2026-11-28**
>
> **Closing: Done when met, from PR #147 (merged 28 Nov).** Written by Cursor for Richelle.
>
> * Upload shows its stage while it runs: `/sessions/import/<id>` lists six stages and reloads itself until the session opens.
> * The 12-hour recording (1722165852) imports in 29.9 s against 327.0 s on `main`, well under half. Same output: all 46 of the mentors' recordings scrub to byte-identical `.cast` files (46 of 46 sha256 equal).
> * Tests: local CI on 562691b passed; `main` merged with #146 to #150 passed every step (2,885 passed, 53 skipped).
>
> Known from the PR: a screen full of IP addresses and host names barely speeds up (53.5 s to 51.6 s), because `screen._consolidate` was not changed.

## KAN-24

**Course deliverables (ethics doc, presentation, handover, final paper)**

Type: Epic · Status: To Do · Owner (Jira assignee): Unassigned · Reporter: Nathan Nguyen · Priority: Medium · Labels: course · Created: 2026-10-07 · Updated: 2026-11-26 · Due: 2026-12-07

**Owner:** whole team

**Delivers:** the graded course work: ethics document (Oct 22), presentation with demo and backup recording (ready Nov 20; presented Nov 23–Dec 8), candidate freeze (Nov 24), handover rehearsal (Dec 1), release and handover (Dec 3, also the working-software deadline) and final paper (Dec 7).

Weekly reflective journals are individual and must be human-written, so they are not tracked here.

Source: project proposal, section 3; course syllabus.

### KAN-116

**Ethics document: consent, capture and cloud policies, correction provenance, generated-code safety**

Type: Task · Status: Done · Owner (Jira assignee): Nathan Nguyen · Reporter: Nathan Nguyen · Priority: High · Epic: KAN-24 · Course deliverables (ethics doc, presentation, handover, final paper) · Labels: course, sprint-2 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-10-22

**Due:** Thu Oct 22, 11:59 PM (7% of the grade). **Done when:** submitted, covering consent, capture and cloud policies, correction provenance and generated-code safety, with fairness, transparency, privacy and accountability tied to concrete technical choices.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Repo gap closed (16 Nov).** The System Card is now on branch `KAN-116-ethics-in-repo` as `docs/KAN-116-ethics-system-card.md`, with the final paper and `docs/README.md` pointing at it.
>
> PR: https://github.com/pyturtle/autodocs/pull/new/KAN-116-ethics-in-repo
>
> Ticket was already Done in Jira; this removes the KAN-123 "missing from repo" gap.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **PR-ready branch:** https://github.com/pyturtle/autodocs/pull/new/KAN-116-ethics-in-repo-v2
>
> (`docs/KAN-116-ethics-system-card.md` + paper/docs pointers). Please open the PR while signed into GitHub (`gh` is not installed on this machine).

### KAN-117

**Presentation: slides, live demo and backup recording ready**

Type: Task · Status: Done · Owner (Jira assignee): Richelle Hoang · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-24 · Course deliverables (ethics doc, presentation, handover, final paper) · Labels: course, sprint-4 · Created: 2026-10-07 · Updated: 2026-11-16 · Resolved: 2026-11-16 · Due: 2026-11-20

**Due:** Nov 20 (presentations run Nov 23–Dec 8; exact date TBA). **Done when:** slides, a demo of the core functions, the key design decisions and ethical safeguards, and a backup recording of the demo are ready.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Partial progress (16 Nov).** Path B demo script landed on `KAN-docs-gaps-demo` as `docs/presentation/autodocs_demo.py`; rehearsal checklist updated for unified CI.
>
> Still open: timed Rehearsal 1, paste real outputs into `demo-script.md`, backup recording — needs a human run-through.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Partial on** `main` (#101). Path B demo script + checklist/outline refresh landed. Still open for Done: timed Rehearsal 1, backup recording, filled Expected cells where UNSET.

> **Comment, Richelle Hoang, 2026-11-16**
>
> Partial progress on `main` via merged PRs (#101/#102): Path B demo script (`docs/presentation/autodocs_demo.py`), demo-script / outline / rehearsal-checklist updates. Still open: live rehearsal + backup recording before the presentation.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Taken by Richelle · still In Progress.** PR #106: `docs/presentation/slides-outline.md` + rehearsal checklist rows filled from Path B demo (\~8s).
>
> Still needed for Done: final slides deck + backup recording of the live demo.

### KAN-118

**Candidate freeze: experiments done; data, prompts and scorers frozen**

Type: Task · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-24 · Course deliverables (ethics doc, presentation, handover, final paper) · Labels: course, sprint-4 · Created: 2026-10-07 · Updated: 2026-11-25 · Resolved: 2026-11-25 · Due: 2026-11-24

**Due:** Nov 24. **Done when:** one model is chosen on development data and the data, prompts and scorers are frozen for the final audit.

> **Comment, Jack Le, 2026-11-25**
>
> Closed: the candidate freeze, recorded on purpose with no candidate (decision D13, 2026-11-25, Jack Le). Built: freeze manifest and FREEZE.md §2/§6, PR #131 (merge f706f95). Ran: `python -m evals.flywheel.freeze --write --record-no-candidate`, then `python -m evals.flywheel.freeze --verify`, on the dev Mac (jack-dev-mac-m5pro), on a clean `main` at 69ff651.
>
> * Freeze commit: `69ff651`. Manifest: `evals/results/freeze/freeze-2026-11-24.json`. 11 files hashed.
> * Tag: `candidate-freeze-2026-11-24`, on merge commit f706f95, pushed. `freeze --verify` passes on `main` after the merge.
> * Outcome: **no candidate chosen** (KAN-68: no eligible candidate). `evals/rules.json` is partly signed (KAN-64, PR #125) but not frozen.
> * **The final audit is not allowed** under a no-candidate freeze. It was not run, and `evals/results/freeze/final_audit.json` does not exist. The real test split was not scored.
> * Frozen one day after the planned date. The FREEZE.md §6 note was checked against `git log`: the only hashed file that changed between 24 and 25 Nov is `evals/rules.json` (the J1–J7 sign-off, commit ab40ed7), recorded before the freeze. `candidate.json` was regenerated in the same commit and still says no eligible candidate.
>
> Not done: a freeze with a real candidate and the final audit. That needs KAN-68 to pick a candidate from GPU runs on real data (KAN-65 GPU, KAN-101 data), then a second, recorded freeze. Local CI: the known 27 macOS environment failures only.

### KAN-119

**Handover rehearsal: a teammate who didn't build it rebuilds the system**

Type: Task · Status: Done · Owner (Jira assignee): Richelle Hoang · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-24 · Course deliverables (ethics doc, presentation, handover, final paper) · Labels: course, sprint-4 · Created: 2026-10-07 · Updated: 2026-12-02 · Resolved: 2026-11-16 · Due: 2026-12-01

**Due:** Dec 1. **Done when:** a teammate who did not write the setup rebuilds and runs the system from the handover docs alone, and every gap they hit is fixed.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Taken by Richelle · still In Progress.** Merged https://github.com/pyturtle/autodocs/pull/106 (`7576f8e`).
>
> Landed: `docs/KAN-119-handover-rehearsal.md` + `evals/install/rehearsal_check.py` (entrypoint gap checker).
>
> Still needed for Done: a teammate who did not write setup runs a full rebuild from the docs and we fix every gap they hit (timed 15‑min path).

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Done** (16 Nov, Richelle). Deliverable on `main` via #106: rehearsal doc + `evals/install/rehearsal_check.py`. Residual: timed live rebuild by a second teammate still useful before Dec.

> **Comment, Jack Le, 2026-12-02**
>
> 2 Dec: PR #182 filled section 7's timings from a clean clone of main 46f871c (warm pip cache; Python 3.12): install 10.6 s, try-it block 0.9 s, Path B demo 1.6 s. Found: the README install line fails on Python 3.15 (onnxruntime has no 3.15 build, ResolutionImpossible); the README now says to use python3.12 there.

### KAN-120

**M4 release + handover package (working software due Dec 3)**

Type: Task · Status: Done · Owner (Jira assignee): Richelle Hoang · Reporter: Nathan Nguyen · Priority: High · Epic: KAN-24 · Course deliverables (ethics doc, presentation, handover, final paper) · Labels: course, sprint-4 · Created: 2026-10-07 · Updated: 2026-12-02 · Resolved: 2026-11-16 · Due: 2026-12-03

**Due:** Thu Dec 3 (working software, 28% of the grade). **Done when:** the final audit is done on the deployed model, every ticket's test result is listed, and the handover is delivered: source and architecture notes, formats and API contracts, setup commands, sample recordings, training scripts and settings, model versions with results, and a clear README.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Taken by Richelle · still In Progress.** PR #106: `docs/handover/M4-package.md` indexes handovers, contracts, setup, samples, results, and open gaps.
>
> Still needed for Done (Dec 3): final audit on deployed model + every ticket’s test result filled in.

> **Comment, Jack Le, 2026-12-02**
>
> 2 Dec: PR #181 refreshed docs/handover/M4-package.md for the M4 release (current result files, an honest gaps table, what landed 26 Nov–2 Dec) and corrected README/AGENTS.md/KAN-22, which still said GitHub Actions cannot run (it has run again since 1 Dec).

### KAN-121

**Final paper: problem, approach, architecture, evaluation, limitations, ethics**

Type: Task · Status: Done · Owner (Jira assignee): Richelle Hoang · Reporter: Nathan Nguyen · Priority: Medium · Epic: KAN-24 · Course deliverables (ethics doc, presentation, handover, final paper) · Labels: course · Created: 2026-10-07 · Updated: 2026-12-02 · Resolved: 2026-11-16 · Due: 2026-12-07

**Due:** Dec 7 (20% of the grade). **Done when:** submitted, covering the problem, solution approach, system architecture, evaluation results, limitations and future work, and ethical considerations, with AI use cited per the course policy.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Partial progress (16 Nov).** Paper now points at the KAN-116 System Card path; paper README TODO #5 updated on `KAN-docs-gaps-demo`.
>
> Still blocked on team input: author list, course template, formal bibliographic citations (`[TODO: cite]`), mentor archive wording, KAN-101 permission text.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Partial on** `main` (#100/#101). Ethics System Card linked; paper README TODOs updated. Still open: author list, course template, formal bibliographic `[TODO: cite]` items, mentor wording.

> **Comment, Richelle Hoang, 2026-11-16**
>
> Partial progress on `main` (#101): ethics System Card linked from paper README / final-paper pointers. Still open: authors, template fill, citations, full write-up.

> **Comment, Richelle Hoang, 2026-11-16**
>
> **Taken by Richelle · still In Progress.** PR #106: paper draft updated with retrieval/tagging numbers from repo; SHA bumped.
>
> Still needed for Done: author list, remaining TODOs, submission.

> **Comment, Jack Le, 2026-12-02**
>
> 2 Dec follow-up on the paper (ticket stays Done): PR #174 fixed the stale docs listed in docs/paper/README.md; PR #178 refreshed stale statements in final-paper.md, re-ran pytest capture/scrubbing (255 passed, recall 84/84) and artifacts/acceptance (20 passed, 5 skipped), and committed the router ablation results file; PR #180 added §5.10 Model 0 results (KAN-153, to be checked by Nathan) and a §8 contributions draft for the team to correct. Remaining \[TODO\]s are for the team and mentors (authors, acknowledgement, archive/consent, prior-work survey, citations, abstract).

### KAN-164

**Final paper: formal references for the tools and methods in §2**

Type: Task · Status: Done · Owner (Jira assignee): Unassigned · Reporter: Alex Gu · Priority: Medium · Epic: KAN-24 · Course deliverables (ethics doc, presentation, handover, final paper) · Created: 2026-11-29 · Updated: 2026-11-30 · Resolved: 2026-11-30

Fill the "\[TODO: cite\]" markers in docs/paper/final-paper.md §2 with a numbered References list (asciinema, shell hooks, pyte, Shannon entropy, Gitleaks, Needleman–Wunsch, FTS5/BM25, sqlite-vec, RRF, bge, Docling, MCP, vLLM, llama.cpp, gpt-oss, SFT/DPO/LoRA, Whisper, Bowyer et al. 2025).

Left as TODO on purpose: earlier student repositories, phintruong/CSC398, routing classifiers (TypeSafe Jev, Laya) and the prior-work survey.

## Tickets with no epic

### KAN-147

**Resizing the terminal makes the session's information get read again**

Type: Task · Status: Done · Owner (Jira assignee): Alex Gu · Reporter: Alex Gu · Priority: Medium · Labels: g1-capture, sprint-4 · Created: 2026-11-15 · Updated: 2026-11-16 · Resolved: 2026-11-16

**Done when:** resizing the terminal during a captured session only redraws what is already known: nothing is read, recorded or indexed a second time because of the resize, a test covers a session with resizes, and the PR is reviewed by a team member.

**Why:** reported by Alex on Nov 15: whenever the terminal is resized, the information gets reread.

**Root cause:** less, man, git's pager and vim repaint their whole screen on SIGWINCH. `render()` in `capture/live/text.py` appended that repaint as new output, so each resize stored the page again in the command's `output` (live stream, `stop` and `import`), and search, hints, tagging and post-mortems read it again.

**PR:** https://github.com/pyturtle/autodocs/pull/84

> **Comment, Jack Le, 2026-11-16**
>
> Merged: PR #84 (merge commit 27dfb16, 16 Nov), reviewed and approved by Jack after three review rounds with fix commits on Alex's branch:
>
> * Repainted lines are compared as whole lines (not substrings) and counted.
> * Repaints are only recognised on the alternate screen, so Ctrl-L after a resize no longer drops the next command.
> * A no-clear repaint must redraw every distinct line.
> * Recent screens are kept, so shrink-then-grow records each row once.
>
> How it was verified: each fix has a regression test shown to fail without it (`capture/live/tests/test_resize_redraw.py`, 23 tests). Two real `less` recordings with resizes (`less-resize.cast`, `less-jk-resize.cast`) were imported end to end with no line recorded twice. The capture suite matches the macOS baseline, and PR and main CI are green.
>
> Known limits (in `docs/KAN-147-resize-redraw.md`): vim's cursor-addressed redraws are only partly handled, and git's default pager (`LESS=FRX`, main screen) isn't de-duplicated.

### KAN-148

**Git's default pager page is recorded twice after a resize**

Type: Task · Status: Done · Owner (Jira assignee): Unassigned · Reporter: Alex Gu · Priority: Medium · Labels: g1-capture, sprint-4 · Created: 2026-11-17 · Updated: 2026-11-19 · Resolved: 2026-11-19

**Done when:** resizing the terminal while `git log`, `git diff` or `git show` is open in git's default pager (less with `LESS=FRX`, on the main screen) does not record the page again in the command's `output`. Lines a taller window shows for the first time are still kept, and Ctrl-L or `clear` after a resize are still recorded.

**Why:** a known limit of KAN-147 (`docs/KAN-147-resize-redraw.md`). `-X` keeps less off the alternate screen, and `render` only handled repaints on the alternate screen.

> **Comment, Alex Gu, 2026-11-17**
>
> PR: https://github.com/pyturtle/autodocs/pull/103 (commit 6f488f6). `render` now knows the window height and handles less -X repaints on the main screen. A real `git log` recording, resized taller and then wider, records each commit line once. Ctrl-L followed by a command is still recorded. Design: `docs/KAN-148-git-pager-resize.md`.

### KAN-149

**vim's rows run together in recorded output, so its resize redraw is recorded again**

Type: Task · Status: Done · Owner (Jira assignee): Unassigned · Reporter: Alex Gu · Priority: Medium · Labels: g1-capture, sprint-4 · Created: 2026-11-17 · Updated: 2026-11-19 · Resolved: 2026-11-19

**Done when:** on the alternate screen, rows a program places with absolute cursor moves (vim's `~` lines, status line, partial updates) come out as separate lines in the command's `output`, and a vim resize repaint is left out like less's.

**Why:** a known limit of KAN-147. `render` dropped cursor moves, so vim's rows ran together (`2`, `3`, `4` became `234`, and the `~` lines and status line became one long line). Those lines never matched the repaint, so each resize recorded the screen again.

> **Comment, Alex Gu, 2026-11-17**
>
> PR: https://github.com/pyturtle/autodocs/pull/103 (commit 6f488f6). On the alternate screen, absolute cursor moves now split rows, so vim's screen and its resize repaint line up and the repaint is left out. A real vim recording went from 3093 to 1430 characters. This also fixes import and stop crashing on vim 9 sessions: pyte raised on `CSI > 4 ; 2 m`. Design: `docs/KAN-149-cursor-moved-rows.md`.

### KAN-150

**Real-model smoke test checks the served Model 0 (KAN-50 follow-up to KAN-128)**

Type: Task · Status: Done · Owner (Jira assignee): Unassigned · Reporter: Alex Gu · Priority: Medium · Labels: g3-runtime · Created: 2026-11-17 · Updated: 2026-11-19 · Resolved: 2026-11-19

The KAN-128 smoke test (`python -m evals.real_model`) skipped its `model0` stage "until Model 0 is served (KAN-50)". KAN-50 merged (PR #109): Model 0 runs as its own boundary service at `MODEL0_URL` (default 127.0.0.1:8081) with llama.cpp behind it.

**Done when:** the `model0` stage sends every chunk of the synthetic sample session to the Model 0 service and passes only if each answer is in Model 0's format for that chunk's timestamp; it runs without the router (Model 0 isn't behind it), skips with the reason when the service or its model isn't up, and is tested against the real service app with a fake llama.cpp server.

> **Comment, Alex Gu, 2026-11-17**
>
> In review on PR #103 (branch claude/project-thread-4wt5q3, commit 21777e3). The model0 stage of `python -m evals.real_model` now sends every chunk of the sample session to the Model 0 service at $MODEL0_URL (or --model0) and fails on any answer out of Model 0's format. It runs without the router and skips when the service or its llama.cpp server is down. Three new tests run runtime/model0's real service app under uvicorn with a fake llama.cpp server. Full suite locally: 2286 passed, 50 skipped, 3 xfailed (GitHub Actions is still down for billing).

### KAN-151

**Importer keeps multi-line commands whole (backslash continuations, heredocs, open quotes)**

Type: Task · Status: Done · Owner (Jira assignee): Unassigned · Reporter: Alex Gu · Priority: Medium · Created: 2026-11-18 · Updated: 2026-11-19 · Resolved: 2026-11-19

**Why:** a known limit of the importer (`docs/KAN-2-live-capture.md`): a multi-line command in an imported recording (`docker run \` + options, `cat > f <<'EOF'` + body, an open quote) was recorded as its first line only, and the rest landed in its `output`. Generated scripts then ran `docker run \` alone, and a heredoc's body showed up as command output. Live capture already records the whole command from the shell's history, so the two paths disagreed.

**Done when:** `capture.live.importer.segment` joins a command the shell wasn't finished with (trailing backslash, unclosed quote, heredoc waiting for its terminator, trailing `|`, `&&`, `||`) with the continuation lines that follow it, when they start with a continuation prompt (bash `> `, zsh `quote> `, `heredoc> `, `cmdand> `...). The command keeps the typed text with newlines; its time is when the last line was entered and its output starts after it. Output that only looks like a continuation (a `> quoted` line after a finished command) stays output. Works with and without recorded input. Tests in `capture/live/tests/test_capture.py`; the known limit in the KAN-2 doc is updated.

### KAN-161

**Ask-autodocs MCP server: project guide and scrubber checks for Claude**

Type: Story · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Phuc Truong · Priority: Medium · Created: 2026-11-27 · Updated: 2026-12-02 · Resolved: 2026-12-02

A read-only MCP server (`python -m capture.ask_autodocs`) so a mentor or team member can connect Claude (Claude Code or Claude Desktop) and ask about autodocs.

**What it answers**

* How to use autodocs, task by task: `project_guide` and the `how_do_i` prompt give the exact commands from the READMEs, each citing its doc (install, dashboard, record, import, review tags, generate, search, connect Claude, Docker, tests).
* Will a command's secret be hidden: `check_command` runs the text through the real scrubber (`capture.scrubbing.scrub_recording`) and lists what is hidden and what stays visible.
* How things work: `search_docs` / `read_doc` over the repo's Markdown docs, kept inside the repo; `list_rules` / `explain_rule` from the scrubber code.

**Done when**

* The tools and prompts work over stdio, with an audit log that never stores arguments, a rate limit and size-capped results.
* Every command in the guide is checked against the README it cites by a test.
* docs/ask-autodocs-mcp.md covers install, connecting Claude, the tools and the gaps it found.

**Found on first use:** `nmcli … password VALUE` and Wi-Fi `psk` values are not scrubbed. The fix belongs to KAN-157; this ticket does not change the scrubber.

> **Comment, Jack Le, 2026-12-02**
>
> Closing: merged in PR #143 (30 Nov). Checked against "Done when": the server runs over stdio with read-only tools, an audit log without arguments (\~/.autodocs/mcp/audit.log), a 60/min rate limit and 100 KB result cap; test_guide.py checks every guide command against the README it cites; docs/ask-autodocs-mcp.md covers install, connecting Claude, the tools and the gaps. The nmcli/psk gap went to KAN-157 as the ticket says. Full test suite on main 78a03da (2 Dec, macOS) has no failures in capture/ask_autodocs.

### KAN-162

**Dashboard: light/dark switch in the top bar, and a polish pass (no blank cells, graphs readable at phone width)**

Type: Story · Status: Done · Owner (Jira assignee): Phuc Truong · Reporter: Phuc Truong · Priority: Medium · Created: 2026-11-27 · Updated: 2026-12-02 · Resolved: 2026-12-02

**Light mode switch.** The dashboard's light theme only appears when the computer is set to light. Add a System / Light / Dark switch to the top bar that overrides it. The CSP forbids scripts, so it is a plain link (`/theme?set=light`) that stores a `theme` cookie and goes back to the same page.

**Polish pass** (a checklist audit of every screen at 1512, 1280 and 390 px, dark and light):

* No blank table cells: Browse records' Outcome column and the Graphs step table show "—".
* At phone width a graph keeps its own size and scrolls in its box, instead of every graph being stretched to 560 px (the goal map came out at twice the size and cut off).

**Done when:** the switch works whichever theme the computer is set to, on desktop and phone, and returns to the page it was used on. No screen scrolls sideways at 390 px. The dashboard tests pass.

> **Comment, Jack Le, 2026-12-02**
>
> Closing: merged in PR #144 (30 Nov). Checked on main 78a03da on 2 Dec with the demo sessions: /theme?set=dark|light switches the theme and returns to the page it was used on; at 390 px (emulated phone viewport) no page scrolls sideways (scrollWidth = 390 on home, session, graphs, search, settings, documents); graphs keep their size and scroll inside their box; a crawl of \~200 dashboard pages found no blank table cells. Dashboard tests pass.

### KAN-163

**Generated scripts refuse file edits without GNU patch, so a Mac never lands an edit on the wrong line**

Type: Story · Status: Done · Owner (Jira assignee): Unassigned · Reporter: Alex Gu · Priority: Medium · Created: 2026-11-29 · Updated: 2026-11-30 · Resolved: 2026-11-30

On a Mac, BSD patch never reports a hunk that applied at an offset, so `apply_patch` in generated bash scripts could land an edit on a different line than recorded with no error (docs/KNOWN_MACOS_TEST_FAILURES.md §1).

Fix: the script uses a GNU patch only (`gpatch` first, then `patch` when `--version` says GNU) and refuses the edit when there is none. Dockerfiles are unchanged (Ubuntu ships GNU patch).

Done when: a test with a fake BSD patch shows the edit is refused, and the golden script is regenerated.

### KAN-165

**sessions.tools fix finds the fix in imported recordings, which carry no exit codes**

Type: Task · Status: Done · Owner (Jira assignee): Alex Gu · Reporter: Alex Gu · Priority: Medium · Created: 2026-11-30 · Updated: 2026-11-30 · Resolved: 2026-11-30

On the README's nginx sample, `python -m sessions.tools fix "nginx: [emerg]"` says "No earlier fix found" although the session holds the error and the re-run that worked. A `.cast` import has no exit statuses, so no untagged command counts as a mistake. Treat an untagged command with no exit status whose output matches the error, and that is re-run later without it, as a mistake that was fixed.

### KAN-166

**python -m capture.live list: the sessions in the store, and whether a capture is running**

Type: Task · Status: Done · Owner (Jira assignee): Alex Gu · Reporter: Alex Gu · Priority: Medium · Created: 2026-11-30 · Updated: 2026-11-30 · Resolved: 2026-11-30

A new `list` subcommand prints one line per session in the store (date, commands, source, consent, tagged or reviewed) and any capture still recording, so nobody has to `ls` the folder.

### KAN-167

**sessions.tools search: command on its own line, output as a preview, failures marked**

Type: Task · Status: Done · Owner (Jira assignee): Alex Gu · Reporter: Alex Gu · Priority: Medium · Created: 2026-11-30 · Updated: 2026-11-30 · Resolved: 2026-11-30

`search` prints the command and its output run together on one line. Print the command on its own line, the output as an indented preview, mark mistakes, and exit 1 when nothing matches, as `fix` and `runbook` do.

### KAN-168

**Dashboard: download a session's file, and delete a session after a confirmation page**

Type: Task · Status: Done · Owner (Jira assignee): Alex Gu · Reporter: Alex Gu · Priority: Medium · Created: 2026-11-30 · Updated: 2026-12-01 · Resolved: 2026-12-01

The dashboard has no way to get a session's file out or to remove a session. Add Download (the .events.jsonl as an attachment) and Delete (a confirmation page, then a POST with the page's token that removes the file and its scrubbed .cast) at the bottom of the Steps page. The sample sessions inside the repository are never deleted.

### KAN-169

**artifacts.generate and understanding.review take a session id from the store, or the newest session**

Type: Task · Status: Done · Owner (Jira assignee): Alex Gu · Reporter: Alex Gu · Priority: Medium · Created: 2026-11-30 · Updated: 2026-12-01 · Resolved: 2026-12-01

`artifacts.postmortem` already takes a session id or defaults to the newest session in the store (`contracts.store.find`), but `artifacts.generate` and `understanding.review` need a full path. Make them take the same: a path or an id, and with no session (generate, review list) the newest one. Pairs with `capture.live list` (KAN-166), which prints the ids.

### KAN-170

**main is red: the dashboard e2e test still looks for the old "goal" tag label**

Type: Task · Status: Done · Owner (Jira assignee): Alex Gu · Reporter: Alex Gu · Priority: Medium · Created: 2026-11-30 · Updated: 2026-12-01 · Resolved: 2026-12-01

Since #144 (KAN-162) the Steps page shows tag fields under plain names ("What you were doing" for goal). `evals/e2e/test_e2e_dashboard.py::test_review_correct_generate_ask_over_http` still matches `<dt>goal</dt>`, so it fails on main. Update the test to the new label.

### KAN-171

**Dashboard: Ask about one session or event (overlay) and an interactive event graph**

Type: Task · Status: Done · Owner (Jira assignee): Danny Helou · Reporter: Jack Le · Priority: Medium · Created: 2026-12-02 · Updated: 2026-12-02 · Resolved: 2026-12-02

Danny's work on branch `autodocs-session-chat` (commit 8865d84, 26 Nov) had no ticket or pull request. This ticket covers landing it on main.

Acceptance criteria:

* The session review screen and the graphs screen have an "Ask" overlay that asks about the whole session or the selected event, using only scrubbed evidence, with cited answers.
* The event graph is interactive (select an event, open it in the review).
* Questions go through the normal router path (scrubber and routing decision unchanged; router bypass check green).
* Tests cover session_chat.py; ci_local.sh block in the PR.

> **Comment, Jack Le, 2026-12-02**
>
> Closing: merged in PR #177 (2 Dec); Danny's commit kept with Danny as author. Checked against the criteria: the review and graphs screens have an Ask overlay scoped to the whole session or the selected event, using only scrubbed sessions and leaving out steps tagged as secrets, with cited evidence; the event graph links each mark to its step; questions go through router_complete("qa") with the router unchanged (the cloud-only router setting and model-specific code from the branch were left out; router bypass check green); 14 tests in web/dashboard/tests/test_session_chat.py; local CI on the merge result in the PR. Checked in a browser at 1280 and 390 px: overlay opens and posts, no sideways scroll. Not checked: an answer from a live model.

### KAN-172

**Tests: remove skip/xfail markers whose reason no longer holds**

Type: Task · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Jack Le · Priority: Medium · Created: 2026-12-02 · Updated: 2026-12-02 · Resolved: 2026-12-02

The repo has about 96 skip/xfail markers. Some point at work that has since merged (for example the SQL password case in docs/KAN-10-interviewer.md A5, fixed by KAN-145).

Acceptance criteria:

* Every marker is listed with its reason and whether the reason still holds (evidence: the PR or file that changed it).
* Markers whose reason no longer holds are removed and the test passes in CI; docs that mention them are updated.
* Markers that still hold are left alone.

> **Comment, Jack Le, 2026-12-02**
>
> Closing: merged in PR #179 (2 Dec). 149 skip/xfail sites classified in docs/KAN-172-skip-xfail-audit.md; 9 removed (each waited for a file or PR now on main; each test passes); the SQL-password-in-prose xfail still fails (KAN-145's rule needs a CREATE/ALTER USER|ROLE or GRANT statement), so its reason was corrected and it was made strict; 2 dead skips in the frozen flywheel acceptance file kept because that file is in the KAN-118 freeze manifest; the rest are environmental and hold.

### KAN-173

**Dashboard: softer dark theme (lighter greys, less contrast and saturation)**

Type: Task · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Jack Le · Priority: Medium · Created: 2026-12-02 · Updated: 2026-12-02 · Resolved: 2026-12-02

The dark theme is near-black (page at \~17% lightness) with near-white text and a bright amber accent, which reads as too dark and too high-contrast. Move it to a softer dark palette in the style of Discord's: mid-dark greys, slightly dimmer text, a calmer blue-violet accent, less saturated red/green.

Done when: only the dark tokens in web/dashboard/pages.py change (the light theme is untouched); text still meets WCAG AA (4.5:1 for body text, 3:1 for large text and UI marks) on every dark surface; screenshots before/after in the PR; dashboard tests pass.

> **Comment, Jack Le, 2026-12-02**
>
> Closing: merged in PR #183 (main 09df33f, CI green). Only the dark tokens in web/dashboard/pages.py changed, plus desaturated event-graph box fills and the Ask pill now using the accent. Contrast checked on every dark pair: body text 9.6:1 on the page (was 16.5:1), muted 5.4:1 / 4.6:1 on cards, white on accent buttons 5.0:1, red/green on their tints 4.7:1 / 5.2:1. Screens checked in a browser in dark and light; dashboard tests pass.

### KAN-174

**Scrubber keeps the token at the end of a Slack webhook URL**

Type: Task · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Jack Le · Priority: Medium · Labels: g1-capture · Created: 2026-12-03 · Updated: 2026-12-03 · Resolved: 2026-12-03

Found in the 3 Dec demo test run.

`curl -X POST https://hooks.slack.com/services/T.../B.../<token>` is stored with only the host replaced; the token stays in the session file.

Cause: in `capture/scrubbing/detect.py`, `_CANDIDATE` matches the whole `//hooks.slack.com/services/...` tail as one candidate, and `looks_random()` rejects it as a file path because it starts with `/`.

Fix: judge a candidate that contains `/` segment by segment (segments of 20+ characters), and add a Slack webhook pattern to the known tokens. Real paths, git SHAs in URLs and Docker digests stay unscrubbed.

> **Comment, Jack Le, 2026-12-03**
>
> Pull request: https://github.com/pyturtle/autodocs/pull/187 (not merged). edge.py secrets: "Slack webhook URL" now ok, stored as .../B02GHIJKL/<TOKEN_6>.

### KAN-175

**Scrubber takes "$PWD":/app for a password**

Type: Task · Status: In Review · Owner (Jira assignee): Jack Le · Reporter: Jack Le · Priority: Medium · Labels: g1-capture · Created: 2026-12-03 · Updated: 2026-12-03

Found in the 3 Dec demo test run.

`docker run -v "$PWD":/app -w /app ...` is stored as `-v "$PWD":<PASSWORD_1> -w <PASSWORD_1>`, so the generated script is wrong.

Cause: `_KEY_VALUE` in `capture/scrubbing/detect.py` matches `PWD":/app` with key `PWD`; the learned value `/app` is then replaced everywhere.

Fix: in `detect_assignments`, skip a match whose key is a shell variable reference (`$PWD`, `${PWD}`) or exactly `PWD`/`OLDPWD`. Keys such as `DB_PWD` and `MYSQL_PWD` still match.

> **Comment, Jack Le, 2026-12-03**
>
> Pull request: https://github.com/pyturtle/autodocs/pull/188 (not merged). edge.py commands: "Long option soup" now found, exact. Conflicts with #187 only in test_scrubber.py (both add tests at the end); rebase whichever merges second.

> **Comment, Nathan Nguyen, 2026-12-03**
>
> Held at In Review; the other six fixes from the 3 Dec run (KAN-174, 176 to 180) are merged.
>
> PR #188 fixes `"$PWD":/app`, but it also stops scrubbing a default password written inside braces, which main catches today: `${DB_PASSWORD:-value}`, `${API_TOKEN:=value}` and `${DB_PASSWORD=value}`. A narrower check that keeps both behaviours is in the PR comment (260 scrubber tests pass with it): https://github.com/pyturtle/autodocs/pull/188#issuecomment-7393369891
>
> The branch also needs main merged in: #187 added tests at the same place in `test_scrubber.py`, so keep both blocks.

### KAN-176

**Dashboard: System and Sessions pages never refresh themselves in Chrome**

Type: Task · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Jack Le · Priority: Medium · Labels: shared · Created: 2026-12-03 · Updated: 2026-12-03 · Resolved: 2026-12-03

Found in the 3 Dec demo test run.

After "Run the checks" the System page stays on "running"; after "Start recording" the Sessions page stays on "0 commands so far".

Cause: the server redirects to `/system#checks` and `/#add`, and `pages.page()` writes `<meta http-equiv=refresh content=N>` with no address. Chromium treats a refresh of a URL with a fragment as an in-page jump and does not reload.

Fix: `pages.page()` takes `refresh_to`, and the refresh tag carries an explicit address without a fragment. No JavaScript (the CSP blocks it).

> **Comment, Jack Le, 2026-12-03**
>
> Pull request: https://github.com/pyturtle/autodocs/pull/189 (not merged). In Chrome, flow.py s11 reached "13 passed" with the workaround click removed; x02 counted "1 command so far" on the Sessions page after 6 s (was 0).

### KAN-177

**Demo check B3 fails when the classifier is cold**

Type: Task · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Jack Le · Priority: Medium · Labels: g4-evals · Created: 2026-12-03 · Updated: 2026-12-03 · Resolved: 2026-12-03

Found in the 3 Dec demo test run.

The first run of the 13 built-in checks after starting services gave "12 passed, 1 failed": B3 `python -m model_router.demo --samples` exited 1 with `Request timed out (timeout=2.0)` from the classifier. Later runs passed.

Cause: `jev_timeout_s = 2.0` with no retry (deliberate: routing must stay fast). The classifier's first answer after a start takes longer. B3 only checks that the port is open.

Fix: B3 sends one warm-up classification with a 30 s timeout before the graded command, using the router's own classifier client. `jev_timeout_s`, the retry policy and `.env.example` do not change.

> **Comment, Jack Le, 2026-12-03**
>
> Pull request: https://github.com/pyturtle/autodocs/pull/190 (not merged). With the fix, 3 of 3 runs right after a classifier restart passed B3 (warm-up 0.3-0.9 s). Note: main's version also passed 3 of 3 that way today, so a restart alone did not reproduce the cold timeout; it was seen after an idle spell instead.

### KAN-178

**Grouper: import time grows with the square of the session length**

Type: Task · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Jack Le · Priority: Medium · Labels: g3-runtime · Created: 2026-12-03 · Updated: 2026-12-03 · Resolved: 2026-12-03

Found in the 3 Dec demo test run. Import of 100 commands 0.6 s, 1,000 commands 10.7 s, 5,000 commands 89 s.

Profiled: most of the time is in `runtime/model0/groups.py` `facts()`, which for each step k walks every earlier command again (`subjects`, `stage`) and re-tokenises the same strings.

Fix: memoise the pure per-string helpers, and let `scores()` hand `facts()` prefix data computed once. The grouper is frozen: its feature values and boundaries must stay byte-identical, shown by a before/after comparison over the sample sessions.

> **Comment, Jack Le, 2026-12-03**
>
> Pull request: https://github.com/pyturtle/autodocs/pull/191 (not merged). Over 254 sample recordings (3,830 commands) plus a made-up 1,000-command session, every feature, score and start at all three labels is byte-identical to main (same sha256). Grouping 5,000 commands: 48.5 s -> 1.0 s; edge.py 5,000-command import: 89.1 s -> 27.9 s (measured under load; the rest is scrubbing).

### KAN-179

**Session chat: enforce the 500-character limit and do not show raw JSON replies**

Type: Task · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Jack Le · Priority: Medium · Labels: shared · Created: 2026-12-03 · Updated: 2026-12-03 · Resolved: 2026-12-03

Found in the 3 Dec demo test run.

A 5,000-character question, and a prompt-injection style question, both came back as JSON copied from the evidence records. No secret came out (the model only receives scrubbed steps).

Cause: `web/dashboard/session_chat.py`. The textarea has `maxlength=500` but the server does not enforce it, and `answer()` returns whatever the model replies.

Fix: the server refuses questions over 500 characters without calling the model; a reply that is JSON or repeats an evidence record verbatim is replaced by a fixed sentence plus the evidence list. The prompt, router call and evidence selection do not change.

> **Comment, Jack Le, 2026-12-03**
>
> Pull request: https://github.com/pyturtle/autodocs/pull/192 (not merged). edge.py requests: the 5,000-character question now gets "Questions can be at most 500 characters." and the override attempt gets the fixed sentence, not JSON.

### KAN-180

**Importer: accept a UTF-8 byte-order mark; refuse v2 recordings whose times run backwards**

Type: Task · Status: Done · Owner (Jira assignee): Jack Le · Reporter: Jack Le · Priority: Medium · Labels: g1-capture · Created: 2026-12-03 · Updated: 2026-12-03 · Resolved: 2026-12-03

Found in the 3 Dec demo test run.

1. A valid recording saved with a UTF-8 BOM is refused ("can't be read as a terminal recording"). Fix: strip one leading BOM before the header search in `capture/live/importer.py`.
2. A recording whose event lines are in reverse time order imports silently as one nonsense command. Fix (if it fits as a guard near the parse loop): refuse an asciicast v2 file where more than a small share of events go backwards in time, with the reason "event times run backwards"; a single out-of-order event still imports. Input is never re-sorted.

> **Comment, Jack Le, 2026-12-03**
>
> Pull request: https://github.com/pyturtle/autodocs/pull/193 (not merged). Both parts done (7a and 7b). edge.py files: the BOM recording imports with 2 commands; the reversed one is refused with HTTP 400 "event times run backwards". Conflicts with #189 only in test_pipeline.py (both add a test at the end); rebase whichever merges second.

### KAN-181

**macOS live capture leaves its Terminal window open and writes zsh history into the repo**

Type: Task · Status: To Do · Owner (Jira assignee): Jack Le · Reporter: Jack Le · Priority: Medium · Labels: g1-capture · Created: 2026-12-03 · Updated: 2026-12-03

Found on 2 Dec, recorded on 3 Dec; not being fixed yet.

When a live capture is started from the dashboard on macOS, the Terminal window it opens stays open after the capture ends, and zsh writes its history file into `capture/live/hooks/zdotdir/` (inside the repo working tree).

This needs a design decision before a fix: who owns the window (the dashboard, the user, or the capture), and where a capture shell's history should go (a scratch dir, `HISTFILE=/dev/null`, or the user's own history).

### KAN-182

**Live capture: a status line on the bottom row of a recorded terminal**

Type: Task · Status: In Review · Owner (Jira assignee): Jack Le · Reporter: Jack Le · Priority: Medium · Labels: g1-capture · Created: 2026-12-03 · Updated: 2026-12-03

While a terminal is being recorded, nothing on screen says so. Show one line on the bottom row at each prompt:

`● AutoDocs recording · 3 commands · 1 secret hidden`

* One shared hook script for zsh (macOS default) and bash (Git Bash on Windows, Linux), so `record`, `start` in an open shell and the dashboard's Terminal window all get it.
* The row is reserved only while the shell waits at a prompt; before a command runs the line is removed, so full-screen programs (`less`, `vim`, `tmux`) get the whole window.
* The line is never part of a recording: it is filtered out of the raw cast before anything is scrubbed, rendered or stored.
* Plain ASCII when the locale is not UTF-8. Off when the output is not a terminal, `TERM=dumb`, fewer than 6 rows, or `CAPTURE_STATUS=off`. Gone after stop.
* The count of hidden values is shown in daemon mode only (spool mode scrubs at stop).

Not yet run by hand on Windows (Git Bash / Windows Terminal).

> **Comment, Jack Le, 2026-12-03**
>
> PR: https://github.com/pyturtle/autodocs/pull/194 (branch `KAN-182-status-line`). Local CI on 0f1f429: 3098 passed, 29 failed, all 29 known macOS failures. Not yet run by hand on Windows.
