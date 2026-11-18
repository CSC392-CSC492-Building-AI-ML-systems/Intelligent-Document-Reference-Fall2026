"""Apply the KAN-68 selection rule to ``evals/results/flywheel/*.json`` and record the outcome.

    python -m evals.flywheel.select_candidate            # print the outcome; writes nothing
    python -m evals.flywheel.select_candidate --write    # write candidate.json and the block in CANDIDATE.md
    python -m evals.flywheel.select_candidate --check    # exit 1 if the committed files are out of date

The rule is ``selection-v1`` in docs/KAN-12-flywheel.md section 14, written before any run that counts was scored.
In short: only completed, counting, non-smoke runs on real dev data are eligible (S1); they must pass the tag dev
rules of ``evals/rules.json`` against the rule-tagger floor (S2), which needs that file frozen with its margins and
floor recorded; the highest mean macro-F1 wins and a tie goes to the team (S3); no candidate is a valid outcome
(S4). Nothing here runs a model or scores anything, and the test split is never read (S5).

Exit codes without ``--check``: 0 a candidate is chosen, 1 a tie the team must decide, 2 no eligible candidate.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from evals.bench import rules as BR

from . import config as C
from . import results as R
from .predict import REPO

SCHEMA = "autodocs-flywheel-candidate/1"
RULE = {"version": "selection-v1", "written": "2026-11-18", "doc": "docs/KAN-12-flywheel.md section 14"}
RESULTS_DIR = REPO / "evals" / "results" / "flywheel"
CONFIGS_DIR = REPO / "evals" / "flywheel" / "configs"
RULES_PATH = REPO / "evals" / "rules.json"
OUT_JSON = RESULTS_DIR / "candidate.json"
DOC = REPO / "evals" / "flywheel" / "CANDIDATE.md"
FINAL_AUDIT = REPO / "evals" / "results" / "freeze" / "final_audit.json"
# Dev numbers already committed by KAN-38 (Richelle). Shown as context; the gate never reads them.
TAGGING_RESULTS = REPO / "understanding" / "tagging" / "results"
BEGIN = "<!-- candidate-selection:begin (python -m evals.flywheel.select_candidate --write) -->"
END = "<!-- candidate-selection:end -->"

SCORER = "understanding.tagging.score"
FIELDS = ("tool", "result", "mistake")
FLOOR_ID = "model1.rule_v1"
MAX_PARAMS = 16_000_000_000
MIN_DPO_PAIRS = 20
MEASURABLE_MARGIN = 0.10  # docs/KAN-12-flywheel.md section 6.2: one dev label flip moves mistake F1 by >= 0.097


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO).as_posix()
    except ValueError:
        return path.name


# --------------------------------------------------------------------------- #
# S1: eligibility
# --------------------------------------------------------------------------- #


def _configs(folder: Path) -> dict[str, tuple[Path, str]]:
    out = {}
    for path in sorted(folder.glob("*.yaml")):
        cfg = C.load(path)
        out[cfg["run_id"]] = (path, C.sha256(cfg))
    return out


def check_run(doc: dict, configs: dict[str, tuple[Path, str]]) -> list[str]:
    """Every S1 line this valid results file fails, in rule order. An empty list means eligible."""
    if doc["status"] != "completed":
        return [f"status {doc['status']}: {doc.get('reason') or 'no reason recorded'}"]
    why = []
    if doc["run_type"] == "cpu-smoke":
        why.append("cpu-smoke run: a plumbing check, never a candidate")
    elif not doc["counts_as_result"]:
        why.append("counts_as_result is false")
    cfg = configs.get(doc["run_id"])
    if cfg is None:
        why.append(f"no config with run_id {doc['run_id']!r} in evals/flywheel/configs/")
    elif cfg[1] != doc["config_sha256"]:
        why.append(f"config_sha256 does not match {cfg[0].name} as committed now")
    if not doc.get("revision"):
        why.append("base model revision is not pinned")
    params = (doc.get("training") or {}).get("total_params")
    if not isinstance(params, int):
        why.append("training.total_params missing, so the 16B limit cannot be checked")
    elif params > MAX_PARAMS:
        why.append(f"{params} parameters is above the 16B limit")
    score = doc.get("score") or {}
    if score.get("scorer") != SCORER:
        why.append(f"scored by {score.get('scorer')!r}, not {SCORER}")
    missing = [f for f in FIELDS if not isinstance(score.get(f"{f}_macro_f1"), (int, float))]
    if missing:
        why.append(f"no macro-F1 for {', '.join(missing)}")
    ds = doc.get("dataset") or {}
    if "synthetic" in (ds.get("redaction_versions") or []):
        why.append("scored on synthetic sessions, not on the real dev split")
    if not ds.get("dev_sha256"):
        why.append("dataset.dev_sha256 missing")
    git = doc.get("git") or {}
    if not git.get("sha") or git.get("dirty") is not False:
        why.append("not trained from a clean, recorded commit (git.dirty must be false)")
    if not (doc.get("adapter") or {}).get("hub_repo"):
        why.append("adapter.hub_repo not set: weights location pending, nothing to hand over")
    if doc["kind"] == "dpo":
        pairs = doc.get("pairs") or {}
        if not pairs.get("n_human_corrected"):
            why.append("DPO pairs are gold-vs-rules bootstrap only (0 human corrections)")
        if (pairs.get("n_used") or 0) < MIN_DPO_PAIRS:
            why.append(f"underpowered: {pairs.get('n_used') or 0} pairs, fewer than {MIN_DPO_PAIRS}")
    if doc["kind"] in ("sft-rationale", "distill"):
        teacher = doc.get("teacher") or {}
        if teacher.get("stand_in") is not False:
            why.append("teacher is a stand-in, not an approved teacher")
    return why


def load_runs(folder: Path, configs: dict[str, tuple[Path, str]]) -> list[dict]:
    """One row per results file: valid or not, eligible or not, with every reason."""
    rows = []
    for f in sorted(folder.glob("*.json")):
        if f.name in R.NON_RUN_FILES:
            continue
        row: dict[str, Any] = {"run_id": f.stem, "file": _rel(f), "file_sha256": _sha256(f)}
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            rows.append({**row, "eligible": False, "reasons": ["not JSON"], "doc": None})
            continue
        bad = R.validate(doc)
        if not bad and doc["run_id"] != f.stem:
            bad = [f"run_id {doc['run_id']!r} does not match the file name"]
        if bad:
            rows.append({**row, "eligible": False, "reasons": [f"invalid results file: {e}" for e in bad], "doc": None})
            continue
        why = check_run(doc, configs)
        rows.append({**row, "eligible": not why, "reasons": why, "doc": doc})
    return rows


# --------------------------------------------------------------------------- #
# S2: the gate from evals/rules.json
# --------------------------------------------------------------------------- #


def _floor_values(rs: BR.RuleSet) -> dict[str, float]:
    """The recorded rule-tagger floor, from the pointer ``<file>#<candidate id>`` in rules.json."""
    spec = next(c for c in rs.floor_candidates if c["candidate_id"] == FLOOR_ID)
    file, _, cid = spec["source"].partition("#")
    doc = json.loads((REPO / file).read_text(encoding="utf-8"))
    runs = doc.get("candidates") if isinstance(doc.get("candidates"), list) else [doc]
    run = next((r for r in runs if r.get("candidate_id") in (cid, FLOOR_ID)), None)
    if run is None:
        raise BR.MissingFloorError(f"{file} has no floor run {cid or FLOOR_ID!r}")
    if run.get("split") != "dev":
        raise BR.MissingFloorError(f"the floor run in {file} is on split {run.get('split')!r}, not dev")
    flat = BR.flatten_metrics(run.get("metrics", {}))
    return {m: v for m, v in flat.items() if m in spec.get("provides", ())}


