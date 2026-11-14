"""KAN-130: `python -m pytest` from the repo root runs every folder, and CI runs every folder.

These guard the three things that broke the root run before: two rootless test modules with the same
file name (pytest refuses to import the second), a folder's requirements file the root install misses,
and a folder with tests that no CI job runs. Standard library only, no network.
"""

import re
from collections import defaultdict
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache"}


def _files(pattern: str) -> list[Path]:
    return [p for p in ROOT.rglob(pattern) if not SKIP_DIRS.intersection(p.relative_to(ROOT).parts)]


def test_rootless_test_modules_have_unique_names():
    """pytest imports a test file outside a package by its bare name, so two `test_x.py` clash."""
    by_name = defaultdict(list)
    for path in _files("test_*.py"):
        if not (path.parent / "__init__.py").exists():
            by_name[path.name].append(path.relative_to(ROOT).as_posix())
    clashes = {name: paths for name, paths in by_name.items() if len(paths) > 1}
    assert clashes == {}, f"rename one of each pair so the root run can collect them: {clashes}"


def test_every_requirements_file_is_in_the_root_install():
    listed = set(re.findall(r"^-r\s+(\S+)", (ROOT / "requirements-dev.txt").read_text(encoding="utf-8"), re.M))
    present = {p.relative_to(ROOT).as_posix() for p in _files("requirements.txt")}
    assert present - listed == set(), "add these to requirements-dev.txt"
    assert listed - present == set(), "requirements-dev.txt names files that do not exist"


def test_ci_runs_every_top_level_folder_that_has_tests():
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    matrix = re.search(r"^\s+folder:\s*\[([^\]]*)\]", workflow, re.M)
    assert matrix, "ci.yml has no `folder: [...]` matrix"
    in_ci = {f.strip() for f in matrix.group(1).split(",")}
    with_tests = {p.relative_to(ROOT).parts[0] for p in _files("test_*.py")}
    assert with_tests - in_ci == set(), "add these folders to the tests matrix in ci.yml"
