"""LoRA DPO run on preference pairs, scored on dev (KAN-67, matrix row ``dpo_v0``).

    # pairs come from the same dataset folder as SFT (artifacts.trainrec writes dpo.train.jsonl from corrections)
    python -m artifacts.trainrec dataset SESSIONS_DIR -o data/private/flywheel/datasets/NAME
    python -m evals.flywheel.train_dpo --config evals/flywheel/configs/dpo_v0.yaml \\
        --dataset data/private/flywheel/datasets/NAME

Pairs (config ``dpo.pairs``):

* ``corrections``: ``dpo.train.jsonl``, chosen = the human-corrected answer, rejected = the model's original. A pair
  exists only where a correction changed a field in ``TRAINED_FIELDS`` (docs/KAN-12-flywheel.md section 2.1 R4).
* ``gold-vs-rules``: a stand-in until corrections exist (KAN-67 handoff, option c). For each ``sft.train.jsonl`` row,
  chosen = the gold answer and rejected = the rule baseline's answer (``understanding.modelio.rules``) in the trained
  fields. A row where the rules already agree with gold in every trained field gives no pair. Results built on these
  pairs say so in ``pairs.source``; they are not evidence about human preferences.
* ``corrections+gold-vs-rules``: both; a row with a human pair gets no bootstrap pair.

The loss is the standard DPO loss (Rafailov et al. 2023) on the summed log-probability of the answer tokens. The
reference model is the starting point with the new LoRA switched off: the base model, or the SFT model when
``dpo.init_adapter`` names an SFT adapter (it is merged into the base first). Only ``train`` pairs are trained on, the
score is on ``sft.dev.jsonl`` with the same scorer as SFT, and the test split is never opened.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import random
import sys
import time
from pathlib import Path
from typing import Any

from . import config as C
from . import results as R
from .predict import REPO, check_private, predict_and_score
from .train_sft import (RESULTS_DIR, RUNS_DIR, RunError, _adapter_sha256, _environment, _git, _rows, _sha256, _stack,
                        encode, load_dataset, load_model, resolve_device, seed_everything)

CURVE_POINTS = 200


# -- pairs ---------------------------------------------------------------------------------------------------


def _answer(labels: dict) -> str:
    return json.dumps(labels, ensure_ascii=False)  # the same text artifacts.trainrec.dataset writes


def gold_vs_rules(sft_rows: list[dict]) -> tuple[list[dict], dict]:
    """Bootstrap pairs from gold SFT rows: chosen = gold answer, rejected = the rule baseline's trained fields.

    Like a correction pair (R4), the rejected answer differs from the chosen one in ``TRAINED_FIELDS`` only, so the
    pair teaches the tags and the wording, never depth or the other bookkeeping fields.
    """
    from artifacts.trainrec.core import TRAINED_FIELDS, response_labels
    from understanding.modelio.rules import RuleAnnotator

    rules = RuleAnnotator()
    pairs, agree, no_answer = [], 0, 0
    for r in sft_rows:
        gold = json.loads(r["messages"][-1]["content"])
        try:
            said = response_labels(json.loads(rules.complete("annotate", [], r["messages"][-2]["content"])))
        except (KeyError, ValueError):
            no_answer += 1  # the rules give no answer for navigation-only steps (cd, pwd)
            continue
        if all(gold.get(f) == said[f] for f in TRAINED_FIELDS):
            agree += 1
            continue
        rejected = {**gold, **{f: said[f] for f in TRAINED_FIELDS}}
        pairs.append({"prompt": r["messages"][:-1], "chosen": [r["messages"][-1]],
                      "rejected": [{"role": "assistant", "content": _answer(rejected)}],
                      "meta": {**r["meta"], "label_source": "gold-vs-rules"}})
    return pairs, {"n_rules_agree": agree, "n_rules_no_answer": no_answer}


def load_pairs(folder: Path, source: str) -> dict:
    """Training pairs for one run, plus counts for the results file. Reads train files only."""
    folder = Path(folder)
    human: list[dict] = []
    if "corrections" in source:
        path = folder / "dpo.train.jsonl"
        human = _rows(path) if path.is_file() else []
    boot: list[dict] = []
    counts: dict[str, Any] = {"n_rules_agree": 0, "n_rules_no_answer": 0}
    if "gold-vs-rules" in source:
        have = {p["meta"]["id"] for p in human}
        boot, counts = gold_vs_rules([r for r in _rows(folder / "sft.train.jsonl") if r["meta"]["id"] not in have])
    pairs = human + boot
    if not pairs:
        hint = (" (no corrections in the train split; dpo.pairs: corrections+gold-vs-rules adds the bootstrap)"
                if source == "corrections" else "")
        raise RunError(f"no preference pairs from {source!r}{hint}")
    return {"pairs": pairs, "info": {"source": source, "n_human_corrected": len(human), "n_gold_vs_rules": len(boot),
                                     **counts}}


def encode_pair(tok, pair: dict, max_seq_len: int) -> tuple[tuple, tuple] | None:
    c = encode(tok, list(pair["prompt"]) + list(pair["chosen"]), max_seq_len)
    r = encode(tok, list(pair["prompt"]) + list(pair["rejected"]), max_seq_len)
    return None if c is None or r is None else (c, r)


# -- loss ----------------------------------------------------------------------------------------------------


def answer_logp(model, ids: list[int], labels: list[int], device: str):
    """Summed log-probability of the answer tokens (labels != -100), which sit at the end of the sequence.

    Only the logits that predict answer tokens are computed (``logits_to_keep``), which keeps a long prompt cheap.
    """
    torch, _, _ = _stack()
    import torch.nn.functional as F

    n = sum(1 for x in labels if x != -100)
    inp = torch.tensor([ids], device=device)
    try:
        logits = model(input_ids=inp, logits_to_keep=n + 1).logits[0, :-1]
    except TypeError:  # an older model class without logits_to_keep
        logits = model(input_ids=inp).logits[0, -(n + 1) : -1]
    target = torch.tensor(labels[-n:], device=device)
    return -F.cross_entropy(logits.float(), target, reduction="sum")


def dpo_loss(pi_c, pi_r, ref_c, ref_r, beta: float):
    """-log sigmoid(beta * ((pi_c - ref_c) - (pi_r - ref_r))); also returns the margin, for the log."""
    torch, _, _ = _stack()
    margin = beta * ((pi_c - ref_c) - (pi_r - ref_r))
    return -torch.nn.functional.logsigmoid(margin), margin


def reference_logps(model, encoded: list, device: str) -> list[tuple[float, float]]:
    """Reference log-probs, once per pair: the policy with its new LoRA switched off."""
    torch, _, _ = _stack()
    model.eval()
    out = []
    with torch.no_grad(), model.disable_adapter():
        for (c_ids, c_lab), (r_ids, r_lab) in encoded:
            out.append((answer_logp(model, c_ids, c_lab, device).item(), answer_logp(model, r_ids, r_lab, device).item()))
    return out


def train(model, encoded: list, refs: list[tuple[float, float]], cfg: dict, device: str) -> dict:
    """Plain LoRA DPO loop: one pair per micro-step, gradient accumulation, linear warmup then constant LR."""
    torch, _, _ = _stack()
    t, beta = cfg["train"], float(cfg["dpo"]["beta"])
    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=t["lr"])
    steps = t["max_steps"] or -(-len(encoded) * t["epochs"] // t["grad_accum"])
    order = random.Random(cfg["seed"])
    queue: list[int] = []
    losses: list[float] = []
    margins: list[float] = []
    model.train()
    for step in range(steps):
        for g in opt.param_groups:
            g["lr"] = t["lr"] * min(1.0, (step + 1) / t["warmup_steps"]) if t["warmup_steps"] else t["lr"]
        total = 0.0
        for _ in range(t["grad_accum"]):
            if not queue:
                queue = list(range(len(encoded)))
                order.shuffle(queue)
            k = queue.pop()
            (c_ids, c_lab), (r_ids, r_lab) = encoded[k]
            loss, margin = dpo_loss(answer_logp(model, c_ids, c_lab, device), answer_logp(model, r_ids, r_lab, device),
                                    refs[k][0], refs[k][1], beta)
            (loss / t["grad_accum"]).backward()
            total += loss.item() / t["grad_accum"]
            margins.append(margin.item())
        opt.step()
        opt.zero_grad()
        losses.append(round(total, 6))
    last = margins[-min(len(margins), len(encoded)) :]
    stride = max(1, len(losses) // CURVE_POINTS)
    return {"steps": steps, "epochs": round(steps * t["grad_accum"] / len(encoded), 3), "beta": beta,
            "loss_first": losses[0], "loss_last": losses[-1], "loss_min": min(losses), "loss_curve": losses[::stride],
            "reward_accuracy_last": round(sum(m > 0 for m in last) / len(last), 4),
            "reward_margin_last": round(sum(last) / len(last), 6)}


# -- run -----------------------------------------------------------------------------------------------------


def _resolve(path: str) -> Path:
    p = Path(path)
    return p if p.is_absolute() else REPO / p


def policy_model(cfg: dict, device: str):
    """The model DPO trains: base (+ merged SFT adapter when ``dpo.init_adapter`` is set) + a fresh LoRA."""
    init = cfg["dpo"]["init_adapter"]
    if init is None:
        model, tok = load_model(cfg, device, train=True)
        return model, tok, None
    folder = _resolve(init)
    if not (folder / "adapter_config.json").is_file():
        raise RunError(f"dpo.init_adapter {init!r} is not a LoRA adapter folder (no adapter_config.json)")
    _, _, peft = _stack()
    model, tok = load_model(cfg, device, adapter=folder)
    model = model.merge_and_unload()  # the SFT model becomes the base, and the reference
    lora = cfg["lora"]
    model = peft.get_peft_model(model, peft.LoraConfig(
        r=lora["r"], lora_alpha=lora["alpha"], lora_dropout=lora["dropout"],
        target_modules=list(lora["target_modules"]), task_type="CAUSAL_LM"))
    return model, tok, _adapter_sha256(folder)


def run(cfg: dict, dataset_dir: Path, run_dir: Path, results_path: Path, notes: str | None = None) -> dict:
    """One DPO run end to end. Always writes ``results_path``; returns the document it wrote."""
    doc: dict[str, Any] = {
        "schema": R.RESULT_SCHEMA, "run_id": cfg["run_id"], "kind": "dpo", "run_type": cfg["run_type"],
        "counts_as_result": cfg["run_type"] != "cpu-smoke", "status": "failed", "reason": None,
        "base_model": cfg["base_model"], "revision": cfg["revision"], "config_sha256": C.sha256(cfg),
        "dataset": None, "split": "dev", "score": None, "training": None, "adapter": None, "pairs": None,
        "git": _git(), "date": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if notes:
        doc["notes"] = notes
    if "gold-vs-rules" in cfg["dpo"]["pairs"]:
        doc["notes"] = ((doc.get("notes") or "") + " Pairs include the gold-vs-rules bootstrap (rejected = the rule "
                        "baseline), not human preferences.").strip()
    started = time.monotonic()
    try:
        run_dir = check_private(run_dir)
        if cfg["kind"] != "dpo":
            raise RunError(f"config kind is {cfg['kind']!r}; train_dpo runs kind: dpo")
        ds = load_dataset(dataset_dir)
        doc["dataset"] = dict(ds["info"])
        p = load_pairs(dataset_dir, cfg["dpo"]["pairs"])
        doc["pairs"] = dict(p["info"])
        dpo_train = Path(dataset_dir) / "dpo.train.jsonl"
        if dpo_train.is_file():
            doc["dataset"]["dpo_train_sha256"] = _sha256(dpo_train)
        device = resolve_device(cfg["device"])
        seed_everything(cfg["seed"])
        model, tok, init_sha = policy_model(cfg, device)
        encoded = [e for e in (encode_pair(tok, x, cfg["max_seq_len"]) for x in p["pairs"]) if e is not None]
        doc["pairs"]["n_used"] = len(encoded)
        doc["pairs"]["n_dropped_too_long"] = len(p["pairs"]) - len(encoded)
        if not encoded:
            raise RunError(f"every pair is longer than max_seq_len={cfg['max_seq_len']}")
        refs = reference_logps(model, encoded, device)
        trainable = sum(x.numel() for x in model.parameters() if x.requires_grad)
        total = sum(x.numel() for x in model.parameters())
        doc["training"] = {**train(model, encoded, refs, cfg, device), "device": device, "dtype": cfg["dtype"],
                           "trainable_params": trainable, "total_params": total}
        adapter_dir = run_dir / "adapter"
        model.save_pretrained(str(adapter_dir))
        doc["adapter"] = {"location": "local", "sha256": _adapter_sha256(adapter_dir), "hub_repo": None,
                          "init_adapter_sha256": init_sha}
        rows = ds["dev"][: cfg["eval"]["limit"]] if cfg["eval"]["limit"] else ds["dev"]
        doc["score"] = predict_and_score(model, tok, rows, cfg["eval"]["max_new_tokens"], device,
                                         run_dir / "predictions.dev.jsonl")
        doc["status"] = "completed"
    except RunError as e:
        doc["reason"] = str(e)
    except Exception as e:  # noqa: BLE001 - any crash is recorded, never lost
        import traceback

        traceback.print_exc()
        doc["reason"] = f"{type(e).__name__} during the run; the traceback is in the console log"
    finally:
        if doc["training"] is not None:
            doc["training"]["wall_seconds"] = round(time.monotonic() - started, 1)
        doc["environment"] = _environment()
        R.write(results_path, doc)
    return doc


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m evals.flywheel.train_dpo", description=__doc__.split("\n\n")[0])
    p.add_argument("--config", type=Path, required=True, help="evals/flywheel/configs/dpo_*.yaml")
    p.add_argument("--dataset", type=Path, required=True, help="a folder written by `python -m artifacts.trainrec dataset`")
    p.add_argument("--eval-split", default="dev", help="always dev; test is refused (final audit only)")
    p.add_argument("--run-dir", type=Path, help="adapter + predictions (default data/private/flywheel/runs/<run_id>)")
    p.add_argument("--results", type=Path, help="results file (default evals/results/flywheel/<run_id>.json)")
    p.add_argument("--notes", help="free text for the results file; no recording content")
    a = p.parse_args(argv)
    if a.eval_split != "dev":
        print("refused: the test split is for the final audit only (KAN-68/KAN-118); runs are scored on dev",
              file=sys.stderr)
        return 2
    try:
        cfg = C.load(a.config)
    except (OSError, C.ConfigError) as e:
        print(f"bad config: {e}", file=sys.stderr)
        return 2
    results_path = a.results or RESULTS_DIR / f"{cfg['run_id']}.json"
    doc = run(cfg, a.dataset, a.run_dir or RUNS_DIR / cfg["run_id"], results_path, a.notes)
    summary = {"status": doc["status"], "reason": doc["reason"], "results": str(results_path), "pairs": doc["pairs"],
               "score": doc["score"], "wall_seconds": (doc["training"] or {}).get("wall_seconds")}
    print(json.dumps(summary, indent=2), file=sys.stderr)
    return 0 if doc["status"] == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
