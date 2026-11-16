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


def _files(pattern: str, root: Path = ROOT) -> list[Path]:
    return [p for p in root.rglob(pattern) if not SKIP_DIRS.intersection(p.relative_to(root).parts)]


def _test_files(root: Path = ROOT) -> list[Path]:
    """Every file pytest collects with its default python_files: test_*.py and *_test.py."""
    return sorted(set(_files("test_*.py", root)) | set(_files("*_test.py", root)))


def module_name(path: Path, root: Path = ROOT) -> str:
    """The name pytest imports a test file under (default "prepend" import mode): the file's stem,
    prefixed by every enclosing folder that has an __init__.py, up to the first one that doesn't."""
    parts = [path.stem]
    folder = path.parent
    while folder != root and (folder / "__init__.py").exists():
        parts.insert(0, folder.name)
        folder = folder.parent
    return ".".join(parts)


def module_clashes(root: Path = ROOT) -> dict[str, list[str]]:
    by_name = defaultdict(list)
    for path in _test_files(root):
        by_name[module_name(path, root)].append(path.relative_to(root).as_posix())
    return {name: paths for name, paths in by_name.items() if len(paths) > 1}


def ci_gaps(workflow: str, root: Path = ROOT) -> list[str]:
    """What keeps the `tests` matrix from running every folder that has tests."""
    matrix = re.search(r"^\s+folder:\s*\[([^\]]*)\]", workflow, re.M)
    tests_job = re.search(r"^  tests:\n(.*?)(?=^  \S|\Z)", workflow, re.M | re.S)
    if not matrix or not tests_job:
        return ["ci.yml has no `tests` job with a `folder: [...]` matrix"]
    gaps = []
    in_ci = {f.strip() for f in matrix.group(1).split(",")}
    missing = {p.relative_to(root).parts[0] for p in _test_files(root)} - in_ci
    if missing:
        gaps.append(f"add these folders to the tests matrix in ci.yml: {sorted(missing)}")
    if re.search(r"^\s+(?:exclude|include):", tests_job.group(1), re.M):
        gaps.append("the tests matrix must be the folder list alone: exclude/include change which folders run")
    detect = re.search(r"find .*", tests_job.group(1))
    if not detect or "'test_*.py'" not in detect.group(0) or "'*_test.py'" not in detect.group(0):
        gaps.append("the detect step must look for both test_*.py and *_test.py")
    return gaps


def test_test_modules_have_unique_names():
    """Two test files with the same module name clash: pytest refuses to import the second. That is
    two `test_x.py` outside a package, and also two `tests/test_x.py` in packages both called `tests`."""
    clashes = module_clashes()
    assert clashes == {}, f"rename one of each pair so the root run can collect them: {clashes}"


def test_every_requirements_file_is_in_the_root_install():
    listed = set(re.findall(r"^-r\s+(\S+)", (ROOT / "requirements-dev.txt").read_text(encoding="utf-8"), re.M))
    present = {p.relative_to(ROOT).as_posix() for p in _files("requirements.txt")}
    assert present - listed == set(), "add these to requirements-dev.txt"
    assert listed - present == set(), "requirements-dev.txt names files that do not exist"


def test_ci_runs_every_top_level_folder_that_has_tests():
    assert ci_gaps((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")) == []


# -- the guards themselves (review R6-ci-2, R6-ci-3) -------------------------------------------


def _write(root: Path, rel: str, text: str = "") -> None:
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text(text, encoding="utf-8")


def test_the_name_guard_sees_two_test_packages_with_the_same_name(tmp_path):
    """R6-ci-2: knowledge/plantA/tests/test_dup.py and capture/plantB/tests/test_dup.py are both `tests.test_dup`."""
    for d in ("knowledge/plantA/tests", "capture/plantB/tests"):
        _write(tmp_path, f"{d}/__init__.py")
        _write(tmp_path, f"{d}/test_dup.py", "def test_ok():\n    pass\n")
    assert module_clashes(tmp_path) == {"tests.test_dup": ["capture/plantB/tests/test_dup.py",
                                                           "knowledge/plantA/tests/test_dup.py"]}
    _write(tmp_path, "capture/plantB/__init__.py")  # now plantB.tests.test_dup: distinct
    assert module_clashes(tmp_path) == {}


_CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")


def test_the_matrix_guard_sees_star_test_files(tmp_path):
    """R6-ci-3: pytest collects newtool/thing_test.py, so a folder holding only those needs a CI job too."""
    _write(tmp_path, "newtool/thing_test.py", "def test_newtool_runs():\n    pass\n")
    assert any("newtool" in g for g in ci_gaps(_CI, tmp_path))


def test_the_matrix_guard_refuses_exclude_and_include():
    """R6-ci-3: `exclude: - folder: web` drops web's job while the folder list still names it."""
    line = re.search(r"^ +folder: \[.*\]\n", _CI, re.M).group(0)
    for extra in ("        exclude:\n          - folder: web\n", "        include:\n          - folder: web\n"):
        assert any("exclude/include" in g for g in ci_gaps(_CI.replace(line, line + extra)))
    assert any("detect step" in g for g in ci_gaps(_CI.replace(" -o -name '*_test.py'", "")))


def test_the_router_bypass_check_blocks():
    """KAN-134: the bypass job fails the PR on a hit. `continue-on-error` would turn a hit green again,
    and its `name` is the required-check name the branch-protection runbook lists."""
    job = re.search(r"^  router-bypass-check:\n(.*?)(?=^  \S|\Z)", _CI, re.M | re.S)
    assert job, "ci.yml has no `router-bypass-check` job"
    assert re.search(r"^    name: router bypass check$", job.group(1), re.M)
    assert "continue-on-error" not in job.group(1)
    assert "python -m model_router.check_calls" in job.group(1)
