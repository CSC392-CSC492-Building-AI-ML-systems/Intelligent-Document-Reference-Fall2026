"""Score a searcher on the retrieval eval set: recall@k and MRR (KAN-71; CI gate KAN-72; epic KAN-13).

    python -m evals.retrieval.score --searcher unified                  # from the repo root
    python -m evals.retrieval.score --searcher keyword --split dev -o runs/retrieval-keyword.json
    python -m evals.retrieval.score --searcher unified --floor evals/retrieval/floors.json   # the KAN-72 gate

Searchers (all built over the frozen corpus in corpus.json, in memory, nothing downloaded):

* ``unified`` -- Group 6's integrated endpoint (KAN-94): ``agent.knowledge.Knowledge.search``, the
  function behind the MCP ``search`` tool, over the mock sessions and the manifest's documents in one
  index. ``--embedder hash`` (default) runs the full hybrid path -- keyword, vectors and label vote fused
  with RRF -- with the deterministic ``HashEmbedder``; ``--embedder none`` turns the vector half off.
  The production embedders (``bge-small``, ``granite-small``) are accepted but download a model on first
  use, so tests and CI never pass them.
* ``keyword`` -- the same records, searched with Group 6's plain ``search.index.Index`` keyword ranking
  (FTS5/BM25 and nothing else). This is the KAN-70 calibration ("Is the set honest?").
* ``empty`` -- returns nothing. It exists to prove the gate fails a broken searcher.

``expected`` counts for recall@k; ``expected`` or ``also_relevant`` counts for MRR (README, "Query
format"). Document hits are compared through ``schema.resolve_expected`` and ``schema.matches``, and the
adapter checks that every document id the endpoint returns is the id ``schema`` derives from its path
and chunk, so a changed id scheme fails loudly instead of scoring zero. ``--floor`` exits 1 when an
overall metric, or a metric of a gated slice (``GATED_SLICES``: the mixed-source ``both`` queries), is below
its floor (KAN-72); floors.json is derived from the committed result files by :func:`floors_from_result`.
"""
from __future__ import annotations

import argparse
import json
import math
import platform
import subprocess
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Callable, Iterable, Optional, Protocol, Sequence

from . import schema

KS = (1, 3, 5, 10)
DEPTH = max(KS)  # MRR is MRR@10: a relevant record below rank 10 scores 0
SLICES = ("difficulty", "kind", "source", "split", "family")
SEARCHERS = ("unified", "keyword", "empty")
EMBEDDERS = ("hash", "none", "bge-small", "granite-small")
GATED = ("mrr", "recall@5", "recall@10")
# Slices the gate also holds to their own floors (same metrics, same margin): the mixed-source queries are
# 12 of 114, so a regression that breaks only them barely moves the overall numbers.
GATED_SLICES = (("source", "both"),)
# KAN-88: what the document queries must reach. The only written numbers are the ones KAN-17 proposed for
# document retrieval (knowledge/idr/eval.py, RECALL_AT_5 and MRR_AT_5, "TBD with Jack"); a test keeps the two
# in step. Reported with --targets, never gated: they were proposed for another corpus (README, "KAN-88").
DOCUMENT_TARGETS = {"recall@5": 0.80, "mrr@5": 0.60}
TARGET_SLICE = ("source", "document")
FLOOR_MARGIN = 0.03
FLOORS = schema.HERE / "floors.json"
RESULTS = schema.REPO_ROOT / "evals" / "results" / "retrieval"
REPORT_FORMAT = "autodocs-retrieval-score/v1"


# -- the math ---------------------------------------------------------------------------------------

def _dedupe(ids: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(ids))


def first_rank(reference_or_id: str, ranked: Sequence[str], concrete: bool,
               repo_root: Path = schema.REPO_ROOT) -> Optional[int]:
    """1-based rank of the first returned id that satisfies the reference, or None."""
    for rank, record_id in enumerate(ranked, 1):
        if (record_id == reference_or_id) if concrete else schema.matches(reference_or_id, record_id, repo_root):
            return rank
    return None


