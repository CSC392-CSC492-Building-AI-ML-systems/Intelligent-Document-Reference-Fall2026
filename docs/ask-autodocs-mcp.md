# Ask autodocs: an MCP server for how to use autodocs, the scrubber and the docs

Jira: KAN-161 · Code: [`capture/ask_autodocs/`](../capture/ask_autodocs) · Tests: [`capture/ask_autodocs/tests/`](../capture/ask_autodocs/tests)

## What it is for

A mentor or team member connects Claude (Claude Code or the Claude desktop app) to this server and asks things like:

- "How do I use autodocs?" / "How do I open the dashboard?" / "How do I record a session and turn it into a Dockerfile?"
- "If I run `nmcli dev wifi connect Home password fakePw7731`, will the recording hide the Wi-Fi password?"
- "Will `DB_PASSWORD=... ./run.sh` be scrubbed? And the same value printed by `cat .env`?"
- "If sudo asks for my password, is what I type hidden?"
- "What does the scrubber miss?" / "What does `capture.live import` do?" / "How are placeholders numbered?"

For how-do-I questions, Claude calls `project_guide`, which answers task by task with the exact commands from the READMEs. For the will-it-be-hidden questions, Claude calls `check_command`, which runs the text through the real scrubber, so the answer comes from the code that runs at capture time and not from the docs. The others are answered from the repo's own Markdown docs and the scrubber's source.

## Install and connect

For step-by-step setup on every client (Claude Code, Claude desktop, Codex, ChatGPT), see [TA-GUIDE.md](TA-GUIDE.md).

It needs the capture requirements and the MCP SDK (`mcp>=2.3,<3`, already in `knowledge/requirements.txt`), so the venv from the root README works as is:

```bash
pip install -r capture/requirements.txt "mcp>=2.3,<3"   # or the full install from the root README
```

**Claude Code**, from the repo root:

```bash
claude mcp add autodocs --env PYTHONPATH="$PWD" -- "$PWD/.venv/bin/python" -m capture.ask_autodocs
```

Keep the name before `--env`, which takes every value after it.

On Windows the Python is `.venv\Scripts\python.exe`. Add `--scope project` to share the entry with the team through `.mcp.json` (each person then needs the same venv path).

**Claude desktop app**: add this to `claude_desktop_config.json` (Settings > Developer > Edit Config), with your clone's path, and restart the app:

```json
{
  "mcpServers": {
    "autodocs": {
      "command": "/path/to/autodocs/.venv/bin/python",
      "args": ["-m", "capture.ask_autodocs"],
      "env": {"PYTHONPATH": "/path/to/autodocs"}
    }
  }
}
```

`python -m capture.ask_autodocs --http` serves the same tools over streamable HTTP on `http://127.0.0.1:8769/mcp` (`--port` to change it). It has no authentication, so it listens on this machine only. It is not mounted on the dashboard: `web/dashboard/server.py` is a standard-library `http.server`, not an ASGI app, so adding an MCP endpoint there would not be a small change.

## Tools

All tools are read-only and write nothing except the audit log.