def gate_state(rs: BR.RuleSet) -> tuple[list[str], dict | None]:
    """Why the gate cannot run yet (empty when it can), and the floor values when it can."""
    blockers = []
    if not rs.frozen:
        blockers.append(f"evals/rules.json ({rs.version}) is not frozen (KAN-64)")
    wanted = {"tags.mean_macro_f1.margin", "tags.field_macro_f1.margin", f"floor.{FLOOR_ID}.source", "floor.measured_on"}
    for _, slot in rs.unset_slots():
        if slot.get("name") in wanted:
            blockers.append(f"rules.json {slot['name']} is unset (owed by {slot.get('supplied_by', '?')})")
    for d in rs.open_decisions():
        if d.get("status") == "open" and d["id"] in ("mistake-enum-or-binary", "dev-set-size"):
            blockers.append(f"rules.json decision {d['id']} is open (owner {d.get('owner', '?')})")
    if blockers:
        return blockers, None
    try:
        return [], _floor_values(rs)
    except (OSError, ValueError, StopIteration, BR.RulesError) as e:
        return [f"the floor run cannot be read: {e}"], None


def _tag_rules(rs: BR.RuleSet) -> BR.RuleSet:
    """The dev rules for tag metrics only: a tag adapter has no model0.* metrics (section 14.2)."""
    return BR.RuleSet(doc=rs.doc, path=rs.path, rules=[r for r in rs.rules if r.metric.startswith("tags.")])