def score_query(q: dict, ranked_ids: Sequence[str], ks: Sequence[int] = KS,
                repo_root: Path = schema.REPO_ROOT) -> dict:
    """Recall@k for each k and the reciprocal rank for one query against one ranked list of record ids.

    recall@k = expected references found in the top k / expected references. A file-level reference
    (``doc:<path>``) is found by any chunk of the file and counts once however many chunks are returned.
    The reciprocal rank is 1 / the rank of the first id that satisfies an ``expected`` *or* an
    ``also_relevant`` reference, and 0 if none does within the list.
    """
    ranked = _dedupe(ranked_ids)
    concrete, file_level = schema.resolve_expected(q, repo_root)
    expected_ranks = {ref: first_rank(cid, ranked, True, repo_root)
                      for ref, cid in zip([r for r in q["expected"] if schema.resolve_reference(r, repo_root)], concrete)}
    expected_ranks.update({ref: first_rank(ref, ranked, False, repo_root) for ref in file_level})
    n_expected = len(expected_ranks)
    row = {f"recall@{k}": sum(1 for r in expected_ranks.values() if r is not None and r <= k) / n_expected
           for k in ks}
    relevant = list(q["expected"]) + list(q.get("also_relevant", []))
    ranks = [r for r in (first_rank(ref, ranked, False, repo_root) for ref in relevant) if r is not None]
    first = min(ranks) if ranks else None
    row["rr"] = 1.0 / first if first else 0.0
    row["rr@5"] = row["rr"] if first and first <= 5 else 0.0
    row["first_relevant_rank"] = first
    row["expected_ranks"] = expected_ranks
    return row


def aggregate(rows: Sequence[dict], ks: Sequence[int] = KS) -> dict:
    """Mean of each metric over the queries (macro average): every query weighs the same.

    ``mrr`` is MRR@10; ``mrr@5`` counts only a first relevant hit in the top 5, the cut-off KAN-17's
    document target is stated at (``DOCUMENT_TARGETS``)."""
    n = len(rows)
    if n == 0:
        return {"n": 0, **{f"recall@{k}": 0.0 for k in ks}, "mrr": 0.0, "mrr@5": 0.0}
    out = {"n": n}
    for k in ks:
        out[f"recall@{k}"] = sum(r[f"recall@{k}"] for r in rows) / n
    out["mrr"] = sum(r["rr"] for r in rows) / n
    out["mrr@5"] = sum(r["rr@5"] for r in rows) / n
    return out


def score(queries: Sequence[dict], search: Callable[[str, int], list[str]], ks: Sequence[int] = KS,
          repo_root: Path = schema.REPO_ROOT, to_reference: Callable[[str], str] = lambda i: i) -> dict:
    """Run every query through ``search`` and score it: overall, per slice and per query."""
    depth = max(ks)
    per_query = []
    for q in queries:
        ranked = _dedupe(search(q["query"], depth))[:depth]
        row = score_query(q, ranked, ks, repo_root)
        per_query.append({"id": q["id"], **{f: q[f] for f in SLICES}, "query": q["query"],
                          "returned": [to_reference(i) for i in ranked], **row})
    by = {}
    for field in SLICES:
        groups: dict[str, list[dict]] = defaultdict(list)
        for row in per_query:
            groups[row[field]].append(row)
        by[field] = {name: _rounded(aggregate(rows, ks)) for name, rows in sorted(groups.items())}
    return {"k": list(ks), "depth": depth, "overall": _rounded(aggregate(per_query, ks)), "by": by,
            "queries": [_rounded(row) for row in per_query]}


def _rounded(metrics: dict) -> dict:
    return {key: round(value, 4) if isinstance(value, float) else value for key, value in metrics.items()}


# -- searchers over the frozen corpus ---------------------------------------------------------------

class Searcher(Protocol):
    name: str
    embedder: Optional[str]

    def search(self, query: str, k: int) -> list[str]: ...

    def reference(self, record_id: str) -> str: ...

    def record_counts(self) -> dict: ...


class IdSchemeMismatch(RuntimeError):
    """The index's document ids are not the ids schema.py derives from path and chunk."""


def _knowledge_on_path() -> None:
    folder = str(schema.REPO_ROOT / "knowledge")
    if folder not in sys.path:
        sys.path.insert(0, folder)


def make_embedder(name: str):
    _knowledge_on_path()
    from search.embed import FastEmbedder, HashEmbedder

    if name == "none":
        return None
    if name == "hash":
        return HashEmbedder()
    return FastEmbedder(name)  # downloads the model on first use; never used by tests or CI


