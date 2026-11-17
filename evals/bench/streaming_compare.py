"""Streaming vs batch annotation on fixtures (KAN-44).

Compares mean macro-F1 from live-style ``StreamingAnnotator.feed`` against
``annotate_session`` (batch helper), both with ``ReplayModel`` on the schema-v1
fixtures. Does not call a served Model 1. When ``evals/rules.json`` has
``streaming.mean_macro_f1.max_drop`` set, checks batch - streaming <= max_drop.

    python -m evals.bench.streaming_compare
    python -m evals.bench.streaming_compare --gold data/samples/schema_v1_sessions -o report.json
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from contracts import dumps_session
from contracts.fixtures import ReplayModel, load_sessions
from understanding.streaming import StreamingAnnotator, annotate_session

from .candidate import tag_scores

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
DEFAULT_GOLD = ROOT / "data" / "samples" / "schema_v1_sessions"


def _base_events(events: list[dict]) -> list[dict]:
    return [e for e in events if e["type"] not in ("annotation", "correction")]


def annotate_streaming(model, header: dict, events: list[dict]) -> list[dict]:
    from artifacts.trainrec.core import time_order

    sa = StreamingAnnotator(model, header, model_name="replay-stream")
    base = _base_events(events)
    anns: list[dict] = []
    for ev in time_order(base):
        anns.extend(sa.feed(ev))
    anns.extend(sa.flush())
    return base + anns


def annotate_batch(model, header: dict, events: list[dict]) -> list[dict]:
    base = _base_events(events)
    anns, _ = annotate_session(model, header, base, model_name="replay-batch")
    return base + anns


def compare_sessions(gold_dir: Path) -> dict:
    sessions = load_dir_sessions(gold_dir)
    model = ReplayModel()
    batch: dict[str, list[dict]] = {}
    streaming: dict[str, list[dict]] = {}
    for sid, (header, evs) in sessions.items():
        batch[sid] = annotate_batch(model, header, evs)
        streaming[sid] = annotate_streaming(model, header, evs)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        batch_dir = root / "batch"
        stream_dir = root / "stream"
        for sid, body in batch.items():
            h = sessions[sid][0]
            batch_dir.mkdir(parents=True, exist_ok=True)
            (batch_dir / f"{sid}.events.jsonl").write_text(dumps_session(h, body), encoding="utf-8")
        for sid, body in streaming.items():
            h = sessions[sid][0]
            stream_dir.mkdir(parents=True, exist_ok=True)
            (stream_dir / f"{sid}.events.jsonl").write_text(dumps_session(h, body), encoding="utf-8")

        batch_tags = tag_scores(gold_dir, batch_dir)
        stream_tags = tag_scores(gold_dir, stream_dir)

    delta = round(batch_tags["mean_macro_f1"] - stream_tags["mean_macro_f1"], 6)
    per_session = {}
    for sid in sorted(sessions):
        n_batch = sum(1 for e in batch[sid] if e.get("type") == "annotation")
        n_stream = sum(1 for e in streaming[sid] if e.get("type") == "annotation")
        per_session[sid] = {
            "batch_annotations": n_batch,
            "streaming_annotations": n_stream,
            "counts_match": n_batch == n_stream,
        }
    return {
        "model": "replay",
        "gold": str(gold_dir.relative_to(ROOT) if gold_dir.is_relative_to(ROOT) else gold_dir),
        "n_sessions": len(sessions),
        "batch": {"mean_macro_f1": batch_tags["mean_macro_f1"], **{k: v for k, v in batch_tags.items() if k != "mean_macro_f1"}},
        "streaming": {"mean_macro_f1": stream_tags["mean_macro_f1"], **{k: v for k, v in stream_tags.items() if k != "mean_macro_f1"}},
        "delta_batch_minus_streaming": delta,
        "per_session": per_session,
        "tag_scores_match": abs(delta) < 1e-9,
        "identical_outputs": abs(delta) < 1e-9 and all(v["counts_match"] for v in per_session.values()),
        "note": "ReplayModel on fixtures only; not a Model 1 pass.",
    }


def load_dir_sessions(d: Path) -> dict[str, tuple[dict, list[dict]]]:
    from .runner import load_dir

    if d.resolve() == DEFAULT_GOLD.resolve():
        return load_sessions()
    return load_dir(d)


def _margin_check(report: dict, rules_path: Path) -> dict | None:
    from . import rules as R

    try:
        rs = R.load_rules(rules_path, require_complete=False)
    except R.RulesError:
        return None
    param = rs.doc.get("parameters", {}).get("streaming.mean_macro_f1.max_drop", {})
    if param.get("__unset__"):
        return {"status": "margin_unset", "rules": str(rules_path)}
    drop = float(param["value"])
    delta = report["delta_batch_minus_streaming"]
    return {
        "status": "pass" if delta <= drop + 1e-9 else "fail",
        "max_drop": drop,
        "observed_drop": delta,
        "rules_version": rs.version,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m evals.bench.streaming_compare")
    p.add_argument("--gold", type=Path, default=DEFAULT_GOLD)
    p.add_argument("-o", "--output", type=Path)
    p.add_argument("--rules", type=Path, default=ROOT / "evals" / "rules.json")
    a = p.parse_args(argv)
    if not a.gold.is_dir():
        p.error(f"--gold {a.gold} is not a directory")
    report = compare_sessions(a.gold)
    margin = _margin_check(report, a.rules)
    if margin:
        report["margin_rule"] = margin
    text = json.dumps(report, indent=2) + "\n"
    print(text, end="")
    if a.output:
        a.output.parent.mkdir(parents=True, exist_ok=True)
        a.output.write_text(text, encoding="utf-8")
    if margin and margin.get("status") == "fail":
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())