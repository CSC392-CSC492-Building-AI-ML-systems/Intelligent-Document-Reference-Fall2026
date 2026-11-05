"""Append-only JSONL log of routing decisions. Never stores prompt text, only its hash."""

import hashlib
import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def prompt_hash(messages: list[dict[str, Any]]) -> str:
    return hashlib.sha256(json.dumps(messages, sort_keys=True).encode()).hexdigest()


class DecisionLogger:
    def __init__(self, path: str | Path | None) -> None:
        self._path = Path(path) if path else None
        self._lock = threading.Lock()
        if self._path:
            self._path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, record: dict[str, Any]) -> None:
        if not self._path:
            return
        line = json.dumps({"ts": datetime.now(timezone.utc).isoformat(), **record}, default=str)
        with self._lock, self._path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
