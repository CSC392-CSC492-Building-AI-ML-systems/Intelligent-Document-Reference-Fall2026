"""Small LoRA SFT run on exported training records, scored on dev (KAN-66, acceptance F7).

    # 1. records -> chat SFT dataset (the KAN-82/83 exporter; consent, licence and scrubbing gates apply)
    python -m artifacts.trainrec dataset SESSIONS_DIR -o data/private/flywheel/datasets/NAME
    # 2. train, score on dev, write evals/results/flywheel/<run_id>.json
    python -m evals.flywheel.train_sft --config evals/flywheel/configs/sft_small.yaml \
        --dataset data/private/flywheel/datasets/NAME

The run trains on ``sft.train.jsonl`` and scores on ``sft.dev.jsonl``. It never reads the test split: the test
split is scored once, at the final audit (KAN-68/KAN-118). Loss is on the assistant answer only.

The adapter and the predictions go to ``data/private/flywheel/runs/<run_id>/`` (gitignored). The results file
holds numbers and hashes only; a failed run still writes one, with ``status: "failed"`` and the reason.
Training needs ``evals/flywheel/requirements-train.txt``; nothing else in the repo does.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import platform
import random
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Sequence

from . import config as C
from . import results as R
from .predict import PRIVATE, REPO, check_private, predict_and_score

RESULTS_DIR = REPO / "evals" / "results" / "flywheel"
RUNS_DIR = PRIVATE / "flywheel" / "runs"
TRAIN_DEPS = "evals/flywheel/requirements-train.txt"
CURVE_POINTS = 200


class RunError(RuntimeError):
    """A reason the run cannot go on. Its message goes into the results file, so it never holds record text."""


# -- dataset -------------------------------------------------------------------------------------------------


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_dataset(folder: Path) -> dict:
    """The train and dev SFT rows of a ``artifacts.trainrec dataset`` folder, plus hashes for the results file.

    Refuses a folder whose manifest puts one session in two splits, and never opens ``sft.test.jsonl``.
    """
    folder = Path(folder)
    manifest_path = folder / "manifest.json"
    for p in (manifest_path, folder / "sft.train.jsonl", folder / "sft.dev.jsonl"):
        if not p.is_file():
            raise RunError(f"dataset folder is missing {p.name}; build it with `python -m artifacts.trainrec dataset`")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    seen: dict[str, str] = {}
    for split, info in (manifest.get("splits") or {}).items():
        for sid in info.get("sessions", []):
            if sid in seen and seen[sid] != split:
                raise RunError(f"manifest puts one session in both {seen[sid]} and {split}; rebuild the dataset")
            seen[sid] = split
    train, dev = _rows(folder / "sft.train.jsonl"), _rows(folder / "sft.dev.jsonl")
    if not train:
        raise RunError("sft.train.jsonl is empty: nothing to train on")
    if not dev:
        raise RunError("sft.dev.jsonl is empty: nothing to score on (the test split is never used instead)")
    teacher = manifest.get("teacher")  # a distill.py folder: which teacher labelled it, as counts
    return {
        "train": train, "dev": dev, "teacher": teacher if isinstance(teacher, dict) else None,
        "info": {"manifest_sha256": _sha256(manifest_path), "train_sha256": _sha256(folder / "sft.train.jsonl"),
                 "dev_sha256": _sha256(folder / "sft.dev.jsonl"), "n_train": len(train), "n_dev": len(dev),
                 "redaction_versions": list(manifest.get("redaction_versions") or [])},
    }


def encode(tokenizer, messages: Sequence[dict], max_seq_len: int) -> tuple[list[int], list[int]] | None:
    """Token ids and labels for one chat row; labels are -100 on everything but the assistant answer.

    The prompt part is the chat template with the generation prompt, exactly what ``predict`` sends, so the
    model learns to continue the same text it is given at scoring time. A row longer than ``max_seq_len`` is
    dropped (``None``) rather than cut, because cutting would remove either the instructions or the answer.
    """
    prompt = tokenizer.apply_chat_template(list(messages[:-1]), tokenize=False, add_generation_prompt=True)
    answer = messages[-1]["content"] + (tokenizer.eos_token or "")
    p_ids = tokenizer(prompt, add_special_tokens=False)["input_ids"]
    a_ids = tokenizer(answer, add_special_tokens=False)["input_ids"]
    if len(p_ids) + len(a_ids) > max_seq_len:
        return None
    return p_ids + a_ids, [-100] * len(p_ids) + list(a_ids)


# -- model ---------------------------------------------------------------------------------------------------


def _stack():
    try:
        import peft
        import torch
        import transformers
    except ImportError as e:
        raise RunError(f"training dependencies are not installed ({e.name}); pip install -r {TRAIN_DEPS}") from None
    return torch, transformers, peft


def resolve_device(name: str) -> str:
    torch, _, _ = _stack()
    if name != "auto":
        return name
    if torch.cuda.is_available():
        return "cuda"
    if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def load_model(cfg: dict, device: str, adapter: Path | None = None, train: bool = False):
    torch, transformers, peft = _stack()
    dtype = getattr(torch, cfg["dtype"])
    tok = transformers.AutoTokenizer.from_pretrained(cfg["base_model"], revision=cfg["revision"])
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    model = transformers.AutoModelForCausalLM.from_pretrained(  # router-exempt: local fine-tuning (KAN-66), no served model call
        cfg["base_model"], revision=cfg["revision"], dtype=dtype)
    model.to(device)
    if adapter is not None:
        model = peft.PeftModel.from_pretrained(model, str(adapter), is_trainable=train)
    elif train:
        lora = cfg["lora"]
        model = peft.get_peft_model(model, peft.LoraConfig(
            r=lora["r"], lora_alpha=lora["alpha"], lora_dropout=lora["dropout"],
            target_modules=list(lora["target_modules"]), task_type="CAUSAL_LM"))
    return model, tok


def seed_everything(seed: int) -> None:
    torch, transformers, _ = _stack()
    random.seed(seed)
    transformers.set_seed(seed)
    torch.manual_seed(seed)


def train(model, examples: list[tuple[list[int], list[int]]], cfg: dict, device: str) -> dict:
    """Plain LoRA SFT loop: batch size 1, gradient accumulation, linear warmup then constant LR."""
    torch, _, _ = _stack()
    t = cfg["train"]
    params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(params, lr=t["lr"])
    steps = t["max_steps"] or -(-len(examples) * t["epochs"] // t["grad_accum"])
    order = random.Random(cfg["seed"])
    queue: list[int] = []
    losses: list[float] = []
    model.train()
    for step in range(steps):
        for g in opt.param_groups:
            g["lr"] = t["lr"] * min(1.0, (step + 1) / t["warmup_steps"]) if t["warmup_steps"] else t["lr"]
        total = 0.0
        for _ in range(t["grad_accum"]):
            if not queue:
                queue = list(range(len(examples)))
                order.shuffle(queue)
            ids, labels = examples[queue.pop()]
            out = model(input_ids=torch.tensor([ids], device=device), labels=torch.tensor([labels], device=device))
            (out.loss / t["grad_accum"]).backward()
            total += out.loss.item() / t["grad_accum"]
        opt.step()
        opt.zero_grad()
        losses.append(round(total, 6))
    stride = max(1, len(losses) // CURVE_POINTS)
    return {"steps": steps, "epochs": round(steps * t["grad_accum"] / len(examples), 3),
            "loss_first": losses[0], "loss_last": losses[-1], "loss_min": min(losses), "loss_curve": losses[::stride]}


# -- run -----------------------------------------------------------------------------------------------------


def _git() -> dict:
    def run(*args: str) -> str:
        try:
            return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""

    return {"sha": run("rev-parse", "HEAD") or None, "dirty": bool(run("status", "--porcelain", "--untracked-files=no"))}


def _environment() -> dict:
    env = {"python": platform.python_version(), "platform": platform.system().lower(), "machine": platform.machine()}
    for name in ("torch", "transformers", "peft"):
        mod = sys.modules.get(name)
        if mod is not None:
            env[name] = getattr(mod, "__version__", None)
    return env


def _adapter_sha256(folder: Path) -> str | None:
    files = sorted(p for p in folder.glob("adapter_model.*") if p.is_file())
    if not files:
        return None
    h = hashlib.sha256()
    for p in files:
        h.update(p.name.encode() + b"\0" + p.read_bytes())
    return h.hexdigest()


def run(cfg: dict, dataset_dir: Path, run_dir: Path, results_path: Path, notes: str | None = None) -> dict:
    """One run end to end. Always writes ``results_path``; returns the document it wrote."""
    doc: dict[str, Any] = {
        "schema": R.RESULT_SCHEMA, "run_id": cfg["run_id"], "kind": cfg["kind"], "run_type": cfg["run_type"],
        "counts_as_result": cfg["run_type"] != "cpu-smoke", "status": "failed", "reason": None,
        "base_model": cfg["base_model"], "revision": cfg["revision"], "config_sha256": C.sha256(cfg),
        "dataset": None, "split": "dev", "score": None, "training": None, "adapter": None,
        "git": _git(), "date": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if notes:
        doc["notes"] = notes
    started = time.monotonic()
    try:
        run_dir = check_private(run_dir)
        if cfg["kind"] == "dpo":
            raise RunError("a dpo config runs with python -m evals.flywheel.train_dpo")
        ds = load_dataset(dataset_dir)
        doc["dataset"] = dict(ds["info"])
        if ds["teacher"] is not None:
            doc["teacher"] = ds["teacher"]
        if cfg["kind"] in ("sft-rationale", "distill") and ds["teacher"] is None:
            raise RunError(f"a {cfg['kind']} run needs a dataset folder built by python -m evals.flywheel.distill")
        device = resolve_device(cfg["device"])
        seed_everything(cfg["seed"])
        model, tok = load_model(cfg, device, train=True)
        examples = [e for e in (encode(tok, r["messages"], cfg["max_seq_len"]) for r in ds["train"]) if e is not None]
        doc["dataset"]["n_train_used"] = len(examples)
        doc["dataset"]["n_dropped_too_long"] = len(ds["train"]) - len(examples)
        if not examples:
            raise RunError(f"every training row is longer than max_seq_len={cfg['max_seq_len']}")
        trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
        total = sum(p.numel() for p in model.parameters())
        doc["training"] = {**train(model, examples, cfg, device), "device": device, "dtype": cfg["dtype"],
                           "trainable_params": trainable, "total_params": total}
        adapter_dir = run_dir / "adapter"
        model.save_pretrained(str(adapter_dir))
        doc["adapter"] = {"location": "local", "sha256": _adapter_sha256(adapter_dir), "hub_repo": None}
        rows = ds["dev"][: cfg["eval"]["limit"]] if cfg["eval"]["limit"] else ds["dev"]
        doc["score"] = predict_and_score(model, tok, rows, cfg["eval"]["max_new_tokens"], device,
                                         run_dir / "predictions.dev.jsonl")
        if cfg["push_to_hub"]:
            import os

            if os.environ.get("HF_TOKEN"):
                model.push_to_hub(cfg["push_to_hub"], private=True, token=os.environ["HF_TOKEN"])
                doc["adapter"].update(location="hub", hub_repo=cfg["push_to_hub"])
            else:
                doc["notes"] = ((doc.get("notes") or "") + " Adapter kept local: HF_TOKEN not set.").strip()
        doc["status"] = "completed"
    except RunError as e:
        doc["reason"] = str(e)
    except Exception as e:  # noqa: BLE001 - any crash is recorded, never lost (README: a failed run still writes a file)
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
    p = argparse.ArgumentParser(prog="python -m evals.flywheel.train_sft", description=__doc__.split("\n\n")[0])
    p.add_argument("--config", type=Path, required=True, help="evals/flywheel/configs/*.yaml")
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
    summary = {"status": doc["status"], "reason": doc["reason"], "results": str(results_path),
               "score": doc["score"], "wall_seconds": (doc["training"] or {}).get("wall_seconds")}
    print(json.dumps(summary, indent=2), file=sys.stderr)
    return 0 if doc["status"] == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
