"""A harness run as a candidate metrics file, the input of the pass rules (KAN-141).

The harness (``runner.run``, KAN-62) and the pass rules (``rules`` + ``compare``,
KAN-64) were merged separately and never met: the runner gated on its own
placeholder thresholds, and ``compare`` read hand-written candidate files. This
turns a run into the candidate file ``evals/results/README.md`` describes, with
the metric ids of the catalog in ``evals/rules.json``:

* ``tags.*`` from ``understanding/tagging/score.py``, which ``rules.json`` names
  as the canonical tag scorer (decision ``canonical-scorer``): gold and predicted
  annotations go through ``contracts.annotation_v1.to_standard`` first, so the
  mistake field is scored as Richelle's category enum, not as a yes/no;
* ``model0.boundary_f1`` = the runner's segmentation F1;
* ``tree.attachment_accuracy`` and ``descriptions.rubric_overall``, reported
  but never gated in rules-v1.

``model0.windowdiff`` is not computed yet (KAN-61), so it is left out and a rule
that needs it reports n/a, which ``rules.evaluate`` counts as a failure.

Metrics only: no recording text, so the file is safe to commit to evals/results/.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from contracts.annotation_v1 import to_standard
from contracts.events import apply_corrections

from .runner import load_dir


def _standard(sessions: dict[str, tuple[dict, list[dict]]]) -> list[dict]:
    out = []
    for sid, (_, events) in sessions.items():
        evs = apply_corrections(events)
        for a in (e for e in evs if e.get("type") == "annotation"):
            try:
                out.append(to_standard(sid, a, evs))
            except (ValueError, KeyError):
                continue  # an annotation on nothing the gold can be lined up with
    return out


def tag_scores(gold_dir: Path, pred_dir: Path) -> dict:
    from understanding.tagging.score import SCORED_FIELDS, score

    gold, pred = _standard(load_dir(gold_dir)), _standard(load_dir(pred_dir))
    for r in gold + pred:  # score() compares strings; a missing field is a wrong answer, never a crash
        for f in SCORED_FIELDS:
            r[f] = str(r.get(f))
    report = score(gold, pred)
    out = {f"{f}_macro_f1": report["fields"][f]["macro_f1"] for f in SCORED_FIELDS}
    out["mean_macro_f1"] = report["mean_macro_f1"]
    return out


def predictions_sha256(pred_dir: Path) -> str:
    """One hash over every prediction file (name and bytes), so two rows from the same run are caught."""
    h = hashlib.sha256()
    for p in sorted(Path(pred_dir).glob("*.events.jsonl")):
        h.update(p.name.encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def to_candidate(report: dict, gold_dir: Path, pred_dir: Path, *, candidate_id: str, split: str = "dev",
                 kind: str = "unknown") -> dict:
    """The candidate metrics file for one ``runner.run`` report."""
    metrics: dict = {}
    if "tagging" in report:
        metrics["tags"] = tag_scores(gold_dir, pred_dir)
        metrics["tree"] = {"attachment_accuracy": report["tagging"]["tree_attachment"]}
    if "segmentation" in report:
        metrics["model0"] = {"boundary_f1": report["segmentation"]["f1"]}
    if "descriptions" in report:
        metrics["descriptions"] = {"rubric_overall": report["descriptions"]["overall"]}
    n_events = sum(1 for _, evs in load_dir(gold_dir).values() for e in evs if e.get("type") in ("command", "file_edit"))
    return {
        "candidate_id": candidate_id,
        "kind": kind,
        "split": split,
        "n_sessions": report["sessions"],
        "n_events": n_events,
        "predictions_sha256": predictions_sha256(pred_dir),
        "missing_sessions": list(report["missing_predictions"]),
        "metrics": metrics,
        "provenance": {"harness": "python -m evals.bench run", "tasks": list(report["tasks"])},
    }
