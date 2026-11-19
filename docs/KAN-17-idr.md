# KAN-17 · IDR: offline document index over MCP (1.2.15)

Group 6 · Knowledge & Assistance. Stories: [KAN-85](https://alexsworkspace-43428909.atlassian.net/browse/KAN-85) (this design), [KAN-86](https://alexsworkspace-43428909.atlassian.net/browse/KAN-86) (index + `search_documents`), [KAN-87](https://alexsworkspace-43428909.atlassian.net/browse/KAN-87) (zones + change tracking), [KAN-88](https://alexsworkspace-43428909.atlassian.net/browse/KAN-88) (retrieval eval + handover).

Code: [`knowledge/search/`](../knowledge/search), [`knowledge/idr/`](../knowledge/idr) · Tests: [`knowledge/tests/`](../knowledge/tests) (`test_idr.py`, `test_index.py`, `test_zones.py`, `test_retrieval.py`)

Status: design from October, updated 18 Nov 2026 to match what is on `main`. What is still open is under [Open items](#open-items).

## Goal

Index a folder of documents on the user's machine, fully offline, and answer questions about it through MCP. This is also the search engine the other Group 6 items reuse: AutoDocs MCP (KAN-18), the unified agent (KAN-19) and the copilot (KAN-20) all read through the same `search()` call. So the interface below is the part other groups build against.

## Shared interface (published for other groups)

Every source writes `Record`s into one index, and every caller reads `Hit`s back ([`knowledge/search/records.py`](../knowledge/search/records.py)).

```python
class Record(BaseModel):
    id: str            # stable: the evidence id "<session_id>#<event_id>", or "doc_<sha1(path)[:12]>_<chunk>"
    source: Literal["terminal_event", "file_edit", "document"]
    text: str          # what gets keyword-indexed and embedded
    metadata: dict     # path, heading, chunk, file_type, mtime, sha256 | session_id, ts, tags, command, exit_code
    label: str = ""    # extra words to find it by, such as a file's name; searched but never shown

class Hit(BaseModel):
    record_id: str
    source: Literal["terminal_event", "file_edit", "document"]
    score: float       # fused RRF score; only comparable within one result list
    excerpt: str       # a few lines around the match, never the whole file
    citation: str      # "docs/setup.md › Install" or "session s_2026-09-28_nginx @ 14:02:11Z"
    metadata: dict     # the Record's metadata

def search(query: str, sources: list[str] | None = None,
           filters: dict | None = None, k: int = 10) -> list[Hit]: ...
```

- `sources=None` searches everything; `sources=["document"]` limits a search to documents.
- `filters` keys: `session_id`, `tags`, `path_prefix`, `file_type`. An unknown key is an error, not ignored.
- Records tagged `password`, `passwordPrompt`, `passwordAgain` or `secret` are never stored, so no query or filter can return them.
- The excerpt and citation format is shared with KAN-19, which adds merging across sources.

## How it works

1. **Watch.** A `watchdog` observer on the included folders re-indexes a file once it has been quiet for 1.5 s, because editors save through temp files and renames.
2. **Decide.** Compare mtime and size with the stored record. If either changed, hash the content; if the hash matches, skip the file.
3. **Extract.** Docling turns PDF, DOCX, PPTX, XLSX, HTML and images into Markdown, with OCR on pages and images that have no text layer. Docling is optional (`knowledge/requirements-docling.txt`, which pulls torch); without it those formats are skipped and picked up once it is installed. Plain text, Markdown, code, CSV and JSON are read directly.
4. **Chunk and embed.** Split by heading into chunks of at most 1,200 characters (about 300 tokens) with a 150-character overlap. Embed with `bge-small-en-v1.5` through fastembed, which runs on the CPU with ONNX and needs no torch. `granite-small` can be chosen for comparison. A hash embedder that needs no download exists for tests and CI.
5. **Store.** One SQLite file (`~/.autodocs/idr.db`): FTS5 for keyword search (BM25) and `sqlite-vec` for vectors, with each chunk's path, position, mtime and hash.
6. **Search.** Run both, and fuse the two ranked lists with Reciprocal Rank Fusion (k = 60; Cormack, Clarke & Büttcher, SIGIR 2009). The 5 best matches on a record's label (a file's name) also get a half-weight vote: a query that names a file can rank it first on keywords and far down on vectors. There is no reranker.

Search needs no LLM. Where Group 6 does call a model (`ask`, runbooks), the call goes through Group 3's router and is `local_only` by default ([`knowledge/llm.py`](../knowledge/llm.py)).

## MCP tools

| Tool | Inputs | Returns |
|---|---|---|
| `search_documents` | `query`, `k`, optional `path_prefix` / `file_type` | `Hit`s with path, heading, excerpt, citation, score |
| `get_document` | `path`, optional `start_chunk` / `end_chunk` | Indexed text of the file or section; nothing outside the zones |
| `list_recent_changes` | `since`, optional `query` / `path_prefix` / `file_type` / `limit` | Files added, changed or deleted, newest first; CSV and JSON include the previous version and a diff |

All three are read-only. The server uses the official MCP Python SDK, version 2 (`mcp>=2.3,<3`): stdio for local clients, and streamable HTTP bound to `127.0.0.1:8765` with `--http`.

## Inclusion and exclusion zones (KAN-87)

One config file, `~/.autodocs/zones.toml`, of include and exclude patterns; exclusion always wins. Always excluded: version control and dependency folders, `.ssh`, `.gnupg`, `.aws`, `.kube`, `.env*`, `.netrc`, `.pgpass`, `credentials`, `secrets.*`, key files such as `*.pem` and `*.key`, shell histories and database files (the full list is in [`knowledge/idr/zones.py`](../knowledge/idr/zones.py)). The watcher enforces zones while the server runs, and changing a zone deletes the records it no longer covers, with their saved versions, so an excluded folder disappears from search right away.

## Inputs and outputs

- **Input:** folders listed in the zone config or on the command line.
- **Output:** one SQLite index file (gitignored, like every `*.db`), the `search()` function above, and an MCP server with three tools.
- **Test corpus:** the previous IDR team's `datasets/` (Intelligent-Document-Reference-Winter2026, MIT, pinned at commit `d0990854ff57`). It is fetched by the eval script, not copied into this repo.

## Acceptance test

| # | Check | Where | State |
|---|---|---|---|
| 1 | **Retrieval.** recall@5 ≥ 0.80 and MRR@5 ≥ 0.60 on document queries | Group 4's scorer, `python -m evals.retrieval.score --searcher unified --targets --by source`; results in [`evals/results/retrieval/`](../evals/results/retrieval/README.md) | Met: 0.80 / 0.65 with the hash embedder, 0.83 / 0.69 with bge-small. The target was proposed here on 22 Oct and adopted on 16 Nov ([decision D1](decisions-2026-11-16.md)) |
| 2 | **Zones.** Excluded and secret-looking files never appear, and excluding a folder removes its records within seconds | `test_exclusion_wins_and_safe_defaults_always_apply`, `test_secrets_and_noise_are_never_indexed`, `test_changing_the_zones_file_removes_records_within_seconds` | Passing |
| 3 | **Change tracking.** After a CSV is rewritten with new rates, `list_recent_changes` lists it with the previous version. This is the Project 9 brief's "find the CSV where the last version had updated shipping rates" query | `test_the_query_finds_the_csv_whose_last_version_updated_shipping_rates` | Passing |
| 4 | **MCP.** The tools answer through an MCP client session, and every hit has a citation and an excerpt | `test_mcp_server_answers_search_documents`, `test_list_recent_changes_answers_over_mcp`, `test_hits_carry_path_heading_and_citation` | Passing |

## Open items

- **The previous team's 27 queries.** `python -m idr.eval` (from `knowledge/`) indexes their corpus with the real pipeline and scores their file-retrieval queries (`fr-001`–`fr-025`, `ocr-004`, `ocr-005`) against the same thresholds. It needs Docling and takes about 50 minutes, so it does not run in CI, and no result of it is committed. Check 1 above is measured on Group 4's query set instead.
- **OCR.** The October plan had a separate check that renames the two image files first, to prove the text came from OCR and not the filename. That check was not built. The two OCR queries are only covered as part of `idr.eval`.
- **Project 9 brief queries.** The brief's own example queries, from the previous team's handoff notes, are not in the query set.
- **Embedding model.** `granite-small` used 18 GB of memory on a 16 GB laptop and its run was stopped, so only bge-small has a result. A comparison on long documents (for example `nomic-embed-text-v1.5`) was not done.

## Plan by sprint

| Sprint | Story | Done when | State |
|---|---|---|---|
| 1 (Oct 15) | KAN-85 | This doc is agreed and `Record` / `search()` are published | Done |
| 2 (Oct 29) | KAN-86 | Watcher → Docling → SQLite hybrid index works, and `search_documents` answers over MCP | Done |
| 3 (Nov 12) | KAN-87 | Zones and CSV/JSON change tracking pass checks 2 and 3 | Done |
| 4 (Nov 19) | KAN-88 | Retrieval target met; handover notes written | Done (closed 16 Nov under D1) |
