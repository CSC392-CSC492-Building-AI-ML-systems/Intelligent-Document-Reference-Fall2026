"""Tests for the pass-rule loader, the freeze mechanism and rule evaluation (KAN-64).

Every number in this file is a **fixture**: hand-written input chosen to exercise
the arithmetic, never a measurement and never a proposed threshold. The real
``evals/rules.json`` has no threshold in it at all, and the first two tests exist
to keep it that way.
"""

from __future__ import annotations

import copy
import json
import subprocess
from pathlib import Path

import pytest

from evals.bench import rules as R

REPO_ROOT = Path(__file__).resolve().parents[3]
RULES_PATH = REPO_ROOT / "evals" / "rules.json"
FIXTURES = Path(__file__).resolve().parent / "fixtures"

# Fixture margins. These are test inputs, not proposals: see fixtures/README.md.
FIXTURE_MARGINS = {
    "tags.mean_macro_f1.margin": 0.05,
    "tags.field_macro_f1.margin": 0.02,
    "model0.boundary_f1.margin": 0.05,
    "model0.windowdiff.margin": 0.05,
    "streaming.mean_macro_f1.max_drop": 0.03,
    "same_task.precision.min": 0.5,
}
FIXTURE_FLOOR = {
    "tags.mean_macro_f1": 0.5,
    "tags.tool_macro_f1": 0.4,
    "tags.result_macro_f1": 0.6,
    "tags.mistake_macro_f1": 0.5,
    "model0.boundary_f1": 0.5,
    "model0.windowdiff": 0.4,
}


def load_candidate(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture
def raw_doc() -> dict:
    return json.loads(RULES_PATH.read_text(encoding="utf-8"))


def fill_parameters(doc: dict, values: dict[str, float]) -> dict:
    """Set every parameter to a fixture value, with the sign-off trail the loader demands."""
    out = copy.deepcopy(doc)
    for name, value in values.items():
        slot = out["parameters"][name]
        slot.pop(R.UNSET_KEY, None)
        slot.update(
            {
                "value": value,
                "agreed_on": "2026-01-01",
                "agreed_by": ["FIXTURE - not a real agreement"],
            }
        )
    for spec in out["floor"]["candidates"]:
        spec["source"] = f"fixtures/{spec['candidate_id']}.json#fixture"
    out["floor"]["measured_on"] = "FIXTURE dataset, not real data"
    for decision in out["decisions_required"]:
        decision["status"] = "resolved"
        decision["resolution"] = "FIXTURE"
    return out


@pytest.fixture
def complete_rules(raw_doc) -> R.RuleSet:
    """The real rule set with fixture margins filled in, not frozen."""
    return R.parse_rules(fill_parameters(raw_doc, FIXTURE_MARGINS), require_complete=True)


@pytest.fixture
def frozen_rules(raw_doc, tmp_path) -> R.RuleSet:
    """The real rule set with fixture margins, frozen at this checkout's HEAD."""
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True
    )
    if head.returncode != 0:
        pytest.skip("not a git checkout, so a freeze commit cannot be referenced")
    doc = R.freeze(
        fill_parameters(raw_doc, FIXTURE_MARGINS),
        at_commit=head.stdout.strip(),
        on="2026-01-01",
        signed_off_by=["FIXTURE"],
    )
    path = tmp_path / "rules.json"
    path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return R.load_rules(path)


# --------------------------------------------------------------------------- #
# the committed rules file: a mechanism with no numbers in it yet
# --------------------------------------------------------------------------- #


def test_committed_rules_file_is_valid_but_has_no_agreed_thresholds(raw_doc):
    rs = R.parse_rules(raw_doc, path=RULES_PATH, require_complete=False)
    assert rs.doc["schema"] == R.SCHEMA_ID
    assert rs.rules, "the rule set must define rules even before the numbers exist"
    assert rs.unset_slots(), "every threshold in rules-v1-draft is still an unset slot"
    assert not rs.frozen


def test_loading_the_committed_rules_strictly_fails_and_names_the_owing_tickets():
    with pytest.raises(R.UnsetThresholdError) as exc:
        R.load_rules(RULES_PATH)
    msg = str(exc.value)
    # The failure has to be usable: it must say what is missing and who owes it.
    # KAN-48 no longer owes a number: same_task.precision.min was recorded on 2026-11-25.
    for ticket in ("KAN-64", "KAN-44", "KAN-61"):
        assert ticket in msg, f"the error should name {ticket} as owing a number"
    assert "No default is applied" in msg


