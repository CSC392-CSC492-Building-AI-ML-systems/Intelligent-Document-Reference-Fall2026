# knowledge/

Group 6 · Knowledge & Assistance: search engine, MCP servers, terminal copilot

**Jira:** KAN-17, KAN-18, KAN-19, KAN-20

**Start from:** https://github.com/CSC392-CSC492-Building-AI-ML-systems/Intelligent-Document-Reference-Winter2026

## Setup

Run from this folder, with Python 3.11 or newer:

```sh
python -m venv .venv
.venv/bin/pip install -r requirements.txt      # Windows: .venv\Scripts\pip
.venv/bin/pip install -r requirements-docling.txt   # optional: PDFs, Office files and images (large, pulls in torch)
python -m pytest tests                         # with the venv active
```

| Package | What it is | Jira |
|---|---|---|
| `search/` | Shared `Record` and `Hit` types; hybrid index: SQLite FTS5 (BM25) + sqlite-vec vectors, fused with RRF ([design](../docs/KAN-17-idr.md)) | KAN-17 |
| `idr/` | Document index: extract (Docling for PDFs and images), chunk, watch folders, MCP server | KAN-17 |
| `sessions/` | AutoDocs tools over terminal sessions: `search_events`, `how_did_i_fix`, `get_file_history`, `generate_runbook`, their MCP server, and the adapter that reads real sessions | KAN-18 |
| `llm.py` | Model calls, through the router and local only by default | KAN-92 |
| `agent/` | One index and one MCP server over documents and terminal sessions | KAN-19 |
| `copilot/` | Shell hooks and a local API: one hint line after a failure that was fixed before | KAN-20 |

## Terminal hints (KAN-98, KAN-99, KAN-100)

To install, on Linux or macOS with `curl`, from this folder and with the venv active:

```sh
python -m copilot --sessions runs/ serve &                 # the local API the hooks call, on 127.0.0.1:8768
echo "source '$PWD/copilot/hooks/autodocs-hints.zsh'" >> ~/.zshrc       # or autodocs-hints.bash and ~/.bashrc
exec "$SHELL"                                              # a new shell, with the hook loaded
python -m copilot check "sudo nginx -t" --exit 1           # what hint would this failure get?
```