def gate(doc: dict, rs: BR.RuleSet, floor: dict) -> dict:
    s = doc["score"]
    cand = {"candidate_id": doc["run_id"], "split": "dev",
            "metrics": {"tags": {"mean_macro_f1": s["mean_macro_f1"],
                                 **{f"{f}_macro_f1": s[f"{f}_macro_f1"] for f in FIELDS}}}}
    out = BR.evaluate(cand, _tag_rules(rs), split="dev", baseline_values={"floor": floor})
    return {"verdict": out["verdict"],
            "checks": [{k: c[k] for k in ("rule_id", "status", "value", "threshold")} for c in out["checks"]]}


# --------------------------------------------------------------------------- #
# the whole rule
# --------------------------------------------------------------------------- #


def _context() -> dict:
    """Dev numbers already committed under understanding/tagging/results/ (dev only; test is never read)."""
    out = {}
    try:
        b = json.loads((TAGGING_RESULTS / "baseline_v1.json").read_text(encoding="utf-8"))["splits"]["dev"]["rule"]
        out["rule_floor_dev"] = {"source": "understanding/tagging/results/baseline_v1.json splits.dev.rule",
                                 "mean_macro_f1": b["mean_macro_f1"], "n_events": b["n_events"]}
        m = json.loads((TAGGING_RESULTS / "model1_v1.json").read_text(encoding="utf-8"))
        out["prompt_only_model1_dev"] = {
            "source": "understanding/tagging/results/model1_v1.json splits.dev, dev_no_offload_16k",
            "model": m["model"], "mean_macro_f1": m["splits"]["dev"]["mean_macro_f1"],
            "mean_macro_f1_no_offload": m["dev_no_offload_16k"]["mean_macro_f1"],
            "n_events": m["splits"]["dev"]["n_events"]}
    except (OSError, KeyError, ValueError):
        pass
    return out


def select(results: Path = RESULTS_DIR, rules_path: Path = RULES_PATH, configs: Path = CONFIGS_DIR,
           final_audit: Path = FINAL_AUDIT) -> dict:
    rs = BR.load_rules(rules_path, require_complete=False)
    rows = load_runs(results, _configs(configs))
    blockers, floor = gate_state(rs)
    warnings = []
    eligible = [r for r in rows if r["eligible"]]
    devs = {r["doc"]["dataset"]["dev_sha256"] for r in eligible}
    if len(devs) > 1:
        blockers.append(f"eligible runs were scored on {len(devs)} different dev sets (dataset.dev_sha256)")
    gate_runs = floor is not None and not blockers
    if gate_runs:
        mean_margin = rs.parameter("tags.mean_macro_f1.margin")
        if mean_margin < MEASURABLE_MARGIN:
            warnings.append(f"tags.mean_macro_f1.margin {mean_margin} is below {MEASURABLE_MARGIN}, which 9 dev "
                            "labels cannot resolve (docs/KAN-12-flywheel.md section 6.2)")
        for r in eligible:
            r["gate"] = gate(r["doc"], rs, floor)
    passing = [r for r in eligible if (r.get("gate") or {}).get("verdict") == BR.PASS]
    for r in eligible:
        if r.get("gate") and r["gate"]["verdict"] != BR.PASS:
            failed = [c["rule_id"] for c in r["gate"]["checks"] if c["status"] != BR.PASS]
            r["reasons"] = [f"fails the dev gate: {', '.join(failed)}"]

    tol = float(rs.selection.get("tie_tolerance") or 0.0)
    ranked = sorted(passing, key=lambda r: -r["doc"]["score"]["mean_macro_f1"])
    chosen = None
    if not ranked:
        outcome = "no-eligible-candidate"
        if not eligible:
            blockers.insert(0, f"none of the {len(rows)} results files is eligible (S1); reasons per run below")
        elif not gate_runs:
            blockers.insert(0, "eligible runs exist but the dev gate cannot run yet (S2)")
        else:
            blockers.insert(0, "no eligible run passes the dev gate (S2)")
    elif len(ranked) > 1 and abs(ranked[0]["doc"]["score"]["mean_macro_f1"]
                                 - ranked[1]["doc"]["score"]["mean_macro_f1"]) <= tol:
        outcome = "tie"
        blockers.insert(0, f"{ranked[0]['run_id']} and {ranked[1]['run_id']} are tied on tags.mean_macro_f1 within "
                           f"{tol}; the team decides and records it in evals/flywheel/DECISIONS.md (S3)")
    else:
        outcome = "chosen"
        chosen = ranked[0]

    return {
        "schema": SCHEMA,
        "selection_rule": RULE,
        "split": "dev",
        "outcome": outcome,
        "candidate": _candidate(chosen, configs) if chosen else None,
        "reasons": blockers,
        "warnings": warnings,
        "rules": {"path": _rel(rules_path), "version": rs.version, "frozen": rs.frozen,
                  "content_hash": BR.content_hash(rs.doc)},
        "gate": {"floor_candidate": FLOOR_ID, "floor_dev": floor,
                 "rules": [r.id for r in _tag_rules(rs).rules_for("dev") if r.gating]},
        "runs_compared": [_row(r) for r in rows],
        "audit": {"test_split_scored": final_audit.is_file(), "final_audit_path": _rel(final_audit)},
        "context": _context(),
    }


