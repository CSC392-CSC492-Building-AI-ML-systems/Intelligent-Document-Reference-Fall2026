# KAN-2 · 1.1.9 Live event capture

**Group 1 · Capture & Privacy** · Design ticket: KAN-25 · Owner: Alex Gu · Status: draft for review

## Goal

Record every command a person runs in bash or zsh as one typed JSON event. Each event holds the command, its working directory, exit code, duration, trimmed output and terminal size. Old asciinema (`.cast`) recordings should import into the same format, so Groups 2 to 6 can work on real data before live capture is finished.

The main fix from the Group 1 research is to **keep terminal size and resize events**. Parser 0 keeps only the header `width`/`height` and drops asciinema `"r"` events, so output from full-screen or wrapped commands can't be laid out again later.

## Approach

Live capture uses one recorder process. It runs the user's shell inside a pseudo-terminal (pty), the same way `script` and asciinema do. Small shell hooks mark where each command starts and ends.

```
 user's terminal
      │  keystrokes / SIGWINCH
      ▼
 autodocs record ──── pty ────► bash / zsh  (hooks sourced automatically)
      │  ◄── output stream + OSC markers ──┘
      ▼
 marker parser ─► event builder ─► scrub() ─► sink (JSONL file now, stream later)
```

1. **Recorder (`autodocs record`).** It starts the shell on a pty, copies everything through to the real terminal unchanged, and reads the output stream. On `SIGWINCH` it reads the new size, passes it to the pty and emits a `resize` event. Python 3.10+, standard library only (`pty`, `termios`, `select`, `signal`). Supports Linux and macOS; Windows is out of scope.
2. **Hooks.** The hooks print invisible OSC 133 escape sequences (the same shell-integration marks VS Code and iTerm2 use), plus one custom mark for the cwd and the command text:
   - zsh uses the built-in `preexec` / `precmd` hooks.
   - bash uses a `DEBUG` trap for preexec and `PROMPT_COMMAND` for precmd (the bash-preexec pattern).
   - The recorder starts the shell with its own rc file (`bash --rcfile`, or a temporary `ZDOTDIR` for zsh). That file sources the user's normal rc and then the hooks, so nobody edits their dotfiles.
3. **Why markers in the stream, not a side channel.** Hooks only know the command line, and only the pty sees the output. Putting the marks in the same byte stream keeps command and output in the right order without a second process to keep in sync. The recorder removes the marks before writing, so they never appear in stored output.
4. **Output trimming.** ANSI codes are stripped and the first 4 KB and last 4 KB are kept, with `truncated` and `output_bytes` recording what was cut. If a command switches to the alternate screen (`vim`, `less`, `top`), its output is replaced by `"alt_screen": true`. File edits made in those programs belong to KAN-3.
5. **Privacy.** Keystrokes are never stored; only the command line from the hook is kept. Every event passes through a `scrub()` step before the sink. In v1 that step does nothing, and KAN-4 fills it in without changing the pipeline. Until then, only synthetic recordings are used, as KAN-4 requires.
6. **Sink.** Each event is appended to `~/.autodocs/sessions/<session_id>.jsonl` (outside the repo) and flushed per line, so a crash still leaves a readable file. KAN-27 adds a second sink that streams to tagging; the event builder doesn't change.
7. **Importer (`autodocs import file.cast`).** Converts asciinema v2:
   - The header `width`/`height` becomes `session_start.term`.
   - `"r"` events (`"COLSxROWS"`) become `resize` events.
   - `"o"` output is split into `command` events at detected prompts, marked `"boundary": "inferred"`. When no prompt is found, the importer emits `output_chunk` events and leaves boundaries to Model 0.
   - Malformed lines are skipped and counted in `session_end.skipped_lines`.

## Inputs and outputs

**In:** a live bash/zsh session, or an asciinema v2 `.cast` file.
**Out:** one JSON Lines file per session. Each line has `schema_version`, `session_id`, `seq`, `event_id` (`<session_id>:<seq>`, used as the evidence id) and `type`.

| type | fields beyond the common ones |
|---|---|
| `session_start` | `ts`, `shell`, `host_os`, `term {cols, rows}`, `source` (`live` / `asciinema`), `capture_version` |
| `command` | `ts_start`, `ts_end`, `duration_ms`, `command`, `cwd`, `exit_code`, `output`, `output_bytes`, `truncated`, `alt_screen`, `term {cols, rows}` at start, `boundary` (`hook` / `inferred`) |
| `resize` | `ts`, `term {cols, rows}` |
| `output_chunk` | `ts`, `text` (importer only, when no boundaries are found) |
| `session_end` | `ts`, `reason` (`exit` / `signal`), `skipped_lines` |

`file_edit` (KAN-3) and redaction metadata (KAN-4) are added to the same file later. This table is a proposal: the schema itself goes to `contracts/` under KAN-102 and needs sign-off from the Group 1 and Group 2 owners.

Example:

```json
{"schema_version":1,"session_id":"s_7f3a","seq":4,"event_id":"s_7f3a:4","type":"command","ts_start":"2026-10-15T18:02:11.204Z","ts_end":"2026-10-15T18:02:12.219Z","duration_ms":1015,"command":"pip install -r requirements.txt","cwd":"/home/u/proj","exit_code":1,"output":"ERROR: Could not find a version that satisfies...","output_bytes":2311,"truncated":false,"alt_screen":false,"term":{"cols":120,"rows":32},"boundary":"hook"}
```

## Acceptance test

These are automated pytest cases that run in CI, using bash and also zsh when it is installed. The recorder is driven through a pty by a script.

1. **Golden live session.** The script runs these commands, plus a resize to 100×30 midway through:
   - `cd /tmp`
   - `echo hello`
   - `false`
   - `sleep 1`
   - `seq 1 200000`
   - a coloured `printf`
   - a two-line command
   - `vim` opened and quit

   The test passes when:
   - Every line validates against the JSON Schema.
   - There is exactly one `command` event per command, in order.
   - The cwd is `/tmp` after the `cd`.
   - The exit codes are 0 and 1 where expected.
   - `sleep` has a duration of at least 1000 ms.
   - `seq` is `truncated` with the correct `output_bytes`.
   - No ANSI codes or OSC marks remain in stored output.
   - `vim` has `alt_screen: true`.
   - A `resize` event of 100×30 appears, and the next command carries that size.
2. **Import.** A synthetic `.cast` in `data/samples/` with one `"r"` event and two broken lines imports with the header size and the resize kept, and `skipped_lines: 2`.
3. **Crash safety.** Killing the recorder with `SIGKILL` mid-session leaves a file where every line still parses.
4. **Overhead.** The hooks add under 10 ms per prompt (median of 100 prompts).

## Plan by sprint

| Sprint | Ticket | Work |
|---|---|---|
| 1 | KAN-25 | This design. Agree the acceptance test. Send the event table to KAN-102 for sign-off. |
| 2 | KAN-26 | Recorder, bash/zsh hooks, JSONL sink and importer. Tests 1–4 green. |
| 3 | KAN-27 | Streaming sink into Group 2 tagging and the goal tree. |
| 4 | KAN-28 | Contract and integration tests on real (scrubbed) recordings, and handover notes, by the Nov 19 cutoff. |

## Open questions

- Is 4 KB + 4 KB the right output limit, or does Group 2 want more context for tagging?
- Should the importer try prompt detection at all, or always emit `output_chunk` and let Model 0 find the boundaries?
