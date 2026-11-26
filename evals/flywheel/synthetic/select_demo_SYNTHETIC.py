"""KAN-68 selection demo on SYNTHETIC mock runs. Not a result, and never the real candidate.

    python -m evals.flywheel.synthetic.select_demo_SYNTHETIC --xml ~/SYNTHETIC_v2_xml

The real selection (``python -m evals.flywheel.select_candidate``) reads ``evals/results/flywheel/`` and says *no
eligible candidate*. This demo shows what the same rule does once runs are eligible. It:

1. copies the two mock CPU smoke runs (``evals/results/flywheel_SYNTHETIC_demo/runs/*_SYNTHETIC_v2.json``, trained
   on the SYNTHETIC_v2 train sessions) and their committed configs into a temporary folder;
2. **in that copy only**, edits every field that keeps them ineligible (run type, counts_as_result, the synthetic
   redaction tag, the hub repo, DPO human corrections) and freezes a copy of ``evals/rules.json`` with the margins
   Jack signed on 2026-11-25 (0.10 mean, 0 per field) and a floor file;
3. calls ``select_candidate.select`` (imported, not edited) in three scenarios:

   * ``honest-floor``: the floor is the rule tagger, measured here on the same 10 mock dev events the runs were
     scored on;
   * ``demo-floor``: a floor **invented for the demo** (0.15 on every metric), below both runs, only so the
     ranking and the "exactly one candidate" step run;
   * ``tie``: the demo floor plus a duplicate of the best run under a second id, to show the tie rule (no pick;
     the team decides).

Output: ``evals/results/flywheel_SYNTHETIC_demo/candidate_SYNTHETIC.json`` (all three outcomes, with
``"synthetic": true``, ``"counts_as_result": false``). Nothing under ``evals/results/flywheel/``, ``evals/rules.json``
or ``evals/flywheel/configs/`` is written.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
DEMO = REPO / "evals" / "results" / "flywheel_SYNTHETIC_demo"
RUNS = DEMO / "runs"
OUT = DEMO / "candidate_SYNTHETIC.json"
CONFIGS = REPO / "evals" / "flywheel" / "configs"
SPLIT = REPO / "understanding" / "tagging" / "data" / "split_SYNTHETIC_v2.json"
LABELS = REPO / "understanding" / "tagging" / "data" / "labels_SYNTHETIC_v2.jsonl"
DEMO_FLOOR = 0.15
FIELDS = ("tool", "result", "mistake")


def _imports():
    for p in (str(REPO), str(REPO / "understanding")):
        if p not in sys.path:
            sys.path.insert(0, p)
    from evals.bench import rules as BR
    from evals.flywheel import config as C
    from evals.flywheel import select_candidate as S
    return BR, C, S


def honest_floor(xml_dir: Path, dev_sessions: list[str]) -> dict:
    """The rule tagger on the mock dev events the runs were scored on (all events of those sessions)."""
    os.environ["AUTODOCS_TAG_SPLIT"] = str(SPLIT)
    from tagging.baseline import rule_predictions
    from tagging.score import load_jsonl, score

    gold = [g for g in load_jsonl(LABELS) if g["recording_id"] in dev_sessions]
    report = score(gold, rule_predictions(dev_sessions, xml_dir))
    return {"mean_macro_f1": report["mean_macro_f1"], "n_events": report["n_events"],
            **{f"{f}_macro_f1": report["fields"][f]["macro_f1"] for f in FIELDS}}


def _make_eligible(doc: dict) -> dict:
    """Copy-only edits that clear every S1 reason. Each one is a thing a real GPU run would have to earn."""
    d = copy.deepcopy(doc)
    d.update(run_type="gpu", counts_as_result=True)
    d["dataset"]["redaction_versions"] = ["SYNTHETIC-demo-not-synthetic-tag"]
    d.setdefault("adapter", {})["hub_repo"] = f"SYNTHETIC-demo/{d['run_id']}-not-a-real-repo"
    if d["kind"] == "dpo":
        d["pairs"] = {**d.get("pairs", {}), "n_human_corrected": 1}
    return d


def _write_case(root: Path, docs: list[dict], floor: dict, BR, C) -> tuple[Path, Path, Path]:
    results, configs = root / "results", root / "configs"
    results.mkdir(parents=True)
    configs.mkdir()
    for d in docs:
        base = d.get("_config_from", d["run_id"])
        cfg = C.load(CONFIGS / f"{base}.yaml")
        cfg = {**cfg, "run_id": d["run_id"], "run_type": "gpu"}
        (configs / f"{d['run_id']}.yaml").write_text(json.dumps(cfg), encoding="utf-8")  # JSON is valid YAML
        d = {k: v for k, v in d.items() if k != "_config_from"}
        d["config_sha256"] = C.sha256(C.load(configs / f"{d['run_id']}.yaml"))
        (results / f"{d['run_id']}.json").write_text(json.dumps(d), encoding="utf-8")
    floor_file = root / "floor.json"
    floor_file.write_text(json.dumps({"candidate_id": "model1.rule_v1", "split": "dev",
                                      "metrics": {"tags": {k: v for k, v in floor.items() if k != "n_events"}}}),
                          encoding="utf-8")
    rules = json.loads((REPO / "evals" / "rules.json").read_text(encoding="utf-8"))
    for name, slot in list(rules["parameters"].items()):
        if isinstance(slot, dict) and slot.get(BR.UNSET_KEY):  # not used by the tag gate; filled so the copy freezes
            rules["parameters"][name] = {"name": name, "units": slot["units"], "value": 0.0,
                                         "agreed_on": "2026-11-25", "agreed_by": "SYNTHETIC demo only, not agreed"}
    for spec in rules["floor"]["candidates"]:
        spec["source"] = f"{floor_file}#{spec['candidate_id']}"
    rules["floor"]["measured_on"] = "SYNTHETIC_v2 mock dev events (demo only)"
    for d in rules["decisions_required"]:
        d["status"] = "resolved"
    rules_file = root / "rules.json"
    rules_file.write_text(json.dumps(BR.freeze(rules, at_commit="0" * 40, on="2026-11-25",
                                               signed_off_by=["SYNTHETIC demo only"])), encoding="utf-8")
    return results, configs, rules_file


def _summary(sel: dict) -> dict:
    return {"outcome": sel["outcome"], "candidate": (sel["candidate"] or {}).get("id"), "reasons": sel["reasons"],
            "warnings": sel["warnings"], "gate": sel["gate"],
            "runs": [{k: r.get(k) for k in ("run_id", "eligible", "reasons", "dev_mean_macro_f1")}
                     for r in sel["runs_compared"]]}


def run(xml_dir: Path) -> dict:
    BR, C, S = _imports()
    docs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(RUNS.glob("*_SYNTHETIC_v2.json"))]
    devs = {d["dataset"]["dev_sha256"] for d in docs}
    assert len(devs) == 1, "the two mock runs must be scored on the same dev events"
    dataset_dev = json.loads((REPO / "data" / "private" / "flywheel" / "datasets" / "SYNTHETIC_v2_train" / "manifest.json")
                             .read_text(encoding="utf-8"))["splits"]["dev"]["sessions"] \
        if (REPO / "data" / "private" / "flywheel" / "datasets" / "SYNTHETIC_v2_train" / "manifest.json").is_file() \
        else ["SYNTHETIC_v2-disk-full-cleanup-01", "SYNTHETIC_v2-docker-build-missing-dependency-03"]
    floor = honest_floor(xml_dir, dataset_dev)
    eligible = [_make_eligible(d) for d in docs]
    best = max(eligible, key=lambda d: d["score"]["mean_macro_f1"])
    twin = {**copy.deepcopy(best), "run_id": best["run_id"] + "_twin", "_config_from": best["run_id"]}
    twin["adapter"]["hub_repo"] += "-twin"
    demo_floor = {"mean_macro_f1": DEMO_FLOOR, **{f"{f}_macro_f1": DEMO_FLOOR for f in FIELDS}}
    cases = {"honest-floor": (eligible, floor), "demo-floor": (eligible, demo_floor),
             "tie": (eligible + [twin], demo_floor)}
    out = {"schema": "autodocs-flywheel-candidate-SYNTHETIC-demo/1", "synthetic": True, "counts_as_result": False,
           "what": "SYNTHETIC demo of the KAN-68 selection rule (select_candidate.select, unchanged). The runs are "
                   "mock CPU smoke runs made eligible in a temporary copy only. Not a candidate; the real "
                   "evals/results/flywheel/candidate.json is untouched.",
           "selection_rule": S.RULE, "corpus": "data/samples/SYNTHETIC_v2",
           "dev_sessions": dataset_dev, "honest_floor_rule_tagger": floor,
           "demo_floor": {"value": DEMO_FLOOR, "note": "invented for the demo, below both runs; not a measurement"},
           "edits_made_in_the_copy_only": ["run_type cpu-smoke -> gpu (results and config)", "counts_as_result -> true",
                                            "dataset.redaction_versions 'synthetic' removed",
                                            "adapter.hub_repo set to a placeholder", "DPO pairs.n_human_corrected -> 1",
                                            "rules.json copy frozen with the floor file and the signed margins"],
           "scenarios": {}}
    with tempfile.TemporaryDirectory(prefix="select-demo-SYNTHETIC-") as tmp:
        for name, (case_docs, case_floor) in cases.items():
            root = Path(tmp) / name
            results, configs, rules_file = _write_case(root, copy.deepcopy(case_docs), case_floor, BR, C)
            sel = S.select(results, rules_file, configs, root / "final_audit.json")
            out["scenarios"][name] = {"floor": case_floor, **_summary(sel)}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--xml", type=Path, required=True, help="mock event XML (data/samples/SYNTHETIC_v2/make_corpus.py --xml-out)")
    a = ap.parse_args(argv)
    out = run(a.xml.expanduser())
    OUT.write_text(json.dumps(out, indent=2, default=str) + "\n", encoding="utf-8")
    for name, sc in out["scenarios"].items():
        print(f"{name:13} outcome={sc['outcome']:22} candidate={sc['candidate']}")
    print(f"wrote {OUT.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
