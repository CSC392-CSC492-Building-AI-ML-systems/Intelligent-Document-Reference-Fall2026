"""Candidate freeze (KAN-118): record what is frozen, and check later that none of it moved.

    python -m evals.flywheel.freeze                       # readiness report; writes nothing
    python -m evals.flywheel.freeze --write               # write the manifest and the block in evals/FREEZE.md
    python -m evals.flywheel.freeze --verify              # recompute every hash against the manifest
    python -m evals.flywheel.freeze --check               # exit 1 if the block in evals/FREEZE.md is out of date

What a freeze is and why is in evals/FREEZE.md section 1. In short: after the freeze the candidate, the files it is
scored with and the rule that chose it stop moving, so that the one test-split score is a real held-out score.

``--write`` refuses unless every line below holds, and says which one does not:

* the working tree is clean, so "the freeze commit" names exactly the files that were hashed;
* ``candidate.json`` is what ``select_candidate`` produces from the committed results files now;
* the selection names exactly one candidate, or ``--record-no-candidate`` is given and it names none
  (``evals/rules.json`` ``process.if_no_candidate_passes``: that is a valid freeze outcome). A tie is never frozen;
* ``evals/rules.json`` is frozen and its content hash matches. With ``--record-no-candidate`` an unfrozen rules
  file is recorded as it is, and the manifest then says the final audit is not allowed;
* the test split has not been scored (no ``final_audit.json``), and no manifest exists yet for that date.

Nothing here runs a model, scores anything or reads the test split. The final audit (FREEZE.md section 3) is a
person's job; this script only gives it a manifest to check against. Hashes are sha256 over the file's bytes with
CRLF turned into LF, so a Windows checkout with ``core.autocrlf`` verifies the same manifest as Linux.

Exit codes: 0 ready / written / verified / up to date; 1 a measured failure (a hash changed, a stale block);
2 not ready, or nothing to verify.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Sequence

from evals.bench import rules as BR

from . import select_candidate as S
from .predict import REPO

SCHEMA = "autodocs-flywheel-freeze/1"
DEFAULT_DATE = "2026-11-24"  # epic KAN-12 due date, evals/FREEZE.md
HASH_METHOD = "sha256 of the file's bytes with CRLF normalised to LF"
FREEZE_DIR = Path("evals/results/freeze")
DOC = Path("evals/FREEZE.md")
CANDIDATE_JSON = Path("evals/results/flywheel/candidate.json")
RULES_JSON = Path("evals/rules.json")
FINAL_AUDIT = FREEZE_DIR / "final_audit.json"
BEGIN = "<!-- freeze-manifest:begin (python -m evals.flywheel.freeze --write) -->"
END = "<!-- freeze-manifest:end -->"
UNSET = "`UNSET`"
SELECTION_WHY = ("the selection record (KAN-68), hashed without its `audit` block, which the final audit updates")

# The measuring apparatus and the claim (evals/FREEZE.md section 1). The first seven rows are the table KAN-65
# wrote; the rest are files that decide the same numbers and were not in it.
HASHED_FILES: tuple[tuple[str, str], ...] = (
    ("understanding/tagging/score.py", "the scorer"),
    ("understanding/tagging/data/labels_v1.jsonl", "the gold labels"),
    ("understanding/tagging/data/split_v1.json", "dev/test membership"),
    ("understanding/tagging/model1_prompt.py", "train/serve prompt parity"),
    ("evals/rules.json", "benchmark pass rules (KAN-64)"),
    ("runtime/eval/routing_test_set.jsonl", "routing evaluation inputs"),
    ("evals/flywheel/tests/test_flywheel_acceptance.py", "the acceptance rules F1–F8"),
    ("understanding/tagging/model1_schema.py", "the schema the model's output is constrained to"),
    ("evals/bench/rules.py", "the code that applies the pass rules"),
    ("evals/flywheel/select_candidate.py", "the selection rule as code"),
)
# candidate.json is not in the list above: the final audit flips its ``audit.test_split_scored`` (FREEZE.md section
# 3 step 6), so its bytes change on purpose. Everything else in it is covered by ``selection_hash``.


class FreezeError(Exception):
    """The freeze cannot be written, or a manifest cannot be read."""


# --------------------------------------------------------------------------- #
# hashing and git
# --------------------------------------------------------------------------- #


def normalise(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(normalise(data)).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def _git(repo: Path, *args: str) -> tuple[int, bytes]:
    try:
        p = subprocess.run(["git", *args], cwd=str(repo), capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:  # git missing, not a checkout
        return 127, str(e).encode()
    return p.returncode, p.stdout if p.returncode == 0 else p.stderr


def git_head(repo: Path) -> str | None:
    code, out = _git(repo, "rev-parse", "HEAD")
    return out.decode().strip() if code == 0 else None


def git_dirty(repo: Path) -> list[str] | None:
    """Changed or untracked paths, or None when this is not a git checkout."""
    code, out = _git(repo, "status", "--porcelain")
    if code != 0:
        return None
    return [line[3:] for line in out.decode().splitlines() if line.strip()]


# --------------------------------------------------------------------------- #
# what is hashed
# --------------------------------------------------------------------------- #


def selection_hash(sel: dict) -> str:
    """sha256 of candidate.json's canonical JSON without its ``audit`` block."""
    body = {k: v for k, v in sel.items() if k != "audit"}
    return hashlib.sha256(BR.canonical_json(body).encode("utf-8")).hexdigest()


