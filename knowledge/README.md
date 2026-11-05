# knowledge/

Group 6 · Knowledge & Assistance: search engine, MCP servers, terminal copilot

**Jira:** KAN-17, KAN-18, KAN-19, KAN-20

**Start from:** https://github.com/CSC392-CSC492-Building-AI-ML-systems/Intelligent-Document-Reference-Winter2026

## Setup

Run from this folder, with Python 3.11 or newer:

```sh
python -m venv .venv
.venv/bin/pip install -r requirements.txt      # Windows: .venv\Scripts\pip
python -m pytest tests                         # with the venv active
```

| Package | What it is | Jira |
|---|---|---|
| `search/` | Shared `Record` and `Hit` types, and the keyword index (SQLite FTS5, BM25) ([design](../docs/KAN-17-idr.md)) | KAN-17 |
| `sessions/` | AutoDocs tools over terminal sessions: `search_events`, `how_did_i_fix` | KAN-18 |

## Try it (KAN-90)

On the mock sessions:

```sh
python -m sessions.tools fix "Peer authentication failed for user"      # how was this fixed before?
python -m sessions.tools fix "Job for nginx.service failed" --command "sudo systemctl restart nginx"
python -m sessions.tools fix "Docusaurus found broken links"            # never fixed: says so
python -m sessions.tools search "nginx certificate" -k 3
python -m sessions.tools search "error" --tag mistake --session s_2026-09-14_nginx
```

`how_did_i_fix` finds past mistakes containing most of the error's words (`MIN_COVERAGE`), then returns the next `successResult` in the same subgoal and the steps in between. Secret-tagged events are never indexed, so no search can return them.

## Mock sessions (KAN-89)

Four fake sessions with mistake-then-fix pairs and one secret-tagged event live in [`data/samples/mock_events/`](../data/samples/mock_events/). Their answer key says what each tool must return.

```sh
python -m sessions.mock                        # one line per session
```

`tests/test_mock_events.py` checks the sessions and the answer key. `tests/test_session_tools.py` holds the acceptance tests for `search_events`, `how_did_i_fix`, `get_file_history` and `generate_runbook`. The `search_events` and `how_did_i_fix` tests pass (KAN-90). The rest are marked as expected failures until KAN-91 and KAN-92 build their tools; remove each mark when its tool lands.
