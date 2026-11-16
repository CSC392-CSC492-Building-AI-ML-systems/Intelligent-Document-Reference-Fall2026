# evals/results/retrieval/

Committed retrieval-eval reports for epic
[KAN-13](https://alexsworkspace-43428909.atlassian.net/browse/KAN-13), produced by
[KAN-71](https://alexsworkspace-43428909.atlassian.net/browse/KAN-71)'s scorer
([`../../retrieval/score.py`](../../retrieval/score.py)) over the query set and frozen corpus in
[`../../retrieval/`](../../retrieval/). One file per run:

```
<date>-<searcher>[-<embedder>].json
```

Each holds the full `score()` output — overall, per `difficulty`, `kind`, `source`, `split` and
`family`, and every query's returned references and expected ranks — plus the corpus version, the git
sha of the code that produced it (`git_dirty: false`), the searcher, the embedder and the Python
version. Returned records are stored as references (`evt_*`, `doc:<path>#<chunk>`), not as
checkout-specific `doc_…` ids, so a file is comparable across machines.

## Re-running it

From the repo root, in the root venv; nothing is downloaded and the index is built in memory, so a
run takes a few seconds. Point `HOME` and `AUTODOCS_SESSIONS` anywhere you like: the scorer reads the
mock sessions and the frozen corpus only, never the session store.

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt     # once
.venv/bin/python -m evals.retrieval.score --searcher unified --embedder hash --targets --by source,kind \
    -o evals/results/retrieval/<date>-unified-hash-64.json
.venv/bin/python -m evals.retrieval.score --searcher keyword --targets --by source,kind \
    -o evals/results/retrieval/<date>-keyword.json
.venv/bin/python -m pytest -q evals/retrieval                                   # scorer, gate and handover tests
```

Commit result files only from a clean tree (`git_dirty: false`), and if the numbers moved regenerate
the floors from them in the same commit (see the CI gate below).

## Headline numbers (`autodocs-local@v1`, 114 queries, k = 10)

Latest: **2026-11-16**, code at `6bc0206` (main after the session store #72, the session reload #77
and #79-#83), Python 3.12. An earlier run on this branch (code at `b4c388c`, never merged) gave
identical rankings query for query: nothing #72-#83 changed reaches `Knowledge.search` over this
corpus. Its files are not kept, as they predate `mrr@5`. All runs are
deterministic: identical rankings on a rerun and on Python 3.11 and 3.12. Recall counts `expected`
only; MRR (MRR@10) counts the first `expected` **or** `also_relevant` hit; MRR@5 the same within the
top 5.

### By query source (`by.source`)

`session` queries are answered by terminal events, `document` queries by document chunks, and `both`
(the mixed-source `cross_source` kind) need an event **and** a document in the results.

| run | source | n | recall@1 | recall@3 | recall@5 | recall@10 | MRR | MRR@5 |
|---|---|---|---|---|---|---|---|---|
| [`2026-11-16-unified-hash-64`](2026-11-16-unified-hash-64.json) | **all** | 114 | 0.27 | 0.53 | 0.66 | 0.75 | 0.58 | 0.57 |
| | `session` | 72 | 0.21 | 0.49 | 0.62 | 0.71 | 0.55 | 0.54 |
| | `document` | 30 | 0.43 | 0.73 | **0.80** | 0.93 | 0.67 | **0.65** |
| | `both` (mixed) | 12 | 0.17 | 0.25 | 0.50 | 0.54 | 0.60 | 0.60 |
| [`2026-11-16-keyword`](2026-11-16-keyword.json) | **all** | 114 | 0.34 | 0.65 | 0.78 | 0.87 | 0.70 | 0.69 |
| | `session` | 72 | 0.30 | 0.66 | 0.76 | 0.87 | 0.67 | 0.67 |
| | `document` | 30 | 0.53 | 0.80 | 0.93 | 0.93 | 0.78 | 0.78 |
| | `both` (mixed) | 12 | 0.08 | 0.25 | 0.54 | 0.71 | 0.62 | 0.61 |
| [`2026-11-16-unified-bge-small`](2026-11-16-unified-bge-small.json) | **all** | 114 | 0.34 | 0.63 | 0.75 | 0.88 | 0.71 | 0.69 |
| | `session` | 72 | 0.34 | 0.64 | 0.76 | 0.89 | 0.73 | 0.72 |
| | `document` | 30 | 0.43 | 0.73 | 0.83 | 0.93 | 0.70 | 0.69 |
| | `both` (mixed) | 12 | 0.12 | 0.38 | 0.46 | 0.71 | 0.60 | 0.58 |

`unified-bge-small` (code at `88a82a4`, model `BAAI/bge-small-en-v1.5`) is a committed result, not a CI
gate: CI has no model cache, so it has no floors and is never rerun there.

### By difficulty (`by.difficulty`)

| run | slice | n | recall@1 | recall@3 | recall@5 | recall@10 | MRR |
|---|---|---|---|---|---|---|---|
| `unified-hash-64` | `verbatim` | 26 | 0.44 | 0.67 | 0.85 | 0.88 | 0.78 |
| | `paraphrase` | 48 | 0.30 | 0.59 | 0.76 | 0.86 | 0.62 |
| | `semantic` | 40 | 0.11 | 0.35 | 0.41 | 0.54 | 0.42 |
| | `test` split | 22 | 0.25 | 0.50 | 0.61 | 0.75 | 0.60 |
| `keyword` | `verbatim` | 26 | 0.56 | 0.77 | 0.81 | 0.88 | 0.89 |
| | `paraphrase` | 48 | 0.43 | 0.72 | 0.87 | 0.95 | 0.74 |
| | `semantic` | 40 | 0.08 | 0.50 | 0.65 | 0.76 | 0.52 |
| | `test` split | 22 | 0.27 | 0.57 | 0.78 | 0.91 | 0.69 |
| `unified-bge-small` | `verbatim` | 26 | 0.48 | 0.60 | 0.81 | 0.92 | 0.83 |
| | `paraphrase` | 48 | 0.39 | 0.72 | 0.80 | 0.95 | 0.74 |
| | `semantic` | 40 | 0.19 | 0.56 | 0.65 | 0.77 | 0.58 |
| | `test` split | 22 | 0.31 | 0.61 | 0.80 | 0.89 | 0.73 |

### KAN-88: the document queries against the target

The document target is KAN-17's proposal, `recall@5 >= 0.80` and `MRR@5 >= 0.60`
(`knowledge/idr/eval.py`, `RECALL_AT_5`, `MRR_AT_5`), written on 22 Oct for the previous IDR team's
corpus, before any of these results. **Decision D1 (16 Nov,
[docs/decisions-2026-11-16.md](../../../docs/decisions-2026-11-16.md)): it is adopted for this corpus,
and it is met with both embedders; KAN-88 is closed.** On this set's 30 `document` queries:

- `unified-hash-64`: recall@5 **0.80** >= 0.80, MRR@5 **0.65** >= 0.60: **met**, recall exactly on the
  line (24 of the 30 queries have their one expected chunk in the top 5, 6 have none).
- `unified-bge-small`: recall@5 **0.83**, MRR@5 **0.69**: **met**.
- `keyword`: recall@5 0.93, MRR@5 0.78: met.

`--targets` prints this line, and
`test_the_kan_88_target_check_is_computed_and_reported_on_the_unified_search` checks that the line is
computed and that its met / NOT met agrees with the numbers; it does not require the target to be met.
The target is reported, not gated: the CI floors are the gate.

**Mixed-source (`both`) queries: no numeric target (decision D2, 16 Nov).** No target was agreed for
them before the results, and inventing one afterwards would not be honest. They pass if the unified
endpoint's integration checks pass (KAN-96 below) and their numbers are recorded here (hash: recall@5
0.50, MRR 0.60; bge-small: 0.46 / 0.60). What stops them getting worse is the CI gate, which holds the
`both` slice to its own floors (below). Those floors were set after the results, from the committed
files, and only guard against regression; they are not a target.

### KAN-96: the number is the endpoint's

`test_the_adapter_ranks_what_the_mcp_search_tool_returns` starts the MCP server
(`agent.server.build_server`) on the same in-memory index, calls its `search` tool through a real MCP
client for all 114 queries (72 session, 30 document, 12 mixed) and requires the record ids to equal
the adapter's ranking, in order. So the table above is what a connected client gets from `search` over
this corpus with `HashEmbedder`. Client setup is in [`knowledge/README.md`](../../../knowledge/README.md),
"Connecting a client (KAN-96)".

What the two runs are:

- **`unified-hash-64`** is Group 6's integrated endpoint (KAN-94): `agent.knowledge.Knowledge.search`,
  the function behind the MCP `search` tool, over the 34 non-secret mock events and the 85 chunks of
  the 19 corpus documents in one index, with the full hybrid path (keyword + vectors + label vote, RRF)
  and the deterministic 64-dimension `HashEmbedder`.
- **`keyword`** is the same index's keyword ranking alone (`search.index.Index.search` with no
  embedder). `unified` with `--embedder none` returns exactly the same rankings (tested).

**Read the unified number with care.** `HashEmbedder` is a hashed bag of words, the embedder Group 6's
own tests use; it is not a semantic model. Fusing its ranking with the keyword one *lowers* every
headline number here (MRR 0.70 → 0.58), and lowers `semantic` most. That is a finding about the
toy embedder, not about the endpoint's production configuration, which uses `bge-small-en-v1.5`. A
`bge-small` run needs a ~130 MB model download, which this repository's tests and CI never do; it is
committed as [`2026-11-16-unified-bge-small`](2026-11-16-unified-bge-small.json) (#95, run once on a
machine with the model cached). It is the number that answers "is hybrid better than keyword": overall
MRR 0.71 against keyword's 0.70, with `semantic` up from 0.52 to 0.58.

Per-kind and per-family numbers are in the files (`by.kind`, `by.family`); for example keyword
`how_did_i_fix` has recall@1 0.06, because a fix rarely shares words with the failure it fixes.

## The CI gate (KAN-72)

`retrieval eval gate` in [`.github/workflows/ci.yml`](../../../.github/workflows/ci.yml) reruns both
committed searchers on every CI run and fails if an overall `mrr`, `recall@5` or `recall@10` falls below
[`../../retrieval/floors.json`](../../retrieval/floors.json), or if the `source=both` (mixed) slice's own
`mrr`, `recall@5` or `recall@10` falls below its floor there (#96; both sets come from `--write-floors`).
The floors are derived from the files
above, not chosen: see [`docs/KAN-13-retrieval-eval.md`](../../../docs/KAN-13-retrieval-eval.md),
"The CI gate". A deliberate change to Group 6's search that moves these numbers commits a new result
file and regenerates the floors from it in the same pull request.

Where the automatic results are recorded: each CI run writes both reports (the same JSON as the files
here) to the `retrieval-eval-reports` artifact, kept 30 days, and the tables, the `by.source`
breakdown and the KAN-88 target line to the run's job summary.

**Handover checklist** for whoever takes this over:

1. Set up the root venv (`requirements-dev.txt`, Python 3.12) and run `python -m pytest -q evals/retrieval`.
2. Re-run both commands under "Re-running it"; they must print the numbers above (the run is
   deterministic) and `ok: ... floor`.
3. To make the gate required, add `retrieval eval gate` to the branch protection list once it is green
   on `main` (docs/KAN-22-testing-and-ci.md, "Admin runbook: making checks block merging").
4. Done: the `bge-small` run (#95) and the document target (agreed 16 Nov, D1). Still open: a second
   labeller (KAN-13 doc, "Labelling protocol").

## Not a result: the KAN-70 calibration

KAN-70 ran a keyword-only index once to check that the query set is not solvable by string matching
(MRR 0.63 overall, `verbatim` 0.91, `semantic` 0.37). KAN-71's scorer reproduces that table exactly
on the code it was run on; see "Is the set honest?" in the KAN-13 doc. Today's `keyword` run is
higher (0.70) because Group 6's index has changed since: every record now carries a label (a file's
name, an event's command and goal) weighted 4x in BM25, and stopwords are dropped from keyword queries.