def hashed_paths(sel: dict) -> list[tuple[str, str]]:
    """The fixed list, plus the chosen candidate's own config and results file."""
    out = list(HASHED_FILES)
    c = sel.get("candidate")
    if c:
        out.append((c["config_path"], "the candidate's training config"))
        out.append((c["results_file"], "the candidate's dev results"))
    return out


def hash_table(repo: Path, sel: dict) -> tuple[list[dict], list[str]]:
    rows, missing = [], []
    for rel, why in hashed_paths(sel):
        path = repo / rel
        if not path.is_file():
            missing.append(rel)
            continue
        rows.append({"path": rel, "sha256": sha256_file(path), "why": why})
    return rows, missing


# --------------------------------------------------------------------------- #
# readiness
# --------------------------------------------------------------------------- #


def rules_state(repo: Path, rs: BR.RuleSet) -> dict:
    """Version, hash and freeze state of rules.json. ``problem`` is set when a frozen file does not check out."""
    state: dict[str, Any] = {"path": RULES_JSON.as_posix(), "version": rs.version, "frozen": rs.frozen,
                             "content_hash": BR.content_hash(rs.doc), "frozen_at": rs.freeze.get("at_commit"),
                             "frozen_on": rs.freeze.get("on"), "signed_off_by": list(rs.freeze.get("signed_off_by") or []),
                             "ancestry": "n/a", "problem": None, "margins": {}}
    for name in ("tags.mean_macro_f1.margin", "tags.field_macro_f1.margin"):
        slot = rs.parameters.get(name)
        state["margins"][name] = None if slot is None or BR.is_unset(slot) else slot.get("value")
    if rs.frozen:
        try:
            state["ancestry"] = BR.verify_freeze(rs, repo_root=repo)["ancestry"]
        except BR.RulesError as e:
            state["problem"] = str(e).splitlines()[0]
    return state