For bash, source [bash-preexec](https://github.com/rcaloras/bash-preexec) first if you can, or a command that history skips gets no hint. To remove the hook, delete that line and open a new shell. The API isn't started for you, and without it a failed command simply gets no hint.

When a command fails, the hook asks the API for a hint in the background, so the prompt never waits, and prints at most one line above the prompt:

```
% sudo nginx -t
autodocs: typo in the certificate path (exmaple). What worked: ls /etc/ssl/certs | grep -i example; edit ...  [session s_2026-09-14_nginx @ 13:13:40Z]
%
```

```sh
hints on | off | quiet       # quiet: only when the same command fails twice in a row
hints mute [folder]          # no hints in a folder or anything under it (default: here)
hints unmute [folder]
hints                        # show the current settings
```

When hints are off or a folder is muted, nothing is sent at all. Settings are in `~/.autodocs/hints/` and apply to every shell straight away. The API also limits hints to one every 10 s, and the same fix to once every 5 minutes (`--min-gap`, `--same-hint-gap`).

Hooks never see a command's output, so the match starts from the command, exit code and directory. With `--sessions`, the API picks up session files as capture writes them, without a restart, and if capture has just recorded this failure, its trimmed error output sharpens the match: the same error from a different command line counts, and a different error from the same command doesn't. Without `--sessions` it uses the mock sessions.

There is no hint unless a past mistake is close enough (`MIN_CONFIDENCE`) and a later step fixed it. The hook never runs anything, and a command typed with a leading space is never sent. The API listens on 127.0.0.1 only, refuses anything a browser could send, and logs nothing, because commands can contain secrets. It reads only scrubbed session files, never capture's spool. Bash sees every command with [bash-preexec](https://github.com/rcaloras/bash-preexec); without it, a command that history skips gets no hint.

### Checking hints on your machine

```sh
python -m copilot.checks usefulness                     # labeled failures: the right hint, or the right silence?
python -m copilot.checks latency                        # time from request to hint; exits 1 over the 200 ms target
python -m copilot.checks latency --events 10000 --live  # a big store, with capture appending as it does live
```

`usefulness_cases.json` lists the failures and what each should do. They were labeled by the person who wrote the matching code, so they catch regressions but don't show that hints help anyone. That needs people using them.

## One endpoint over documents and sessions (KAN-94)

```sh
python -m agent.server ~/notes --once --ask "how did we set up nginx?"   # index, search once, exit
python -m agent.server ~/notes                 # MCP over stdio; keeps watching ~/notes
python -m agent.server ~/notes --http          # MCP over HTTP at http://127.0.0.1:8765/mcp
```

Documents and terminal events go into one SQLite file (`~/.autodocs/knowledge.db`), so `search` ranks them against each other. Every hit carries its source type (`document`, `terminal_event` or `file_edit`), its path or its session and timestamp, a citation and an excerpt. Secret-tagged events are never indexed. Terminal events come from `--sessions FOLDER`, or from the mock sessions if you don't give one.

| Tool | Returns |
|---|---|
| `search(query, k, sources, session_id, tags, path_prefix, file_type)` | The best results from every source, or only from `sources` |
| `ask(question)` | An answer from the local model where every claim cites a numbered source |
| `search_documents`, `get_document`, `list_recent_changes` | Documents only (below) |
| `search_events`, `how_did_i_fix`, `get_file_history`, `generate_runbook` | Terminal sessions only (below) |

`python -m sessions.server` serves only the session tools, and `python -m idr.server` only the document tools.

### Connecting a client (KAN-96)

Every client below starts the same server. Use full paths: a client may not start it from this folder or expand `~`. On Windows, the Python is at `.venv\Scripts\python.exe`.

**Claude Code**, from the repo root:

```sh
claude mcp add autodocs --env PYTHONPATH="$PWD/knowledge" -- "$PWD/knowledge/.venv/bin/python" -m agent.server --sessions "$PWD/runs" "$HOME/notes"
```

**Claude Desktop**, in `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "autodocs": {
      "command": "/full/path/to/knowledge/.venv/bin/python",
      "args": ["-m", "agent.server", "--sessions", "/full/path/to/runs", "/home/me/notes"],
      "env": {"PYTHONPATH": "/full/path/to/knowledge"}
    }
  }
}
```

**Any other MCP client, over HTTP.** Start the server yourself and connect to `http://127.0.0.1:8765/mcp`:

```sh
python -m agent.server --sessions runs/ ~/notes --http
```

It listens on 127.0.0.1 only and refuses a request whose `Host` header isn't local, which stops DNS rebinding. Anyone logged in to the same machine can reach it, and it has no login of its own, so don't use it on a shared machine.

The first start downloads the embedding model (about 130 MB) into `~/.cache/autodocs/models`; after that, everything runs offline. Documents are indexed in the background, so a large folder shows up in results gradually. `ask` and `generate_runbook` need the router for model answers (see Runbooks below), and without it they answer from search results and recorded commands.

### Answers with citations (KAN-95)

```sh
python -m agent.server ~/notes --once --answer "how did we set up nginx?"
```

The model sees only the best search results, numbered, and has to cite them by number. A citation of a source that doesn't exist is removed, and an answer that cites nothing isn't shown as an answer. In that case, or with no model, the reply is what the search found, and `answered_by` says `search`. Models are called through the router and are local only (see Runbooks below).

A document that sessions edited links to the session that last changed it: search hits carry `last_changed`, and the model is told about it. A path in a session may have a scrubbed folder name, such as `/home/<USER_1>/app.conf`, which matches any one folder name in that position.

## Document search over MCP (KAN-86)

```sh
python -m idr.server ~/notes --once --ask "how do I rotate the TLS certificate?"   # index, search once, exit
python -m idr.server ~/notes                   # MCP over stdio; keeps watching ~/notes
python -m idr.server ~/notes --http            # MCP over HTTP at http://127.0.0.1:8765/mcp
python -m idr.eval                             # retrieval check on the previous IDR team's corpus
```

The server indexes the folders in the background and then keeps them up to date: a watchdog watcher re-indexes a file once it has been quiet for 1.5 s, and skips files whose mtime, size or content hash haven't changed. Its tools are read-only:

| Tool | Returns |
|---|---|
| `search_documents(query, k, path_prefix, file_type)` | The best excerpts, each with a citation (`path › heading`) |
| `get_document(path, start_chunk, end_chunk)` | Indexed text of a file; nothing outside the zones |
| `list_recent_changes(since, query, path_prefix, file_type, limit)` | Files added, changed or deleted, newest first; CSV and JSON include the previous version and a diff |

The index lives in `~/.autodocs/idr.db`. The first run downloads bge-small-en-v1.5 (about 130 MB); after that, everything is offline.

### Zones (KAN-87)

One file, `~/.autodocs/zones.toml` (or `--zones FILE`), says what may be indexed. Folders given on the command line are added to `include`.

```toml
include = ["~/notes", "~/work/docs"]
exclude = ["~/notes/private", "drafts", "*.tmp"]
```

Exclusion always wins. A pattern with no slash matches any file or folder name; one with a slash, or starting with `~`, matches a path and everything under it. These are always excluded: version control and dependency folders, `.ssh`, `.gnupg`, `.aws`, `.kube`, `.env*`, `.netrc`, `.pgpass`, `credentials`, `secrets.*`, key files such as `*.pem` and `*.key`, shell histories and database files (the full list is in `idr/zones.py`).

Changes to the file apply while the server runs. Whatever is no longer covered leaves the index right away, with its saved versions and history, and new folders are scanned. A folder that goes missing, such as an unmounted disk, keeps its records. A link pointing out of a folder isn't followed.

CSV and JSON files up to 1 MB keep their previous version and a diff in the index file, including after the file is deleted. Excluding a file removes them.

To use it from Claude Code, run this from the repo root (on Windows, use `.venv\Scripts\python.exe`):

```sh
claude mcp add autodocs-idr --env PYTHONPATH="$PWD/knowledge" -- "$PWD/knowledge/.venv/bin/python" -m idr.server ~/notes
```

## Real sessions (KAN-91)

`--sessions FOLDER` on `sessions.tools`, `sessions.server`, `agent.server` and `copilot` reads every `*.events.jsonl` under a folder, in the shared format ([`contracts/`](../contracts)). Without it they read the session store (`$AUTODOCS_SESSIONS`, else `~/.autodocs/sessions`, KAN-124), or the mock sessions while that folder doesn't exist; the servers keep watching for it, so the first session a fresh machine records is picked up too. `sessions.server`, `agent.server` and `copilot` check the folder's file times before each request (at most once a second), so a session that stops, or a session file you delete, is in or out of the next answer without a restart (KAN-136). The adapter (`sessions/adapter.py`) is the only code that knows that format:

- An event's id is its evidence id, `<session_id>#<event_id>`.
- A human `correction` overrides the annotation it corrects. An `explanation` is searchable.
- Annotations follow AnnotationStandard v1.0. Any `mistake` category but `none` becomes the `mistake` tag, `result` becomes a tag, `depth` gives the goal tree, and `secrets` signs keep an event out of the index. Without annotations, a non-zero exit code counts as a mistake. Imported recordings have no exit codes, so they rely on annotations.
- A session with no `redaction` record was never scrubbed, so it is skipped with a warning.
- While a session runs, capture appends to `live.events.jsonl`. When it stops, `session.events.jsonl` replaces that. Nothing under `.spool` is ever read.

`how_did_i_fix` looks later in the same subgoal: the same command working is the best evidence, then the next tagged success, then in untagged sessions the same program exiting 0.

```sh
python -m sessions.tools --sessions runs/ history /etc/nginx/sites-available/default   # edits to a file, newest first
python -m sessions.tools --sessions runs/ history default                               # a bare name matches the end of a path
```

## Runbooks (KAN-92)

```sh
python -m sessions.tools runbook "Deploy nginx with TLS"             # through the router, if one is running
python -m sessions.tools runbook "Deploy nginx with TLS" --no-model  # the recorded commands, no model
```

`generate_runbook(goal)` takes a goal or subgoal by name, or by most of its words, and uses its most recent session. Mistakes, `discovery` events and anything secret-tagged are dropped before a model sees them. The result lists the events it came from, and `written_by` says whether a model wrote the steps. If no model is available, or its reply isn't a numbered list, the steps are the recorded commands.

Model calls go through the router and are `local_only` by default. To use one, run `pip install -e ../runtime` from this folder and start the router (see [`runtime/`](../runtime)); `ROUTER_URL` says where it listens.

## Try it (KAN-90)

On the mock sessions:

```sh
python -m sessions.tools fix "Peer authentication failed for user"      # how was this fixed before?
python -m sessions.tools fix "Job for nginx.service failed" --command "sudo systemctl restart nginx"
python -m sessions.tools fix "Docusaurus found broken links"            # never fixed: says so
python -m sessions.tools search "nginx certificate" -k 3
python -m sessions.tools search "error" --tag mistake --session s_2026-09-14_nginx
```

`search` prints each result as its session and time, `[FAILED]` when it was a mistake, the command (or `edit <path>`) on its own line, and up to three lines of its output's end (or the edit's changed lines), each cut at 100 characters (KAN-167):

