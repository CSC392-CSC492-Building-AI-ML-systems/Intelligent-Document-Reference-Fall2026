"""Make ``evals/`` importable as the root of the ``bench`` package.

``evals/conftest.py`` belongs to KAN-61; this one keeps the KAN-64 tests runnable
on their own with ``cd evals && python -m pytest bench/tests -q``.
"""

from __future__ import annotations

import sys
from pathlib import Path

EVALS_ROOT = Path(__file__).resolve().parents[2]
if str(EVALS_ROOT) not in sys.path:
    sys.path.insert(0, str(EVALS_ROOT))
