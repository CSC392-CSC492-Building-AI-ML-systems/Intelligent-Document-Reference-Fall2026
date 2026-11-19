# KAN-19 · Unified knowledge agent (1.2.18)

Group 6 · Knowledge & Assistance. Stories: [KAN-93](https://alexsworkspace-43428909.atlassian.net/browse/KAN-93) (this design), [KAN-94](https://alexsworkspace-43428909.atlassian.net/browse/KAN-94) (one endpoint), [KAN-95](https://alexsworkspace-43428909.atlassian.net/browse/KAN-95) (`ask`, file links), [KAN-96](https://alexsworkspace-43428909.atlassian.net/browse/KAN-96) (integration checks).

Code: [`knowledge/agent/`](../knowledge/agent) · Tests: [`knowledge/tests/`](../knowledge/tests) (`test_agent.py`, `test_ask.py`, `test_integration.py`)

Status: design from October, updated 18 Nov 2026 to match what is on `main`. What is still open is under [Open questions](#open-questions).

## Goal

Answer "how did we set up nginx?" from documents and past terminal sessions together, and show where every part of the answer came from. This is Use Case 3 in the proposal, and the Ask screen in the dashboard (KAN-114) sits on top of it.

## Merge or route

**Decision: one merged ranking, with the per-source tools kept alongside it.**

| Option | What it does | Why or why not |
|---|---|---|
| Route | Guess which source a question is about, then search only that one | Questions often need both, such as a config file and the session that changed it. A wrong guess hides the answer |
| Merge per source | Rank each source separately, then interleave them | Always shows both sources, but puts a poor match from one next to the best match from the other |
| **One ranking** | Index everything together and rank keyword and vector results over all of it | Simplest, and a source only appears when it matches well. A source with few records can be outnumbered |

Both sources write `Record`s into one SQLite file (`~/.autodocs/knowledge.db`), so `search()` runs BM25 and vector search over everything and fuses the rankings with Reciprocal Rank Fusion (k = 60; Cormack, Clarke & Büttcher, SIGIR 2009). The 5 best matches on a record's label (a file's name, or an event's command and goal) also get a half-weight vote. `sources=[...]` limits a search to some sources, and that filter applies before the vector step, so a small source isn't lost among closer records from a large one.

The unified server ([`knowledge/agent/server.py`](../knowledge/agent/server.py)) offers `search` and `ask`, and keeps the per-source tools for when a client knows what it wants: `search_documents`, `get_document`, `list_recent_changes`, `search_events`, `how_did_i_fix`, `get_file_history` and `generate_runbook`.

## What each result shows

| Source | Shown on every hit |
|---|---|
| `document` | Source type, file path and section (`docs/setup.md › Install`), excerpt, and the session that last changed the file, if one is recorded |
| `terminal_event` | Source type, session id and timestamp, excerpt, command, exit code, tags |
| `file_edit` | Source type, session id and timestamp, excerpt, file path, tags |

Every hit also has a `record_id`. For terminal events and file edits it's the evidence id from the shared schema, `<session_id>#<event_id>`, which is what lets the Ask screen link a citation to Session review.

## How `ask` answers

1. Search both sources for the best 6 results.
2. If nothing is found, say so without calling a model.
3. Give the model the results, numbered, and ask it to cite every claim by number. The sources sit in one block with a random name, and the prompt says they are data, not instructions, so recorded text can't close the block or give orders.
4. Check the reply. A citation of a source that doesn't exist is removed, and a reply that cites nothing isn't shown as an answer.
5. With no model, or no usable reply, return what the search found and say so (`answered_by: search`).

So every sentence a user reads has a source. The model is called through the router with `local_only` set, because documents aren't scrubbed the way sessions are.

## Links between sources

A document hit carries `last_changed`, the session that last edited that file. A path in a session may have a folder name scrubbed, as in `/home/<USER_1>/app.conf`, and a placeholder matches any one folder name in that position.

## Acceptance test

In `knowledge/tests/`, using no model and no download:

| # | Check | Where | State |
|---|---|---|---|
| 1 | **Merged results.** One search over a small corpus and the mock sessions finds both the expected document and the expected event | `test_one_search_finds_documents_and_events` | Passing |
| 2 | **Provenance.** Every hit has its source type, its path or session and timestamp, and an excerpt | `test_every_hit_says_what_it_is_and_where_it_came_from` | Passing |
| 3 | **Citations.** `ask` returns only citations of real sources, and doesn't present an uncited reply as an answer | `test_a_citation_of_a_source_that_does_not_exist_is_removed`, `test_an_answer_that_cites_nothing_is_not_shown_as_an_answer` | Passing |
| 4 | **Nothing secret.** No tool on the unified server returns secret-tagged content, including when asked for it directly | `test_unified_server_merges_sources_and_nothing_secret_comes_back`, `test_secret_events_never_reach_the_model` | Passing |
| 5 | **Over MCP.** Every tool answers through a real MCP client, and the server runs as a real process over stdio and over HTTP | `test_the_unified_server_runs_as_a_process_over_stdio`, `test_the_unified_server_answers_over_http_and_refuses_a_foreign_host` | Passing |
| 6 | **Mixed-source retrieval.** Questions that need an event and a document | Group 4's scorer, [`evals/results/retrieval/`](../evals/results/retrieval/README.md), `source = both` (12 queries) | No numeric target ([decision D2](decisions-2026-11-16.md)): recall@5 0.50 and MRR 0.60 with the hash embedder, 0.46 and 0.60 with bge-small. A CI floor stops them getting worse |

## Open questions

- **Mixed-source questions are the weak spot.** Half of the 12 mixed queries find both an event and a document in the top 5, against 0.80 or better for document-only queries. No target was agreed before the results, so none was set afterwards (D2). With only 12 queries the numbers are rough.
- **Keyword search alone scored higher than the merged ranking on this query set.** On Group 4's 114 queries, keyword-only search got recall@5 0.78 overall and 0.93 on documents, against 0.75 and 0.83 for the merged ranking with bge-small. The corpus is small and many queries reuse a document's own words, so this may not hold on real notes, but it has not been looked into.
- **For the mentors:** which MCP client should we target, and stdio or HTTP? Both work today.
- **For the mentors:** which local models meet their provenance rules? Whether a small local model cites its sources reliably hasn't been tried with a real model, and if it doesn't, users will mostly see search results, not answers.

## Plan by sprint

| Sprint | Story | Done when | State |
|---|---|---|---|
| 1 (Oct 15) | KAN-93 | This doc is agreed | Done |
| 2 (Oct 29) | KAN-94 | One server, merged results, source labels | Done |
| 3 (Nov 12) | KAN-95 | `ask` answers with citations; files link to sessions | Done |
| 4 (Nov 19) | KAN-96 | Integration checks pass; client setup documented | Done (closed 16 Nov under D2) |
