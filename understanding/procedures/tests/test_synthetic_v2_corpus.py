"""The SYNTHETIC_v2 mock corpus (data/samples/SYNTHETIC_v2): deterministic, readable by the real readers,
shaped to exercise same_task_score's known weakness, and free of anything that looks like a secret.

Everything checked here is mock data; nothing in this file is a project result.
"""
from __future__ import annotations

import importlib.util
import json
import re
import sys
from itertools import combinations
from pathlib import Path

from contracts import loads_session
from contracts.events import MISTAKES, validate_session
from tagging.events import load_events

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
CORPUS = ROOT / "data" / "samples" / "SYNTHETIC_v2"


def _generator():
    spec = importlib.util.spec_from_file_location("make_corpus_synthetic_v2", CORPUS / "make_corpus.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # dataclasses look their module up here
    spec.loader.exec_module(mod)
    return mod


GEN = _generator()
MANIFEST = json.loads((CORPUS / "corpus_SYNTHETIC_v2.json").read_text(encoding="utf-8"))
SESSIONS = MANIFEST["sessions"]


def test_the_generator_is_deterministic_and_the_committed_files_are_current():
    assert GEN.all_files() == GEN.all_files()
    assert GEN.main(["--check"]) == 0, "run: python data/samples/SYNTHETIC_v2/make_corpus.py"


def test_everything_is_labelled_as_mock():
    assert MANIFEST["synthetic"] is True and MANIFEST["counts_as_result"] is False
    for rel in GEN.DERIVED.values():
        assert "SYNTHETIC" in rel
    assert all(sid.startswith("SYNTHETIC_v2-") for sid in SESSIONS)
    for name in [p.name for p in (CORPUS / "sessions").iterdir()] + list(GEN.xml_files()):
        assert "SYNTHETIC" in name
    assert not (CORPUS / "xml").exists(), "event XML stays out of data/ (artifacts/acceptance/test_model2.py)"


def test_session_files_pass_the_events_v1_validator():
    for sid in SESSIONS:
        header, events = loads_session((CORPUS / "sessions" / f"{sid}.events.jsonl").read_text(encoding="utf-8"))
        assert validate_session(header, events) == [], sid
        assert header["origin"] == "mock" and header["provenance"]["consent"] == "synthetic"


def test_event_xml_rebuilds_exactly_the_generated_commands(tmp_path):
    assert GEN.main(["--xml-out", str(tmp_path / "xml")]) == 0
    assert GEN.main(["--check"]) == 0, "--xml-out must not touch the committed files"
    for sid, s in SESSIONS.items():
        events = load_events(tmp_path / "xml" / f"{sid}_parsed.xml")
        assert [[c.text for c in e.commands] for e in events] == [e["commands"] for e in s["events"]], sid


def test_gold_tags_use_the_annotation_standard_and_cover_every_event():
    labels = [json.loads(line) for line in (ROOT / GEN.DERIVED["labels"]).read_text(encoding="utf-8").splitlines()]
    assert len(labels) == sum(len(s["events"]) for s in SESSIONS.values())
    assert {r["mistake"] for r in labels} <= set(MISTAKES)
    assert {r["result"] for r in labels} <= {"success", "failure", "partial", "unknown"}
    assert len({r["mistake"] for r in labels}) >= 6, "mistakes should be varied, not one cause"
    assert all(r["synthetic"] is True for r in labels)


def test_split_and_pairs_are_large_enough_for_the_mock_runs():
    split = json.loads((ROOT / GEN.DERIVED["split"]).read_text(encoding="utf-8"))
    assert len(split["test"]) == 12 and len(split["dev"]) == 4
    groups = [set(split[k]) for k in ("dev", "test", "train")]
    assert all(not (a & b) for a, b in combinations(groups, 2)), "a session is in one split only"
    assert set().union(*groups) == set(SESSIONS)
    pairs = json.loads((ROOT / GEN.DERIVED["pairs"]).read_text(encoding="utf-8"))
    labels = [GEN_pair(pairs["sessions"][a], pairs["sessions"][b]) for a, b in combinations(sorted(pairs["sessions"]), 2)]
    assert labels.count("same") >= 24 and labels.count("related") > 0
    assert len({s["task"] for s in SESSIONS.values()}) >= 8


def GEN_pair(a: dict, b: dict) -> str:
    from procedures.evaluate import pair_label

    return pair_label(a, b)


def test_every_task_has_a_short_and_a_long_run():
    """Short (4 commands) and long (30+) runs of one task are same_task_score's weak spot; keep them in."""
    by_task: dict[str, list[int]] = {}
    for s in SESSIONS.values():
        by_task.setdefault(s["task"], []).append(s["commands"])
    for task, sizes in by_task.items():
        assert min(sizes) == 4 and max(sizes) >= 30, (task, sizes)
        assert len(sizes) >= 3, task


_SECRETS = re.compile(
    r"ghp_[A-Za-z0-9]{20,}|github_pat_|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY|xox[abp]-|sk-[A-Za-z0-9]{20,}"
    r"|password\s*[=:]|passwd\s*[=:]|token\s*[=:]|secret\s*[=:]", re.IGNORECASE)
_IP = re.compile(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b")
_HOST = re.compile(r"\b[a-z0-9-]+\.(?:com|net|org|io|edu|ca)\b")
_HOME = re.compile(r"/home/([a-z0-9_-]+)")


def test_no_secret_looking_strings_real_hosts_or_real_users():
    texts = [p.read_text(encoding="utf-8") for p in sorted(CORPUS.rglob("*")) if p.is_file() and p.suffix in (".jsonl", ".xml", ".json")]
    texts += [(ROOT / rel).read_text(encoding="utf-8") for rel in GEN.DERIVED.values()]
    texts += list(GEN.xml_files().values())
    for text in texts:
        assert not _SECRETS.search(text), _SECRETS.search(text).group(0)
        for ip in _IP.findall(text):
            assert ip.startswith("10.0.0.") or ip in ("0.0.0.0",), ip
        for host in _HOST.findall(text):
            assert host.endswith("example.com"), host
        assert set(_HOME.findall(text)) <= set(GEN.USERS), set(_HOME.findall(text))
