"""Compare candidate models on one split against the frozen pass rules (KAN-64).

    python -m evals.bench compare --rules evals/rules.json \
        --candidate runs/floor/dev.json --candidate runs/prompt-v4/dev.json \
        --split dev --out-md evals/results/dev_comparison.md \
        --out-json evals/results/dev_comparison.json

A harness run becomes a candidate file with ``python -m evals.bench run ... --candidate-out``
(``evals.bench.candidate``).

Input is **metrics only**: one small JSON per candidate (the contract is in
``evals/results/README.md``). No recording text, no predictions, no prompts reach
this script, so its output is safe to commit and to publish in a PR.

Two modes, and the mode is not a matter of taste:

* ``gate``   - the rules file is frozen and complete, so every gated rule is
  resolved and each candidate gets a pass or a fail, and a candidate is
  recommended. This is what the Nov 24 freeze needs.
* ``report`` - the rules file still has unset thresholds. The table then shows
  values and deltas from the floor **and nothing else**: no pass marks, no
  recommendation. Seeing the numbers must not be a way to pick the thresholds
  afterwards, so report mode says so on the page.

The test split is refused unless ``--final-audit`` is given *and* the rules are
frozen (``evals.bench.rules.guard_split``).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from . import rules as R

log = logging.getLogger(__name__)

REPORT_SCHEMA = "autodocs-bench-comparison/1"

#: The only keys a candidate metrics file may carry. Anything else is rejected so
#: recording text cannot be smuggled into a committed results file.
CANDIDATE_KEYS = {
    "candidate_id",
    "kind",
    "split",
    "metrics",
    "n_sessions",
    "n_events",
    "gold_sha256",
    "predictions_sha256",
    "missing_sessions",
    "provides_baseline",
    "provenance",
    "fixture",
    "notes",
}


class CandidateError(R.RulesError):
    """A candidate metrics file does not match the contract."""


def validate_candidate(doc: Mapping, where: str = "<candidate>") -> dict:
    unknown = set(doc) - CANDIDATE_KEYS
    if unknown:
        raise CandidateError(
            f"{where}: unexpected keys {sorted(unknown)}. A candidate file carries metrics and "
            "provenance only; recording text must never appear in evals/results/."
        )
    for key in ("candidate_id", "split"):
        if not isinstance(doc.get(key), str) or not doc[key]:
            raise CandidateError(f"{where}: {key!r} must be a non-empty string")
    if not isinstance(doc.get("metrics"), Mapping) or not doc["metrics"]:
        raise CandidateError(f"{where}: 'metrics' must be a non-empty object")
    flat = R.flatten_metrics(doc["metrics"])
    if not flat:
        raise CandidateError(f"{where}: 'metrics' has no numeric leaves")
    return dict(doc)


def load_candidate(path: str | Path) -> dict:
    p = Path(path)
    return validate_candidate(json.loads(p.read_text(encoding="utf-8")), str(p))


def baseline_values(candidates: Sequence[Mapping], rs: R.RuleSet) -> dict[str, dict[str, float]]:
    """Collect the baseline runs the rules refer to, out of the candidates themselves.

    The floor candidate is named in ``rules.json`` (``floor.candidate_id``). Any
    other baseline (the batch run that KAN-44's streaming rule compares against)
    declares itself with ``provides_baseline``.
    """
    out: dict[str, dict[str, float]] = {}
    by_id = {c["candidate_id"]: c for c in candidates}
    floor: dict[str, float] = {}
    for spec in rs.floor_candidates:
        run = by_id.get(spec["candidate_id"])
        if run is None:
            continue
        flat = R.flatten_metrics(run.get("metrics", {}))
        # A floor candidate only floors the metrics it declares, so a rule tagger
        # cannot accidentally become the baseline for Model 0 boundaries.
        floor.update({m: v for m, v in flat.items() if m in spec.get("provides", ())})
    if floor:
        out["floor"] = floor
    for c in candidates:
        if c.get("provides_baseline"):
            out[c["provides_baseline"]] = R.flatten_metrics(c.get("metrics", {}))
    return out


def _gated_metrics(rs: R.RuleSet, split: str, *, final_audit: bool) -> list[str]:
    seen: list[str] = []
    for rule in rs.rules_for(split, gating_only=True):
        if rule.final_audit_only and not final_audit:
            continue
        if rule.metric not in seen:
            seen.append(rule.metric)
    return seen


def compare(
    candidates: Sequence[Mapping],
    rs: R.RuleSet,
    *,
    split: str = "dev",
    final_audit: bool = False,
    mode: str = "auto",
    now: str | None = None,
) -> dict:
    """Build the comparison report for one split."""
    R.guard_split(rs, split, final_audit=final_audit)
    if not candidates:
        raise CandidateError("no candidates to compare")

    readiness = rs.freeze_readiness()
    if mode == "auto":
        mode = "gate" if (rs.frozen and not readiness) else "report"
    if mode not in ("gate", "report"):
        raise ValueError(f"unknown mode {mode!r}")
    if mode == "gate" and (readiness or not rs.frozen):
        raise R.UnsetThresholdError(
            "cannot gate: the rules file is not a frozen, complete set of pass rules.\n  - "
            + "\n  - ".join(readiness or ["freeze.frozen is false"])
            + "\n  Agree the numbers, freeze the file, then re-run. Report mode shows the deltas "
            "without pass marks in the meantime."
        )

    ids = [c["candidate_id"] for c in candidates]
    if len(set(ids)) != len(ids):
        raise CandidateError(f"duplicate candidate ids: {sorted(ids)}")
    for c in candidates:
        if c["split"] != split:
            raise CandidateError(
                f"candidate {c['candidate_id']!r} was scored on {c['split']!r}, not {split!r}"
            )

    warnings: list[str] = []
    _check_same_gold(candidates, warnings)
    bases = baseline_values(candidates, rs)
    floor_ids = rs.floor_candidate_ids
    metrics = _gated_metrics(rs, split, final_audit=final_audit)
    missing_floors = [
        fid for fid in floor_ids if fid not in {c["candidate_id"] for c in candidates}
    ]
    if missing_floors:
        warnings.append(
            f"floor run(s) {missing_floors} are not among the candidates; their floor deltas and "
            "floor-relative rules cannot be resolved"
        )

    rows: list[dict] = []
    for c in candidates:
        flat = R.flatten_metrics(c.get("metrics", {}))
        row: dict[str, Any] = {
            "candidate_id": c["candidate_id"],
            "kind": c.get("kind", "unknown"),
            "is_floor": c["candidate_id"] in floor_ids,
            "n_sessions": c.get("n_sessions"),
            "n_events": c.get("n_events"),
            "predictions_sha256": c.get("predictions_sha256"),
            "missing_sessions": list(c.get("missing_sessions", ())),
            "fixture": bool(c.get("fixture", False)),
            "values": {m: flat.get(m) for m in metrics},
            "floor_delta": {
                m: (None if flat.get(m) is None or bases.get("floor", {}).get(m) is None
                    else round(flat[m] - bases["floor"][m], 4))
                for m in metrics
            },
        }
        if mode == "gate":
            result = R.evaluate(
                c, rs, split=split, baseline_values=bases, final_audit=final_audit
            )
            # A floor run is the baseline, not a contender: it cannot beat itself
            # by a margin, and it has no reason to produce the other model's
            # metrics. Its row shows the checks but never a pass/fail verdict.
            row["verdict"] = "baseline" if row["is_floor"] else result["verdict"]
            row["checks"] = result["checks"]
        else:
            row["verdict"] = "ungated"
            row["checks"] = []
        rows.append(row)

    # Duplicate prediction hashes mean two "different" candidates are the same run.
    by_hash: dict[str, list[str]] = {}
    for c in candidates:
        h = c.get("predictions_sha256")
        if h:
            by_hash.setdefault(h, []).append(c["candidate_id"])
    duplicates = {h: v for h, v in by_hash.items() if len(v) > 1}
    for h, who in duplicates.items():
        warnings.append(f"candidates {who} share prediction hash {h[:12]}: they are the same run")
    for c in candidates:
        if not c.get("predictions_sha256"):
            warnings.append(
                f"candidate {c['candidate_id']!r} has no predictions_sha256, so its row cannot be "
                "tied to a specific run (KAN-118 needs the hash)"
            )
        if c.get("fixture"):
            warnings.append(
                f"candidate {c['candidate_id']!r} is a FIXTURE, not a model run; it must not "
                "appear in a published comparison"
            )

    recommended, reason = _recommend(rows, rs, mode=mode)
    return {
        "schema": REPORT_SCHEMA,
        "generated_at": now or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "split": split,
        "mode": mode,
        "final_audit": final_audit,
        "rules": R.provenance(rs),
        "freeze_readiness": readiness,
        "floor": {
            "candidate_ids": floor_ids,
            "missing": missing_floors,
            "resolved": not missing_floors and "floor" in bases,
            "values": {m: bases.get("floor", {}).get(m) for m in metrics},
        },
        "gated_metrics": metrics,
        "candidates": rows,
        "duplicate_prediction_hashes": duplicates,
        "recommended_candidate": recommended,
        "recommendation_reason": reason,
        "warnings": warnings,
    }


def _check_same_gold(candidates: Sequence[Mapping], warnings: list[str]) -> None:
    """Refuse a table whose rows were scored on different gold data.

    A floor measured on all dev sessions says nothing about a candidate scored on an easier subset, and the
    split name alone can't tell them apart. Rows with a ``gold_sha256`` must all share it; rows without one
    (older or hand-written files) must at least agree on ``n_sessions`` and ``n_events``. Fixtures are left
    out: they already carry a warning that they must not appear in a published comparison.
    """
    real = [c for c in candidates if not c.get("fixture")]
    groups: dict[str, list[str]] = {}
    for c in real:
        if c.get("gold_sha256"):
            groups.setdefault(c["gold_sha256"], []).append(c["candidate_id"])
    if len(groups) > 1:
        raise CandidateError(
            "candidates were scored on different gold data: "
            + "; ".join(f"{who} on gold {h[:12]}" for h, who in groups.items())
            + ". Score them all on the same gold folder."
        )
    sizes = {c["candidate_id"]: (c.get("n_sessions"), c.get("n_events")) for c in real}
    if len(set(sizes.values())) > 1:
        raise CandidateError(
            "candidates were scored on different amounts of gold data (n_sessions, n_events): "
            + ", ".join(f"{cid} {n}" for cid, n in sizes.items())
        )
    for c in real:
        if not c.get("gold_sha256"):
            warnings.append(
                f"candidate {c['candidate_id']!r} has no gold_sha256, so only its session and event counts "
                "could be checked against the other rows"
            )


def _recommend(rows: Sequence[Mapping], rs: R.RuleSet, *, mode: str) -> tuple[str | None, str]:
    if mode != "gate":
        return None, (
            "report mode: the pass rules are not frozen, so this table deliberately names no "
            "winner. Choosing a candidate from an ungated table is how thresholds get tuned to "
            "numbers someone has already seen."
        )
    passing = [r for r in rows if r["verdict"] == R.PASS and not r["is_floor"]]
    if not passing:
        return None, (
            "no candidate passed every gated rule on this split. That is a valid freeze outcome: "
            "record it, and only change a margin before the freeze as a new rules version."
        )
    primary = rs.selection.get("primary_metric")
    tol = float(rs.selection.get("tie_tolerance", 0.0) or 0.0)
    order = [primary, *rs.selection.get("tie_break", [])] if primary else []

    def sort_key(row: Mapping):
        return tuple(-(row["values"].get(m) or float("-inf")) for m in order)

    ranked = sorted(passing, key=sort_key) if order else list(passing)
    best = ranked[0]
    if primary and len(ranked) > 1:
        a, b = best["values"].get(primary), ranked[1]["values"].get(primary)
        if a is not None and b is not None and abs(a - b) <= tol:
            return None, (
                f"{best['candidate_id']} and {ranked[1]['candidate_id']} are tied on "
                f"{primary} within {tol}; the team picks, not this script."
            )
    return best["candidate_id"], (
        f"passes every gated rule on this split and ranks first on {primary or 'the rule set'}"
    )


# --------------------------------------------------------------------------- #
# rendering
# --------------------------------------------------------------------------- #


def _cell(row: Mapping, metric: str, mode: str) -> str:
    value = row["values"].get(metric)
    if value is None:
        return "n/a"
    delta = row["floor_delta"].get(metric)
    text = f"{value:.4f}"
    if delta is not None and not row["is_floor"]:
        text += f" ({delta:+.4f})"
    if mode == "gate":
        check = next(
            (c for c in row["checks"] if c["metric"] == metric and c["status"] != R.EXEMPT), None
        )
        if check is None:
            exempt = any(c["metric"] == metric and c["status"] == R.EXEMPT for c in row["checks"])
            text += " exempt" if exempt else ""
        elif check["status"] == R.PASS:
            text += " ok"
        elif check["status"] == R.FAIL:
            text += f" FAIL (needs {check['op']} {check['threshold']:.4f})"
        else:
            text += " n/a"
    return text


def render_markdown(report: Mapping) -> str:
    out: list[str] = []
    out.append(f"# Candidate comparison - `{report['split']}` split")
    out.append("")
    out.append(
        f"Rules `{report['rules']['version']}` "
        f"(content hash `{report['rules']['content_hash'][:12]}`, "
        f"frozen: {'yes' if report['rules']['frozen'] else 'no'}) · "
        f"mode **{report['mode']}** · generated {report['generated_at']}"
    )
    out.append("")
    if report["mode"] == "report":
        out.append(
            "> **Not a gate.** The pass rules are not frozen, so this table shows values and "
            "deltas from the no-model floor only - no pass marks and no recommendation."
        )
        out.append(">")
        out.append("> Outstanding before these rules can gate anything:")
        for item in report["freeze_readiness"] or ["(unknown)"]:
            out.append(f"> - {item}")
        out.append("")
    if not report["floor"]["resolved"]:
        out.append(
            f"> **No floor run.** {report['floor']['missing'] or report['floor']['candidate_ids']} "
            "is not among the candidates, so floor deltas are blank. Pass rules in this project "
            "are relative to the no-model floor measured on real data; without it there is "
            "nothing to be relative to."
        )
        out.append("")

    metrics = list(report["gated_metrics"])
    header = ["candidate", "kind", "n events", "pred hash", *metrics, "verdict"]
    out.append("| " + " | ".join(header) + " |")
    out.append("|" + "|".join(["---"] * len(header)) + "|")
    for row in report["candidates"]:
        cells = [
            f"`{row['candidate_id']}`" + (" (floor)" if row["is_floor"] else ""),
            row["kind"],
            str(row["n_events"] if row["n_events"] is not None else "?"),
            (row["predictions_sha256"] or "none")[:12],
            *[_cell(row, m, report["mode"]) for m in metrics],
            row["verdict"],
        ]
        out.append("| " + " | ".join(cells) + " |")
    out.append("")
    out.append(
        "Recommended candidate: "
        + (f"**`{report['recommended_candidate']}`**" if report["recommended_candidate"] else "**none**")
        + f" - {report['recommendation_reason']}"
    )
    if report["warnings"]:
        out.append("")
        out.append("## Warnings")
        for w in report["warnings"]:
            out.append(f"- {w}")
    out.append("")
    out.append(
        "Metric definitions and the pass-rule mechanism: `docs/KAN-11-pass-rules.md`. "
        "Values in brackets are the delta from the floor on the same split."
    )
    out.append("")
    return "\n".join(out)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def main(argv: Sequence[str] | None = None) -> int:
    """Exit 0 = report written; 1 = gated and nothing passed; 2 = refused."""
    p = argparse.ArgumentParser(prog="python -m evals.bench compare", description=__doc__.split("\n")[0])
    p.add_argument("--rules", type=Path, required=True, help="path to evals/rules.json")
    p.add_argument(
        "--candidate",
        type=Path,
        action="append",
        default=[],
        required=True,
        metavar="METRICS_JSON",
        help="a candidate metrics file (repeatable)",
    )
    p.add_argument("--split", default="dev", choices=list(R.SPLITS))
    p.add_argument(
        "--final-audit",
        action="store_true",
        help="this is the one held-out audit run (KAN-118); required for --split test",
    )
    p.add_argument("--mode", default="auto", choices=["auto", "gate", "report"])
    p.add_argument("--out-md", type=Path)
    p.add_argument("--out-json", type=Path)
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    rs = R.load_rules(a.rules, require_complete=False)
    try:
        report = compare(
            [load_candidate(c) for c in a.candidate],
            rs,
            split=a.split,
            final_audit=a.final_audit,
            mode=a.mode,
        )
    except (R.SplitGuardError, R.UnsetThresholdError, R.FreezeViolationError, CandidateError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2

    md = render_markdown(report)
    if a.out_md:
        a.out_md.parent.mkdir(parents=True, exist_ok=True)
        a.out_md.write_text(md, encoding="utf-8")
    if a.out_json:
        a.out_json.parent.mkdir(parents=True, exist_ok=True)
        a.out_json.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if not (a.out_md or a.out_json):
        print(md)
    for w in report["warnings"]:
        log.warning("%s", w)
    if report["mode"] == "gate" and not report["recommended_candidate"]:
        print(f"no candidate recommended: {report['recommendation_reason']}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
