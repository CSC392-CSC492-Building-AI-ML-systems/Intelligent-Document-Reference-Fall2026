"""Run the KAN-52 check (eval/quant_eval.py) on the SYNTHETIC_v2 mock corpus. Mock data: never a result.

    # from runtime/, with the mock event XML written outside the repo
    python ../data/samples/SYNTHETIC_v2/make_corpus.py --xml-out ~/SYNTHETIC_v2_xml
    python eval/quant_eval_SYNTHETIC.py prompts --xml ~/SYNTHETIC_v2_xml          # writes the mock speed prompts
    python eval/quant_eval_SYNTHETIC.py run --xml ~/SYNTHETIC_v2_xml -- <quant_eval.py arguments>

``prompts`` builds the speed prompts with Model 1's real prompt builder (``tagging.model1.prompt_rows``, the KAN-49
format) from the mock **dev** sessions only, into ``eval/bench_prompts_SYNTHETIC_v2_dev.jsonl``.

``run`` calls ``quant_eval.main`` unchanged, with three things pointed at the mock corpus: the tag split
(``AUTODOCS_TAG_SPLIT``), the event XML (``AUTODOCS_EVENT_XML_DIR``) and the gold labels (``quant_eval`` reads
``labels_v1.jsonl`` by name; this driver hands it ``labels_SYNTHETIC_v2.jsonl`` instead, for that one read). The
results file is then marked ``"synthetic": true`` and ``"counts_as_result": false``. Nothing in quant_eval.py,
the real labels or the real split is changed, and the test split is never touched (quant_eval refuses it anyway).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
UNDERSTANDING = REPO / "understanding"
SPLIT = UNDERSTANDING / "tagging" / "data" / "split_SYNTHETIC_v2.json"
LABELS = UNDERSTANDING / "tagging" / "data" / "labels_SYNTHETIC_v2.jsonl"
REAL_LABELS = UNDERSTANDING / "tagging" / "data" / "labels_v1.jsonl"
PROMPTS = RUNTIME / "eval" / "bench_prompts_SYNTHETIC_v2_dev.jsonl"


def _point_at_mock(xml_dir: Path) -> None:
    """Must run before anything imports tagging: its split and XML paths are read at import time."""
    os.environ["AUTODOCS_TAG_SPLIT"] = str(SPLIT)
    os.environ["AUTODOCS_EVENT_XML_DIR"] = str(xml_dir.expanduser().resolve())
    for p in (str(UNDERSTANDING), str(REPO), str(RUNTIME), str(RUNTIME / "eval")):
        if p not in sys.path:
            sys.path.insert(0, p)


def write_prompts(out: Path = PROMPTS) -> int:
    from tagging.model1 import prompt_rows

    rows = prompt_rows("dev")
    with out.open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps({"prompt": r["prompt"], "recording_id": r["recording_id"], "idx": r["idx"],
                                 "curr_depth": r.get("curr_depth", 0), "synthetic": True,
                                 "note": "SYNTHETIC_v2 mock dev session, Model 1 prompt (KAN-49 format); "
                                         "made-up commands, no real recording"}) + "\n")
    return len(rows)


def run(argv: list[str]) -> int:
    import quant_eval
    import tagging.score as score

    real_load = score.load_jsonl

    def load_jsonl(path):
        if Path(path).resolve() == REAL_LABELS.resolve():
            path = LABELS  # the one read quant_eval makes by name; everything else is untouched
        return real_load(path)

    score.load_jsonl = load_jsonl
    code = quant_eval.main(argv)
    out = _out_path(argv)
    if out and out.is_file():
        doc = json.loads(out.read_text(encoding="utf-8"))
        doc.update({"synthetic": True, "counts_as_result": False, "corpus": "data/samples/SYNTHETIC_v2",
                    "gold": str(LABELS.relative_to(REPO)), "split_file": str(SPLIT.relative_to(REPO))})
        out.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return code


def _out_path(argv: list[str]) -> Path | None:
    for i, a in enumerate(argv):
        if a == "--out" and i + 1 < len(argv):
            return Path(argv[i + 1])
        if a.startswith("--out="):
            return Path(a.split("=", 1)[1])
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["prompts", "run"])
    ap.add_argument("--xml", type=Path, required=True, help="folder with the mock event XML (make_corpus.py --xml-out)")
    argv = list(sys.argv[1:] if argv is None else argv)
    rest = argv[argv.index("--") + 1:] if "--" in argv else []
    a = ap.parse_args(argv[:argv.index("--")] if "--" in argv else argv)
    _point_at_mock(a.xml)
    if a.action == "prompts":
        print(f"wrote {write_prompts()} mock prompts to {PROMPTS.relative_to(REPO)}")
        return 0
    if not _out_path(rest) or "SYNTHETIC" not in str(_out_path(rest)):
        ap.error("pass --out with SYNTHETIC in the file name, so a mock result can't land in a real slot")
    return run(rest)


if __name__ == "__main__":
    sys.exit(main())
