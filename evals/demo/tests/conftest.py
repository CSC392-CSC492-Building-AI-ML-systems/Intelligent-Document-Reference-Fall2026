"""Lets pytest import the pipeline packages from the repo root."""

import sys
from pathlib import Path

_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
