# Lets pytest import this package as `retrieval` and the knowledge/ packages
# (search, sessions) from any working directory, the same way knowledge/conftest.py
# does for its own folder. Keep this file next to the package it serves.
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent          # evals/retrieval
REPO = HERE.parents[1]                          # repository root

for path in (HERE.parent, REPO / "knowledge"):  # evals/, knowledge/
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
