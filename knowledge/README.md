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
| `search/` | Shared `Record` and `Hit` types; the search engine goes here ([design](../docs/KAN-17-idr.md)) | KAN-17 |
| `sessions/` | AutoDocs MCP over terminal sessions | KAN-18 |

## Mock sessions (KAN-89)

Four fake sessions with mistake-then-fix pairs and one secret-tagged event live in [`data/samples/mock_events/`](../data/samples/mock_events/). Their answer key says what each tool must return.

```sh
python -m sessions.mock                        # one line per session
```

`tests/test_mock_events.py` checks the sessions and the answer key. `tests/test_session_tools.py` holds the acceptance tests for `search_events`, `how_did_i_fix`, `get_file_history` and `generate_runbook`. They are marked as expected failures until KAN-90, KAN-91 and KAN-92 build the tools; remove each mark when its tool lands.
