"""Rebuild or check corpus.json, the frozen file list the queries are labelled against.

    python -m retrieval.build_corpus --check     # from evals/: exit 1 if the manifest is stale
    python -m retrieval.build_corpus --write     # regenerate it (then re-check every label)

The manifest exists so labels cannot rot in silence. `expected` ids are only
correct for a particular corpus: if a mock session gains an event or a fake
document is reworded, the "best answer" may change. Hashing the files makes that
edit a test failure instead of a quiet loss of eval validity.

Only the two folders below are ever listed. Anything else — a downloaded corpus,
real recordings — belongs to a different corpus version and a different query
file (see docs/KAN-13-retrieval-eval.md).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .schema import CORPUS, REPO_ROOT, corpus_entries, load_corpus, sha256_of

VERSION = "autodocs-local@v1"
SESSION_DIR = "data/samples/mock_events/sessions"
DOCUMENT_DIR = "data/samples/docs"
ANSWER_KEY = "data/samples/mock_events/answer_key.json"


def _entry(rel_path: str, repo_root: Path) -> dict:
    path = repo_root / rel_path
    return {"path": rel_path, "bytes": path.stat().st_size, "sha256": sha256_of(path)}


def build(repo_root: Path = REPO_ROOT, version: str = VERSION) -> dict:
    sessions, documents = [], []
    for path in sorted((repo_root / SESSION_DIR).glob("*.json")):
        entry = _entry(f"{SESSION_DIR}/{path.name}", repo_root)
        entry["events"] = len(json.loads(path.read_text(encoding="utf-8"))["events"])
        sessions.append(entry)
    for path in sorted((repo_root / DOCUMENT_DIR).iterdir()):
        if path.is_file() and not path.name.startswith("."):
            documents.append(_entry(f"{DOCUMENT_DIR}/{path.name}", repo_root))
    return {
        "version": version,
        "description": "The four Group 6 mock terminal sessions (KAN-89) plus the invented "
                       "document corpus in data/samples/docs/ (KAN-70). Offline and reproducible; "
                       "no download, no model, no real data.",
        "sessions": sessions,
        "documents": documents,
        "other": [_entry(ANSWER_KEY, repo_root)],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m retrieval.build_corpus", description=__doc__.split("\n")[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", action="store_true", help="overwrite corpus.json")
    group.add_argument("--check", action="store_true", help="compare the files on disk with corpus.json")
    parser.add_argument("--version", default=None, help="corpus version to write (default: keep the current one)")
    args = parser.parse_args(argv)

    current = load_corpus() if CORPUS.is_file() else {}
    fresh = build(version=args.version or current.get("version", VERSION))
    if args.write:
        CORPUS.write_text(json.dumps(fresh, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {CORPUS.name}: {len(fresh['sessions'])} sessions, {len(fresh['documents'])} documents")
        return 0

    on_disk = {e["path"]: e for e in corpus_entries(fresh)}
    listed = {e["path"]: e for e in corpus_entries(current)}
    problems = [f"not in the manifest: {p}" for p in sorted(set(on_disk) - set(listed))]
    problems += [f"missing from disk: {p}" for p in sorted(set(listed) - set(on_disk))]
    problems += [f"changed: {p}" for p in sorted(set(listed) & set(on_disk))
                 if listed[p]["sha256"] != on_disk[p]["sha256"]]
    if problems:
        print("\n".join(problems), file=sys.stderr)
        print(f"corpus.json is stale; bump the version and re-check every label that cites a changed file",
              file=sys.stderr)
        return 1
    print(f"ok: {CORPUS.name} matches {len(on_disk)} files ({current.get('version')})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
