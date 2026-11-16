# KAN-13 · Retrieval eval set (recall@k, MRR)

Epic [KAN-13](https://alexsworkspace-43428909.atlassian.net/browse/KAN-13).
This document covers the query set — [KAN-70](https://alexsworkspace-43428909.atlassian.net/browse/KAN-70),
delivered in [`evals/retrieval/`](../evals/retrieval/) — the format that
[KAN-71](https://alexsworkspace-43428909.atlassian.net/browse/KAN-71) (scoring) and
[KAN-72](https://alexsworkspace-43428909.atlassian.net/browse/KAN-72) (CI) build on, and the first
KAN-71 results ("Results on Group 6's search"). KAN-69's other half, "agree the query/answer format with Group 6",
is proposed here; see "Still to agree".

## Goal

One query set, scored against Group 6's search, that tells us whether retrieval
is getting better or worse. Jira's whole acceptance criterion is: *"the eval set
has 100+ queries over a fixed test corpus of sessions and documents, each with
its expected record ids."* Everything below that line — the kinds, the mix, the
corpus, the difficulty labels, the held-out split — is this ticket's decision,
and is written down here so it can be argued with rather than guessed at.

Delivered: **114 queries**, all validated, every expected reference resolving to
a record the index really produces.

## Inputs: the fixed corpus

`corpus.version = autodocs-local@v1`, listed with sizes and SHA-256 in
`evals/retrieval/corpus.json`. Two parts, both already in the repository, both
invented:

| Part | Where | Size |
|---|---|---|
| terminal sessions | `data/samples/mock_events/sessions/*.json` (Group 6, KAN-89) | 4 sessions, 35 events |
| documents | `data/samples/docs/` (new, KAN-70) | 19 files, 85 chunks |

The index built from it holds **119 records**: the 34 events that are not secret-tagged (31 commands,
3 file edits; `evt_pg_03` is never stored) plus the 85 document chunks. Earlier versions of this
table said "119 chunks", which conflated the two counts.

The documents deliberately shadow the sessions — nginx with TLS, the Postgres
application database, the Python search service, the Docusaurus docs site — so a
question whose best answers are *one session event and one document chunk* has
somewhere to land. `data/samples/docs/README.md` says what each file is for and
why it is shaped the way it is (one file whose name carries the query terms and
whose body explains them; one index file that is almost only file names; two
postmortems that retell a session in different words; a CSV and a headingless
`.txt` so more than one `file_type` is exercised).

Nothing is downloaded and no model is needed, so the set is reproducible offline
and in CI. The previous IDR team's 27 file-level queries and their 23 MB corpus
stay **out** of this set: they need a download and Docling, so they belong to a
separate corpus version run weekly (KAN-72), not to the quick check.

Why a manifest with hashes: `expected` ids are only correct *for a particular
corpus*. If a mock session gains an event or a fake document is reworded, the
best answer can change. Hashing makes that edit a test failure
(`test_corpus_manifest_matches_the_files_on_disk`) instead of a quiet loss of
validity.

## The query format

One JSON object per line in `evals/retrieval/queries.jsonl`:

```json
{"id": "q041", "kind": "how_did_i_fix", "source": "session", "difficulty": "verbatim",
 "split": "dev",
 "query": "Job for nginx.service failed because the control process exited with error code.",
 "expected": ["evt_nginx_11"],
 "also_relevant": ["evt_nginx_08", "evt_nginx_09", "evt_nginx_10"],
 "corpus": "autodocs-local@v1", "family": "nginx-logdir", "labelers": ["jack"],
 "notes": "answer_key how_did_i_fix #1; expected = success, also_relevant = mistake + steps"}
```

Field meanings are tabulated in `evals/retrieval/README.md`. The decisions worth
defending:

**1. `expected` holds references, not raw index ids.** For a session event the
reference *is* the record id: `sessions.mock.Event.to_record()` sets
`Record.id = Event.id`, so `evt_pg_08` is literally what `Hit.record_id` will
be. Documents are different. `knowledge/idr/indexer.py` ids a chunk as
`doc_<sha1(absolute posix path)[:12]>_<chunk>`, and that hash changes with the
checkout directory, so a hard-coded `doc_…` id would be correct on one machine
and wrong in CI. A document is therefore referenced by **repo-relative path and
chunk**: `doc:data/samples/docs/pg_hba.conf.md#3`, or
`doc:data/samples/docs/service-inventory.csv` for "any chunk of this file"
(file-level, as in `knowledge/idr/eval.py`). `schema.resolve_reference` derives
the real id, `schema.matches` answers "does this returned id satisfy this
reference", and `schema.resolve_expected(query)` is the one call KAN-71 needs.

This also means the set survives a change to the id scheme: if Nathan switches
to relative-path hashing, or KAN-94 introduces a composite id, only
`schema.document_id_prefix` changes, and
`test_document_id_matches_the_indexer_formula` fails loudly in the meantime. It
is a deliberate departure from the handoff's suggestion of a separate
`expected_docs` field: KAN-71 compares one ranked list of ids against one set of
references, and a second field would mean two code paths through the scorer.

**2. `expected` vs `also_relevant`.** `expected` is what a good search *must*
return and is the only input to recall@k. `also_relevant` is acceptable and
counts for MRR only. This is the reference implementation's semantics
(`retrieval_eval/core.py` in phintruong/CSC398, KAN-69/KAN-71), kept unchanged
so that scorer ports across. For `how_did_i_fix` the convention is
`expected = [the success event]` and `also_relevant = the mistake + the steps`,
matching `data/samples/mock_events/answer_key.json`.

**3. Seven kinds.** The six from the handoff plus `runbook`. Group 6's answer
key already has a `generate_runbook` category and its cases are genuinely
multi-id ("these seven events are the procedure"), which is exactly the shape
recall@k is for; folding them into another kind would have hidden them.

| kind | n | what it asks |
|---|---|---|
| `document` | 30 | a question answered by a committed document chunk |
| `find_command` | 23 | "what did I run to …" |
| `explain_error` | 17 | an error, pasted or described |
| `how_did_i_fix` | 16 | "how was this fixed before" — answer is the fix, not the failure |
| `cross_source` | 12 | needs one session event **and** one document chunk |
| `runbook` | 11 | the ordered set of events that make up a procedure |
| `file_history` | 5 | every change to one path |

`file_history` is small on purpose. The corpus contains exactly three
`file_edit` events over two paths; an eighth `file_history` query would be a
seventh way of asking about `/etc/nginx/sites-available/default` and would
inflate the count without adding retrieval difficulty. The test floor for that
kind is 4 and says why in a comment.

**4. `difficulty`, so the headline numbers mean something.** 100 queries that
all paste an error string verbatim would give a keyword index a near-perfect
score and tell us nothing. Each query is labelled by how much wording it shares
with the evidence: `verbatim` (26), `paraphrase` (48), `semantic` (40 — asks for
the same thing in words the corpus mostly does not use). The label is **tested,
not asserted**: `test_difficulty_labels_track_lexical_overlap_on_sessions`
measures content-word overlap between each query and its evidence and requires
`verbatim > paraphrase > semantic` on the means, no `semantic` query above 0.6,
and at least 10 genuinely low-overlap (≤ 0.25) session queries. Four queries were
relabelled during authoring because that test disagreed with the label.

**5. `family`, so paraphrase padding is visible.** 35 events cannot support 70
independent session questions. Queries that retell the same story share a
`family` (`nginx-cert-typo`, `pg-peer-auth`, `node-engine`, …), so KAN-71 can
report per-family and a reader can see how much of a number comes from one
underlying incident. No family may exceed a sixth of the set.

**6. `split`, so nobody tunes on the whole set.** `split` is derived from the id
(every fifth query is `test`) rather than stored independently, so the held-out
slice cannot drift: 92 dev, 22 test. KAN-71 §4.5 asked for this; the rule is
checked by `test_held_out_split_follows_the_id_rule`.

**7. No secret-tagged id, ever.** `evt_pg_03` carries a password, Group 6's
index drops secret-tagged records before storing them, and
`data/samples/docs/secrets-handling.md` states the policy. Expecting such an id
would be both a guaranteed miss and a policy breach, so the validator rejects
it and `test_no_secret_tagged_id_is_ever_referenced` asserts it.

## Acceptance test

```bash
cd evals/retrieval
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest tests -q
```

29 passed, 1 skipped (Python 3.12.13, `pydantic` + `pytest` only). The skip is
`test_document_chunk_indices_exist`, which needs `knowledge/idr/chunk.py` from
KAN-86 (PR #6) and is unavailable on `main`; it passes when that code is
importable. The checks that matter:

- ≥ 100 queries, each with ≥ 1 expected reference, ids unique and contiguous.
- **Every reference resolves**: every `evt_*` exists in the sessions, every
  `doc:` path is in `corpus.json` *and* on disk, every chunk index is smaller
  than the number of chunks the real chunker produces. A set with a dangling id
  is worse than a smaller set, so this is the test the ticket lives or dies on.
- No secret-tagged id anywhere; corpus files unchanged against their hashes;
  every query cites the corpus version.
- Coverage and honesty: per-kind floors, ≥ 30 document and ≥ 10 cross-source
  queries, cross-source queries really expecting both sources, ≥ 30 multi-id
  queries, `verbatim` at most 35% of the set, and the difficulty labels tracking
  measured lexical overlap.
- Every `search_events`, `how_did_i_fix` and `generate_runbook` case in Group
  6's answer key is reachable from this set, so the two cannot drift apart.
- The CLI: `python -m retrieval.schema` prints `ok: 114 queries` and exits 0; a
  tampered id, a secret id or three broken rows each exit 1 and list **every**
  problem, not the first.

## Is the set honest?

A difficulty calibration, run once by KAN-70 and **not** a KAN-71 result: Group
6's `Index` with no embedder (keyword/FTS5 only) over the 34 non-secret mock events plus the
85 document chunks, 119 records, k = 10.

| slice | recall@1 | recall@3 | recall@5 | recall@10 | MRR |
|---|---|---|---|---|---|
| all 114 | 0.29 | 0.55 | 0.69 | 0.82 | 0.63 |
| `verbatim` (26) | 0.54 | 0.81 | 0.81 | 0.92 | 0.91 |
| `paraphrase` (48) | 0.32 | 0.66 | 0.84 | 0.92 | 0.70 |
| `semantic` (40) | 0.08 | 0.24 | 0.45 | 0.64 | 0.37 |
| `how_did_i_fix` (16) | 0.00 | 0.22 | 0.28 | 0.59 | 0.74 |
| `cross_source` (12) | 0.08 | 0.12 | 0.33 | 0.67 | 0.46 |
| `document` (30) | 0.37 | 0.77 | 0.93 | 0.93 | 0.66 |

The point is the spread, not the level: keyword search gets 0.91 MRR on the
verbatim tier and 0.37 on the semantic one, and `recall@1 = 0.00` on
`how_did_i_fix` because the fix rarely shares words with the failure. There is
real headroom for the hybrid index and the integrated endpoint to show up in. No
result file was committed, because this run used neither the integrated search
nor a reviewed scorer; see `evals/results/retrieval/README.md`.

**Reproduced by KAN-71's scorer, cell for cell.** KAN-70's throwaway script built an `Index()`
with no embedder, added `Event.to_record()` for every mock event and one `Record` per document chunk
using the indexer's own id formula. Running `evals/retrieval/score.py`'s `score()` over exactly that —
`knowledge/search` and `knowledge/sessions` as of `12bd282` (KAN-90, the index KAN-70 used: no
record labels, no stopword list), the KAN-86 chunker (`ffedd48:knowledge/idr/chunk.py`, which chunks
this corpus identically to today's) — gives every number in the table above (overall 0.29 / 0.55 /
0.69 / 0.82 / MRR 0.63; `verbatim` MRR 0.91, `semantic` 0.37; `how_did_i_fix` recall@1 0.00). That
check was run once from a `git archive` of those commits and is not committed: it is a property of
old code. It confirms the scorer's semantics (recall over `expected`, MRR over `expected` or
`also_relevant`, file-level references counted once) are the ones the calibration used.

## Results on Group 6's search (KAN-71)

`python -m evals.retrieval.score --searcher unified|keyword` from the repo root. Result files and the
headline tables: [`evals/results/retrieval/`](../evals/results/retrieval/). Run on 2026-11-16 at
`6bc0206`, on main after the session store (#72) and the session reload (#77); an earlier run on this
branch at `b4c388c` gave identical rankings query for query (its files predate MRR@5 and are not kept). All 114 queries, deterministic
(identical rankings on a rerun, on Python 3.11 and 3.12).

By query source, the split the handover asks for (`session` answered by terminal events, `document` by
document chunks, `both` the 12 mixed-source `cross_source` queries that need one of each):

| run | source | recall@1 | recall@3 | recall@5 | recall@10 | MRR | MRR@5 |
|---|---|---|---|---|---|---|---|
| `unified` (KAN-94 endpoint, `HashEmbedder`) | `session` (72) | 0.21 | 0.49 | 0.62 | 0.71 | 0.55 | 0.54 |
| | `document` (30) | 0.43 | 0.73 | 0.80 | 0.93 | 0.67 | 0.65 |
| | `both` (12) | 0.17 | 0.25 | 0.50 | 0.54 | 0.60 | 0.60 |
| `keyword` | `session` (72) | 0.30 | 0.66 | 0.76 | 0.87 | 0.67 | 0.67 |
| | `document` (30) | 0.53 | 0.80 | 0.93 | 0.93 | 0.78 | 0.78 |
| | `both` (12) | 0.08 | 0.25 | 0.54 | 0.71 | 0.62 | 0.61 |
| `unified` (KAN-94 endpoint, `bge-small`, #95) | `session` (72) | 0.34 | 0.64 | 0.76 | 0.89 | 0.73 | 0.72 |
| | `document` (30) | 0.43 | 0.73 | 0.83 | 0.93 | 0.70 | 0.69 |
| | `both` (12) | 0.12 | 0.38 | 0.46 | 0.71 | 0.60 | 0.58 |

**KAN-88 (decision D1, 16 Nov).** The document target is KAN-17's `recall@5 >= 0.80`, `MRR@5 >= 0.60`
(`knowledge/idr/eval.py`), proposed on 22 Oct, before these results, and adopted for this corpus on
16 Nov ([docs/decisions-2026-11-16.md](decisions-2026-11-16.md)). The `document` queries on the unified
endpoint meet it with both embedders: hash recall@5 0.80 (exactly on the line) and MRR@5 0.65,
bge-small 0.83 and 0.69. KAN-88 is closed. `--targets` prints the check and a test checks it is computed
and reported (not that it is met); it is reported, not gated (the CI floors are the gate).

**KAN-96 (decision D2, 16 Nov).** The mixed-source (`both`) queries have **no numeric target**. No
target was agreed before the results, and inventing one afterwards would not be honest. The pass rule
is: the endpoint's integration checks pass (a test calls the MCP `search` tool through a real client for
all 114 queries, mixed-source included, and requires the same ranking the adapter scores), the mixed
numbers are recorded (hash: recall@5 0.50, MRR 0.60; bge-small: 0.46 / 0.60), and the CI gate holds the
`both` slice to its own floors (#96). Those floors were set after the results and only guard against
regression.

By difficulty:

| run | slice | recall@1 | recall@3 | recall@5 | recall@10 | MRR |
|---|---|---|---|---|---|---|
| `unified` (KAN-94 endpoint, `HashEmbedder`) | all 114 | 0.27 | 0.53 | 0.66 | 0.75 | 0.58 |
| | `verbatim` (26) | 0.44 | 0.67 | 0.85 | 0.88 | 0.78 |
| | `paraphrase` (48) | 0.30 | 0.59 | 0.76 | 0.86 | 0.62 |
| | `semantic` (40) | 0.11 | 0.35 | 0.41 | 0.54 | 0.42 |
| `keyword` (same index, keyword ranking only) | all 114 | 0.34 | 0.65 | 0.78 | 0.87 | 0.70 |
| | `verbatim` (26) | 0.56 | 0.77 | 0.81 | 0.88 | 0.89 |
| | `paraphrase` (48) | 0.43 | 0.72 | 0.87 | 0.95 | 0.74 |
| | `semantic` (40) | 0.08 | 0.50 | 0.65 | 0.76 | 0.52 |

How the adapters meet the endpoint:

- **`unified` calls `agent.knowledge.Knowledge.search`**, the function the MCP `search` tool wraps,
  on a `Knowledge` built in memory from `sessions.mock.load_sessions()` and every document in
  `corpus.json` (each must come back `indexed`). Not the MCP transport: the tool only caps `k` at 50,
  refreshes live sessions (#77; nothing to refresh here) and relabels hits, none of which changes the
  ranking, and `test_the_adapter_ranks_what_the_mcp_search_tool_returns` proves it on every query. It
  never reads the session store (#72), so `AUTODOCS_SESSIONS` and `~/.autodocs` do not affect it.
- **Record ids map one to one; KAN-94 introduced no composite id.** Events keep their `evt_*` id and
  document chunks keep `doc_<sha1(absolute path)[:12]>_<chunk>`. The adapter does not trust that: it
  reads each document record's `path` and `chunk` from the index and requires
  `schema.resolve_reference("doc:<path>#<chunk>")` to equal the record id, raising `IdSchemeMismatch`
  otherwise (tested by faking a changed scheme). The risk listed under "Open risks" is therefore a
  loud failure now, not a silent zero. Reports store references, not `doc_…` ids.
- **The embedder is the honest boundary.** The endpoint's production embedder is `bge-small-en-v1.5`,
  a ~130 MB download; the tests and CI never download a model, so the committed `unified` number uses
  `HashEmbedder`, a hashed bag of words with no semantics. Fusing it into the ranking costs 0.12 MRR
  against keyword alone, most of it on `semantic` queries — evidence that a lexical "vector" half only
  adds noise, and **not** a measurement of the hybrid search users get. The `bge-small` number answers
  "is hybrid better than keyword". It was run once on a machine with the model cached
  (`python -m evals.retrieval.score --searcher unified --embedder bge-small -o …`) and committed in #95
  as `evals/results/retrieval/2026-11-16-unified-bge-small.json`: overall MRR 0.71 against keyword's
  0.70.
- Today's `keyword` (0.70) is above the KAN-70 calibration (0.63) because the index changed in
  between: every record now carries a label (a file's name, an event's command and goal) weighted 4x
  in BM25, and stopwords are dropped from keyword queries.

Nothing was tuned: no code, label or parameter was changed in response to these numbers, on either
split. The `test` split (22 queries) scores within 0.03 MRR of `dev` on both runs.

## The CI gate (KAN-72)

The `retrieval eval gate` job in `.github/workflows/ci.yml` runs on every CI run:

```bash
python -m evals.retrieval.score --searcher unified --embedder hash --floor   # KAN-94 endpoint
python -m evals.retrieval.score --searcher keyword --floor                   # its keyword ranking
python -m evals.retrieval.score --searcher empty --floor --floor-of keyword  # must fail, or the job fails
```

Each run exits 1 if its overall `mrr`, `recall@5` or `recall@10` is below
`evals/retrieval/floors.json`, or if the `source=both` (mixed) slice's own `mrr`, `recall@5` or
`recall@10` is below its floor there (#96). Both sets of floors are written by `--write-floors`. Both
reports go to the job summary and a 30-day artifact.

**The floors are derived, not chosen.** Each is the newest committed KAN-71 result's overall number
(2026-11-16) minus **0.03**, rounded down to two decimals, written by
`python -m evals.retrieval.score --write-floors <result files>`; a test fails if the file and the rule
disagree, and another if floors.json does not cite the newest result file.

| searcher | metric | committed | floor |
|---|---|---|---|
| `unified-hash-64` | MRR | 0.585 | 0.55 |
| | recall@5 | 0.656 | 0.62 |
| | recall@10 | 0.753 | 0.72 |
| `keyword` | MRR | 0.696 | 0.66 |
| | recall@5 | 0.779 | 0.74 |
| | recall@10 | 0.868 | 0.83 |

The `source=both` slice (12 queries) has its own floors under `by.source.both`, by the same rule:

| searcher | metric | committed | floor |
|---|---|---|---|
| `unified-hash-64` | MRR | 0.603 | 0.57 |
| | recall@5 | 0.500 | 0.47 |
| | recall@10 | 0.542 | 0.51 |
| `keyword` | MRR | 0.622 | 0.59 |
| | recall@5 | 0.542 | 0.51 |
| | recall@10 | 0.708 | 0.67 |

Why 0.03. The run is deterministic (identical rankings on reruns and on Python 3.11 and 3.12), so
the margin is not there to absorb noise; a margin of zero would pass today. It is a tolerance for
deliberate trade-offs: one query whose first relevant hit falls out of the top 10 costs 1/114 ≈ 0.009
MRR, so 0.03 lets Group 6 land a ranking change that loses about three queries' worth somewhere and
gains elsewhere, without a floor edit. Anything larger, or a broken index (an empty searcher scores 0
and fails all three, as the job's third step proves), fails. The other slices are not gated, and even the
`both` slice is small (12 queries, so one query moves it by 0.08); its floors are there because it has
no target (D2), so the floor is the only thing stopping it from getting worse. They were set after the
results and are not a target.

Gated metrics are `mrr`, `recall@5` and `recall@10`. `recall@1` and `recall@3` are the most sensitive
to small reorderings near the top, and a regression big enough to matter also shows in MRR.

**Moving a floor** is a reviewed change, never an edit to `floors.json`: a pull request that changes
Group 6's search on purpose commits a new result file
(`python -m evals.retrieval.score ... -o evals/results/retrieval/<date>-<label>.json`), regenerates the
floors from it, and says in its description why the number moved. The `bge-small` result (#95) has no
floor: CI cannot run it.

## Labelling protocol, and what is missing

Each query's `expected` set was derived from the corpus itself: the answer key
for the 18 seeded cases, and for the rest by reading the events or the document
section and asking "which record is the answer, and which are merely nearby".
`labelers` records who did it.

38 queries (every third id) carry `["jack", "jack-pass2"]`: a second review pass
in which each of those queries was re-read against the printed evidence — the
event's tags, exit code, goal path, command and output, or the document chunk's
heading and text — and its `expected` and `also_relevant` sets re-judged. It
changed one set: `q060` ("which file did I touch to change how local connections
authenticate?") had `evt_pg_09` in `also_relevant`, which is a service reload,
not a file edit, and has no business in a `file_history` answer. 1 change in 38
is a 97% agreement rate between the two passes.

Separately, the difficulty labels were checked against measured content-word
overlap across all 114 queries and **nine** were relabelled where the label and
the measurement disagreed (five on the session side, four on the document side).
That check is now the committed test
`test_difficulty_labels_track_lexical_overlap_on_sessions`.

**Neither of these is the two-labeler check the handoff asks for.** One person
cannot be two independent labelers, and reporting 97% as an inter-annotator
agreement would be a fabricated number in a document other tickets will cite. A
real second labeler — Nathan for the session half, since Group 6 owns the answer
key, or whoever runs the KAN-105 pilot labelling — is still needed, and is filed
as a blocker. The mechanism is in place: add the handle to `labelers`, resolve
each disagreement, and record the real agreement rate here.

## Still to agree (KAN-69, with Group 6)

Proposed above, not yet confirmed by Nathan. None of it blocks KAN-71's interim
run, and all of it is cheap to change because the queries store paths and event
ids rather than index ids.

1. `expected` / `also_relevant` semantics: recall counts `expected` only, MRR
   counts the first `expected` **or** `also_relevant` hit.
2. Document expectations as `doc:<repo-relative path>#<chunk>` resolved at run
   time, rather than stored `doc_…` ids.
3. The seven kinds, including `runbook`, and the per-kind floors.
4. Whether `k ∈ {1, 3, 5, 10}` (the reference's choice) is the reporting set.
5. A pass threshold for CI. **Deliberately unset.** `knowledge/idr/eval.py`
   carries `recall@5 = 0.80`, `MRR@5 = 0.60` marked "TBD with Jack", and the
   reference gates at MRR ≥ 0.8 on a different corpus; neither is a number for
   this set. KAN-72's floor should be taken from the first committed KAN-71
   result, not from an aspiration. *Done that way by KAN-72; see "The CI gate".*
   *16 Nov: the document target (0.80 / 0.60) is agreed for this set (D1, met);
   the mixed-source queries have no target (D2). See
   [decisions-2026-11-16.md](decisions-2026-11-16.md).*

## Plan by sprint

| Sprint | Ticket | State |
|---|---|---|
| 2 | KAN-69 format + first 20 queries | format proposed here; the 20 queries are subsumed by the 114 |
| 2 | **KAN-70** 100+ queries with expected ids | **done**: 114 queries, corpus manifest, validator, tests |
| 3 | **KAN-71** recall@k and MRR on the integrated search | **done** for the deterministic configurations: scorer + adapters in `evals/retrieval/score.py`, results for `unified` (KAN-94, `HashEmbedder`) and `keyword` committed, and the `bge-small` run (#95) |
| 3 | **KAN-72** the eval runs in CI | **done**: `retrieval eval gate` job, floors from the committed KAN-71 results, proven to fail an empty searcher; reports in the job summary and a 30-day artifact |
| 3 | KAN-71 re-run on main (16 Nov) | **done**: unchanged after #72-#83; `by.source` and MRR@5 reported, KAN-88 document target met and agreed (D1), MCP `search` equivalence tested (KAN-96) |

## Open risks

- **35 events is thin.** The session half leans on paraphrase families. When
  real scrubbed sessions arrive (KAN-101), add a second query file under
  `data/private/` with the same schema and a new corpus version, and report the
  two separately rather than merging them.
- **KAN-94 may introduce a new composite record id.** Path-and-chunk references
  and event ids survive that; a stored `doc_…` id would not. That is the main
  reason for decision 1. *KAN-71:* KAN-94 kept the ids unchanged, and the scorer's
  adapter now fails with `IdSchemeMismatch` if they ever stop matching
  `schema.resolve_reference`.
- **Document ids depend on the absolute checkout path** until Nathan changes the
  scheme. Nothing in this set depends on it, but anything that caches resolved
  ids between machines would be wrong.
- The fake documents must stay free of secret-shaped strings or Gitleaks
  (KAN-107) will flag them. `secrets-handling.md` describes redaction without
  containing an example value, on purpose.
