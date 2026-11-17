"""Training-run config for the flywheel (KAN-66).

One YAML file describes one run. The CPU smoke config and the GPU config differ only in these values, so the
same commands run on a laptop and on the booked GPU (``configs/sft_smoke_cpu.yaml`` vs ``configs/sft_small.yaml``).
The config hash goes into the results file, so a result can always be traced to the exact settings.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

RUN_TYPES = ("gpu", "cpu-smoke")
# sft: gold labels (train_sft). sft-rationale: gold labels after a teacher rationale, and distill: a teacher's
# labels, both trained by train_sft on a folder distill.py builds. dpo: preference pairs (train_dpo).
KINDS = ("sft", "sft-rationale", "distill", "dpo")
# Where DPO pairs come from: human corrections (artifacts.trainrec dpo.train.jsonl), the gold-vs-rules bootstrap
# (gold answer chosen, rule-baseline answer rejected; a stand-in until corrections exist), or both.
PAIR_SOURCES = ("corrections", "gold-vs-rules", "corrections+gold-vs-rules")
DEVICES = ("auto", "cuda", "mps", "cpu")
DTYPES = ("float32", "bfloat16", "float16")

DEFAULTS: dict[str, Any] = {
    "run_id": None,
    "run_type": None,
    "kind": "sft",
    "base_model": None,
    "revision": None,
    "device": "auto",
    "dtype": "float32",
    "seed": 42,
    "max_seq_len": 2048,
    "lora": {"r": 8, "alpha": 16, "dropout": 0.05, "target_modules": ["q_proj", "k_proj", "v_proj", "o_proj"]},
    "train": {"epochs": 1, "max_steps": None, "lr": 2.0e-4, "grad_accum": 1, "warmup_steps": 0},
    "eval": {"max_new_tokens": 700, "limit": None},
    "dpo": {"beta": 0.1, "init_adapter": None, "pairs": "corrections"},
    "push_to_hub": None,
}


class ConfigError(ValueError):
    pass


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def check(cfg: dict) -> dict:
    """Fill defaults and refuse a config that cannot describe a run. Returns the full config."""
    unknown = set(cfg) - set(DEFAULTS)
    if unknown:
        raise ConfigError(f"unknown config keys: {sorted(unknown)}")
    full = _merge(DEFAULTS, cfg)
    for k in ("run_id", "run_type", "base_model"):
        if not isinstance(full[k], str) or not full[k].strip():
            raise ConfigError(f"config needs {k!r}")
    if not all(c.isalnum() or c in "-_." for c in full["run_id"]):
        raise ConfigError("run_id may only hold letters, digits, '-', '_' and '.' (it names the results file)")
    if full["run_type"] not in RUN_TYPES:
        raise ConfigError(f"run_type must be one of {RUN_TYPES}")
    if full["kind"] not in KINDS:
        raise ConfigError(f"kind must be one of {KINDS}")
    d = full["dpo"]
    if d["pairs"] not in PAIR_SOURCES:
        raise ConfigError(f"dpo.pairs must be one of {PAIR_SOURCES}")
    if not isinstance(d["beta"], (int, float)) or isinstance(d["beta"], bool) or d["beta"] <= 0:
        raise ConfigError("dpo.beta must be a positive number")
    if d["init_adapter"] is not None and (not isinstance(d["init_adapter"], str) or not d["init_adapter"].strip()):
        raise ConfigError("dpo.init_adapter is a path to a LoRA adapter folder, or null")
    if full["device"] not in DEVICES:
        raise ConfigError(f"device must be one of {DEVICES}")
    if full["dtype"] not in DTYPES:
        raise ConfigError(f"dtype must be one of {DTYPES}")
    t = full["train"]
    if t["max_steps"] is None and (not isinstance(t["epochs"], int) or t["epochs"] < 1):
        raise ConfigError("train.epochs must be a positive integer when train.max_steps is not set")
    if t["max_steps"] is not None and (not isinstance(t["max_steps"], int) or t["max_steps"] < 1):
        raise ConfigError("train.max_steps must be a positive integer")
    if not isinstance(t["grad_accum"], int) or t["grad_accum"] < 1:
        raise ConfigError("train.grad_accum must be a positive integer")
    if not isinstance(full["max_seq_len"], int) or full["max_seq_len"] < 64:
        raise ConfigError("max_seq_len must be an integer >= 64")
    return full


def load(path: str | Path) -> dict:
    import yaml

    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ConfigError(f"{path}: a config is a YAML mapping")
    return check(raw)


def sha256(cfg: dict) -> str:
    """Hash of the filled-in config, so two files that mean the same run hash the same.

    ``dpo`` only counts for a DPO run and ``kind`` only when it is not ``sft``, so an SFT config hashes the same
    as it did before KAN-67 added those keys (``sft_smoke_cpu.json`` keeps a hash that can be re-checked)."""
    c = dict(cfg)
    if c.get("kind") != "dpo":
        c.pop("dpo", None)
    if c.get("kind") == "sft":
        c.pop("kind")
    return hashlib.sha256(json.dumps(c, sort_keys=True).encode()).hexdigest()