def readiness(repo: Path, sel: dict, rs: BR.RuleSet, *, date: str, sel_stale: bool = False,
              record_no_candidate: bool = False) -> list[str]:
    """Every reason the freeze cannot be written now. An empty list means ``--write`` will go ahead."""
    why = []
    dirty = git_dirty(repo)
    if dirty is None or git_head(repo) is None:
        why.append("not a git checkout with a commit: there is no freeze commit to record")
    elif dirty:
        shown = ", ".join(dirty[:5]) + (f" and {len(dirty) - 5} more" if len(dirty) > 5 else "")
        why.append(f"the working tree is not clean ({shown}): commit or remove these first")
    if sel_stale:
        why.append("candidate.json is out of date: run python -m evals.flywheel.select_candidate --write and commit")

    outcome = sel.get("outcome")
    if outcome == "tie":
        why.append("the selection is a tie: the team decides and records it in evals/flywheel/DECISIONS.md first")
    elif outcome == "no-eligible-candidate":
        if not record_no_candidate:
            why.append("no candidate is chosen (KAN-68). That is a valid outcome, but it is only frozen on purpose: "
                       "pass --record-no-candidate")
    elif outcome != "chosen" or not sel.get("candidate"):
        why.append(f"candidate.json has outcome {outcome!r}, which this script does not know")
    if sel.get("split") != "dev":
        why.append(f"the selection was made on split {sel.get('split')!r}, not dev")

    rules = rules_state(repo, rs)
    if rules["problem"]:
        why.append(f"evals/rules.json: {rules['problem']}")
    elif not rs.frozen and not (outcome == "no-eligible-candidate" and record_no_candidate):
        why.append(f"evals/rules.json ({rs.version}) is not frozen (KAN-64): a candidate cannot be audited "
                   "against rules that can still change")
    if sel.get("audit", {}).get("test_split_scored") or (repo / FINAL_AUDIT).is_file():
        why.append(f"{FINAL_AUDIT.as_posix()} exists: the test split was already scored, so nothing can be frozen "
                   "ahead of it any more")
    _, missing = hash_table(repo, sel)
    why += [f"{m} is missing, so it cannot be hashed" for m in missing]
    if manifest_path(repo, date).is_file():
        why.append(f"{manifest_path(repo, date).relative_to(repo).as_posix()} already exists: a freeze is never "
                   "overwritten. A change after it goes in evals/FREEZE.md section 6")
    return why


# --------------------------------------------------------------------------- #
# the manifest
# --------------------------------------------------------------------------- #


def manifest_path(repo: Path, date: str) -> Path:
    return repo / FREEZE_DIR / f"freeze-{date}.json"


def latest_manifest(repo: Path) -> Path | None:
    found = sorted((repo / FREEZE_DIR).glob("freeze-*.json"))
    return found[-1] if found else None


def build(repo: Path, sel: dict, rs: BR.RuleSet, *, date: str, now: dt.datetime | None = None) -> dict:
    """The manifest for the tree as it is now. Call ``readiness`` first; this does not re-check it."""
    now = now or dt.datetime.now(dt.timezone.utc)
    files, missing = hash_table(repo, sel)
    if missing:
        raise FreezeError(f"cannot hash: {', '.join(missing)}")
    rules = rules_state(repo, rs)
    rules.pop("problem")
    outcome = sel["outcome"]
    blockers = []
    if outcome != "chosen":
        blockers.append("no candidate is chosen, so there is nothing to score on the test split")
    if not rs.frozen:
        blockers.append("evals/rules.json is not frozen, and bench.rules.guard_split refuses the test split without it")
    return {
        "schema": SCHEMA,
        "freeze": {"date": date, "commit": git_head(repo), "tree_clean": True,
                   "timestamp_utc": now.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                   "tag": f"candidate-freeze-{date}",
                   "tag_note": "the tag is created by a person after the freeze commit is on main"},
        "outcome": outcome,
        "candidate": sel.get("candidate"),
        "selection": {"path": CANDIDATE_JSON.as_posix(), "content_hash": selection_hash(sel),
                      "content_hash_covers": "candidate.json without its audit block, as canonical JSON",
                      "rule": sel.get("selection_rule"), "split": sel.get("split"),
                      "runs_compared": [r["run_id"] for r in sel.get("runs_compared", [])],
                      "reasons": sel.get("reasons", []),
                      "floor_candidate": sel.get("gate", {}).get("floor_candidate"),
                      "floor_dev": sel.get("gate", {}).get("floor_dev")},
        "rules": rules,
        "hash_method": HASH_METHOD,
        "hashed_files": files,
        "audit": {"allowed": not blockers, "not_allowed_because": blockers,
                  "test_split_scored": False, "final_audit_path": FINAL_AUDIT.as_posix(),
                  "owner": None, "owner_note": "a person, not an agent (evals/FREEZE.md section 3)"},
    }


def dump(manifest: dict) -> str:
    return json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def load_manifest(path: Path) -> dict:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise FreezeError(f"cannot read {path}: {e}") from None
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA or not isinstance(doc.get("hashed_files"), list):
        raise FreezeError(f"{path} is not a freeze manifest ({SCHEMA})")
    return doc