| Tool | What it returns |
|---|---|
| `project_guide(task="")` | How to use autodocs. With no task: a one-paragraph overview of the flow (record, scrub, tag, review, generate, search) and the task list. With a task id or a few words ("open the dashboard", "make a dockerfile"): that task's steps in order, each with its exact commands, the folder to run them from and the doc it comes from, plus up to two related tasks. Tasks: `install`, `try_sample`, `dashboard`, `record_live`, `import_cast`, `review_tags`, `generate`, `search_past`, `connect_claude`, `run_stack`, `check_scrubbing`, `test_and_contribute`. The steps live in [`guide.py`](../capture/ask_autodocs/guide.py); every command is copied from the README it cites, and `test_guide.py` fails if a README stops holding it, so update the README first, then the guide. |
| `check_command(command, output="", typed_input="", terms=[])` | Builds an in-memory recording: a `$ ` prompt, the command, then `output`, then `typed_input` as keystrokes with echo off (for a password typed at a prompt, end `output` with the prompt). Runs it through `capture.scrubbing.scrub_recording`, the function the importer, the recorder and the live daemon call, and runs the command text through the same scrubber's `find_spans`/`rewrite` with the same placeholder map, as `Session.stop` does for each command event. `terms` are extra names to hide (`--term`). Returns `verdict` (`hidden`, `partly_visible`, `visible`, `nothing_found`), `hidden` (field, offsets, kind and placeholder of each replaced value, never the value), `scrubbed_command`, `scrubbed_output`, `scrubbed_typed_input`, `scrubbed_screen`, and `still_visible`. |
| `list_rules()` | The scrubber's rules (each detector in `detect.DETECTORS` plus the prompt, full-screen, header, extra-terms and learn-once passes) with the kinds each produces, the code it lives in, a one-line summary, and the known gaps quoted from [KAN-4-scrubbing.md](KAN-4-scrubbing.md). |
| `explain_rule(name)` | One rule: its docstring, its row of the KAN-4 table, its allowlists, and its source code. |
| `search_docs(query, k=5)` | Up to 10 sections of the repo's docs with path, heading, line and an excerpt, at most two from one file. READMEs and AGENTS.md rank higher, the paper, slides and review reports lower. When the query is a how-to that fits a guide task, the result also names that task under `guide`. The docs are the top-level `*.md` files, everything under `docs/` and `knowledge/`, and each folder's `README.md`. |
| `read_doc(path, start_line=1, max_lines=300)` | Lines of one of those docs. Any other path is refused: absolute paths, `..`, code, `data/`, `.env*`, `.git`. |
| `list_docs()` | Every path `read_doc` can open. |
| `how_to_use()` | How the tools fit together and how to answer with them. |

Prompts: `how_do_i(task)`, `will_this_be_hidden(command, output="")` and `explain_component(name)`.

**`still_visible`** is a second, looser look at the scrubbed text, not part of capture: a value right after a word such as password, psk, token or pin; a word that mixes upper case, lower case and digits; a short line right after a placeholder (the rest of a value that wrapped). Values are given masked (`fa******31`) with offsets into the scrubbed field. Treat it as "looks like a secret and was kept", not as proof. `nothing_found` is not proof either: a plain value with no keyword, prompt or known format (`./deploy summer2024`) is a documented gap and this check misses it too.

**Limits.** Results over 100 KB are replaced by a notice. `command` is capped at 8,000 characters, `output` at 32,000, `typed_input` at 1,000. More than 60 calls a minute are refused.

**Audit log.** Each call appends one JSON line to `~/.autodocs/mcp/audit.log` (`$AUTODOCS_MCP_AUDIT` to move it): time, tool, outcome (`ok`, `refused`, `error`, `rate_limited`), milliseconds and result size. Arguments are never logged, because they may hold the secret being asked about. The file is outside the repository.

## What it showed on first use (scrub-0.5.0)

The Wi-Fi credential cases below describe the original release. The current scrubber hides both forms.

From `check_command` on fake values, and the tests above:

- `nmcli dev wifi connect Home password fakePw7731`: **not hidden**. The value has no `=`, no `--flag` and no prompt. `still_visible` reports it.
- `nmcli con modify Home wifi-sec.psk fakePw7731` and `802-11-wireless-security.psk=fakePw7731`: **not hidden**. `psk` is not one of the scrubber's keywords, so even the `key=value` form is kept.
- `DB_PASSWORD=fakePw7731 ./run.sh`: hidden as `DB_PASSWORD=<PASSWORD_1> ./run.sh`.
- `cat .env` printing `DB_PASSWORD=fakePw77` with the rest of the value (`31`) on the next line: the first part becomes `<PASSWORD_1>`, the `31` is kept and reported in `still_visible` (KAN-4 section 6, item 2: values wrapped on the normal screen are not joined).
- A password typed after `[sudo] password for alice: `: hidden as `<PASSWORD_1>`.

Fixing the scrubber gaps is a separate change to `capture/scrubbing/` (planted set first, then the detector, then `REDACTION_VERSION`, per KAN-4 section 5).

## Tests

```bash
python -m pytest capture/ask_autodocs capture/scrubbing
```

The tool-logic tests need only `capture/requirements.txt`. The MCP round trip (tools listed, prompts, audit rows with no arguments, the rate limit) skips without the `mcp` package.
