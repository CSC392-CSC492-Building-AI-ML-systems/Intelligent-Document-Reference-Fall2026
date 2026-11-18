"""Run a base model (plus a LoRA adapter) over the dev SFT rows and score it (KAN-66).

    python -m evals.flywheel.predict --config CONFIG --dataset DATASET_DIR --adapter ADAPTER_DIR [--out PREDS.jsonl]

Train/serve parity: the prompt is the dataset row's system + user messages, which ``artifacts.trainrec.dataset``
builds with the same text the streaming annotator sends at serving time, and every reply goes through the serving
parser ``understanding.streaming.annotator.parse_labels``. Scoring uses the repo's canonical tag scorer,
``understanding.tagging.score.score`` (``evals/rules.json`` decision ``canonical-scorer``), over ``tool``,
``result`` and ``mistake``.

Predictions hold model text derived from recordings, so they are written under ``data/private/`` only. The score
returned here is numbers only.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Iterable, Sequence

REPO = Path(__file__).resolve().parents[2]
PRIVATE = REPO / "data" / "private"


def check_private(path: Path) -> Path:
    """Refuse to write model text inside the repo anywhere except the gitignored data/private/."""
    p = Path(path).resolve()
    if (p == REPO or REPO in p.parents) and not (p == PRIVATE or PRIVATE in p.parents):
        raise ValueError(f"{path} is inside the repo but not under data/private/; prompts and predictions "
                         "are recording-derived and must stay out of git")
    return p


def gold_labels(row: dict) -> dict:
    """The training answer of one SFT chat row (the assistant message), as a dict."""
    return json.loads(row["messages"][-1]["content"])


def parsed(reply: str) -> tuple[dict, bool]:
    """(labels, whether the reply held a JSON object). The serving parser never raises."""
    from understanding.streaming.annotator import parse_labels

    ok = False
    start, end = reply.find("{"), reply.rfind("}")
    if start != -1 and end > start:
        try:
            ok = isinstance(json.loads(reply[start : end + 1]), dict)
        except ValueError:
            ok = False
    return parse_labels(reply), ok


def score_rows(rows: Sequence[dict], preds: dict[str, dict], parse_ok: dict[str, bool] | None = None) -> dict:
    """Score predicted labels against the rows' gold answers. A missing prediction counts as wrong.

    Numbers only: per-field macro-F1 and accuracy, the mean, the event count and the parse rate. Label counts
    are left out because tool names can be recording-specific.
    """
    from understanding.tagging.score import SCORED_FIELDS, score

    gold, pred = [], []
    for r in rows:
        rid = r["meta"]["id"]
        g = gold_labels(r)
        gold.append({"recording_id": rid, "idx": 0, **{f: str(g.get(f)) for f in SCORED_FIELDS}})
        if rid in preds:
            pred.append({"recording_id": rid, "idx": 0, **{f: str(preds[rid].get(f)) for f in SCORED_FIELDS}})
    report = score(gold, pred)
    out: dict[str, Any] = {
        "scorer": "understanding.tagging.score",
        "n_events": report["n_events"],
        "mean_macro_f1": report["mean_macro_f1"],
    }
    for f in SCORED_FIELDS:
        out[f"{f}_macro_f1"] = report["fields"][f]["macro_f1"]
        out[f"{f}_accuracy"] = report["fields"][f]["accuracy"]
    if parse_ok is not None:
        out["parse_rate"] = round(sum(parse_ok.get(r["meta"]["id"], False) for r in rows) / len(rows), 4) if rows else 0.0
    return out


def generate(model, tokenizer, rows: Iterable[dict], max_new_tokens: int, device: str) -> dict[str, str]:
    """Greedy replies, one per row, keyed by record id."""
    import torch

    model.eval()
    out = {}
    for r in rows:
        prompt = tokenizer.apply_chat_template(r["messages"][:-1], tokenize=False, add_generation_prompt=True)
        ids = tokenizer(prompt, return_tensors="pt", add_special_tokens=False).to(device)
        with torch.no_grad():
            gen = model.generate(**ids, max_new_tokens=max_new_tokens, do_sample=False,
                                 pad_token_id=tokenizer.pad_token_id or tokenizer.eos_token_id)
        out[r["meta"]["id"]] = tokenizer.decode(gen[0, ids["input_ids"].shape[1] :], skip_special_tokens=True)
    return out


def predict_and_score(model, tokenizer, rows: Sequence[dict], max_new_tokens: int, device: str,
                      preds_path: Path | None = None) -> dict:
    replies = generate(model, tokenizer, rows, max_new_tokens, device)
    preds, ok = {}, {}
    for rid, reply in replies.items():
        preds[rid], ok[rid] = parsed(reply)
    if preds_path is not None:
        p = check_private(preds_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("".join(json.dumps({"id": rid, "labels": preds[rid], "parsed": ok[rid]}, ensure_ascii=False) + "\n"
                             for rid in sorted(preds)), encoding="utf-8")
    return score_rows(rows, preds, ok)


def main(argv: list[str] | None = None) -> int:
    from . import config as C
    from .train_sft import load_dataset, load_model, resolve_device

    p = argparse.ArgumentParser(prog="python -m evals.flywheel.predict", description=__doc__.split("\n\n")[0])
    p.add_argument("--config", type=Path, required=True)
    p.add_argument("--dataset", type=Path, required=True, help="a folder written by `python -m artifacts.trainrec dataset`")
    p.add_argument("--adapter", type=Path, help="LoRA adapter folder; without it the base model is scored")
    p.add_argument("--out", type=Path, help="predictions JSONL (must be under data/private/ if inside the repo)")
    a = p.parse_args(argv)
    cfg = C.load(a.config)
    ds = load_dataset(a.dataset)
    device = resolve_device(cfg["device"])
    model, tok = load_model(cfg, device, adapter=a.adapter)
    rows = ds["dev"][: cfg["eval"]["limit"]] if cfg["eval"]["limit"] else ds["dev"]
    print(json.dumps(predict_and_score(model, tok, rows, cfg["eval"]["max_new_tokens"], device, a.out), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