def test_every_unset_slot_documents_its_owner_and_ticket(raw_doc):
    rs = R.parse_rules(raw_doc, require_complete=False)
    for where, slot in rs.unset_slots():
        assert slot.get("supplied_by"), f"{where} must name the ticket that supplies it"
        assert slot.get("owner"), f"{where} must name an owner"
        assert slot.get("description"), f"{where} must say what the number means"


def test_kan40_margin_is_the_same_parameter_as_the_dev_gate(raw_doc):
    """"The margin set at M1" (KAN-40) must not become a second number."""
    rs = R.parse_rules(raw_doc, require_complete=False)
    dev = next(r for r in rs.rules if r.id == "tags.mean_macro_f1.dev")
    audit = next(r for r in rs.rules if r.id == "tags.mean_macro_f1.test.audit")
    assert dev.margin_ref == audit.margin_ref == "tags.mean_macro_f1.margin"


def test_gameable_metrics_are_reported_not_gated(raw_doc):
    rs = R.parse_rules(raw_doc, require_complete=False)
    gated = {r.metric for r in rs.rules if r.gating}
    assert "descriptions.rubric_overall" not in gated
    assert "tree.attachment_accuracy" not in gated


def test_parameter_raises_with_a_usable_message(raw_doc):
    rs = R.parse_rules(raw_doc, require_complete=False)
    with pytest.raises(R.UnsetThresholdError) as exc:
        rs.parameter("model0.boundary_f1.margin")
    assert "KAN-64" in str(exc.value)
    assert "Do NOT pass a default" in str(exc.value)


def test_the_values_signed_on_2026_11_25_are_recorded_with_their_signer(raw_doc):
    rs = R.parse_rules(raw_doc, require_complete=False)
    expected = {"tags.mean_macro_f1.margin": 0.10, "tags.field_macro_f1.margin": 0.0, "same_task.precision.min": 0.90}
    for name, value in expected.items():
        assert rs.parameter(name) == pytest.approx(value)
        slot = raw_doc["parameters"][name]
        assert slot["agreed_on"] == "2026-11-25" and slot["agreed_by"] == "Jack Le"
    resolved = {d["id"]: d for d in raw_doc["decisions_required"] if d["status"] == "resolved"}
    assert set(resolved) == {"mistake-enum-or-binary", "dev-set-size", "canonical-scorer"}
    assert all(d["resolved_on"] == "2026-11-25" and d["resolved_by"] == "Jack Le" for d in resolved.values())
    # what is still owed, on purpose: the Model 0 and streaming margins, the floor and the WindowDiff decision
    still_unset = {slot.get("name", where) for where, slot in rs.unset_slots()}
    assert still_unset == {"model0.boundary_f1.margin", "model0.windowdiff.margin", "streaming.mean_macro_f1.max_drop",
                           "floor.model1.rule_v1.source", "floor.model0.lines_v1.source", "floor.measured_on"}
    assert [d["id"] for d in rs.open_decisions()] == ["windowdiff-unit-and-k"]
    assert not rs.frozen


# --------------------------------------------------------------------------- #
# schema validation
# --------------------------------------------------------------------------- #


def test_a_threshold_cannot_appear_without_a_recorded_agreement(raw_doc):
    doc = copy.deepcopy(raw_doc)
    slot = doc["parameters"]["model0.boundary_f1.margin"]
    slot.pop(R.UNSET_KEY)
    slot["value"] = 0.10  # fixture value, slipped in with no sign-off trail
    with pytest.raises(R.RulesSchemaError, match="agreed_on"):
        R.parse_rules(doc, require_complete=False)


def test_unknown_metric_in_a_rule_is_an_error_not_a_skipped_rule(raw_doc):
    doc = copy.deepcopy(raw_doc)
    doc["rules"][0]["metric"] = "tags.invented_metric"
    with pytest.raises(R.RulesSchemaError, match="metrics catalog"):
        R.parse_rules(doc, require_complete=False)


def test_floor_relative_rule_without_a_floor_is_an_error(raw_doc):
    doc = copy.deepcopy(raw_doc)
    doc["floor"]["candidates"][0]["provides"] = []
    with pytest.raises(R.RulesSchemaError, match="no floor candidate provides"):
        R.parse_rules(doc, require_complete=False)


