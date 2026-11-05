"""The old Model 2 (the previous team's "Model 3", the Dockerizer): the checks
that would have to pass before option A in `docs/KAN-14-dockerfile.md` could be
revived.

Nothing here downloads anything. KAN-73 assessed the adapter from its public
metadata only; the shared brief forbids model weights in this repo. Point
`AUTODOCS_MODEL2_ADAPTER` at a local adapter directory (or an offline Hugging
Face cache snapshot) to turn the first check on; the generation checks need a
GPU booked through KAN-65.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

import spec

ADAPTER = os.environ.get(spec.ADAPTER_ENV)


@pytest.fixture
def adapter_dir() -> Path:
    if not ADAPTER:
        pytest.skip(f"set {spec.ADAPTER_ENV} to a local copy of {spec.MODEL2['hf_repo']} "
                    "(not downloaded here: shared brief rule 4 keeps weights out of the repo)")
    p = Path(ADAPTER)
    if not (p / "adapter_config.json").is_file():
        pytest.fail(f"{spec.ADAPTER_ENV}={p} has no adapter_config.json")
    return p


def test_adapter_is_the_adapter_that_was_assessed(adapter_dir):
    """The recorded assessment matches the files on disk: a LoRA adapter, not
    merged weights, on the Unsloth bnb-4bit DeepSeek-R1-Distill-Llama-8B base."""
    cfg = json.loads((adapter_dir / "adapter_config.json").read_text(encoding="utf-8"))
    assert cfg["peft_type"] == spec.MODEL2["peft_type"]
    assert cfg["base_model_name_or_path"] == spec.MODEL2["base_model"]
    assert cfg["r"] == spec.MODEL2["r"] and cfg["lora_alpha"] == spec.MODEL2["lora_alpha"]
    assert set(cfg["target_modules"]) == set(spec.MODEL2["target_modules"])
    assert not list(adapter_dir.glob("model*.safetensors")), \
        "merged base weights found; the assessment says this repo has the adapter only"


def test_adapter_loads_on_the_recorded_base(adapter_dir):
    """Loading the adapter needs the bnb-4bit base, so bitsandbytes and CUDA.
    This is the check KAN-65's GPU booking exists for."""
    pytest.importorskip("peft", reason="peft is not installed; KAN-50/KAN-65 own the serving environment")
    torch = pytest.importorskip("torch", reason="torch is not installed; KAN-50/KAN-65 own the serving environment")
    if not torch.cuda.is_available():
        pytest.skip(f"no CUDA device: {spec.MODEL2['base_model']} is a bitsandbytes 4-bit checkpoint and "
                    "cannot be loaded on CPU or MPS (KAN-65 books the GPU)")
    pytest.skip("KAN-74 owns the first real generation run; KAN-73 only records what it would need")


def test_generated_dockerfile_from_the_model_passes_the_same_checks():
    """D9's real body: a Dockerfile written by the model goes through exactly the
    same D1-D8 checks as the template path, and is rejected otherwise."""
    pytest.skip(f"needs {spec.CHECKS['D9'][1]} and the router task 'generate_artifact' (PR #13)")


def test_the_pipeline_does_not_produce_the_input_the_model_expects(root):
    """Why option A needs a bridge, stated as a check: the model was trained on
    keystroke-level `<recording>` XML, and nothing in this repo emits that."""
    assert "keystroke" in spec.MODEL2["input_shape"]
    xml = sorted((root / "data").rglob("*.xml")) if (root / "data").is_dir() else []
    assert not xml, f"unexpected XML session data in data/: {[str(p) for p in xml]}"
