"""Model 0 service settings, read from the environment. Defaults are in the root .env.example."""

from __future__ import annotations

import os
from dataclasses import dataclass

# The llama.cpp server that holds the Phi-4 base and the Model 0 LoRA (runtime/serve/model0.sh).
DEFAULT_LLAMA_URL = "http://127.0.0.1:8082"


@dataclass(frozen=True)
class Model0Settings:
    llama_url: str
    model: str
    quant: str
    timeout_s: float

    @classmethod
    def from_env(cls) -> "Model0Settings":
        return cls(
            llama_url=os.environ.get("MODEL0_LLAMA_URL", DEFAULT_LLAMA_URL).rstrip("/"),
            # Labels reported in every answer, so results say which weights produced them.
            model=os.environ.get("MODEL0_MODEL", "phi-4+model_0_streaming_timestamp"),
            quant=os.environ.get("MODEL0_QUANT", "Q4_K_M"),
            timeout_s=float(os.environ.get("MODEL0_TIMEOUT_S", "120")),
        )
