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

```bash
# from the repo root; nothing is downloaded, the index is built in memory
python -m evals.retrieval.score --searcher unified --embedder hash -o evals/results/retrieval/<date>-unified-hash-64.json
python -m evals.retrieval.score --searcher keyword                 -o evals/results/retrieval/<date>-keyword.json
```

## Headline numbers (`autodocs-local@v1`, 114 queries, k = 10)

All runs are deterministic: identical rankings on a rerun and on Python 3.11 and 3.12.
Recall counts `expected` only; MRR (MRR@10) counts the first `expected` **or** `also_relevant` hit.

| run | slice | n | recall@1 | recall@3 | recall@5 | recall@10 | MRR |
|---|---|---|---|---|---|---|---|
| [`2026-11-14-unified-hash-64`](2026-11-14-unified-hash-64.json) | all | 114 | 0.27 | 0.53 | 0.66 | 0.75 | 0.58 |
| | `verbatim` | 26 | 0.44 | 0.67 | 0.85 | 0.88 | 0.78 |
| | `paraphrase` | 48 | 0.30 | 0.59 | 0.76 | 0.86 | 0.62 |
| | `semantic` | 40 | 0.11 | 0.35 | 0.41 | 0.54 | 0.42 |
| | `test` split | 22 | 0.25 | 0.50 | 0.61 | 0.75 | 0.60 |
| [`2026-11-14-keyword`](2026-11-14-keyword.json) | all | 114 | 0.34 | 0.65 | 0.78 | 0.87 | 0.70 |
| | `verbatim` | 26 | 0.56 | 0.77 | 0.81 | 0.88 | 0.89 |
| | `paraphrase` | 48 | 0.43 | 0.72 | 0.87 | 0.95 | 0.74 |
| | `semantic` | 40 | 0.08 | 0.50 | 0.65 | 0.76 | 0.52 |
| | `test` split | 22 | 0.27 | 0.57 | 0.78 | 0.91 | 0.69 |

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
the next result to commit (`--embedder bge-small`, run once on a machine with the model cached), and
it is the number that answers "is hybrid better than keyword".

Per-kind and per-family numbers are in the files (`by.kind`, `by.family`); for example keyword
`how_did_i_fix` has recall@1 0.06, because a fix rarely shares words with the failure it fixes.

## The CI gate (KAN-72)

`retrieval eval gate` in [`.github/workflows/ci.yml`](../../../.github/workflows/ci.yml) reruns both
committed searchers on every CI run and fails if an overall `mrr`, `recall@5` or `recall@10` falls below
[`../../retrieval/floors.json`](../../retrieval/floors.json). The floors are derived from the files
above, not chosen: see [`docs/KAN-13-retrieval-eval.md`](../../../docs/KAN-13-retrieval-eval.md),
"The CI gate". A deliberate change to Group 6's search that moves these numbers commits a new result
file and regenerates the floors from it in the same pull request.

## Not a result: the KAN-70 calibration

KAN-70 ran a keyword-only index once to check that the query set is not solvable by string matching
(MRR 0.63 overall, `verbatim` 0.91, `semantic` 0.37). KAN-71's scorer reproduces that table exactly
on the code it was run on; see "Is the set honest?" in the KAN-13 doc. Today's `keyword` run is
higher (0.70) because Group 6's index has changed since: every record now carries a label (a file's
name, an event's command and goal) weighted 4x in BM25, and stopwords are dropped from keyword queries.
