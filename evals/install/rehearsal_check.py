"""Verify README install paths and key CLI entrypoints (KAN-119).

    python evals/install/rehearsal_check.py
    python evals/install/rehearsal_check.py path/to/README.md

Prints a gap list and exits 1 when anything critical is missing. Does not run pip or pytest.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

REQUIREMENTS = [
    "capture/requirements.txt",  # optional in README install line — still checked if present
    "understanding/requirements.txt",
    "runtime/requirements.txt",
    "artifacts/requirements.txt",
    "knowledge/requirements.txt",
    "requirements-dev.txt",
]

PATHS = [
    "data/samples/golden/nginx-fix.cast",
    "data/samples/schema_v1_sessions",
    "evals/install/clean_install.sh",
    "evals/install/readme_steps.py",
    ".github/workflows/ci.yml",
    "docs/KAN-22-testing-and-ci.md",
]

MODULES = [
    "capture.live",
    "evals.bench",
    "artifacts.generate",
    "artifacts.postmortem",
    "understanding.streaming",
    "knowledge.sessions.tools",
]


def _gaps(readme: Path) -> list[str]:
    gaps: list[str] = []
    for rel in REQUIREMENTS:
        p = ROOT / rel
        if not p.is_file():
            if rel == "capture/requirements.txt":
                continue  # README says capture may be stdlib-only
            gaps.append(f"missing file: {rel}")
    for rel in PATHS:
        p = ROOT / rel
        if rel.endswith("_sessions"):
            if not p.is_dir() or not list(p.glob("*.events.jsonl")):
                gaps.append(f"missing or empty: {rel}/")
        elif not p.exists():
            gaps.append(f"missing path: {rel}")
    for mod in MODULES:
        if importlib.util.find_spec(mod) is None:
            gaps.append(f"python -m {mod.split('.')[0]} not importable (module {mod!r})")
    if readme.is_file():
        text = readme.read_text(encoding="utf-8")
        if "## Install" not in text:
            gaps.append("README has no '## Install' section")
        else:
            from evals.install.readme_steps import install_blocks

            if not install_blocks(text):
                gaps.append("README '## Install' has no bash code blocks")
            for token in ("python -m capture.live import", "sessions.tools", "python -m artifacts.generate"):
                if token not in text:
                    gaps.append(f"README install section does not mention {token!r}")
            for req in re.findall(r"-r\s+(\S+)", "\n".join(install_blocks(text))):
                if not (ROOT / req).is_file() and req != "capture/requirements.txt":
                    gaps.append(f"README installs missing requirements file: {req}")
    else:
        gaps.append(f"README not found: {readme}")
    return gaps


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    readme = ROOT / (args[0] if args else "README.md")
    gaps = _gaps(readme)
    if gaps:
        print("Gaps (fix README, paths, or PYTHONPATH from repo root):", file=sys.stderr)
        for g in gaps:
            print(f"  - {g}", file=sys.stderr)
        return 1
    print(f"OK: {len(MODULES)} entrypoints and README install steps look consistent ({readme.relative_to(ROOT)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())