def test_a_metric_may_have_only_one_floor(raw_doc):
    doc = copy.deepcopy(raw_doc)
    doc["floor"]["candidates"][1]["provides"].append("tags.mean_macro_f1")
    with pytest.raises(R.RulesSchemaError, match="exactly one floor"):
        R.parse_rules(doc, require_complete=False)


def test_unknown_rule_key_is_rejected(raw_doc):
    doc = copy.deepcopy(raw_doc)
    doc["rules"][0]["threshold"] = 0.49  # the shape this project refuses to use
    with pytest.raises(R.RulesSchemaError, match="unknown keys"):
        R.parse_rules(doc, require_complete=False)


# --------------------------------------------------------------------------- #
# threshold arithmetic
# --------------------------------------------------------------------------- #


def test_floor_relative_threshold_for_a_higher_is_better_metric(complete_rules):
    rule = next(r for r in complete_rules.rules if r.id == "tags.mean_macro_f1.dev")
    op, threshold, base, margin = complete_rules.resolve_threshold(
        rule, baseline_values={"floor": FIXTURE_FLOOR}
    )
    assert (op, base, margin) == (">=", 0.5, 0.05)
    assert threshold == pytest.approx(0.55)


def test_floor_relative_threshold_for_a_lower_is_better_metric(complete_rules):
    rule = next(r for r in complete_rules.rules if r.id == "model0.windowdiff.dev")
    op, threshold, base, margin = complete_rules.resolve_threshold(
        rule, baseline_values={"floor": FIXTURE_FLOOR}
    )
    assert op == "<="
    assert threshold == pytest.approx(0.35)  # floor 0.40 - margin 0.05, lower is better


def test_reference_relative_threshold_is_a_tolerance_not_a_margin_to_beat(complete_rules):
    """KAN-44: streaming must stay *within* max_drop of batch, not beat it."""
    rule = next(r for r in complete_rules.rules if r.id == "streaming.mean_macro_f1.test.audit")
    op, threshold, base, margin = complete_rules.resolve_threshold(
        rule, baseline_values={"batch": {"streaming.mean_macro_f1": 0.70}}
    )
    assert (op, base, margin) == (">=", 0.70, 0.03)
    assert threshold == pytest.approx(0.67)


def test_absolute_rule_reads_its_parameter_directly(complete_rules):
    rule = next(r for r in complete_rules.rules if r.id == "same_task.precision.labelled")
    op, threshold, base, margin = complete_rules.resolve_threshold(rule)
    assert (op, threshold, base, margin) == (">=", 0.5, None, None)


def test_missing_floor_value_refuses_rather_than_guessing(complete_rules):
    rule = next(r for r in complete_rules.rules if r.id == "tags.mean_macro_f1.dev")
    with pytest.raises(R.MissingFloorError, match="Refusing to guess"):
        complete_rules.resolve_threshold(rule, baseline_values={})


# --------------------------------------------------------------------------- #
# the freeze mechanism
# --------------------------------------------------------------------------- #


def test_cannot_freeze_while_a_threshold_is_unset(raw_doc):
    with pytest.raises(R.FreezeViolationError, match="cannot freeze"):
        R.freeze(raw_doc, at_commit="0" * 40, on="2026-11-19", signed_off_by=["someone"])


def test_cannot_freeze_without_naming_who_signed_off(raw_doc):
    with pytest.raises(R.FreezeViolationError, match="signed"):
        R.freeze(
            fill_parameters(raw_doc, FIXTURE_MARGINS),
            at_commit="0" * 40,
            on="2026-11-19",
            signed_off_by=[],
        )


def test_freeze_records_a_hash_over_the_whole_file(raw_doc):
    doc = R.freeze(
        fill_parameters(raw_doc, FIXTURE_MARGINS),
        at_commit="0" * 40,
        on="2026-11-19",
        signed_off_by=["FIXTURE"],
    )
    assert doc["freeze"]["frozen"] is True
    assert doc["freeze"]["content_hash"] == R.content_hash(doc)
    R.parse_rules(doc)  # a frozen document must still validate


def test_editing_a_margin_after_the_freeze_fails_loudly(raw_doc, tmp_path):
    doc = R.freeze(
        fill_parameters(raw_doc, FIXTURE_MARGINS),
        at_commit="0" * 40,
        on="2026-11-19",
        signed_off_by=["FIXTURE"],
    )
    doc["parameters"]["tags.mean_macro_f1.margin"]["value"] = 0.01  # a quiet loosening
    path = tmp_path / "rules.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(R.FreezeViolationError, match="edited after it was frozen"):
        R.load_rules(path, require_complete=False)