```
1. session s_2026-09-14_nginx @ 13:11:02Z  [FAILED (exit 1)]
   $ sudo nginx -t
   | nginx: [emerg] cannot load certificate "/etc/ssl/certs/exmaple.crt": BIO_new_file() failed (SSL: ...
   | nginx: configuration file /etc/nginx/nginx.conf test failed
```

`how_did_i_fix` finds past mistakes containing most of the error's words (`MIN_COVERAGE`), then returns the next `successResult` in the same subgoal and the steps in between. An imported `.cast` records no exit statuses, so there a command whose output holds the error counts as the mistake when the same command is run again later in its subgoal and its output no longer has the error; that run is what worked (KAN-165). On the README's nginx sample, `fix "nginx: [emerg]"` now returns the `sed` edit and the second `sudo nginx -t`. Secret-tagged events are never indexed, so no search can return them.

## Mock sessions (KAN-89)

Four fake sessions with mistake-then-fix pairs and one secret-tagged event live in [`data/samples/mock_events/`](../data/samples/mock_events/). Their answer key says what each tool must return.

```sh
python -m sessions.mock                        # one line per session
```

`tests/test_mock_events.py` checks the sessions and the answer key. `tests/test_session_tools.py` holds the acceptance tests for `search_events`, `how_did_i_fix`, `get_file_history` and `generate_runbook`. `tests/test_integration.py` runs every tool together over MCP, including a real server process, and checks that nothing secret-tagged comes back from any of them.