class CorpusSearcher:
    """Group 6's unified index (agent.knowledge.Knowledge) over exactly the manifest's corpus."""

    def __init__(self, name: str, embedder_name: str, corpus: Optional[dict] = None,
                 repo_root: Path = schema.REPO_ROOT):
        _knowledge_on_path()
        from agent.knowledge import Knowledge
        from sessions.mock import load_sessions

        corpus = corpus or schema.load_corpus()
        embedder = make_embedder(embedder_name)
        self.name = name
        self.embedder = None if embedder is None else embedder.name
        self.repo_root = repo_root
        self.knowledge = Knowledge(":memory:", embedder, load_sessions())
        for document in corpus["documents"]:
            outcome = self.knowledge.documents.index_file(repo_root / document["path"])
            if outcome != "indexed":
                raise RuntimeError(f"{document['path']}: the indexer said {outcome!r}, not 'indexed'")
        self._references = self._map_ids()

    def _map_ids(self) -> dict[str, str]:
        """record id -> reference (evt_* or doc:<repo path>#<chunk>), checking the id scheme on the way."""
        references = {}
        rows = self.knowledge.documents.index.db.execute("SELECT id, source, metadata FROM records")
        for record_id, source, metadata in rows:
            if source != "document":
                if not schema.is_event_ref(record_id):
                    raise IdSchemeMismatch(f"event id {record_id!r} is not an evt_* reference")
                references[record_id] = record_id
                continue
            meta = json.loads(metadata)
            rel = Path(meta["path"]).relative_to(self.repo_root.resolve()).as_posix()
            reference = f"doc:{rel}#{meta['chunk']}"
            if schema.resolve_reference(reference, self.repo_root) != record_id:
                raise IdSchemeMismatch(
                    f"{record_id!r} is {reference} but schema.py derives "
                    f"{schema.resolve_reference(reference, self.repo_root)!r}: update schema.document_id_prefix")
            references[record_id] = reference
        return references

    def record_counts(self) -> dict:
        counts: dict[str, int] = defaultdict(int)
        for (source,) in self.knowledge.documents.index.db.execute("SELECT source FROM records"):
            counts[source] += 1
        return dict(sorted(counts.items()))

    def reference(self, record_id: str) -> str:
        try:
            return self._references[record_id]
        except KeyError:
            raise IdSchemeMismatch(f"search returned {record_id!r}, which is not a record in the index") from None

    def search(self, query: str, k: int) -> list[str]:
        if self.name == "keyword":
            hits = self.knowledge.documents.index.search(query, k=k)
        else:
            hits = self.knowledge.search(query, k=k)
        return [h.record_id for h in hits]


class EmptySearcher:
    name, embedder = "empty", None

    def search(self, query: str, k: int) -> list[str]:
        return []

    def reference(self, record_id: str) -> str:
        return record_id

    def record_counts(self) -> dict:
        return {}


def make_searcher(name: str, embedder: str = "hash") -> Searcher:
    if name == "empty":
        return EmptySearcher()
    if name == "keyword":
        return CorpusSearcher("keyword", "none")
    if name == "unified":
        return CorpusSearcher("unified", embedder)
    raise ValueError(f"unknown searcher {name!r}; choose from {list(SEARCHERS)}")


def label(searcher: Searcher) -> str:
    """The name a result is filed and floored under: ``keyword``, ``unified-hash-64``, ``unified``."""
    return f"{searcher.name}-{searcher.embedder}" if searcher.embedder else searcher.name


# -- one run ----------------------------------------------------------------------------------------

GIT_TIMEOUT = 10  # seconds; a hung git (lock, network filesystem) must not hang the scorer or CI


def git_sha(repo_root: Path = schema.REPO_ROOT) -> tuple[Optional[str], Optional[bool]]:
    """(HEAD's sha, whether tracked files differ), or (None, None) -- unknown -- if git fails or hangs."""
    try:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo_root, capture_output=True, text=True,
                             check=True, timeout=GIT_TIMEOUT).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=repo_root,
                               capture_output=True, text=True, check=True, timeout=GIT_TIMEOUT).stdout.strip() != ""
        return sha, dirty
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return None, None


