# evals/results/retrieval/

Committed retrieval-eval reports. **Empty on purpose.**

Producing recall@k and MRR is
[KAN-71](https://alexsworkspace-43428909.atlassian.net/browse/KAN-71), not
KAN-70. KAN-70 delivered the query set and the corpus manifest in
[`../../retrieval/`](../../retrieval/); no score belongs here until KAN-71 runs
a named searcher and can say which one it was.

When KAN-71 lands, one file per run:

```
<date>-<searcher>[-<embedder>].json
```

each holding the full `score()` output plus the corpus version, the git sha, the
searcher name and the embedder name, with a table of headline numbers added to
this README. KAN-72 then runs the keyword searcher in CI against a floor taken
from the first committed result.

## Not a result: the difficulty calibration from KAN-70

KAN-70 ran a keyword-only index (Group 6's `Index` with no embedder, over the
mock events and `data/samples/docs/`) once, to check that the query set is not
solvable by string matching — a set that a keyword index aces would make
KAN-71's numbers meaningless. It separates cleanly by difficulty tier
(`verbatim` MRR 0.91, `semantic` MRR 0.37). The numbers and the reproduction
command are in
[`docs/KAN-13-retrieval-eval.md`](../../../docs/KAN-13-retrieval-eval.md)
("Is the set honest?"), deliberately not in a result file: that run used neither
the integrated search (KAN-94) nor a committed scorer, so it is a property of
the query set, not a score for Group 6's search.
