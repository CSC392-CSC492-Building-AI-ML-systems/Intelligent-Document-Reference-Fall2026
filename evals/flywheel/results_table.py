"""Render ``evals/results/flywheel/*.json`` as the results table in docs/KAN-12-flywheel.md (KAN-67).

    python -m evals.flywheel.results_table            # print the table
    python -m evals.flywheel.results_table --write    # replace the table in the design doc
    python -m evals.flywheel.results_table --check    # exit 1 if the doc and the files disagree, or a file is invalid

The table sits between two marker comments in the design doc, so it is only ever generated, never hand-edited.
Every run file is listed, including failed and blocked runs (``candidate.json``, KAN-68's selection record, is
not a run and is skipped); a CPU smoke run is marked as such and never shows as a result. Scores are on the dev split; the test split is never shown because no file may hold it.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import results as R
from .predict import REPO

RESULTS_DIR = REPO / "evals" / "results" / "flywheel"
DOC = REPO / "docs" / "KAN-12-flywheel.md"
BEGIN = "<!-- flywheel-results-table:begin (python -m evals.flywheel.results_table --write) -->"
END = "<!-- flywheel-results-table:end -->"
COLUMNS = ("run", "kind", "type", "status", "counts", "base model", "data", "dev mean F1", "tool", "result",
           "mistake", "parsed", "n dev", "steps", "note")


def _f(x) -> str:
    return f"{x:.3f}" if isinstance(x, (int, float)) and not isinstance(x, bool) else "—"


def _data(doc: dict) -> str:
    ds, pairs, teacher = doc.get("dataset") or {}, doc.get("pairs") or {}, doc.get("teacher") or {}
    if pairs:
        return (f"{pairs.get('n_used', pairs.get('n_human_corrected', 0) + pairs.get('n_gold_vs_rules', 0))} pairs "
                f"({pairs.get('n_human_corrected', 0)} corrected, {pairs.get('n_gold_vs_rules', 0)} gold-vs-rules)")
    if teacher:
        who = f"stand-in {teacher.get('model')}" if teacher.get("stand_in") else f"teacher {teacher.get('model')}"
        return f"{ds.get('n_train_used', teacher.get('n_used', '?'))} train rows, {who}"
    if ds:
        return f"{ds.get('n_train_used', ds.get('n_train', '?'))} train rows"
    return "—"


def _note(doc: dict) -> str:
    text = doc.get("reason") if doc["status"] != "completed" else doc.get("notes")
    return (text or "").replace("|", "/").replace("\n", " ").strip()


def row(doc: dict) -> list[str]:
    s = doc.get("score") or {}
    kind_type = "smoke" if doc["run_type"] == "cpu-smoke" else doc["run_type"]
    return [f"`{doc['run_id']}`", doc["kind"], kind_type, doc["status"], "yes" if doc["counts_as_result"] else "no",
            f"`{doc['base_model']}`", _data(doc), _f(s.get("mean_macro_f1")), _f(s.get("tool_macro_f1")),
            _f(s.get("result_macro_f1")), _f(s.get("mistake_macro_f1")), _f(s.get("parse_rate")),
            str(s.get("n_events", "—")), str((doc.get("training") or {}).get("steps", "—")), _note(doc)]


def load(folder: Path = RESULTS_DIR) -> tuple[list[dict], list[str]]:
    docs, errs = [], []
    for f in sorted(folder.glob("*.json")):
        if f.name in R.NON_RUN_FILES:
            continue
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except ValueError as e:
            errs.append(f"{f.name}: not JSON ({e})")
            continue
        bad = R.validate(doc)
        if bad:
            errs.append(f"{f.name}: {bad}")
            continue
        if doc["run_id"] != f.stem:
            errs.append(f"{f.name}: run_id {doc['run_id']!r} does not match the file name")
            continue
        docs.append(doc)
    return docs, errs


def render(docs: list[dict]) -> str:
    lines = ["| " + " | ".join(COLUMNS) + " |", "|" + "---|" * len(COLUMNS)]
    lines += ["| " + " | ".join(row(d)) + " |" for d in docs]
    return "\n".join(lines) + "\n"


def splice(doc_text: str, table: str) -> str:
    if BEGIN not in doc_text or END not in doc_text:
        raise ValueError(f"the design doc has no results-table markers ({BEGIN} ... {END})")
    head, rest = doc_text.split(BEGIN, 1)
    _, tail = rest.split(END, 1)
    return f"{head}{BEGIN}\n{table}{END}{tail}"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m evals.flywheel.results_table", description=__doc__.split("\n\n")[0])
    g = p.add_mutually_exclusive_group()
    g.add_argument("--write", action="store_true", help="replace the table in the design doc")
    g.add_argument("--check", action="store_true", help="exit 1 if the design doc's table is out of date")
    p.add_argument("--results", type=Path, default=RESULTS_DIR, help=argparse.SUPPRESS)
    p.add_argument("--doc", type=Path, default=DOC, help=argparse.SUPPRESS)
    a = p.parse_args(argv)
    docs, errs = load(a.results)
    for e in errs:
        print(f"invalid results file: {e}", file=sys.stderr)
    table = render(docs)
    if not (a.write or a.check):
        sys.stdout.write(table)
        return 1 if errs else 0
    text = a.doc.read_text(encoding="utf-8")
    new = splice(text, table)
    if a.check:
        if new != text:
            print(f"{a.doc.name}: the results table is out of date; run python -m evals.flywheel.results_table --write",
                  file=sys.stderr)
            return 1
        return 1 if errs else 0
    a.doc.write_text(new, encoding="utf-8")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