def run(searcher: Searcher, split: str = "all", queries: Optional[Sequence[dict]] = None,
        corpus: Optional[dict] = None) -> dict:
    corpus = corpus or schema.load_corpus()
    problems = schema.verify_corpus(corpus)
    if problems:
        raise RuntimeError("the corpus differs from corpus.json, so the labels may not hold:\n" + "\n".join(problems))
    queries = list(queries if queries is not None else schema.load_queries())
    if split != "all":
        queries = [q for q in queries if q["split"] == split]
    result = score(queries, searcher.search, to_reference=searcher.reference)
    sha, dirty = git_sha()
    header = {"format": REPORT_FORMAT, "ticket": "KAN-71", "date": date.today().isoformat(),
              "searcher": searcher.name, "embedder": searcher.embedder, "label": label(searcher),
              "corpus": corpus["version"], "split": split, "git_sha": sha, "git_dirty": dirty,
              "python": platform.python_version(), "records": searcher.record_counts()}
    return {**header, **result}


# -- the gate (KAN-72) ------------------------------------------------------------------------------

def floor_of(value: float, margin: float = FLOOR_MARGIN) -> float:
    """``value - margin``, rounded *down* to two decimals so the floor never exceeds the margin rule."""
    return max(0.0, math.floor(round((value - margin) * 100, 6)) / 100)


def floors_from_result(result: dict, margin: float = FLOOR_MARGIN) -> dict:
    """The overall floors at the top level (the format readers have always used), the gated slices' floors
    under ``by``, shaped like a result's ``by``: ``{"source": {"both": {metric: floor}}}``."""
    entry = {"from": None, "margin": margin, **{m: floor_of(result["overall"][m], margin) for m in GATED}}
    by: dict = {}
    for field, name in GATED_SLICES:
        m = result["by"][field].get(name)
        if m is None or m["n"] == 0:
            raise ValueError(f"the result has no `{field}={name}` queries to floor")
        by.setdefault(field, {})[name] = {metric: floor_of(m[metric], margin) for metric in GATED}
    entry["by"] = by
    return entry


def write_floors(result_paths: Sequence[Path], path: Optional[Path] = None, margin: float = FLOOR_MARGIN) -> dict:
    """floors.json (default ``FLOORS``) from committed result files: each gated metric minus the margin,
    rounded down."""
    path = FLOORS if path is None else path
    slices = " and ".join(f"`{field}={name}`" for field, name in GATED_SLICES)
    floors: dict = {"_about": f"KAN-72 gate floors: each committed result's {', '.join(GATED)} minus {margin}, "
                              "rounded down to two decimals: overall at the top of each entry, and for the "
                              f"{slices} queries (sessions and documents together) under `by`. The gate fails "
                              "if any of them drops below its floor. Regenerate with "
                              "`python -m evals.retrieval.score --write-floors RESULT.json ...`; never edit by hand."}
    for result_path in result_paths:
        result = json.loads(Path(result_path).read_text(encoding="utf-8"))
        if result["split"] != "all":
            raise ValueError(f"{result_path}: floors come from a full-set run, not split {result['split']!r}")
        entry = floors_from_result(result, margin)
        entry["from"] = Path(result_path).resolve().relative_to(schema.REPO_ROOT).as_posix()
        floors[result["label"]] = entry
    path.write_text(json.dumps(floors, indent=2) + "\n", encoding="utf-8")
    return floors


def check_floors(result: dict, floors: dict, as_label: Optional[str] = None) -> list[str]:
    """Every gated overall metric, and every gated slice metric floored under the entry's ``by``, below its
    floor, as a line; empty means the gate passes. An entry without ``by`` (the format before slice floors)
    holds the overall numbers only.

    ``as_label`` holds the run to another searcher's floors (CI checks ``empty`` against ``keyword``'s).
    """
    name = as_label or result["label"]
    entry = floors.get(name)
    if entry is None:
        have = sorted(k for k in floors if not k.startswith("_"))
        return [f"no floor for {name!r} in floors.json (have: {have})"]
    if result["split"] != "all":
        return [f"floors apply to the full set; this run is split {result['split']!r}"]
    failures = [f"{m} = {result['overall'][m]:.4f} is below the floor {entry[m]:.2f} (from {entry['from']})"
                for m in GATED if result["overall"][m] < entry[m]]
    for field, names in entry.get("by", {}).items():
        for name, slice_floors in names.items():
            m = result["by"].get(field, {}).get(name)
            if m is None or m["n"] == 0:
                failures.append(f"`{field}={name}` has a floor but no queries in this run")
                continue
            failures += [f"`{field}={name}` {metric} = {m[metric]:.4f} is below the floor {floor:.2f} "
                         f"(from {entry['from']})" for metric, floor in slice_floors.items() if m[metric] < floor]
    return failures