# --------------------------------------------------------------------------- #
# verify
# --------------------------------------------------------------------------- #


def verify(repo: Path, manifest: dict) -> dict:
    """Compare the manifest with the working tree, and with the freeze commit when git has it.

    ``changed`` lists every file whose bytes differ from the manifest, in the tree or at the freeze commit;
    ``missing`` every file that is gone. ``ancestry`` is ok / failed / unverified, as in ``bench.rules``: a shallow
    clone or an export cannot prove the history, and that is reported, never passed.
    """
    changed, missing = [], []
    commit = manifest.get("freeze", {}).get("commit")
    have_commit = bool(commit) and _git(repo, "cat-file", "-e", f"{commit}^{{commit}}")[0] == 0
    for row in manifest["hashed_files"]:
        rel, want = row["path"], row["sha256"]
        path = repo / rel
        if not path.is_file():
            missing.append(rel)
        elif sha256_file(path) != want:
            changed.append(f"{rel} (working tree)")
        if have_commit:
            code, blob = _git(repo, "show", f"{commit}:{rel}")
            if code != 0:
                changed.append(f"{rel} (not in the freeze commit {commit[:12]})")
            elif sha256_bytes(blob) != want:
                changed.append(f"{rel} (differs from the freeze commit {commit[:12]})")
    want = manifest.get("selection", {}).get("content_hash")
    if want:
        rel = manifest["selection"].get("path", CANDIDATE_JSON.as_posix())
        try:
            if selection_hash(json.loads((repo / rel).read_text(encoding="utf-8"))) != want:
                changed.append(f"{rel} (the selection differs; its audit block is not compared)")
        except OSError:
            missing.append(rel)
        except (ValueError, AttributeError):
            changed.append(f"{rel} (no longer a selection record)")
    if not have_commit:
        ancestry = "unverified"
    elif _git(repo, "merge-base", "--is-ancestor", commit, "HEAD")[0] == 0:
        ancestry = "ok"
    else:
        ancestry = "failed"
    audit_file = (repo / manifest.get("audit", {}).get("final_audit_path", FINAL_AUDIT.as_posix())).is_file()
    return {"ok": not changed and not missing and ancestry != "failed", "changed": changed, "missing": missing,
            "ancestry": ancestry, "freeze_commit": commit, "files_checked": len(manifest["hashed_files"]) + bool(want),
            "final_audit_exists": audit_file}


# --------------------------------------------------------------------------- #
# the block in evals/FREEZE.md
# --------------------------------------------------------------------------- #


def _v(x: Any) -> str:
    if x is None or x == "" or x == []:
        return UNSET
    if isinstance(x, float):
        return f"{x:.4f}".rstrip("0").rstrip(".")
    return f"`{x}`"