def test_the_freeze_commit_and_signoff_are_covered_by_the_hash(raw_doc):
    doc = R.freeze(
        fill_parameters(raw_doc, FIXTURE_MARGINS),
        at_commit="0" * 40,
        on="2026-11-19",
        signed_off_by=["FIXTURE"],
    )
    for key, value in (("at_commit", "1" * 40), ("on", "2026-12-01"), ("signed_off_by", ["x"])):
        tampered = copy.deepcopy(doc)
        tampered["freeze"][key] = value
        with pytest.raises(R.FreezeViolationError, match="edited after it was frozen"):
            R.parse_rules(tampered, require_complete=False)


def test_verify_freeze_accepts_a_commit_on_this_history(frozen_rules):
    status = R.verify_freeze(frozen_rules, repo_root=REPO_ROOT)
    assert status["content_hash_ok"] is True
    assert status["ancestry"] == "ok"


def _frozen_at(raw_doc, tmp_path, sha: str) -> R.RuleSet:
    doc = R.freeze(
        fill_parameters(raw_doc, FIXTURE_MARGINS),
        at_commit=sha,
        on="2026-11-19",
        signed_off_by=["FIXTURE"],
    )
    path = tmp_path / "rules.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return R.load_rules(path)


def test_verify_freeze_rejects_a_commit_that_is_not_on_this_history(raw_doc, tmp_path):
    """A real commit from an unrelated history must fail, not read as unverified."""
    other = tmp_path / "other-repo"
    other.mkdir()
    env = ["-c", "user.email=t@t", "-c", "user.name=t"]
    for args in (
        ["init", "-q", "-b", "main"],
        [*env, "commit", "-q", "--allow-empty", "-m", "a"],
        ["checkout", "-q", "--orphan", "elsewhere"],
        [*env, "commit", "-q", "--allow-empty", "-m", "b"],
    ):
        if subprocess.run(["git", *args], cwd=other, capture_output=True).returncode != 0:
            pytest.skip("git could not create a scratch repository here")
    sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=other, capture_output=True, text=True
    ).stdout.strip()
    subprocess.run(["git", "checkout", "-q", "main"], cwd=other, capture_output=True)
    rs = _frozen_at(raw_doc, tmp_path, sha)
    with pytest.raises(R.FreezeViolationError, match="not an ancestor of HEAD"):
        R.verify_freeze(rs, repo_root=other)


def test_verify_freeze_reports_unverified_when_the_commit_is_absent(raw_doc, tmp_path):
    """A shallow clone lacking the freeze commit is unverified, never a pass."""
    rs = _frozen_at(raw_doc, tmp_path, "0" * 40)
    status = R.verify_freeze(rs, repo_root=REPO_ROOT)
    assert status["ancestry"] == "unverified"
    assert "not present in the repository" in status["detail"]


def test_verify_freeze_reports_unverified_outside_a_checkout(frozen_rules, tmp_path):
    status = R.verify_freeze(frozen_rules, repo_root=tmp_path)
    assert status["ancestry"] == "unverified", "a missing checkout must not read as a pass"


def test_verify_freeze_on_the_committed_draft_says_what_is_outstanding(raw_doc):
    rs = R.parse_rules(raw_doc, path=RULES_PATH, require_complete=False)
    status = R.verify_freeze(rs)
    assert status["frozen"] is False
    assert status["freeze_readiness"], "the draft must list what blocks the freeze"


# --------------------------------------------------------------------------- #
# provenance: proving which rules a run used
# --------------------------------------------------------------------------- #


def test_provenance_round_trips(frozen_rules):
    prov = R.provenance(frozen_rules)
    assert prov["content_hash"] == prov["recorded_content_hash"]
    R.check_provenance(prov, frozen_rules)  # must not raise


def test_provenance_detects_rules_changed_after_a_result_was_recorded(frozen_rules):
    recorded = R.provenance(frozen_rules)
    moved = copy.deepcopy(frozen_rules)
    moved.doc["parameters"]["tags.mean_macro_f1.margin"]["value"] = 0.42
    with pytest.raises(R.FreezeViolationError, match="changed since this result was recorded"):
        R.check_provenance(recorded, moved)


# --------------------------------------------------------------------------- #
# the split guard
# --------------------------------------------------------------------------- #


def test_dev_split_is_always_allowed(complete_rules):
    R.guard_split(complete_rules, "dev", final_audit=False)


