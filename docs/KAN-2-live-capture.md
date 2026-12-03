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

### Status line

A recorded terminal shows on its bottom row that it is being recorded:

```
 ● AutoDocs recording · 12 commands · 2 secrets hidden
```

* **Where:** every way of recording (`record`, `start` in an open shell, a terminal the dashboard opens), in bash and zsh. The same file, `hooks/status.sh`, is sourced by both hook files, so macOS (zsh, Terminal or iTerm2), Windows (Git Bash, in mintty or Windows Terminal) and Linux get it without a setting. A locale that isn't UTF-8 gets `* AutoDocs recording | 12 commands`.
* **When:** only while the shell waits at a prompt. Before a command runs, the line is removed and the whole window is given back, so `vim`, `less`, `tmux` and other full-screen programs are not affected. It comes back with the next prompt and follows the window's size.
* **Numbers:** `hook post --status` prints `status <commands> <values hidden>` and the hook draws them. The daemon knows how many values it has replaced so far; in spool mode nothing is scrubbed before `stop`, so only the command count is shown. Only counts cross this path, never a recorded value.
* **Not shown** when the output isn't a terminal, `TERM` is `dumb`, the window has fewer than 6 rows, or `CAPTURE_STATUS=off`. After `stop` the line goes away at the next prompt.
* **Not recorded:** asciinema records the line with everything else on the terminal. `capture/live/status.py` removes every drawing of it from the raw cast before anything is scrubbed, rendered or saved, including a drawing the recorder's buffer cut in two, so outputs and the saved `.cast` are the same with the line on or off.
* **Tested** in a pseudo-terminal with bash 3.2 and zsh on macOS (`capture/live/tests/test_status.py`). Not yet run by hand in Git Bash on Windows.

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
3. **Scrub first** with `scrub_recording`. Segmentation only ever sees scrubbed text. Each command's text and output then go through the same scrubber once more (`scrub_again`): they are read with the line editing applied, and a value typed with a correction (`10.2.`, Backspace, `172.16.0.17`) is whole there but split in the streams, where the scrubber can miss it. A value it already knows keeps its placeholder, and the header's counts include any new one. The scrubbed `.cast` (`--cast-out`) can still hold such a value: the stream scrubber does not yet apply the editing.
4. **Commands from the typed lines** (KAN-153). When the typed keys were recorded and no `--prompt` is given, the commands are the lines Model 0's line reader (`runtime/model0/lines.py`) says were typed at a shell, whatever the prompt looks like (a zsh theme, a prompt with the time in it). It starts from the keys: every line ended with Enter gets a kind, and an answer, a password, or keys typed into an editor or a pager are not commands. A line completed with Tab, recalled from history, found with Ctrl-R or edited with the arrow keys is read back from the scrubbed screen as the shell drew it. Lines typed at a continuation prompt join the command above as in the multi-line rule below, and also when zsh names what it waits for (`for> `) or after a bash line that opened a `for`, `while`, `if` or `case`. A command's output runs from the line break that ends its command line to the line the next one was typed on, and it ended when that line's prompt was drawn. The header says `import.commands: "from the typed lines (model0-lines-v1)"`. If `runtime/` is not next to `capture/`, Model 0 cannot read the recording, or it finds no command, the prompt rule is used.

   **The prompt rule** (no typed keys, `--prompt`, or the fallback): render the output (escape codes dropped, backspace and `\r` applied) and find prompt lines. **When input was recorded**, a prompt-looking line is a command only if the user pressed Enter on it, so `$ pip install demo` printed by `cat README.md` stays output. Without input, every prompt line counts, and the header says so (`import.commands: "from prompts on screen (no input recorded)"`). Accepted shapes are `user@host:path$ `, `[user@host dir]$ `, `path$ `, `➜  dir`, and bare `$ `/`# `/`% `, each with an optional `(venv) ` prefix. `--prompt REGEX` handles anything unusual. The text after the prompt is the command, and output runs to the next prompt.

5. **A shell inside `screen`** (KAN-159): the session runs on the alternate screen, and readline and screen edit a typed line in place. The scrubber follows those edits (step 3), so the session is no longer blanked and its commands are found as usual. A line edited in the middle can come out as typed rather than as shown (`git sttusa` for `git status`), because commands are read from the scrubbed stream, never from a raw screen. The busybox/Alpine prompt `host:/path# ` is accepted too.

**Known limits:** without the typed keys, prompts that don't match any of these shapes give no commands, so use `--prompt`. With them, a line the shell redraws by counting columns is read in the columns the shell counted: the scrubber made names wider or narrower (`<IP_1>` for an address, a longer `<USER_1>@<HOST_1>` prompt), so the line reader is given each placeholder's old width (`placeholder_widths`, lengths only, used while reading and never stored). On the mentors' recordings 8 of the 519 commands still come out garbled, and a replaced name edited on the line reads as its old placeholder with the new characters after it (`<USER_2>3`), since what it became is not in the scrubbed recording. `!!` stays as typed. Full-screen programs (vim, htop) produce messy output text.

**Multi-line commands** (KAN-151): a command the shell wasn't done with (a trailing `\`, an open quote, a heredoc still waiting for its terminator, a line ending in `|`, `&&` or `||`) is joined with the continuation lines after it, the way it was typed, with newlines between lines and the continuation prompt removed. A continuation line must start with a continuation prompt: bash's default `> ` or zsh's `%_> ` (`quote> `, `heredoc> `, `cmdand> `...). Its time is when the last line was entered, and its output starts after that line. Output that only looks like a continuation (`> quoted text` after a finished command) stays output. A custom `PS2` without a trailing `> ` (or an empty one) isn't recognised, so those commands are still cut to their first line.
