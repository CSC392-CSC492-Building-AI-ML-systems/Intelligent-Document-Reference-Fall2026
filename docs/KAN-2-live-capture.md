# Live capture and importer: implementation notes (1.1.9)

Jira: epic [KAN-2](https://alexsworkspace-43428909.atlassian.net/browse/KAN-2) · implementation [KAN-26](https://alexsworkspace-43428909.atlassian.net/browse/KAN-26) · scrubbing inside capture [KAN-35](https://alexsworkspace-43428909.atlassian.net/browse/KAN-35)
The capture design and acceptance test are KAN-25 (alex). This page describes what the code does now so the design can be checked against it. Anything that differs from KAN-25 should change here, not there.
Code: [`capture/live/`](../capture/live) · Output format: [`contracts/events.py`](../contracts/events.py) (event schema v1, KAN-102) · Tests: [`capture/live/tests/test_capture.py`](../capture/live/tests/test_capture.py)

## Two ways in, one format out

| Path | Use it for | Gives you |
|---|---|---|
| **Live hooks** (`python -m capture.live start` / `stop`, or `record`) | new sessions | exact command line, cwd, exit code, duration, terminal size and resizes, `file_edit` diffs; plus output when a `.cast` is recorded alongside |
| **Importer** (`python -m capture.live import old.cast`) | old DocStream recordings | commands recovered from the screen (prompt detection), output, terminal size and resizes; exit code is `null` |

Both write `<name>.events.jsonl`: a `session` header line, then `command`, `resize` and `file_edit` events. `python -m capture.live validate FILE…` checks a file against schema v1.

## Live capture

```bash
eval "$(python -m capture.live start --dir runs/s1 --source julia-laptop --consent recorded-by-owner --license CC-BY-SA-4.0)"
# optional, for output: asciinema rec --stdin "$CAPTURE_DIR/.spool/raw.cast"
# ... work ...
python -m capture.live stop --dir runs/s1          # -> runs/s1/session.events.jsonl (+ session.cast)

# or all in one (needs asciinema): records with --stdin, hooks on, stops at exit
python -m capture.live record --dir runs/s1 --source … --consent … --license …
```

* **bash:** `DEBUG` trap = preexec (deduplicated by history number, so pressing Enter on an empty line records nothing), `PROMPT_COMMAND` = precmd. **zsh:** `add-zsh-hook preexec/precmd`.
* Each hook runs `python -m capture.live hook pre|post` (about 50–100 ms each; a long-running helper process is the obvious speed-up later). A hook never fails the shell. Errors print only the exception type and the exit status is always 0.
* **Output** isn't visible to shell hooks, so it comes from the `.cast`. At `stop`, each command gets the rendered, ANSI-stripped output printed between its preexec and precmd, trimmed to the first 1000 + last 3000 characters (`output_truncated: true`). The hook clock is matched to the cast clock using the cast's `timestamp`.
* **Terminal size:** the size at `start` goes in the header and each command carries the size at its start. Resizes are taken from the cast's `"r"` events when present, otherwise from `$COLUMNS`/`$LINES` changes seen by precmd.
* **Suspended editors (B11):** exit status 148 (Ctrl-Z) with a new job in `jobs -p` keeps the snapshot pending. The `file_edit` is produced at the first precmd after that job is gone (`t_end` after `fg`).

### Where unscrubbed data lives (KAN-35)

**By default nothing raw is written between hooks:** `start` and `record` run the capture daemon (below), which keeps the state and the placeholder map in memory. The only raw file is asciinema's own `raw.cast`, which a recorder has to write and `stop` deletes. Without the daemon installed, or with `start --spool`, hooks are separate processes and raw state (commands, file snapshots) sits in `<dir>/.spool/` (mode 0700) between calls; `start` says so when it happens. Only `stop` reads it. `stop` scrubs **everything with one placeholder map**: the cast first, so passwords typed at prompts are learned, then commands, cwds, outputs and diffs. It writes the scrubbed files and **deletes the spool**. Nothing outside the spool is written before scrubbing. `session.cast` and `session.events.jsonl` carry `redaction` and `provenance`.

**After a crash.** `stop` keeps every valid record of a damaged cast and skips the rest: a line cut off mid-write, a well-formed line that isn't a record (`[0.5, "o", 17]`), a time that isn't a sane number (`10**1000`). The count goes in `header.capture.cast_lines_skipped`. If the header line itself was lost, or the file is empty or holds nothing usable, a minimal header is rebuilt from the session (start time, terminal size), so a damaged cast never blocks `stop`: it finishes, scrubs and deletes the raw files. If raw files can't be deleted, `stop` names them and exits 1 instead of reporting success. `python -m capture.live purge --dir runs/s1` deletes a capture's raw data without writing a session.

**Not covered:** a raw `.spool/` or `raw.cast` left by a crash stays on disk until `stop` or `purge`. The repo's `.gitignore` only ignores `*.cast` outside `data/samples/`; the team should add `runs/` (or `**/.spool/`) so a capture directory can't be committed by accident.

### Daemon mode: live streaming (KAN-27)

```bash
eval "$(python -m capture.live start [--annotate rules|model1] --dir runs/s1 --source … --consent … --license …)"
```

`start` (the default; `--daemon` makes it required) launches a detached `python -m capture.live daemon`, which holds the session state, file snapshots and **the placeholder map in memory**. The hooks don't change: `hook pre|post` sees `.spool/daemon.json` (port + random token, mode 0600) and sends the event to the daemon on 127.0.0.1 instead of writing a spool.

* **Streaming:** each closed command is scrubbed straight away with the session's map. Its output comes from the raw cast, **re-scrubbed from the start every time** with the same map: a secret whose characters arrive across two hook calls is still seen whole, so the part that arrives later is removed rather than streamed. The scrubbed event is appended to `live.events.jsonl` (schema v1; the header has `redaction.streaming: true`), which tagging and the goal tree can tail.
* **`--annotate rules|model1`** also feeds every event to an in-process `StreamingAnnotator` (via `understanding.modelio.Guarded`), and the annotations go into the same live file. That is the "no manual steps" path into tagging and the goal tree. `rules` needs no model; `model1` sends each event to Model 1 through the model router at `$ROUTER_URL` ([KAN-127](KAN-127-live-model1.md)). `--annotate-timeout` (default 2 s, at most 4) is how long one annotation may hold up the shell.
* **On disk while running:** only `daemon.json` and asciinema's own `raw.cast`. `stop` writes `session.events.jsonl` and `session.cast` with the same map, so placeholders match what was streamed, and then deletes the spool.
* **The final file is the whole history.** Annotations, review corrections and interview answers written to `live.events.jsonl` while the capture ran are carried into `session.events.jsonl` at `stop`, so nothing reviewed live is lost. Placeholders a reviewer's scrubbed correction introduced are reserved, so the daemon never gives the same number to another value.
* **Earlier lines are corrected too.** Every update, and `stop` itself (even when no command closed since the last hook), re-scrubs the events already streamed with what is known now. If one changes (the first half of a token that only became recognisable when the rest arrived, or a value later typed at a password prompt), `live.events.jsonl` is rewritten in place, keeping every line other tools appended, so no fragment stays on disk and live and final placeholders agree. A reader tailing the file should re-read it when it shrinks or is replaced. Labels in the live file (annotations, corrections, explanations, from any writer) are scrubbed again too, and any run of 8 or more characters of a known secret is removed, so a summary that echoed the first half of a token is cleaned; a tool name that held one becomes `unknown`. The annotator's own history and labels are updated the same way, so later prompts don't carry the fragment. What can't be undone: a model that already received a prompt with the fragment (before it was recognisable) has seen it; the prompt guard still applies to anything sent to a model.
* **Python API:** `Session.start(...)` keeps state in memory by default too; `memory=False` is the spool mode the hooks use without the daemon.

## Importer

1. Load leniently: bad JSON lines, wrong-shaped events (including data that isn't text, like `[1.0, "o", 17]`), non-finite or absurd times, and out-of-order times are skipped or clamped and counted in `header.import.skipped_lines`. An out-of-range header timestamp gives `started: null`. Only a missing header is fatal.
2. Convert asciicast v3 intervals to absolute times.
3. **Scrub first** with `scrub_recording`. Segmentation only ever sees scrubbed text, with one exception, step 5.
4. Render the output (escape codes dropped, backspace and `\r` applied) and find prompt lines. **When input was recorded**, a prompt-looking line is a command only if the user pressed Enter on it, so `$ pip install demo` printed by `cat README.md` stays output. Without input, every prompt line counts, and the header says so (`import.commands: "from prompts on screen (no input recorded)"`). Accepted shapes are `user@host:path$ `, `[user@host dir]$ `, `path$ `, `➜  dir`, and bare `$ `/`# `/`% `, each with an optional `(venv) ` prefix. `--prompt REGEX` handles anything unusual. The text after the prompt is the command, and output runs to the next prompt.

5. **A shell on the alternate screen** (KAN-159): inside `screen` or `tmux`, or a VM console, the shell runs on the alternate screen, where the stream reading cuts edited and recalled lines short and the scrubber leaves prompts without their user and host. There a command is every Enter whose screen row starts with a prompt: the line, its directory and its output (rows up to the next command line, scrolled-off rows included) are read off a pyte render of the **raw** recording in memory and scrubbed at once with the recording's own scrubber, the same placeholder map, the way live capture treats the command lines its hooks report. Rendering the scrubbed recording instead puts every cursor move after a placeholder in the wrong column. Nothing is read in a stretch opened by an editor, pager or monitor (`vim`, `less`, `man`, `htop`, `git`...; `capture/live/multiplexer.py` `NOT_A_SHELL`), in a segment the scrubber had to blank, or without recorded input. The busybox/Alpine prompt `host:/path# ` is accepted too.

**Known limits:** prompts that don't match any of these shapes give no commands, so use `--prompt`. Full-screen programs (vim, htop) produce messy output text.

**Multi-line commands** (KAN-151): a command the shell wasn't done with (a trailing `\`, an open quote, a heredoc still waiting for its terminator, a line ending in `|`, `&&` or `||`) is joined with the continuation lines after it, the way it was typed, with newlines between lines and the continuation prompt removed. A continuation line must start with a continuation prompt: bash's default `> ` or zsh's `%_> ` (`quote> `, `heredoc> `, `cmdand> `...). Its time is when the last line was entered, and its output starts after that line. Output that only looks like a continuation (`> quoted text` after a finished command) stays output. A custom `PS2` without a trailing `> ` (or an empty one) isn't recognised, so those commands are still cut to their first line.
