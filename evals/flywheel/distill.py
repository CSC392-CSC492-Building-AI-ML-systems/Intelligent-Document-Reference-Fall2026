"""Build a student training folder from teacher output (KAN-67, matrix rows ``rat_v0`` and ``distil_v0``).

    # rat_v0: gold labels, each after the teacher's rationale for them
    python -m evals.flywheel.distill --dataset DS --teacher-outputs data/private/flywheel/teacher/X.explain.jsonl \\
        --mode rationale -o data/private/flywheel/datasets/X-rat
    # distil_v0: the teacher's own labels (with its rationale when it gave one); gold not needed
    python -m evals.flywheel.distill --dataset DS --teacher-outputs data/private/flywheel/teacher/X.label.jsonl \\
        --mode labels -o data/private/flywheel/datasets/X-distil
    # CPU smoke run only: the rule baseline stands in for a teacher (no rationale; not a distillation result)
    python -m evals.flywheel.distill --dataset DS --stand-in rules --mode labels -o data/private/flywheel/datasets/X-si

Then train the student with ``python -m evals.flywheel.train_sft`` and a config of kind ``sft-rationale`` or
``distill``. The output folder has the same files ``train_sft`` reads:

* ``sft.train.jsonl``: the dataset's train prompts (unchanged, so train/serve parity holds) with the new answers.
  Rows with no usable teacher output are left out and counted.
* ``sft.dev.jsonl``: copied byte for byte from the source folder, so the student is scored on gold dev labels.
* ``manifest.json``: the source manifest's train/dev sessions, its hash, and a ``teacher`` block of counts that
  ``train_sft`` copies into the results file. ``sft.test.jsonl`` is never copied or read.

The folder holds event text and teacher text, so it must be under ``data/private/``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

from .predict import check_private

SCHEMA = "autodocs-flywheel-distill/1"
MODES = ("rationale", "labels")
STAND_INS = ("rules",)


def _rows(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def _answer(labels: dict) -> str:
    return json.dumps(labels, ensure_ascii=False)  # the same text artifacts.trainrec.dataset writes


def stand_in_outputs(rows: list[dict], name: str) -> list[dict]:
    """Teacher-shaped output from the rule baseline, for a CPU smoke run of this path. It is not a teacher."""
    if name != "rules":
        raise ValueError(f"stand-in must be one of {STAND_INS}")
    from understanding.modelio.rules import RuleAnnotator
    from understanding.streaming.annotator import parse_labels

    rules, out = RuleAnnotator(), []
    for r in rows:
        try:
            reply = rules.complete("annotate", [], r["messages"][-2]["content"])
        except (KeyError, ValueError):
            continue  # navigation-only step: the rules give no answer
        out.append({"id": r["meta"]["id"], "mode": "label", "rationale": None, "labels": parse_labels(reply),
                    "parsed": True, "teacher": {"model": RuleAnnotator.name, "target": "local", "rule": "stand-in"}})
    return out


def student_rows(train: list[dict], outputs: list[dict], mode: str) -> tuple[list[dict], dict]:
    """New training rows and the teacher counts for the manifest."""
    from artifacts.trainrec.core import response_labels

    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    by_id = {o["id"]: o for o in outputs}
    rows, models, targets = [], set(), set()
    n_no_json = sum(1 for o in outputs if o.get("mode") == "label" and not o.get("parsed"))
    for r in train:
        o = by_id.get(r["meta"]["id"])
        if o is None:
            continue
        rationale = o.get("rationale")
        if mode == "rationale":
            if not rationale:
                continue
            answer = f"Rationale: {rationale}\n{r['messages'][-1]['content']}"  # gold labels, after the reason
        else:
            if o.get("labels") is None:
                continue
            labels = _answer(response_labels(o["labels"]))
            answer = f"Rationale: {rationale}\n{labels}" if rationale else labels
        teacher = o.get("teacher") or {}
        models.add(teacher.get("model") or "unknown")
        targets.add(teacher.get("target") or "unknown")
        msgs = [dict(m) for m in r["messages"][:-1]] + [{"role": "assistant", "content": answer}]
        label_source = f"teacher:{teacher.get('model') or 'unknown'}" if mode == "labels" else r["meta"]["label_source"]
        rows.append({"messages": msgs, "meta": {**r["meta"], "label_source": label_source}})
    info = {"model": ",".join(sorted(models)) or None, "target": ",".join(sorted(targets)) or None,
            "mode": mode, "n_requested": len(train), "n_with_rationale": sum(1 for o in outputs if o.get("rationale")),
            "n_with_labels": sum(1 for o in outputs if o.get("labels") is not None), "n_no_json": n_no_json,
            "n_used": len(rows)}
    return rows, info


def build(source: Path, out: Path, mode: str, outputs: list[dict], stand_in: str | None = None) -> dict:
    """Write the student folder; returns its manifest."""
    source, out = Path(source), check_private(out)
    manifest_path = source / "manifest.json"
    for p in (manifest_path, source / "sft.train.jsonl", source / "sft.dev.jsonl"):
        if not p.is_file():
            raise FileNotFoundError(f"{source} is missing {p.name}; build it with `python -m artifacts.trainrec dataset`")
    src = json.loads(manifest_path.read_text(encoding="utf-8"))
    rows, info = student_rows(_rows(source / "sft.train.jsonl"), outputs, mode)
    if not rows:
        raise ValueError(f"no usable teacher output for mode {mode!r}; nothing to train on")
    info["stand_in"] = bool(stand_in)
    out.mkdir(parents=True, exist_ok=True)
    (out / "sft.train.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                                         encoding="utf-8")
    shutil.copyfile(source / "sft.dev.jsonl", out / "sft.dev.jsonl")
    splits = {k: v for k, v in (src.get("splits") or {}).items() if k in ("train", "dev")}
    manifest = {"schema": SCHEMA, "source_manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
                "splits": splits, "redaction_versions": list(src.get("redaction_versions") or []), "teacher": info}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m evals.flywheel.distill", description=__doc__.split("\n\n")[0])
    p.add_argument("--dataset", type=Path, required=True, help="a folder written by `python -m artifacts.trainrec dataset`")
    p.add_argument("--mode", choices=MODES, required=True)
    p.add_argument("-o", "--out", type=Path, required=True, help="new folder under data/private/")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--teacher-outputs", type=Path, help="JSONL from python -m evals.flywheel.rationales")
    src.add_argument("--stand-in", choices=STAND_INS, help="CPU smoke run only: the rule baseline instead of a teacher")
    a = p.parse_args(argv)
    if a.stand_in and a.mode != "labels":
        print("refused: the rule stand-in gives labels, not rationales; use --mode labels", file=sys.stderr)
        return 2
    try:
        outputs = (stand_in_outputs(_rows(a.dataset / "sft.train.jsonl"), a.stand_in) if a.stand_in
                   else _rows(a.teacher_outputs))
        manifest = build(a.dataset, a.out, a.mode, outputs, a.stand_in)
    except (OSError, ValueError) as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    print(json.dumps(manifest["teacher"], indent=2), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