def test_test_split_is_refused_without_the_final_audit_flag(frozen_rules):
    with pytest.raises(R.SplitGuardError, match="not tagged as the final audit"):
        R.guard_split(frozen_rules, "test", final_audit=False)


def test_test_split_is_refused_while_the_rules_are_not_frozen(complete_rules):
    with pytest.raises(R.SplitGuardError, match="not frozen"):
        R.guard_split(complete_rules, "test", final_audit=True)


def test_test_split_is_allowed_once_frozen_and_flagged(frozen_rules):
    R.guard_split(frozen_rules, "test", final_audit=True)


def test_the_refusal_is_logged(frozen_rules, caplog):
    with caplog.at_level("WARNING"):
        with pytest.raises(R.SplitGuardError):
            R.guard_split(frozen_rules, "test", final_audit=False)
    assert "split guard refused" in caplog.text


# --------------------------------------------------------------------------- #
# evaluation against fixture candidates
# --------------------------------------------------------------------------- #


def test_the_floor_candidate_is_exempt_from_its_own_rules(frozen_rules):
    result = R.evaluate(
        load_candidate("fixture_floor_tags.json"),
        frozen_rules,
        baseline_values={"floor": FIXTURE_FLOOR},
    )
    tag_checks = [c for c in result["checks"] if c["metric"].startswith("tags.")]
    assert tag_checks and all(c["status"] == R.EXEMPT for c in tag_checks)


def test_a_candidate_above_every_fixture_margin_passes(frozen_rules):
    result = R.evaluate(
        load_candidate("fixture_candidate_better.json"),
        frozen_rules,
        baseline_values={"floor": FIXTURE_FLOOR},
    )
    assert result["verdict"] == R.PASS
    assert {c["status"] for c in result["checks"]} == {R.PASS}


def test_a_candidate_inside_the_fixture_margins_fails(frozen_rules):
    result = R.evaluate(
        load_candidate("fixture_candidate_worse.json"),
        frozen_rules,
        baseline_values={"floor": FIXTURE_FLOOR},
    )
    assert result["verdict"] == R.FAIL
    failed = {c["metric"] for c in result["checks"] if c["status"] == R.FAIL}
    assert "tags.mean_macro_f1" in failed


def test_a_metric_the_candidate_never_produced_is_visible_and_not_a_pass(frozen_rules):
    result = R.evaluate(
        load_candidate("fixture_candidate_partial.json"),
        frozen_rules,
        baseline_values={"floor": FIXTURE_FLOOR},
    )
    na = {c["metric"] for c in result["checks"] if c["status"] == R.NA}
    assert na == {"model0.boundary_f1", "model0.windowdiff"}
    assert result["verdict"] == R.FAIL, "a gated metric reported as n/a must not pass"


def test_a_missing_session_fails_the_candidate(frozen_rules):
    candidate = load_candidate("fixture_candidate_better.json")
    candidate["missing_sessions"] = ["fixture-session-3"]
    result = R.evaluate(candidate, frozen_rules, baseline_values={"floor": FIXTURE_FLOOR})
    assert result["verdict"] == R.FAIL


def test_evaluating_a_candidate_scored_on_another_split_is_refused(frozen_rules):
    candidate = load_candidate("fixture_candidate_better.json") | {"split": "test"}
    with pytest.raises(R.RulesError, match="Mixing splits"):
        R.evaluate(candidate, frozen_rules, split="dev", baseline_values={"floor": FIXTURE_FLOOR})


def test_final_audit_only_rules_do_not_run_on_dev(frozen_rules):
    result = R.evaluate(
        load_candidate("fixture_candidate_better.json"),
        frozen_rules,
        split="dev",
        baseline_values={"floor": FIXTURE_FLOOR},
    )
    assert all(not c["rule_id"].endswith(".audit") for c in result["checks"])


def test_every_result_carries_the_rules_it_was_produced_under(frozen_rules):
    result = R.evaluate(
        load_candidate("fixture_candidate_better.json"),
        frozen_rules,
        baseline_values={"floor": FIXTURE_FLOOR},
    )
    R.check_provenance(result["rules"], frozen_rules)


def test_flatten_metrics_ignores_non_numeric_leaves():
    flat = R.flatten_metrics({"tags": {"mean_macro_f1": 0.5, "note": "text"}, "ok": True})
    assert flat == {"tags.mean_macro_f1": 0.5}
