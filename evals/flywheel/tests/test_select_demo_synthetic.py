"""The KAN-68 SYNTHETIC selection demo: three outcomes from the unchanged rule, nothing real touched."""
from __future__ import annotations

import hashlib
import importlib.util
import sys
from pathlib import Path

from evals.flywheel.synthetic import select_demo_SYNTHETIC as D

REPO = Path(__file__).resolve().parents[3]
REAL = [REPO / "evals" / "results" / "flywheel" / "candidate.json", REPO / "evals" / "rules.json",
        *sorted((REPO / "evals" / "flywheel" / "configs").glob("*.yaml"))]


def _xml(tmp_path: Path) -> Path:
    spec = importlib.util.spec_from_file_location("make_corpus_for_demo", REPO / "data" / "samples" / "SYNTHETIC_v2" / "make_corpus.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    out = tmp_path / "xml"
    out.mkdir()
    for name, text in mod.xml_files().items():
        (out / name).write_text(text, encoding="utf-8")
    return out


def test_the_demo_picks_one_breaks_ties_as_written_and_touches_nothing_real(tmp_path):
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in REAL}
    out = D.run(_xml(tmp_path))
    assert out["synthetic"] is True and out["counts_as_result"] is False
    sc = out["scenarios"]
    assert sc["honest-floor"]["outcome"] == "no-eligible-candidate" and sc["honest-floor"]["candidate"] is None
    assert sc["demo-floor"]["outcome"] == "chosen" and sc["demo-floor"]["candidate"] == "dpo_smoke_cpu"
    assert sc["tie"]["outcome"] == "tie" and sc["tie"]["candidate"] is None
    assert {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in REAL} == before


def test_the_committed_demo_output_matches_a_rerun(tmp_path):
    import json

    committed = json.loads(D.OUT.read_text(encoding="utf-8"))
    fresh = json.loads(json.dumps(D.run(_xml(tmp_path)), default=str))
    assert {k: v["outcome"] for k, v in committed["scenarios"].items()} == {k: v["outcome"] for k, v in fresh["scenarios"].items()}
    assert committed["honest_floor_rule_tagger"] == fresh["honest_floor_rule_tagger"]