def _row(r: dict) -> dict:
    doc = r["doc"] or {}
    return {"run_id": r["run_id"], "file": r["file"], "file_sha256": r["file_sha256"],
            "kind": doc.get("kind"), "run_type": doc.get("run_type"), "status": doc.get("status"),
            "split": doc.get("split"), "counts_as_result": doc.get("counts_as_result"),
            "mean_macro_f1": (doc.get("score") or {}).get("mean_macro_f1"),
            "eligible": r["eligible"], "gate": r.get("gate"), "reasons": r["reasons"]}


def _candidate(r: dict, configs: Path) -> dict:
    doc = r["doc"]
    cfg = _configs(configs)[doc["run_id"]][0]
    s, ds, ad = doc["score"], doc["dataset"], doc["adapter"]
    return {"id": doc["run_id"], "kind": doc["kind"], "base": doc["base_model"], "base_revision": doc["revision"],
            "adapter_hf_id": ad.get("hub_repo"), "adapter_revision": None, "adapter_sha256": ad.get("sha256"),
            "config_path": _rel(cfg), "config_sha256": doc["config_sha256"],
            "dataset_manifest_sha256": ds.get("manifest_sha256"), "dev_sha256": ds.get("dev_sha256"),
            "results_file": r["file"], "results_sha256": r["file_sha256"], "git_sha": doc["git"]["sha"],
            "dev_score": {"mean_macro_f1": s["mean_macro_f1"], **{f"{f}_macro_f1": s[f"{f}_macro_f1"] for f in FIELDS},
                          "n_events": s.get("n_events")}}


# --------------------------------------------------------------------------- #
# output
# --------------------------------------------------------------------------- #


def _f(x) -> str:
    return f"{x:.3f}" if isinstance(x, (int, float)) and not isinstance(x, bool) else "—"


