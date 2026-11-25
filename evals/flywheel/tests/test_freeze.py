"""KAN-118 freeze tool (evals/flywheel/freeze.py) on a throwaway git repository.

Every candidate, score, margin and sign-off below is made up for the test and lives in tmp_path. None of it is a
model result or a team agreement. The last three tests read the real repository, and only check that nothing is
frozen there by accident and that the generated block in evals/FREEZE.md is in step with the tool.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from evals.bench import rules as BR
from evals.flywheel import freeze as F
from evals.flywheel import select_candidate as S

REPO = Path(__file__).resolve().parents[3]
DATE = "2026-01-02"
CONFIG = "evals/flywheel/configs/sft_x.yaml"
RESULTS = "evals/results/flywheel/sft_x.json"


def git(repo: Path, *args: str) -> str:
    p = subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid",
                        "-c", "commit.gpgsign=false", *args], cwd=repo, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    return p.stdout.strip()


def commit(repo: Path, message: str = "change") -> str:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def write(repo: Path, rel: str, text: str) -> None:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def rules_doc(*, frozen: bool) -> dict:
    """The real rules file; frozen=True fills every slot with a made-up value and freezes the copy."""
    doc = json.loads((REPO / "evals" / "rules.json").read_text(encoding="utf-8"))
    if not frozen:
        return doc
    for name, slot in list(doc["parameters"].items()):
        # Every margin here is the test's own, including the ones recorded in the real file on 2026-11-25,
        # so these tests do not depend on (or move with) the team's numbers.
        if isinstance(slot, dict) and (slot.get(BR.UNSET_KEY) or "value" in slot):
            doc["parameters"][name] = {"name": name, "units": slot["units"], "value": 0.1,
                                       "agreed_on": "2026-01-01", "agreed_by": ["TEST - not a real agreement"]}
    for spec in doc["floor"]["candidates"]:
        spec["source"] = f"floor.json#{spec['candidate_id']}"
    doc["floor"]["measured_on"] = "TEST data, not real"
    for d in doc["decisions_required"]:
        d["status"] = "resolved"
    return BR.freeze(doc, at_commit="0" * 40, on="2026-01-01", signed_off_by=["TEST"])


def selection(outcome: str = "chosen") -> dict:
    chosen = {"id": "sft_x", "kind": "sft", "base": "org/model-1b", "base_revision": "a" * 40,
              "adapter_hf_id": "team/sft_x", "config_path": CONFIG, "config_sha256": "c" * 64,
              "dataset_manifest_sha256": "m" * 64, "results_file": RESULTS, "results_sha256": "r" * 64,
              "dev_score": {"mean_macro_f1": 0.8, "n_events": 9}}
    return {"schema": S.SCHEMA, "selection_rule": S.RULE, "split": "dev", "outcome": outcome,
            "candidate": chosen if outcome == "chosen" else None,
            "reasons": [] if outcome == "chosen" else ["made-up reason"],
            "runs_compared": [{"run_id": "sft_x"}, {"run_id": "dpo_x"}],
            "gate": {"floor_candidate": "model1.rule_v1", "floor_dev": {"tags.mean_macro_f1": 0.6}},
            "audit": {"test_split_scored": False, "final_audit_path": F.FINAL_AUDIT.as_posix()}}


@pytest.fixture
def repo(tmp_path):
    """A committed tree with every hashed file, a frozen rules file and a chosen candidate."""
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "core.autocrlf", "false")
    for rel, _ in F.HASHED_FILES:
        write(root, rel, f"content of {rel}\nsecond line\n")
    write(root, CONFIG, "run_id: sft_x\n")
    write(root, RESULTS, "{}\n")
    write(root, F.RULES_JSON.as_posix(), json.dumps(rules_doc(frozen=True)))
    write(root, F.CANDIDATE_JSON.as_posix(), json.dumps(selection()))
    write(root, F.DOC.as_posix(), f"# Candidate freeze\n\n{F.BEGIN}\n{F.render(None)}{F.END}\n\nafter\n")
    commit(root, "initial")
    return root


def set_selection(repo: Path, outcome: str) -> dict:
    sel = selection(outcome)
    write(repo, F.CANDIDATE_JSON.as_posix(), json.dumps(sel))
    commit(repo, f"selection: {outcome}")
    return sel


def set_rules(repo: Path, *, frozen: bool) -> BR.RuleSet:
    write(repo, F.RULES_JSON.as_posix(), json.dumps(rules_doc(frozen=frozen)))
    commit(repo, "rules")
    return rules(repo)


def rules(repo: Path) -> BR.RuleSet:
    return BR.load_rules(repo / F.RULES_JSON, require_complete=False)


def run(repo: Path, *args: str) -> int:
    return F.main(["--repo", str(repo), "--date", DATE, *args])


def frozen_manifest(repo: Path) -> dict:
    assert run(repo, "--write") == 0
    return F.load_manifest(F.manifest_path(repo, DATE))


# --------------------------------------------------------------------------- #
# readiness: what stops a freeze
# --------------------------------------------------------------------------- #


def test_a_clean_tree_with_one_candidate_and_frozen_rules_is_ready(repo):
    assert F.readiness(repo, selection(), rules(repo), date=DATE) == []
    assert run(repo) == 0


def test_a_dirty_tree_is_not_frozen(repo):
    write(repo, "understanding/tagging/score.py", "edited but not committed\n")
    why = F.readiness(repo, selection(), rules(repo), date=DATE)
    assert len(why) == 1 and "not clean" in why[0] and "understanding/tagging/score.py" in why[0]
    assert run(repo, "--write") == 2
    assert not F.manifest_path(repo, DATE).exists()


def test_a_stale_selection_record_is_not_frozen(repo):
    why = F.readiness(repo, selection(), rules(repo), date=DATE, sel_stale=True)
    assert len(why) == 1 and "out of date" in why[0]


def test_no_candidate_is_frozen_only_on_purpose(repo):
    sel = set_selection(repo, "no-eligible-candidate")
    why = F.readiness(repo, sel, rules(repo), date=DATE)
    assert len(why) == 1 and "--record-no-candidate" in why[0]
    assert run(repo, "--write") == 2
    assert F.readiness(repo, sel, rules(repo), date=DATE, record_no_candidate=True) == []


def test_a_tie_is_never_frozen(repo):
    sel = set_selection(repo, "tie")
    for flag in (False, True):
        why = F.readiness(repo, sel, rules(repo), date=DATE, record_no_candidate=flag)
        assert len(why) == 1 and "tie" in why[0]


def test_a_candidate_is_not_frozen_against_rules_that_can_still_change(repo):
    rs = set_rules(repo, frozen=False)
    why = F.readiness(repo, selection(), rs, date=DATE, record_no_candidate=True)
    assert len(why) == 1 and "not frozen" in why[0]


def test_frozen_rules_edited_in_place_stop_the_freeze(repo, capsys):
    doc = rules_doc(frozen=True)
    doc["parameters"]["tags.mean_macro_f1.margin"]["value"] = 0.01  # after the sign-off, hash not updated
    write(repo, F.RULES_JSON.as_posix(), json.dumps(doc))
    commit(repo, "tamper")
    assert run(repo, "--write") == 2
    assert "content_hash" in capsys.readouterr().err
    assert not F.manifest_path(repo, DATE).exists()


def test_nothing_is_frozen_once_the_test_split_was_scored(repo):
    write(repo, F.FINAL_AUDIT.as_posix(), "{}\n")
    commit(repo, "audit")
    why = F.readiness(repo, selection(), rules(repo), date=DATE)
    assert len(why) == 1 and "already scored" in why[0]


def test_a_missing_hashed_file_is_named(repo):
    (repo / "understanding/tagging/data/split_v1.json").unlink()
    commit(repo, "remove split")
    why = F.readiness(repo, selection(), rules(repo), date=DATE)
    assert why == ["understanding/tagging/data/split_v1.json is missing, so it cannot be hashed"]


def test_a_selection_made_on_the_test_split_is_not_frozen(repo):
    sel = {**selection(), "split": "test"}
    assert any("not dev" in w for w in F.readiness(repo, sel, rules(repo), date=DATE))


# --------------------------------------------------------------------------- #
# write
# --------------------------------------------------------------------------- #


def test_write_records_the_commit_the_candidate_and_every_hash(repo):
    head = git(repo, "rev-parse", "HEAD")
    m = frozen_manifest(repo)
    assert m["schema"] == F.SCHEMA
    assert m["freeze"]["commit"] == head and m["freeze"]["date"] == DATE and m["freeze"]["tree_clean"] is True
    assert m["freeze"]["tag"] == f"candidate-freeze-{DATE}"
    assert m["outcome"] == "chosen" and m["candidate"]["id"] == "sft_x"
    assert m["selection"]["rule"] == S.RULE and m["selection"]["runs_compared"] == ["sft_x", "dpo_x"]
    assert m["rules"]["frozen"] is True and m["rules"]["content_hash"] == BR.content_hash(rules(repo).doc)
    assert m["rules"]["margins"] == {"tags.mean_macro_f1.margin": 0.1, "tags.field_macro_f1.margin": 0.1}
    paths = [r["path"] for r in m["hashed_files"]]
    assert paths == [rel for rel, _ in F.HASHED_FILES] + [CONFIG, RESULTS]
    for row in m["hashed_files"]:
        assert row["sha256"] == F.sha256_file(repo / row["path"]) and len(row["sha256"]) == 64
    assert m["audit"] == {"allowed": True, "not_allowed_because": [], "test_split_scored": False,
                          "final_audit_path": F.FINAL_AUDIT.as_posix(), "owner": None,
                          "owner_note": m["audit"]["owner_note"]}


def test_write_fills_the_block_in_the_doc_and_leaves_the_rest(repo):
    m = frozen_manifest(repo)
    text = (repo / F.DOC).read_text(encoding="utf-8")
    assert text.startswith("# Candidate freeze\n") and text.endswith("\nafter\n")
    assert m["freeze"]["commit"] in text and "`sft_x`" in text and "UNSET" not in text
    assert all(r["sha256"] in text for r in m["hashed_files"]) and m["selection"]["content_hash"] in text
    assert run(repo, "--check") == 0


def test_a_freeze_is_never_overwritten(repo):
    before = frozen_manifest(repo)
    commit(repo, "freeze")
    why = F.readiness(repo, selection(), rules(repo), date=DATE)
    assert len(why) == 1 and "already exists" in why[0]
    assert run(repo, "--write") == 2
    assert F.load_manifest(F.manifest_path(repo, DATE)) == before


def test_no_candidate_with_unfrozen_rules_is_recorded_and_the_audit_is_not_allowed(repo):
    set_rules(repo, frozen=False)
    set_selection(repo, "no-eligible-candidate")
    assert run(repo, "--write", "--record-no-candidate") == 0
    m = F.load_manifest(F.manifest_path(repo, DATE))
    assert m["outcome"] == "no-eligible-candidate" and m["candidate"] is None
    assert m["rules"]["frozen"] is False and m["rules"]["margins"]["tags.mean_macro_f1.margin"] == 0.10
    assert m["rules"]["margins"]["tags.field_macro_f1.margin"] == 0  # signed 2026-11-25, rules still unfrozen
    assert m["audit"]["allowed"] is False and len(m["audit"]["not_allowed_because"]) == 2
    assert [r["path"] for r in m["hashed_files"]] == [rel for rel, _ in F.HASHED_FILES]
    text = (repo / F.DOC).read_text(encoding="utf-8")
    assert "no candidate chosen" in text and "final audit is not allowed" in text
    assert run(repo, "--check") == 0 and run(repo, "--verify") == 0


# --------------------------------------------------------------------------- #
# verify
# --------------------------------------------------------------------------- #


def test_verify_passes_on_the_frozen_tree_and_after_unrelated_commits(repo):
    frozen_manifest(repo)
    commit(repo, "freeze")
    write(repo, "docs/unrelated.md", "not in the manifest\n")
    commit(repo, "unrelated")
    out = F.verify(repo, F.load_manifest(F.manifest_path(repo, DATE)))
    assert out["ok"] and out["changed"] == [] and out["missing"] == [] and out["ancestry"] == "ok"
    assert out["files_checked"] == len(F.HASHED_FILES) + 3 and out["final_audit_exists"] is False
    assert run(repo, "--verify") == 0


def test_verify_fails_when_one_byte_of_a_hashed_file_changes(repo, capsys):
    frozen_manifest(repo)
    commit(repo, "freeze")
    write(repo, "understanding/tagging/data/labels_v1.jsonl", "content of understanding/tagging/data/labels_v1.jsonl\nsecond linE\n")
    out = F.verify(repo, F.load_manifest(F.manifest_path(repo, DATE)))
    assert not out["ok"] and out["changed"] == ["understanding/tagging/data/labels_v1.jsonl (working tree)"]
    commit(repo, "relabel after the freeze")
    assert run(repo, "--verify") == 1
    assert "CHANGED  understanding/tagging/data/labels_v1.jsonl" in capsys.readouterr().out


def test_verify_ignores_line_endings_and_nothing_else(repo):
    frozen_manifest(repo)
    path = repo / "understanding/tagging/score.py"
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    assert F.verify(repo, F.load_manifest(F.manifest_path(repo, DATE)))["ok"]
    path.write_bytes(path.read_bytes() + b" ")
    assert not F.verify(repo, F.load_manifest(F.manifest_path(repo, DATE)))["ok"]


def test_the_final_audit_may_flip_its_flag_but_the_selection_may_not_change(repo):
    m = frozen_manifest(repo)
    assert m["selection"]["content_hash"] == F.selection_hash(selection())
    sel = selection()
    sel["audit"]["test_split_scored"] = True  # FREEZE.md section 3, step 6
    write(repo, F.CANDIDATE_JSON.as_posix(), json.dumps(sel, indent=2))
    assert F.verify(repo, m)["ok"]
    sel["candidate"]["id"] = "dpo_x"  # a different pick after the freeze
    write(repo, F.CANDIDATE_JSON.as_posix(), json.dumps(sel))
    out = F.verify(repo, m)
    assert not out["ok"] and len(out["changed"]) == 1 and "selection differs" in out["changed"][0]
    (repo / F.CANDIDATE_JSON).unlink()
    assert F.verify(repo, m)["missing"] == [F.CANDIDATE_JSON.as_posix()]


def test_verify_reports_a_missing_file(repo):
    frozen_manifest(repo)
    (repo / "runtime/eval/routing_test_set.jsonl").unlink()
    out = F.verify(repo, F.load_manifest(F.manifest_path(repo, DATE)))
    assert not out["ok"] and out["missing"] == ["runtime/eval/routing_test_set.jsonl"]


def test_verify_fails_on_a_history_that_does_not_contain_the_freeze_commit(repo):
    m = frozen_manifest(repo)
    git(repo, "checkout", "-q", "--orphan", "elsewhere")
    commit(repo, "a history without the freeze commit")
    out = F.verify(repo, m)
    assert out["ancestry"] == "failed" and not out["ok"]


def test_verify_says_unverified_when_the_freeze_commit_is_unknown(repo):
    m = frozen_manifest(repo)
    m["freeze"]["commit"] = "f" * 40  # as in a shallow clone or an export
    out = F.verify(repo, m)
    assert out["ancestry"] == "unverified" and out["ok"]  # hashes still match; the history is reported, not passed


def test_verify_with_nothing_frozen_is_not_a_pass(repo):
    assert run(repo, "--verify") == 2


def test_a_file_that_is_not_a_manifest_is_refused(repo, capsys):
    write(repo, "evals/results/freeze/freeze-2026-01-02.json", json.dumps({"schema": "something else"}))
    assert run(repo, "--verify") == 2
    assert "not a freeze manifest" in capsys.readouterr().err


# --------------------------------------------------------------------------- #
# the doc block
# --------------------------------------------------------------------------- #


def test_a_value_filled_in_by_hand_fails_the_check(repo):
    assert run(repo, "--check") == 0
    doc = repo / F.DOC
    doc.write_text(doc.read_text(encoding="utf-8").replace("| Candidate id | `UNSET` |", "| Candidate id | `sft_x` |"),
                   encoding="utf-8")
    assert run(repo, "--check") == 1


def test_a_doc_without_markers_fails_the_check_and_stops_a_write(repo):
    write(repo, F.DOC.as_posix(), "# Candidate freeze\n\nno markers\n")
    commit(repo, "doc without markers")
    assert run(repo, "--check") == 1
    with pytest.raises(F.FreezeError):
        F.splice("no markers", "block")


def test_the_date_must_be_a_date(repo):
    with pytest.raises(SystemExit):
        F.main(["--repo", str(repo), "--date", "next-tuesday"])


# --------------------------------------------------------------------------- #
# the real repository
# --------------------------------------------------------------------------- #


def test_every_hashed_file_exists_in_the_repo_and_the_kan65_table_is_covered():
    missing = [rel for rel, _ in F.HASHED_FILES if not (REPO / rel).is_file()]
    assert not missing, f"freeze.HASHED_FILES names files that are not in the repo: {missing}"
    kan65 = {"understanding/tagging/score.py", "understanding/tagging/data/labels_v1.jsonl",
             "understanding/tagging/data/split_v1.json", "understanding/tagging/model1_prompt.py", "evals/rules.json",
             "runtime/eval/routing_test_set.jsonl", "evals/flywheel/tests/test_flywheel_acceptance.py"}
    assert kan65 <= {rel for rel, _ in F.HASHED_FILES}


def test_the_block_in_freeze_md_is_up_to_date():
    assert F.doc_is_current(REPO), "evals/FREEZE.md section 2 is stale; see python -m evals.flywheel.freeze --check"


def test_a_committed_manifest_matches_the_tree_it_claims_to_freeze():
    """Nothing is frozen until someone runs --write. Once a manifest is committed, the tree must still match it."""
    path = F.latest_manifest(REPO)
    if path is None:
        text = (REPO / F.DOC).read_text(encoding="utf-8")
        block = text.split(F.BEGIN, 1)[1].split(F.END, 1)[0]
        assert "| Freeze commit | `UNSET` |" in block and "Nothing is frozen yet" in block
        return
    out = F.verify(REPO, F.load_manifest(path))
    assert not out["changed"] and not out["missing"], f"changed after the freeze: {out['changed'] + out['missing']}"
