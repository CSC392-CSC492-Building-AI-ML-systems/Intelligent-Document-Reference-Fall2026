# evals/retrieval/

The retrieval eval **query set** for epic
[KAN-13](https://alexsworkspace-43428909.atlassian.net/browse/KAN-13).
This folder is [KAN-70](https://alexsworkspace-43428909.atlassian.net/browse/KAN-70)
(the queries, the corpus manifest and the validator). The scorer, the searcher
adapters and the reports are KAN-71; the CI job is KAN-72. Neither is here yet.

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
| `tests/` | the acceptance test: 100+ queries, every reference resolves, no secret ids, honest difficulty mix |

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