def render(sel: dict) -> str:
    lines = []
    c = sel["candidate"]
    if c:
        lines.append(f"**Outcome: `{c['id']}` is the candidate** (rule `{sel['selection_rule']['version']}`, dev "
                     f"split). Dev mean macro-F1 {_f(c['dev_score']['mean_macro_f1'])}.")
    elif sel["outcome"] == "tie":
        lines.append("**Outcome: tie. No candidate is chosen; the team decides (S3).**")
    else:
        lines.append(f"**Outcome: no eligible candidate.** Rule `{sel['selection_rule']['version']}`, dev split "
                     "only. Nothing was chosen, and the test split was not scored.")
    lines += ["", "Why:", ""] + [f"- {b}" for b in sel["reasons"]]
    lines += [f"- warning: {w}" for w in sel["warnings"]]
    lines += ["", "| run | kind | type | status | counts | dev mean F1 | eligible | reasons |",
              "|---|---|---|---|---|---|---|---|"]
    for r in sel["runs_compared"]:
        why = "; ".join(r["reasons"]).replace("|", "/") or "—"
        typ = "smoke" if r["run_type"] == "cpu-smoke" else (r["run_type"] or "—")
        counts = {True: "yes", False: "no"}.get(r["counts_as_result"], "—")
        lines.append(f"| `{r['run_id']}` | {r['kind'] or '—'} | {typ} | {r['status'] or 'invalid'} | {counts} | "
                     f"{_f(r['mean_macro_f1'])} | {'yes' if r['eligible'] else 'no'} | {why} |")
    rules = sel["rules"]
    lines += ["", f"Gate: `{rules['path']}` version `{rules['version']}`, frozen: "
                  f"{'yes' if rules['frozen'] else 'no'}, content hash `{rules['content_hash'][:12]}`. "
                  f"Floor `{sel['gate']['floor_candidate']}` on dev: "
                  + (", ".join(f"{k} {_f(v)}" for k, v in sorted(sel["gate"]["floor_dev"].items()))
                     if sel["gate"]["floor_dev"] else "not recorded in rules.json yet") + "."]
    ctx = sel["context"]
    if ctx:
        lines += ["", "Context only (committed dev numbers; the gate does not read them):", ""]
        if "rule_floor_dev" in ctx:
            x = ctx["rule_floor_dev"]
            lines.append(f"- rule tagger, dev mean macro-F1 {x['mean_macro_f1']} on {x['n_events']} events "
                         f"(`{x['source']}`)")
        if "prompt_only_model1_dev" in ctx:
            x = ctx["prompt_only_model1_dev"]
            lines.append(f"- prompt-only Model 1 (`{x['model']}`), dev mean macro-F1 {x['mean_macro_f1']} "
                         f"(CPU offload) / {x['mean_macro_f1_no_offload']} (no offload) on {x['n_events']} "
                         f"events (`{x['source']}`)")
    lines += ["", f"Test split scored: {'yes' if sel['audit']['test_split_scored'] else 'no'} "
                  f"(`{sel['audit']['final_audit_path']}` is written once, by the KAN-118 final audit)."]
    return "\n".join(lines) + "\n"


def dump(sel: dict) -> str:
    return json.dumps(sel, indent=2, sort_keys=True) + "\n"


def splice(text: str, block: str) -> str:
    if BEGIN not in text or END not in text:
        raise ValueError(f"CANDIDATE.md has no selection markers ({BEGIN} ... {END})")
    head, rest = text.split(BEGIN, 1)
    _, tail = rest.split(END, 1)
    return f"{head}{BEGIN}\n{block}{END}{tail}"


EXIT = {"chosen": 0, "tie": 1, "no-eligible-candidate": 2}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m evals.flywheel.select_candidate", description=__doc__.split("\n\n")[0])
    g = p.add_mutually_exclusive_group()
    g.add_argument("--write", action="store_true", help="write candidate.json and the block in CANDIDATE.md")
    g.add_argument("--check", action="store_true", help="exit 1 if candidate.json or CANDIDATE.md is out of date")
    p.add_argument("--results", type=Path, default=RESULTS_DIR, help=argparse.SUPPRESS)
    p.add_argument("--rules", type=Path, default=RULES_PATH, help=argparse.SUPPRESS)
    p.add_argument("--configs", type=Path, default=CONFIGS_DIR, help=argparse.SUPPRESS)
    p.add_argument("--out-json", type=Path, default=None, help=argparse.SUPPRESS)
    p.add_argument("--doc", type=Path, default=DOC, help=argparse.SUPPRESS)
    p.add_argument("--final-audit", type=Path, default=FINAL_AUDIT, help=argparse.SUPPRESS)
    a = p.parse_args(argv)
    out_json = a.out_json or a.results / "candidate.json"
    sel = select(a.results, a.rules, a.configs, a.final_audit)
    block = render(sel)
    if a.check:
        stale = []
        if not out_json.is_file() or out_json.read_text(encoding="utf-8") != dump(sel):
            stale.append(out_json.name)
        text = a.doc.read_text(encoding="utf-8") if a.doc.is_file() else ""
        if BEGIN not in text or splice(text, block) != text:
            stale.append(a.doc.name)
        if stale:
            print(f"out of date: {', '.join(stale)}; run python -m evals.flywheel.select_candidate --write",
                  file=sys.stderr)
            return 1
        return 0
    sys.stdout.write(block)
    if a.write:
        out_json.write_text(dump(sel), encoding="utf-8")
        a.doc.write_text(splice(a.doc.read_text(encoding="utf-8"), block), encoding="utf-8")
    return EXIT[sel["outcome"]]


if __name__ == "__main__":
    sys.exit(main())
