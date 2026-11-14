"""python -m evals.bench run --gold DIR --pred DIR [-o report.json] [--rules rules.json]
                           [--candidate-out cand.json --candidate-id ID [--split dev] [--kind prompt]]
python -m evals.bench baseline --gold DIR --out DIR [--model replay|rules]   # reference predictions
python -m evals.bench compare --rules evals/rules.json --candidate cand.json ...   # KAN-64 pass rules

`run` exits 1 when a smoke threshold fails (so CI can gate on it, KAN-63). ``--candidate-out`` writes the
run as a candidate metrics file for ``compare``, which applies the agreed pass rules in evals/rules.json.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from contracts import dumps_session

from .runner import DEFAULT_RULES, TASKS, load_dir, run, write_report


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m evals.bench")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--gold", type=Path, required=True)
    r.add_argument("--pred", type=Path, required=True)
    r.add_argument("-o", "--output", type=Path)
    r.add_argument("--rules", type=Path, help="JSON {metric: threshold}; default: bench.runner.DEFAULT_RULES")
    r.add_argument("--tasks", default=",".join(TASKS),
                   help="comma-separated subset of " + ",".join(TASKS) + " (default: all)")
    r.add_argument("--candidate-out", type=Path, help="also write the run as a candidate metrics file for `compare`")
    r.add_argument("--candidate-id", help="the candidate's id (a floor run uses the id in evals/rules.json)")
    r.add_argument("--split", default="dev", help="which split --gold is (default: dev)")
    r.add_argument("--kind", default="unknown",
                   choices=["unknown", "prompt", "sft", "dpo", "quantized", "rule-floor", "fixture"])
    sub.add_parser("compare", add_help=False, help="compare candidates against evals/rules.json (see compare --help)")
    b = sub.add_parser("baseline")
    b.add_argument("--gold", type=Path, required=True)
    b.add_argument("--out", type=Path, required=True)
    b.add_argument("--model", choices=["replay", "rules"], default="replay",
                   help="replay = recorded replies (upper bound on fixtures); rules = no-model floor (understanding.modelio.rules)")
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["compare"]:
        from .compare import main as compare_main

        return compare_main(argv[1:])
    a = p.parse_args(argv)
    if a.cmd == "run" and a.candidate_out and not a.candidate_id:
        p.error("--candidate-out needs --candidate-id")

    if a.cmd == "baseline":
        from contracts.fixtures import ReplayModel
        from understanding.modelio.rules import RuleAnnotator
        from understanding.streaming import annotate_session

        model = ReplayModel() if a.model == "replay" else RuleAnnotator()

        a.out.mkdir(parents=True, exist_ok=True)
        for sid, (h, evs) in load_dir(a.gold).items():
            base = [e for e in evs if e["type"] not in ("annotation", "correction")]
            anns, _ = annotate_session(model, h, base)
            (a.out / f"{sid}.events.jsonl").write_text(dumps_session(h, base + anns), encoding="utf-8")
        return 0

    rules = json.loads(a.rules.read_text()) if a.rules else DEFAULT_RULES
    report = run(a.gold, a.pred, rules, tasks=tuple(t.strip() for t in a.tasks.split(",") if t.strip()))
    if a.output:
        write_report(report, a.output)
    if a.candidate_out:
        from .candidate import to_candidate

        cand = to_candidate(report, a.gold, a.pred, candidate_id=a.candidate_id, split=a.split, kind=a.kind)
        a.candidate_out.parent.mkdir(parents=True, exist_ok=True)
        a.candidate_out.write_text(json.dumps(cand, indent=2) + "\n", encoding="utf-8")
    summary = {k: report[k] for k in ("sessions", "tasks", "missing_predictions", "errors", "pass")}
    summary["checks"] = [f"{c['metric']}={c['value']} (>= {c['threshold']}) {'ok' if c['pass'] else 'FAIL'}" for c in report["checks"]]
    print(json.dumps(summary, indent=2))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
