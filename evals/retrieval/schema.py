"""Query format and validator for the retrieval eval set (KAN-70, epic KAN-13).

    python -m retrieval.schema                      # from evals/: validate queries.jsonl
    python -m retrieval.schema --queries other.jsonl

One JSON object per line in ``queries.jsonl``:

    {"id": "q001", "kind": "explain_error", "source": "session",
     "difficulty": "verbatim", "split": "dev",
     "query": "nginx cannot load certificate",
     "expected": ["evt_nginx_04"], "also_relevant": ["evt_nginx_03"],
     "corpus": "autodocs-local@v1", "family": "nginx-cert-typo",
     "labelers": ["jack", "jack-2nd-pass"], "notes": "answer_key search_events #1"}

``expected`` holds **record references**, not raw index ids, so the file is
machine independent:

* ``evt_pg_08``  — a mock terminal event: this *is* ``Hit.record_id``
  (``sessions.mock.Event.to_record`` sets ``Record.id = Event.id``).
* ``doc:<repo-relative path>#<chunk>`` — one chunk of a committed document.
  ``knowledge/idr/indexer.py`` ids documents as
  ``doc_<sha1(absolute posix path)[:12]>_<chunk>``, which differs per checkout,
  so the reference carries the path and :func:`resolve_reference` derives the
  id for the machine it runs on.
* ``doc:<repo-relative path>`` — the whole file; any chunk of it counts
  (file-level scoring, as in ``knowledge/idr/eval.py``).

``expected`` ids a good search **must** return (recall); ``also_relevant`` ids
are acceptable and count for MRR only. KAN-71 consumes both.

The functions :func:`validate_query`, :func:`load_queries` and
:func:`check_ids_exist` keep the names used by the reference implementation
(``retrieval_eval/core.py`` in phintruong/CSC398) so KAN-71's scorer ports onto
this file unchanged.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Callable, Iterable, NamedTuple, Optional, Sequence

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
QUERIES = HERE / "queries.jsonl"
CORPUS = HERE / "corpus.json"

QUERY_KINDS = ("how_did_i_fix", "explain_error", "find_command", "file_history",
               "runbook", "document", "cross_source")
SOURCES = ("session", "document", "both")
DIFFICULTIES = ("verbatim", "paraphrase", "semantic")
SPLITS = ("dev", "test")

REQUIRED = {"id": str, "kind": str, "source": str, "difficulty": str, "split": str,
            "query": str, "expected": list, "corpus": str, "family": str, "labelers": list}
OPTIONAL = {"also_relevant": list, "notes": str}

QUERY_ID = re.compile(r"^q\d{3}$")
EVENT_ID = re.compile(r"^evt_[a-z0-9_]+$")
DOC_REF = re.compile(r"^doc:(?P<path>[^#\s]+?)(?:#(?P<chunk>\d+))?$")

# Every fifth query is held out, so no one can tune on the whole set (KAN-71 §4.5).
TEST_EVERY = 5


class DocRef(NamedTuple):
    """A document reference: a repo-relative path and a chunk index, or None for the whole file."""
    path: str
    chunk: Optional[int]


def parse_doc_ref(reference: str) -> Optional[DocRef]:
    match = DOC_REF.match(reference)
    if not match:
        return None
    chunk = match.group("chunk")
    return DocRef(match.group("path"), int(chunk) if chunk is not None else None)


def is_event_ref(reference: str) -> bool:
    return bool(EVENT_ID.match(reference))


# -- the query file ---------------------------------------------------------------

def load_queries(path: Path = QUERIES) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def split_for(query_id: str) -> str:
    """dev or test, derived from the id so the held-out slice cannot drift."""
    return "test" if int(query_id[1:]) % TEST_EVERY == 0 else "dev"


def validate_query(q: dict) -> list[str]:
    """Every problem with one query, as human-readable lines. Never raises."""
    errors: list[str] = []
    qid = q.get("id", "?")
    for field, kind in REQUIRED.items():
        if not isinstance(q.get(field), kind):
            errors.append(f"{qid}: {field!r} missing or not {kind.__name__}")
    for field, kind in OPTIONAL.items():
        if field in q and not isinstance(q[field], kind):
            errors.append(f"{qid}: {field!r} is not {kind.__name__}")
    unknown = set(q) - set(REQUIRED) - set(OPTIONAL)
    if unknown:
        errors.append(f"{qid}: unknown field(s) {sorted(unknown)}")
    if errors:
        return errors

    if not QUERY_ID.match(q["id"]):
        errors.append(f"{qid}: id must look like q001")
    if q["kind"] not in QUERY_KINDS:
        errors.append(f"{qid}: kind {q['kind']!r} not in {list(QUERY_KINDS)}")
    if q["source"] not in SOURCES:
        errors.append(f"{qid}: source {q['source']!r} not in {list(SOURCES)}")
    if q["difficulty"] not in DIFFICULTIES:
        errors.append(f"{qid}: difficulty {q['difficulty']!r} not in {list(DIFFICULTIES)}")
    if q["split"] not in SPLITS:
        errors.append(f"{qid}: split {q['split']!r} not in {list(SPLITS)}")
    elif q["split"] != split_for(q["id"]):
        errors.append(f"{qid}: split should be {split_for(q['id'])!r} (every {TEST_EVERY}th query is held out)")
    if not q["query"].strip():
        errors.append(f"{qid}: query is empty")
    if not q["expected"]:
        errors.append(f"{qid}: expected is empty — a query with no answer cannot be scored")
    if not q["labelers"]:
        errors.append(f"{qid}: labelers is empty")

    also = q.get("also_relevant", [])
    overlap = set(q["expected"]) & set(also)
    if overlap:
        errors.append(f"{qid}: {sorted(overlap)} is in both expected and also_relevant")
    for field, references in (("expected", q["expected"]), ("also_relevant", also)):
        if len(set(references)) != len(references):
            errors.append(f"{qid}: {field} repeats a reference")
        for reference in references:
            if not isinstance(reference, str):
                errors.append(f"{qid}: {reference!r} in {field} is not a string")
            elif not (is_event_ref(reference) or parse_doc_ref(reference)):
                errors.append(f"{qid}: {reference!r} is not a record reference "
                              f"(evt_*, doc:<path> or doc:<path>#<chunk>)")

    kinds = _reference_kinds(q)
    if q["source"] == "session" and "document" in kinds:
        errors.append(f"{qid}: source is 'session' but a document reference is expected")
    if q["source"] == "document" and "session" in kinds:
        errors.append(f"{qid}: source is 'document' but a session event is expected")
    if q["source"] == "both" and kinds != {"session", "document"}:
        errors.append(f"{qid}: source is 'both' but the references cover only {sorted(kinds) or ['nothing']}")
    if q["kind"] == "cross_source" and q["source"] != "both":
        errors.append(f"{qid}: kind 'cross_source' requires source 'both'")
    if q["kind"] == "document" and q["source"] != "document":
        errors.append(f"{qid}: kind 'document' requires source 'document'")
    return errors


def _reference_kinds(q: dict) -> set[str]:
    kinds = set()
    for reference in list(q["expected"]) + list(q.get("also_relevant", [])):
        if isinstance(reference, str) and is_event_ref(reference):
            kinds.add("session")
        elif isinstance(reference, str) and parse_doc_ref(reference):
            kinds.add("document")
    return kinds


def check_ids_exist(queries: Sequence[dict], event_ids: Iterable[str], corpus: dict,
                    forbidden_ids: Iterable[str] = ()) -> list[str]:
    """Every reference resolves: the event exists, or the document is in the corpus
    manifest and on disk. A dangling reference makes the whole set worthless, so this
    runs in the tests and in the CLI."""
    known_events = set(event_ids)
    documents = {d["path"] for d in corpus.get("documents", [])}
    forbidden = set(forbidden_ids)
    errors: list[str] = []
    for q in queries:
        for reference in list(q["expected"]) + list(q.get("also_relevant", [])):
            if not isinstance(reference, str):
                continue
            if is_event_ref(reference):
                if reference in forbidden:
                    errors.append(f"{q['id']}: {reference} is a secret-tagged event and may never be expected")
                elif reference not in known_events:
                    errors.append(f"{q['id']}: {reference} is not an event in the corpus")
                continue
            ref = parse_doc_ref(reference)
            if ref is None:
                continue  # validate_query already reported the malformed reference
            if ref.path not in documents:
                errors.append(f"{q['id']}: {ref.path} is not a document in {CORPUS.name}")
            elif not (REPO_ROOT / ref.path).is_file():
                errors.append(f"{q['id']}: {ref.path} is in the manifest but missing on disk")
    return errors


# -- document ids ----------------------------------------------------------------

def _doc_key(absolute_posix: str) -> str:
    """knowledge/idr/indexer.py: doc_key() — Windows paths are matched case-insensitively."""
    import os

    return absolute_posix if os.sep == "/" else absolute_posix.lower()


def document_id_prefix(rel_path: str, repo_root: Path = REPO_ROOT) -> str:
    """``doc_<sha1(absolute posix path)[:12]>_`` — the id prefix every chunk of the file shares.

    Mirrors ``DocumentIndex.index_file`` exactly; change it only when that changes.
    """
    absolute = (repo_root / rel_path).resolve().as_posix()
    return "doc_" + hashlib.sha1(_doc_key(absolute).encode()).hexdigest()[:12] + "_"


def resolve_reference(reference: str, repo_root: Path = REPO_ROOT) -> Optional[str]:
    """The concrete ``Hit.record_id`` this reference names, or None when it names a
    whole file (use :func:`matches` for those)."""
    if is_event_ref(reference):
        return reference
    ref = parse_doc_ref(reference)
    if ref is None or ref.chunk is None:
        return None
    return f"{document_id_prefix(ref.path, repo_root)}{ref.chunk}"


def matches(reference: str, record_id: str, repo_root: Path = REPO_ROOT) -> bool:
    """Does a record id returned by search satisfy this reference?"""
    resolved = resolve_reference(reference, repo_root)
    if resolved is not None:
        return record_id == resolved
    ref = parse_doc_ref(reference)
    return ref is not None and record_id.startswith(document_id_prefix(ref.path, repo_root))


def resolve_expected(q: dict, repo_root: Path = REPO_ROOT) -> tuple[list[str], list[str]]:
    """(concrete record ids, file-level references left for :func:`matches`) for one query.

    KAN-71's scorer calls this before comparing against a ranked list of ids.
    """
    concrete, file_level = [], []
    for reference in q["expected"]:
        resolved = resolve_reference(reference, repo_root)
        (concrete if resolved else file_level).append(resolved or reference)
    return concrete, file_level


# -- the corpus manifest ----------------------------------------------------------

def load_corpus(path: Path = CORPUS) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def corpus_entries(corpus: dict) -> list[dict]:
    return [*corpus.get("sessions", []), *corpus.get("documents", []), *corpus.get("other", [])]


def verify_corpus(corpus: dict, repo_root: Path = REPO_ROOT) -> list[str]:
    """Every listed file is present and unchanged. Labels rot silently otherwise:
    if someone edits a mock session, the expected ids may no longer be the best answers."""
    errors = []
    for entry in corpus_entries(corpus):
        path = repo_root / entry["path"]
        if not path.is_file():
            errors.append(f"{entry['path']}: listed in the manifest but missing")
            continue
        if path.stat().st_size != entry["bytes"]:
            errors.append(f"{entry['path']}: size {path.stat().st_size} != manifest {entry['bytes']}")
        digest = sha256_of(path)
        if digest != entry["sha256"]:
            errors.append(f"{entry['path']}: sha256 changed (bump the corpus version in {CORPUS.name}"
                          f" and re-check the labels that cite it)")
    return errors


# -- session events ---------------------------------------------------------------

def mock_events() -> tuple[set[str], set[str]]:
    """(every mock event id, the secret-tagged ones). Imports Group 6's loader, which is
    the only definition of what the corpus contains; falls back to reading the session
    JSON directly if knowledge/ is not importable (pydantic missing)."""
    try:
        from search.records import SECRET_TAGS
        from sessions.mock import load_sessions

        events = load_sessions()
        return {e.id for e in events}, {e.id for e in events if not SECRET_TAGS.isdisjoint(e.tags)}
    except Exception:  # pragma: no cover - exercised only without knowledge/ on sys.path
        secret_tags = {"password", "passwordPrompt", "passwordAgain", "secret"}
        all_ids, secret_ids = set(), set()
        for path in sorted((REPO_ROOT / "data/samples/mock_events/sessions").glob("*.json")):
            for raw in json.loads(path.read_text(encoding="utf-8"))["events"]:
                all_ids.add(raw["id"])
                if not secret_tags.isdisjoint(raw.get("tags", ())):
                    secret_ids.add(raw["id"])
        return all_ids, secret_ids


# -- CLI --------------------------------------------------------------------------

def validate_all(queries: Sequence[dict], corpus: dict) -> list[str]:
    event_ids, secret_ids = mock_events()
    errors = [e for q in queries for e in validate_query(q)]
    seen: dict[str, str] = {}
    for q in queries:
        qid = q.get("id")
        if qid in seen:
            errors.append(f"{qid}: duplicate query id")
        seen[qid] = q.get("query", "")
    errors += verify_corpus(corpus)
    errors += check_ids_exist(queries, event_ids, corpus, forbidden_ids=secret_ids)
    for q in queries:
        if q.get("corpus") != corpus.get("version"):
            errors.append(f"{q.get('id')}: corpus {q.get('corpus')!r} != manifest version {corpus.get('version')!r}")
    return errors


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m retrieval.schema", description=__doc__.split("\n")[0])
    parser.add_argument("--queries", type=Path, default=QUERIES)
    parser.add_argument("--corpus", type=Path, default=CORPUS)
    parser.add_argument("--counts", action="store_true", help="also print the per-kind breakdown")
    args = parser.parse_args(argv)

    queries = load_queries(args.queries)
    errors = validate_all(queries, load_corpus(args.corpus))
    if errors:
        print("\n".join(errors), file=sys.stderr)
        print(f"{len(errors)} problem(s) in {len(queries)} queries", file=sys.stderr)
        return 1
    print(f"ok: {len(queries)} queries")
    if args.counts:
        for field in ("kind", "source", "difficulty", "split"):
            counts = {}
            for q in queries:
                counts[q[field]] = counts.get(q[field], 0) + 1
            print(f"  {field}: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
