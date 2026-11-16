"""Makes ``evals.bench`` importable when pytest starts inside ``evals/`` (KAN-141: one import root, the repo's)."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