def render(manifest: dict | None, manifest_rel: str | None = None) -> str:
    """Section 2 of evals/FREEZE.md. With no manifest every value is UNSET, which is the state before the freeze."""
    m = manifest or {}
    fz, c, sel, rules = m.get("freeze", {}), m.get("candidate") or {}, m.get("selection", {}), m.get("rules", {})
    frozen = bool(manifest)
    none_chosen = frozen and not c
    cand = (lambda x: "none chosen" if none_chosen else _v(x))
    if not frozen:
        head = "Nothing is frozen yet: no manifest exists under `evals/results/freeze/`."
    else:
        head = (f"Frozen. Manifest: [`{manifest_rel}`](../{manifest_rel}). Outcome: "
                + (f"candidate `{c['id']}`." if c else "**no candidate chosen**.")
                + (" The final audit is allowed." if m["audit"]["allowed"] else
                   " **The final audit is not allowed:** " + "; ".join(m["audit"]["not_allowed_because"]) + "."))
    margins = rules.get("margins", {})
    margin = (UNSET if not frozen else
              f"mean {_v(margins.get('tags.mean_macro_f1.margin'))}, per field "
              f"{_v(margins.get('tags.field_macro_f1.margin'))}")
    rules_cell = (UNSET if not frozen else
                  f"{_v(rules.get('version'))}, frozen: {'yes' if rules.get('frozen') else '**no**'}, "
                  f"content hash {_v((rules.get('content_hash') or '')[:12])}")
    floor = sel.get("floor_dev") or {}
    dev =(c.get("dev_score") or {}).get("mean_macro_f1")
    rule = sel.get("rule") or {}
    lines = [head, "", "| Item | Value | Source |", "|---|---|---|",
             f"| Freeze commit | {_v(fz.get('commit'))} | git HEAD at freeze time; tree must be clean |",
             f"| Git tag | `candidate-freeze-{fz.get('date', DEFAULT_DATE)}` (created by Jack after the PR merges; "
             "this script does not create it) | by hand |",
             f"| Freeze timestamp (UTC) | {_v(fz.get('timestamp_utc'))} | `freeze.py` |",
             f"| Candidate id | {cand(c.get('id'))} | `results/flywheel/candidate.json` |",
             f"| Base model | {cand(c.get('base'))} | ditto |",
             f"| Adapter location | {cand(c.get('adapter_hf_id'))} | ditto (Hugging Face repo) |",
             f"| Training config hash | {cand(c.get('config_sha256'))} | ditto |",
             f"| Dataset hash | {cand(c.get('dataset_manifest_sha256'))} | ditto |",
             f"| Selection rule version | {_v(rule.get('version'))} | `docs/KAN-12-flywheel.md` section 14, dated "
             "**before** the final runs |",
             f"| Selection margin (D-MARGIN) | {margin} | `rules.json` `tags.mean_macro_f1.margin` and "
             "`tags.field_macro_f1.margin` (design section 14.2) |",
             f"| Rules file | {rules_cell} | `rules.json` |",
             f"| Runs compared | {_v(', '.join(sel.get('runs_compared', [])))} | `results/flywheel/candidate.json` |",
             f"| Dev score of the candidate | {cand(dev)} | ditto |",
             f"| Rule-baseline dev floor | {_v(floor.get('tags.mean_macro_f1'))} | `rules.json` "
             "`floor.model1.rule_v1.source` (design section 14.2) |",
             "", "### Hashed files (content hashes recorded, never edited after the freeze)", "",
             f"Hash: {HASH_METHOD}.", "", "| Path | Hash | Why it is in the manifest |", "|---|---|---|"]
    if frozen:
        lines += [f"| `{r['path']}` | `{r['sha256']}` | {r['why']} |" for r in m["hashed_files"]]
        lines.append(f"| `{sel.get('path')}` | `{sel.get('content_hash')}` | {SELECTION_WHY} |")
    else:
        lines += [f"| `{rel}` | {UNSET} | {why} |" for rel, why in HASHED_FILES]
        lines.append(f"| the candidate's config and results file | {UNSET} | added when a candidate is chosen |")
        lines.append(f"| `{CANDIDATE_JSON.as_posix()}` | {UNSET} | {SELECTION_WHY} |")
    return "\n".join(lines) + "\n"


def splice(text: str, block: str) -> str:
    if BEGIN not in text or END not in text:
        raise FreezeError(f"FREEZE.md has no manifest markers ({BEGIN} ... {END})")
    head, rest = text.split(BEGIN, 1)
    _, tail = rest.split(END, 1)
    return f"{head}{BEGIN}\n{block}{END}{tail}"


def block_for(repo: Path) -> str:
    path = latest_manifest(repo)
    if path is None:
        return render(None)
    return render(load_manifest(path), path.relative_to(repo).as_posix())


def doc_is_current(repo: Path) -> bool:
    text = (repo / DOC).read_text(encoding="utf-8").replace("\r\n", "\n") if (repo / DOC).is_file() else ""
    return BEGIN in text and splice(text, block_for(repo)) == text


# --------------------------------------------------------------------------- #
# command line
# --------------------------------------------------------------------------- #


