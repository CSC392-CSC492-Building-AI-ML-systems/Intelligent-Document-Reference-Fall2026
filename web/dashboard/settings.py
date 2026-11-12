"""Privacy settings (KAN-115): one local JSON file that capture reads.

Location: $AUTODOCS_SETTINGS, else ~/.config/autodocs/privacy.json. It never
leaves the machine and is never committed.

    {"extra_terms": ["AcmeCorp"]}   # always scrubbed (customer / project names)

What may be sent to a cloud model is not stored here: the Privacy page reads
and changes it through the model router's own API (router_policy.py), so the
router (runtime/model_router, KAN-9) stays the only place it is decided.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {"extra_terms": []}


def path() -> Path:
    env = os.environ.get("AUTODOCS_SETTINGS")
    return Path(env) if env else Path.home() / ".config" / "autodocs" / "privacy.json"


def normalize(raw: Any) -> dict:
    """Coerce anything into a valid settings dict (unknown keys dropped, bad values -> defaults)."""
    s = json.loads(json.dumps(DEFAULTS))
    if not isinstance(raw, dict):
        return s
    terms = raw.get("extra_terms")
    if isinstance(terms, list):
        seen: list[str] = []
        for t in terms:
            if isinstance(t, str) and t.strip() and t.strip() not in seen:
                seen.append(t.strip())
        s["extra_terms"] = seen
    return s


def load(p: Path | None = None) -> dict:
    p = p or path()
    try:
        return normalize(json.loads(p.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return normalize(None)


def save(settings: dict, p: Path | None = None) -> Path:
    p = p or path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(normalize(settings), indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, p)
    return p
