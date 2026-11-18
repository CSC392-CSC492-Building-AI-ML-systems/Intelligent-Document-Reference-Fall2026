"""Flywheel acceptance test F1-F8 (KAN-65; F1-F7 filled in by KAN-66).

The Jira Done-when for KAN-65 is "the flywheel design has an acceptance test". The pass rules live in
``docs/KAN-12-flywheel.md`` section 5; this module is the executable copy of that table, written **before** any
training run is scored so the bar cannot move afterwards.

A test that needs a resource we do not have is skipped with the ticket that must provide it (AGENT_EXECUTION_PLAN.md
section 7). State after KAN-66:

* F1-F6 run against the exporter and dataset builder the training run reads, ``artifacts.trainrec`` (KAN-82/83,
  which took the place of the ``records.py`` / ``export.py`` / ``dataset.py`` the design named), on the synthetic
  sample sessions. Corrections come from ``contracts.events.apply_corrections`` (KAN-39).
* F3's last clause (design section 2.1 R4) passes since KAN-67: ``artifacts.trainrec.core.TRAINED_FIELDS`` decides
  which corrections make a preference pair, so a correction to ``depth`` alone makes none.
* F7 checks every committed ``evals/results/flywheel/*.json`` and the failure path of ``train_sft.run``. Training
  itself needs ``requirements-train.txt`` and is not run in CI; see ``test_flywheel_train_sft.py``.
* F8 checks KAN-68's ``candidate.json`` (chosen on dev only, every run file compared, test not scored); the
  final-audit half is KAN-118's.

Read ``docs/KAN-12-flywheel.md`` section 6 before reading any number these tests ever produce: the dev split has
**9 gold labels**, and a single label flip moves ``mistake`` macro-F1 by between 0.097 and 0.50. F7 is a
plumbing check. It is not evidence that a fine-tune helped.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from artifacts.trainrec import NotScrubbed, export_preferences, export_sft, validate_record
from artifacts.trainrec.core import time_order
from artifacts.trainrec.dataset import build
from contracts import parse_evidence_id
from contracts.fixtures import load_sessions

REPO = Path(__file__).resolve().parents[3]
DESIGN_DOC = REPO / "docs" / "KAN-12-flywheel.md"
SAMPLES = REPO / "data" / "samples" / "schema_v1_sessions"
RESULTS = REPO / "evals" / "results" / "flywheel"

NEEDS_CANDIDATE = "blocked on KAN-68 (candidate.json) and KAN-118 (freeze.py)"
TRAINED_FIELDS = ("goal", "tool", "result", "mistake", "summary")  # design doc section 2.1 R4

SESSIONS = load_sessions()


def _records():
    for sid, (h, evs) in sorted(SESSIONS.items()):
        for r in export_sft(h, evs) + export_preferences(h, evs):
            yield sid, evs, r


def _strings(obj) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        return [s for v in obj.values() for s in _strings(v)]
    if isinstance(obj, list):
        return [s for v in obj for s in _strings(v)]
    return []


def test_f1_every_record_validates() -> None:
    """F1: every exported record passes records.validate_record with zero errors.

    schema == "trainrec-v1"; kind in {sft, preference}; input has a target and a list context; an sft record has
    an output, a preference record has distinct chosen and rejected; provenance carries session, evidence,
    redaction, consent and license.
    """
    recs = [r for _, _, r in _records()]
    assert {r["kind"] for r in recs} == {"sft", "preference"}
    for r in recs:
        assert validate_record(r) == [], r["id"]
        assert r["schema"] == "trainrec-v1"
        assert isinstance(r["input"]["context"], list) and "target" in r["input"]
        assert {"session", "evidence", "redaction", "consent", "license"} <= set(r["provenance"])


def test_f2_no_future_leakage() -> None:
    """F2: no record's input.context holds an event at or after its input.target.

    Checked twice: by position in recording order, and by text - no string that occurs only in events after the
    target may appear anywhere in the input. The second check matters because clipping a long output could
    reintroduce future text.
    """
    for sid, evs, r in _records():
        steps = time_order(evs)
        pos = {e["id"]: i for i, e in enumerate(steps)}
        tgt = r["input"]["target"]["id"]
        assert all(pos[c["id"]] < pos[tgt] for c in r["input"]["context"]), (sid, tgt)
        seen, earlier = _strings(r["input"]), _strings(steps[: pos[tgt] + 1])
        for e in steps[pos[tgt] + 1 :]:
            for key in ("output", "diff", "command", "path"):
                val = e.get(key)
                if val and len(val) > 12 and not any(val in s for s in earlier):
                    assert not any(val in s for s in seen), (sid, tgt, key)


def test_f3_corrections_reach_the_records() -> None:
    """F3: a correction that changed a value shows up as the corrected value in the SFT output.

    The matching preference record has chosen[field] == new and rejected[field] == old. A correction whose
    new == old produces no preference record. A correction to a field outside TRAINED_FIELDS
    (goal, tool, result, mistake, summary) produces no preference record - see the design doc section 2.1 R4;
    that last clause is test_f3_untrained_field_correction_makes_no_pair below.
    """
    h, evs = SESSIONS["mock-nginx-port"]
    (corr,) = [e for e in evs if e["type"] == "correction"]
    sft = {r["provenance"]["annotation"]: r for r in export_sft(h, evs)}
    assert sft[corr["target"]]["output"][corr["field"]] == corr["new"]
    (pref,) = export_preferences(h, evs)
    assert pref["chosen"][corr["field"]] == corr["new"]
    assert pref["rejected"][corr["field"]] == corr["old"]
    no_change = [e for e in evs if e["type"] != "correction"] + [{**corr, "new": corr["old"]}]
    assert export_preferences(h, no_change) == []


def test_f3_untrained_field_correction_makes_no_pair() -> None:
    """F3, last clause (design section 2.1 R4, enforced by artifacts.trainrec since KAN-67): a correction to a field
    outside TRAINED_FIELDS makes no preference pair, and a pair never differs in such a field."""
    from artifacts.trainrec.core import TRAINED_FIELDS as EXPORTER_TRAINED_FIELDS

    assert EXPORTER_TRAINED_FIELDS == TRAINED_FIELDS
    h, evs = SESSIONS["mock-nginx-port"]
    base = [e for e in evs if e["type"] != "correction"]
    ann = next(e for e in base if e["type"] == "annotation")
    for field, new in (("depth", (ann.get("depth") or 0) + 1), ("mistake_note", "a note nobody trains on")):
        assert field not in TRAINED_FIELDS
        c = {"type": "correction", "id": "x900", "target": ann["id"], "field": field, "author": "r",
             "new": new, "t_created": "2026-12-01T00:00:00Z"}
        assert export_preferences(h, base + [c]) == [], field
    # a correction to depth next to one to summary: one pair, and it differs in summary only
    both = base + [{"type": "correction", "id": "x901", "target": ann["id"], "field": "depth", "author": "r",
                    "new": (ann.get("depth") or 0) + 1, "t_created": "2026-12-01T00:00:00Z"},
                   {"type": "correction", "id": "x902", "target": ann["id"], "field": "summary", "author": "r",
                    "new": "A corrected summary.", "t_created": "2026-12-01T00:00:01Z"}]
    (pref,) = export_preferences(h, both)
    assert [f for f in pref["chosen"] if pref["chosen"][f] != pref["rejected"][f]] == ["summary"]


def test_f4_unscrubbed_and_unconsented_are_refused(tmp_path) -> None:
    """F4: a session with no redaction block raises NotScrubbed and writes nothing.

    A session whose consent or license is disallowed is skipped, and the CLI lists it with the reason. The skip
    message contains no command text and no command output - only ids and the policy reason.
    """
    h, evs = SESSIONS["mock-docker-build"]
    with pytest.raises(NotScrubbed):
        export_sft({**h, "redaction": {}}, evs)

    d = tmp_path / "sessions"
    d.mkdir()
    texts = {}
    for sid in ("mock-docker-build", "mock-git-conflict", "mock-python-venv"):
        texts[sid] = (SAMPLES / f"{sid}.events.jsonl").read_text(encoding="utf-8")
    texts["mock-git-conflict"] = texts["mock-git-conflict"].replace('"license": "CC0-1.0"', '"license": "none"', 1)
    texts["mock-python-venv"] = texts["mock-python-venv"].replace('"consent": "synthetic"', '"consent": "unknown"', 1)
    for sid, text in texts.items():
        (d / f"{sid}.events.jsonl").write_text(text, encoding="utf-8")
    out = tmp_path / "records.jsonl"
    r = subprocess.run([sys.executable, "-m", "artifacts.trainrec", "export", str(d), "-o", str(out)],
                       capture_output=True, text=True, cwd=REPO)
    assert r.returncode == 0, r.stderr
    skipped = {s["session"]: s["reason"] for s in json.loads(r.stderr)["skipped"]}
    assert set(skipped) == {"mock-git-conflict", "mock-python-venv"}
    exported = {json.loads(line)["provenance"]["session"] for line in out.read_text(encoding="utf-8").splitlines()}
    assert exported == {"mock-docker-build"}
    for sid in skipped:
        for e in SESSIONS[sid][1]:
            for key in ("command", "output"):
                val = e.get(key)
                if isinstance(val, str) and len(val) > 3:
                    assert val not in r.stderr, (sid, key)


def test_f5_reexport_is_identical(tmp_path) -> None:
    """F5: exporting twice over the same input gives byte-identical files.

    Identical record ids (content hashes), identical order, and an identical manifest.json apart from one
    explicitly excluded timestamp field.
    """
    a, b = tmp_path / "a", tmp_path / "b"
    files = sorted(SAMPLES.glob("*.events.jsonl"))
    build(files, a)
    build(files, b)
    names = sorted(p.name for p in a.iterdir())
    assert names == sorted(p.name for p in b.iterdir())
    assert "sft.train.jsonl" in names and "manifest.json" in names
    for n in names:
        assert (a / n).read_bytes() == (b / n).read_bytes(), n
    ids = [json.loads(line)["meta"]["id"] for line in (a / "sft.train.jsonl").read_text(encoding="utf-8").splitlines()]
    assert ids and len(ids) == len(set(ids))


def test_f6_evidence_exists() -> None:
    """F6: every provenance.evidence id resolves to an event in its session, and every provenance.session
    resolves to a session header. No dangling ids - this is what makes "delete everything from session X"
    possible.
    """
    for sid, evs, r in _records():
        assert r["provenance"]["session"] in SESSIONS
        ids = {e["id"] for e in SESSIONS[r["provenance"]["session"]][1]}
        for eid in r["provenance"]["evidence"]:
            s, e = parse_evidence_id(eid)
            assert s == sid and e in ids, eid


def test_f7_small_training_run_completes(tmp_path, monkeypatch) -> None:
    """F7: a small SFT run completes end to end and writes evals/results/flywheel/<run>.json.

    The results file records the base model, the config hash, the dataset hash, the split used ("dev"), the score
    and a terminal status. Beating any baseline is **not** required. A run that fails still writes a record with
    status "failed" and the reason, so a failed experiment is visible rather than missing.
    """
    from evals.flywheel import config as C
    from evals.flywheel import results as R
    from evals.flywheel import train_sft as T

    files = sorted(f for f in RESULTS.glob("*.json") if f.name not in R.NON_RUN_FILES)
    if not files:
        pytest.skip("no run has been recorded in evals/results/flywheel/ yet")
    for f in files:
        doc = json.loads(f.read_text(encoding="utf-8"))
        assert R.validate(doc) == [], f.name
        assert doc["run_id"] == f.stem
        assert doc["split"] == "dev" and doc["status"] in R.STATUSES
        assert doc["base_model"] and len(doc["config_sha256"]) == 64
        if doc["status"] == "completed":
            assert len(doc["dataset"]["train_sha256"]) == 64 and len(doc["dataset"]["dev_sha256"]) == 64
            assert isinstance(doc["score"]["mean_macro_f1"], float)

    # the failure path: no training stack -> a "failed" record with the reason, never a missing file
    def no_stack():
        raise T.RunError("training dependencies are not installed (torch)")

    monkeypatch.setattr(T, "_stack", no_stack)
    ds = tmp_path / "ds"
    build(sorted(SAMPLES.glob("*.events.jsonl")), ds)
    cfg = C.check({"run_id": "f7_failed", "run_type": "cpu-smoke", "base_model": "none/none"})
    out = tmp_path / "f7_failed.json"
    doc = T.run(cfg, ds, tmp_path / "run", out)
    assert doc["status"] == "failed" and "not installed" in doc["reason"]
    assert R.validate(json.loads(out.read_text(encoding="utf-8"))) == []


def test_f8_candidate_chosen_on_dev_only() -> None:
    """F8: the candidate is chosen on the dev split only, and the test split is scored exactly once.

    candidate.json records which runs were compared and on which split. Any run whose results JSON reports a
    "test" split is disqualified from selection. audit.test_split_scored stays false until
    evals/results/freeze/final_audit.json exists.

    The KAN-68 half: candidate.json is produced by the written rule from the committed results files, compares
    every run file, and never chooses a run that is not on dev. The test split itself is scored by KAN-118's
    final audit, once; until that file exists the record must say the test split was not scored.
    """
    from evals.flywheel import results as R
    from evals.flywheel import select_candidate as S

    path = RESULTS / "candidate.json"
    if not path.is_file():
        pytest.skip(NEEDS_CANDIDATE)
    sel = json.loads(path.read_text(encoding="utf-8"))
    assert sel == S.select(), "candidate.json is stale; run python -m evals.flywheel.select_candidate --write"
    assert sel["split"] == "dev"
    run_files = sorted(f.stem for f in RESULTS.glob("*.json") if f.name not in R.NON_RUN_FILES)
    assert sorted(r["run_id"] for r in sel["runs_compared"]) == run_files
    for r in sel["runs_compared"]:
        if r["split"] != "dev":
            assert not r["eligible"], f"{r['run_id']} reports split {r['split']!r} and must be disqualified"
    if sel["candidate"] is not None:
        chosen = next(r for r in sel["runs_compared"] if r["run_id"] == sel["candidate"]["id"])
        assert chosen["eligible"] and chosen["split"] == "dev"
    final_audit = REPO / "evals" / "results" / "freeze" / "final_audit.json"
    assert sel["audit"]["test_split_scored"] is final_audit.is_file()


def test_design_doc_and_this_module_do_not_drift() -> None:
    """Not an F-test: a guard. The acceptance table in docs/KAN-12-flywheel.md section 5 is the pass rule and
    this module is its executable copy, so every F id must appear in both.
    """
    if not DESIGN_DOC.is_file():
        pytest.skip(f"design doc not found at {DESIGN_DOC}")
    doc = DESIGN_DOC.read_text(encoding="utf-8")
    missing = [f"F{n}" for n in range(1, 9) if f"**F{n}**" not in doc]
    assert not missing, f"design doc section 5 is missing pass rules for: {missing}"
    here = Path(__file__).read_text(encoding="utf-8")
    for n in range(1, 9):
        assert f"def test_f{n}_" in here, f"no test for F{n} in this module"
