"""Retrieval check for IDR (docs/KAN-17-idr.md, acceptance test 1).

    python -m idr.eval                         # from knowledge/; downloads the corpus once (23 MB)
    python -m idr.eval --model granite-small   # same queries, IBM Granite embeddings; see the warning below
    python -m idr.eval --fresh                 # rebuild the index from scratch; OCR output stays cached

Indexes the previous IDR team's test corpus (MIT, pinned commit) with the real
pipeline, runs their 27 file-retrieval queries (benchmark_queries.json), and
reports recall@5 and MRR@5 at the file level: a query counts as found when
one of its top 5 distinct files is the expected one. Exits 1 below the
proposed thresholds, which are still to be agreed with Group 4 (KAN-69).

A first run takes about 50 minutes with Docling, and a rebuild about 25. Don't run
granite-small on a machine you need: it reached 18 GB of memory after 179 of about
9,700 chunks on a 16 GB laptop, and that run was stopped.
"""
import argparse
import io
import json
import logging
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

from search.embed import MODELS, FastEmbedder

from .extract import ExtractCache, docling_available
from .indexer import DocumentIndex

QUERIES = Path(__file__).with_name("benchmark_queries.json")
CACHE = Path.home() / ".cache" / "autodocs"
RECALL_AT_5, MRR_AT_5 = 0.80, 0.60  # proposed in docs/KAN-17-idr.md, agreed 16 Nov (docs/decisions-2026-11-16.md)


def fetch_corpus(repo: str, commit: str) -> Path:
    """The repo's datasets/ folder at the pinned commit, downloaded once into the cache."""
    root = CACHE / f"idr-winter2026-{commit[:12]}"
    if (root / "datasets").is_dir():
        return root
    url = repo.replace("https://github.com/", "https://codeload.github.com/") + f"/tar.gz/{commit}"
    print(f"downloading {url}", file=sys.stderr)
    data = urllib.request.urlopen(url, timeout=120).read()
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        top = tar.getmembers()[0].name.split("/")[0]
        members = []
        for m in tar.getmembers():
            if m.name.startswith(f"{top}/datasets/") and (m.isfile() or m.isdir()):
                m.name = m.name[len(top) + 1:]
                members.append(m)
        root.mkdir(parents=True, exist_ok=True)
        tar.extractall(root, members=members, filter="data")
    return root


def top_files(doc_index: DocumentIndex, query: str, corpus: Path, n: int = 5) -> list[str]:
    """The first n distinct files in the results, as paths relative to the corpus root."""
    prefix = corpus.resolve().as_posix() + "/"
    files: list[str] = []
    for hit in doc_index.search_documents(query, k=50):
        rel = hit.metadata["path"].removeprefix(prefix)
        if rel not in files:
            files.append(rel)
        if len(files) == n:
            break
    return files


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m idr.eval", description=__doc__.split("\n")[0])
    parser.add_argument("--fresh", action="store_true", help="delete the cached index first")
    parser.add_argument("--model", choices=list(MODELS), default="bge-small", help="embedding model to test")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    sys.stdout.reconfigure(errors="replace")

    spec = json.loads(QUERIES.read_text(encoding="utf-8"))
    corpus = fetch_corpus(spec["repo"], spec["commit"])
    db = corpus / f"idr-eval-{args.model}.db"  # one index per model: vectors from different models don't mix
    if args.fresh and db.exists():
        db.unlink()
    if not docling_available():
        print("note: Docling is not installed, so PDFs and images are skipped (pip install -r requirements-docling.txt)")

    # Kept apart from the index, so --fresh rebuilds it without running OCR on everything again.
    cache = ExtractCache(str(corpus / "docling-cache.sqlite"))
    doc_index = DocumentIndex(str(db), FastEmbedder(args.model), extract_cache=cache)
    print(f"model: {doc_index.index.embedder.name}")
    started = time.monotonic()
    outcomes = doc_index.scan(corpus / "datasets")
    print(f"indexed {doc_index.stats()} in {time.monotonic() - started:.0f}s: {dict(outcomes)}\n")

    found, reciprocal = 0, 0.0
    for q in spec["queries"]:
        files = top_files(doc_index, q["query"], corpus)
        rank = files.index(q["expected_file"]) + 1 if q["expected_file"] in files else 0
        found += bool(rank)
        reciprocal += 1 / rank if rank else 0.0
        mark = f"#{rank}" if rank else "miss"
        print(f"{q['id']:8} {mark:5} {q['query'][:60]:60}  -> {files[0] if files else '-'}")

    n = len(spec["queries"])
    recall, mrr = found / n, reciprocal / n
    ok = recall >= RECALL_AT_5 and mrr >= MRR_AT_5
    print(f"\nrecall@5 = {recall:.2f} (target {RECALL_AT_5})   MRR@5 = {mrr:.2f} (target {MRR_AT_5})   "
          f"{'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
