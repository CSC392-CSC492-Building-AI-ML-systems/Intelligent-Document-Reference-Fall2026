"""Flywheel acceptance test F1-F8 (KAN-65).

The Jira Done-when for KAN-65 is "the flywheel design has an acceptance test". The pass rules live in
``docs/KAN-12-flywheel.md`` section 5; this module is the executable copy of that table, written **before** any
training run is scored so the bar cannot move afterwards.

Every F-test is skipped today, because the thing it would check does not exist yet. Each skip reason names the
ticket that must provide the input - that is the repository rule for tests that need a resource we do not have
(AGENT_EXECUTION_PLAN.md section 7). As each ticket lands it replaces the ``pytest.skip`` with the real assertions:

* KAN-39 provides corrections (``contracts/corrections.py``)         -> F3
* KAN-66 provides ``records.py`` / ``export.py`` / ``dataset.py``    -> F1, F2, F3, F4, F5, F6
* KAN-66 plus a GPU (DECISIONS.md D-GPU) provides a training run     -> F7
* KAN-68 and KAN-118 provide ``candidate.json`` and the freeze       -> F8

Read ``docs/KAN-12-flywheel.md`` section 6 before reading any number these tests ever produce: the dev split has
**9 gold labels**, and a single label flip moves ``mistake`` macro-F1 by between 0.097 and 0.50. F7 is a
plumbing check. It is not evidence that a fine-tune helped.
"""

from __future__ import annotations

from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
DESIGN_DOC = REPO / "docs" / "KAN-12-flywheel.md"

NEEDS_EXPORT = "blocked on KAN-66: evals/flywheel/{records,export,dataset}.py do not exist yet"
NEEDS_CORRECTIONS = "blocked on KAN-39 (contracts/corrections.py) and KAN-66 (export)"
NEEDS_TRAINING_RUN = "blocked on KAN-66 (train_sft.py) and a GPU: see evals/flywheel/DECISIONS.md D-GPU"
NEEDS_CANDIDATE = "blocked on KAN-68 (candidate.json) and KAN-118 (freeze.py)"


def test_f1_every_record_validates() -> None:
    """F1: every exported record passes records.validate_record with zero errors.

    schema == "trainrec-v1"; kind in {sft, preference}; input has a target and a list context; an sft record has
    an output, a preference record has distinct chosen and rejected; provenance carries session, evidence,
    redaction, consent and license.
    """
    pytest.skip(NEEDS_EXPORT)


def test_f2_no_future_leakage() -> None:
    """F2: no record's input.context holds an event at or after its input.target.

    Checked twice: by position in recording order, and by text - no string that occurs only in events after the
    target may appear anywhere in the input. The second check matters because clipping a long output could
    reintroduce future text.
    """
    pytest.skip(NEEDS_EXPORT)


def test_f3_corrections_reach_the_records() -> None:
    """F3: a correction that changed a value shows up as the corrected value in the SFT output.

    The matching preference record has chosen[field] == new and rejected[field] == old. A correction whose
    new == old produces no preference record. A correction to a field outside TRAINED_FIELDS
    (goal, tool, result, mistake, summary) produces no preference record - see the design doc section 2.1 R4.
    """
    pytest.skip(NEEDS_CORRECTIONS)


def test_f4_unscrubbed_and_unconsented_are_refused() -> None:
    """F4: a session with no redaction block raises NotScrubbed and writes nothing.

    A session whose consent or license is disallowed is skipped, and the CLI lists it with the reason. The skip
    message contains no command text and no command output - only ids and the policy reason.
    """
    pytest.skip(NEEDS_EXPORT)


def test_f5_reexport_is_identical() -> None:
    """F5: exporting twice over the same input gives byte-identical files.

    Identical record ids (content hashes), identical order, and an identical manifest.json apart from one
    explicitly excluded timestamp field.
    """
    pytest.skip(NEEDS_EXPORT)


def test_f6_evidence_exists() -> None:
    """F6: every provenance.evidence id resolves to an event in its session, and every provenance.session
    resolves to a session header. No dangling ids - this is what makes "delete everything from session X"
    possible.
    """
    pytest.skip(NEEDS_EXPORT)


def test_f7_small_training_run_completes() -> None:
    """F7: a small SFT run completes end to end and writes evals/results/flywheel/<run>.json.

    The results file records the base model, the config hash, the dataset hash, the split used ("dev"), the score
    and a terminal status. Beating any baseline is **not** required. A run that fails still writes a record with
    status "failed" and the reason, so a failed experiment is visible rather than missing.
    """
    pytest.skip(NEEDS_TRAINING_RUN)


def test_f8_candidate_chosen_on_dev_only() -> None:
    """F8: the candidate is chosen on the dev split only, and the test split is scored exactly once.

    candidate.json records which runs were compared and on which split. Any run whose results JSON reports a
    "test" split is disqualified from selection. audit.test_split_scored stays false until
    evals/results/freeze/final_audit.json exists.
    """
    pytest.skip(NEEDS_CANDIDATE)


def test_design_doc_and_this_module_do_not_drift() -> None:
    """Not an F-test: a guard. The acceptance table in docs/KAN-12-flywheel.md section 5 is the pass rule and
    this module is its executable copy, so every F id must appear in both. This test is the only one here that
    runs today.
    """
    if not DESIGN_DOC.is_file():
        pytest.skip(f"design doc not found at {DESIGN_DOC}")
    doc = DESIGN_DOC.read_text(encoding="utf-8")
    missing = [f"F{n}" for n in range(1, 9) if f"**F{n}**" not in doc]
    assert not missing, f"design doc section 5 is missing pass rules for: {missing}"
    here = Path(__file__).read_text(encoding="utf-8")
    for n in range(1, 9):
        assert f"def test_f{n}_" in here, f"no test for F{n} in this module"
