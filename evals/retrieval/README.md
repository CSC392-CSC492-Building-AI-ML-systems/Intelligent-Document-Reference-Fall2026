# evals/retrieval/

The retrieval eval **query set** for epic
[KAN-13](https://alexsworkspace-43428909.atlassian.net/browse/KAN-13).
[KAN-70](https://alexsworkspace-43428909.atlassian.net/browse/KAN-70) made the
queries, the corpus manifest and the validator;
[KAN-71](https://alexsworkspace-43428909.atlassian.net/browse/KAN-71) added the
scorer and the searcher adapters (`score.py`), whose reports are committed in
[`../results/retrieval/`](../results/retrieval/) with a headline table;
[KAN-72](https://alexsworkspace-43428909.atlassian.net/browse/KAN-72) runs it in CI as the
`retrieval eval gate` job against `floors.json`.

Design and the decisions behind the format: [`docs/KAN-13-retrieval-eval.md`](../../docs/KAN-13-retrieval-eval.md).

## Setup and running

```bash
cd evals/retrieval
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest tests -q                 # the acceptance test for KAN-70

cd ..                                               # from evals/
retrieval/.venv/bin/python -m retrieval.schema --counts        # validate, print the breakdown
retrieval/.venv/bin/python -m retrieval.build_corpus --check   # the corpus files are unchanged
```

## Scoring a searcher (KAN-71)

From the repo root, in the root venv (`requirements-dev.txt`). The adapters import Group 6's
`knowledge/` code; `keyword` needs only `pydantic`, the hybrid `unified` path also needs `sqlite-vec`
(`knowledge/requirements.txt`), and in the KAN-70 venv above those tests skip.

```bash
python -m evals.retrieval.score --searcher unified                  # the KAN-94 endpoint, HashEmbedder
python -m evals.retrieval.score --searcher keyword --by difficulty,kind
python -m evals.retrieval.score --searcher unified --split dev -o runs/retrieval.json
python -m evals.retrieval.score --searcher unified --targets --by source       # sessions / documents / mixed, KAN-88 line
```

`--targets` adds one line: whether the 30 `document` queries reach KAN-17's proposed document target
(`recall@5 >= 0.80`, `MRR@5 >= 0.60`, the numbers in `knowledge/idr/eval.py`). It never changes the
exit code. Reports carry `mrr@5` next to `mrr` (MRR@10) for that comparison.

| `--searcher` | What it scores |
|---|---|
| `unified` | `agent.knowledge.Knowledge.search`, the function behind the MCP `search` tool (KAN-94), over the mock events and the manifest's documents in one in-memory index. `--embedder hash` (default) runs the hybrid path with the deterministic `HashEmbedder`; `none` turns vectors off; `bge-small` / `granite-small` download a model on first use and are never used by tests or CI |
| `keyword` | the same records, ranked by Group 6's `Index` keyword search alone (FTS5/BM25) |
| `empty` | returns nothing; proves a gate fails a broken searcher |

`recall@k` (k = 1, 3, 5, 10) is the share of a query's `expected` references in the top k, averaged
over queries; MRR is MRR@10 over `expected` **or** `also_relevant`. A file-level reference
(`doc:<path>`) is found by any chunk of the file and counts once. Every slice (`difficulty`, `kind`,
`source`, `split`, `family`) is in the report. The adapter checks that each document id the index
returns is the id `schema.resolve_reference` derives from its path and chunk, and stops with
`IdSchemeMismatch` if not, so a change to Group 6's id scheme cannot quietly score zero. Before
scoring, the corpus files are checked against `corpus.json`. Do not tune anything on the `test` split.

The CI gate (KAN-72) is the same command with `--floor`:

```bash
python -m evals.retrieval.score --searcher keyword --floor                     # exit 1 below a floor
python -m evals.retrieval.score --searcher empty --floor --floor-of keyword    # must exit 1
python -m evals.retrieval.score --write-floors evals/results/retrieval/<new result>.json ...   # move the floors
```

## Dependencies of the validator

`pydantic` and `pytest` are the only dependencies: validating the set must need no
model, no network and no SQLite extension. `conftest.py` puts `evals/` and
`knowledge/` on `sys.path`, so `sessions.mock` is imported from Group 6's code
rather than copied.

## Files

| File | What it is |
|---|---|
| `queries.jsonl` | the query set, one JSON object per line |
| `corpus.json` | the frozen file list the labels were made against (path, size, sha256) |
| `schema.py` | the format, the validator, and reference → record-id resolution |
| `build_corpus.py` | `--check` / `--write` the manifest |
| `score.py` | the scorer, the searcher adapters and the `--floor` gate (KAN-71, KAN-72) |
| `floors.json` | the CI gate's floors, generated from the committed results by `--write-floors`; never edited by hand (KAN-72) |
| `tests/` | `test_retrieval_queries.py`: the KAN-70 acceptance test (100+ queries, every reference resolves, no secret ids, honest difficulty mix); `test_retrieval_score.py`: the scorer's math on hand-made rankings and an end-to-end run on the real set; `test_retrieval_gate.py`: the floors follow their rule, today's search passes, an empty or reversed searcher fails |

## Query format

```json
{"id": "q001", "kind": "explain_error", "source": "session", "difficulty": "verbatim",
 "split": "dev", "query": "nginx cannot load certificate",
 "expected": ["evt_nginx_04"], "also_relevant": ["evt_nginx_03"],
 "corpus": "autodocs-local@v1", "family": "nginx-cert-typo",
 "labelers": ["jack"], "notes": "answer_key search_events #1"}
```

| Field | Meaning |
|---|---|
| `kind` | `how_did_i_fix`, `explain_error`, `find_command`, `file_history`, `runbook`, `document`, `cross_source` |
| `source` | `session`, `document` or `both` — derived from the references and checked by the validator |
| `difficulty` | `verbatim` (the query repeats corpus wording), `paraphrase`, `semantic` (little shared wording) |
| `split` | `dev` or `test`; every fifth id is `test`, so nothing can be tuned on the whole set |
| `expected` | references a good search **must** return → recall@k |
| `also_relevant` | references that are acceptable → MRR only, never recall |
| `family` | the story the query belongs to, so near-duplicates can be reported together |
| `corpus` | must equal `corpus.json`'s `version` |

**References, not raw ids.** `evt_pg_08` *is* the record id Group 6's index
returns for a mock event. Document record ids are
`doc_<sha1(absolute path)[:12]>_<chunk>` and therefore differ per checkout, so a
document is referenced as `doc:<repo-relative path>#<chunk>` (one chunk) or
`doc:<repo-relative path>` (any chunk of the file). `schema.resolve_reference`
and `schema.matches` convert a reference to the id of the machine it runs on;
`schema.resolve_expected(query)` is the entry point KAN-71 calls.

## Breakdown (114 queries, `autodocs-local@v1`)

| kind | n | | source | n | | difficulty | n |
|---|---|---|---|---|---|---|---|
| `document` | 30 | | `session` | 72 | | `paraphrase` | 48 |
| `find_command` | 23 | | `document` | 30 | | `semantic` | 40 |
| `explain_error` | 17 | | `both` | 12 | | `verbatim` | 26 |
| `how_did_i_fix` | 16 | | | | | | |
| `cross_source` | 12 | | **split** | **n** | | | |
| `runbook` | 11 | | `dev` | 92 | | | |
| `file_history` | 5 | | `test` | 22 | | | |

33 queries expect more than one id. `file_history` is small on purpose: the
corpus holds only three `file_edit` events over two paths.