def _current_selection(repo: Path) -> tuple[dict, bool]:
    """The committed candidate.json, and whether it differs from what the rule produces now."""
    path = repo / CANDIDATE_JSON
    if not path.is_file():
        raise FreezeError(f"{CANDIDATE_JSON.as_posix()} does not exist: KAN-68's selection has not been written")
    sel = json.loads(path.read_text(encoding="utf-8"))
    stale = repo == REPO and sel != S.select()
    return sel, stale


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m evals.flywheel.freeze", description=__doc__.split("\n\n")[0])
    g = p.add_mutually_exclusive_group()
    g.add_argument("--write", action="store_true", help="write the manifest and the block in evals/FREEZE.md")
    g.add_argument("--verify", action="store_true", help="recompute every hash against the manifest")
    g.add_argument("--check", action="store_true", help="exit 1 if the block in evals/FREEZE.md is out of date")
    p.add_argument("--date", default=DEFAULT_DATE, help=f"the freeze date in the file name (default {DEFAULT_DATE})")
    p.add_argument("--record-no-candidate", action="store_true",
                   help="freeze the outcome 'no candidate chosen' (only with --write)")
    p.add_argument("--manifest", type=Path, default=None, help="with --verify: the manifest to check (default: newest)")
    p.add_argument("--repo", type=Path, default=REPO, help=argparse.SUPPRESS)
    a = p.parse_args(argv)
    repo = a.repo.resolve()
    try:
        dt.date.fromisoformat(a.date)
    except ValueError:
        p.error(f"--date must be YYYY-MM-DD, got {a.date!r}")

    try:
        if a.check:
            if doc_is_current(repo):
                return 0
            print("out of date: evals/FREEZE.md section 2 does not match the manifest "
                  "(or its absence); run python -m evals.flywheel.freeze --write, or restore the block",
                  file=sys.stderr)
            return 1

        if a.verify:
            path = a.manifest or latest_manifest(repo)
            if path is None:
                print("nothing to verify: no manifest under evals/results/freeze/ (nothing is frozen yet)")
                return 2
            out = verify(repo, load_manifest(path))
            print(f"manifest: {path}")
            print(f"freeze commit: {out['freeze_commit']} (ancestry: {out['ancestry']})")
            print(f"files checked: {out['files_checked']}; final audit file exists: {out['final_audit_exists']}")
            for rel in out["missing"]:
                print(f"MISSING  {rel}")
            for rel in out["changed"]:
                print(f"CHANGED  {rel}")
            if out["ancestry"] == "failed":
                print("FAILED   the freeze commit is not an ancestor of HEAD")
            print("verified: nothing in the manifest has changed" if out["ok"] else
                  "NOT VERIFIED: the audit number is not valid against this tree (evals/FREEZE.md section 6)")
            return 0 if out["ok"] else 1

        sel, stale = _current_selection(repo)
        rs = BR.load_rules(repo / RULES_JSON, require_complete=False)
        why = readiness(repo, sel, rs, date=a.date, sel_stale=stale, record_no_candidate=a.record_no_candidate)
        if not a.write:
            print(f"Freeze readiness for {a.date} (nothing is written without --write):")
            print(f"  selection outcome: {sel.get('outcome')}"
                  + (f", candidate {sel['candidate']['id']}" if sel.get("candidate") else ""))
            print(f"  rules: {rs.version}, frozen: {'yes' if rs.frozen else 'no'}")
            for w in why:
                print(f"  - not ready: {w}")
            print("  ready: --write will record the freeze" if not why else f"  {len(why)} thing(s) to settle first")
            return 0 if not why else 2
        if why:
            print("cannot freeze:", file=sys.stderr)
            for w in why:
                print(f"  - {w}", file=sys.stderr)
            return 2
        manifest = build(repo, sel, rs, date=a.date)
        out = manifest_path(repo, a.date)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(dump(manifest), encoding="utf-8", newline="\n")
        doc = repo / DOC
        text = doc.read_text(encoding="utf-8").replace("\r\n", "\n")
        doc.write_text(splice(text, render(manifest, out.relative_to(repo).as_posix())), encoding="utf-8", newline="\n")
        print(f"wrote {out.relative_to(repo).as_posix()} and section 2 of {DOC.as_posix()}")
        print(f"next: commit both files, then tag the freeze commit as {manifest['freeze']['tag']}")
        return 0
    except (FreezeError, BR.RulesError) as e:
        print(f"freeze: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