def check_targets(result: dict, targets: Optional[dict] = None, where: tuple = TARGET_SLICE) -> tuple[bool, str]:
    """KAN-88: does the document slice reach KAN-17's targets? (met, one line saying so). Not a gate."""
    targets = DOCUMENT_TARGETS if targets is None else targets
    field, name = where
    m = result["by"][field].get(name)
    if m is None or m["n"] == 0:
        return False, f"KAN-88 targets: no `{name}` queries in this run (split {result['split']!r})"
    parts = [f"{metric} {m[metric]:.2f} {'>=' if m[metric] >= t else '<'} {t:.2f}" for metric, t in targets.items()]
    met = all(m[metric] >= t for metric, t in targets.items())
    return met, (f"KAN-88 targets on the {m['n']} `{name}` queries: " + ", ".join(parts)
                 + (": met" if met else ": NOT met"))


# -- output -----------------------------------------------------------------------------------------

def table(result: dict, fields: Sequence[str] = ("difficulty",)) -> str:
    """A Markdown table of the headline numbers: overall, then each value of the given slices."""
    head = "| slice | n | " + " | ".join(f"recall@{k}" for k in result["k"]) + " | MRR |"
    lines = [head, "|---" * (3 + len(result["k"])) + "|"]

    def line(name: str, m: dict) -> str:
        return f"| {name} | {m['n']} | " + " | ".join(f"{m[f'recall@{k}']:.2f}" for k in result["k"]) + f" | {m['mrr']:.2f} |"

    lines.append(line(f"all ({result['split']})", result["overall"]))
    for field in fields:
        for name, m in result["by"][field].items():
            lines.append(line(f"`{name}`", m))
    return "\n".join(lines)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.retrieval.score", description=__doc__.split("\n")[0])
    parser.add_argument("--searcher", choices=SEARCHERS, default="unified")
    parser.add_argument("--embedder", choices=EMBEDDERS, default="hash",
                        help="for --searcher unified (default hash: deterministic, no download)")
    parser.add_argument("--split", choices=("all", "dev", "test"), default="all")
    parser.add_argument("-o", "--output", type=Path, help="write the full report here (JSON)")
    parser.add_argument("--floor", type=Path, nargs="?", const=FLOORS,
                        help=f"exit 1 if an overall or gated-slice metric is below its floor (default file {FLOORS.name})")
    parser.add_argument("--floor-of", metavar="LABEL",
                        help="with --floor: use this searcher's floors instead of the run's own (e.g. keyword)")
    parser.add_argument("--targets", action="store_true",
                        help="also print whether the document queries reach KAN-17's targets (KAN-88; never gates)")
    parser.add_argument("--by", default="difficulty", help="comma-separated slices for the printed table")
    parser.add_argument("--write-floors", type=Path, nargs="+", metavar="RESULT",
                        help=f"regenerate {FLOORS.name} from these committed result files, then exit")
    args = parser.parse_args(argv)
    if args.write_floors:
        floors = write_floors(args.write_floors)
        print(f"wrote {FLOORS.name}: " + ", ".join(k for k in floors if not k.startswith("_")))
        return 0

    searcher = make_searcher(args.searcher, args.embedder)
    result = run(searcher, args.split)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(f"{result['label']} on {result['corpus']} ({result['overall']['n']} queries, split {args.split})")
    print(table(result, [f for f in args.by.split(",") if f]))
    if args.targets:
        print(check_targets(result)[1])
    if args.floor:
        failures = check_floors(result, json.loads(args.floor.read_text(encoding="utf-8")), args.floor_of)
        if failures:
            print("\n".join(["FAIL: retrieval eval gate", *failures]), file=sys.stderr)
            return 1
        print(f"ok: {result['label']} is at or above every {args.floor_of or result['label']} floor in {args.floor.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
