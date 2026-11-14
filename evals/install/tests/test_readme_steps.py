"""The README's install steps exist and point at files that exist (KAN-142).

The real check is evals/install/clean_install.sh in a fresh container, weekly. This catches the
cheap half on every PR: a renamed requirements file or a sample that moved breaks the README.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

from evals.install.readme_steps import install_blocks

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
README = (ROOT / "README.md").read_text(encoding="utf-8")


def test_the_readme_has_install_steps():
    blocks = install_blocks(README)
    assert len(blocks) >= 2, "README needs an install block and a try-it block under '## Install'"
    text = "\n".join(blocks)
    for stage in ("python -m capture.live import", "sessions.tools", "python -m artifacts.generate"):
        assert stage in text, f"the try-it block no longer runs {stage!r}"


def test_every_folder_with_python_code_is_installed_from_its_requirements_file():
    text = "\n".join(install_blocks(README))
    named = set(re.findall(r"-r\s+(\S+)", text))
    for req in named:
        assert (ROOT / req).is_file(), f"README installs {req}, which does not exist"
    for folder in ("capture", "understanding", "runtime", "artifacts", "knowledge"):
        assert f"{folder}/requirements.txt" in named, f"README does not install {folder}/"


def test_every_repo_path_in_the_steps_exists():
    for block in install_blocks(README):
        for line in block.splitlines():
            for word in shlex.split(line, comments=True):
                if word.startswith("data/samples/"):
                    assert (ROOT / word).is_file(), f"README uses {word}, which does not exist"


def test_extraction_stops_at_the_next_section():
    doc = "# x\n## Install\n```bash\necho one\n```\ntext\n```sh\necho two\n```\n## Next\n```bash\necho no\n```\n"
    assert install_blocks(doc) == ["echo one", "echo two"]
    assert install_blocks("# no install section\n") == []


# --- clean-install.yml's trigger filter covers what the try-it block runs (review R6-reconcile-8) ---------

WORKFLOW = (ROOT / ".github" / "workflows" / "clean-install.yml").read_text(encoding="utf-8")


def _trigger_paths(event: str) -> list[str]:
    """The `paths:` list under `on.<event>` (a plain-text read; the workflow has no YAML parser dependency)."""
    lines = WORKFLOW.splitlines()
    if f"  {event}:" not in lines:
        return []
    i = lines.index(f"  {event}:")
    paths, inside = [], False
    for line in lines[i + 1:]:
        if line and not line.startswith("    "):
            break
        if line.strip() == "paths:":
            inside = True
        elif inside and line.strip().startswith("- "):
            paths.append(line.strip()[2:].strip('"'))
        elif inside and not line.strip().startswith("#"):
            inside = False
    return paths


def _glob_re(pattern: str) -> re.Pattern:
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile(out + r"\Z")


def _triggers(paths: list[str], file: str) -> bool:
    """GitHub's rule: the last matching pattern wins, and a `!` pattern excludes."""
    hit = False
    for p in paths:
        neg = p.startswith("!")
        if _glob_re(p.lstrip("!")).match(file):
            hit = not neg
    return hit


def _first_party_files(module: str, roots: list[Path], seen: set[Path]) -> None:
    parts = module.split(".")
    for root in roots:
        for cand in (root.joinpath(*parts).with_suffix(".py"), root.joinpath(*parts, "__init__.py")):
            if cand.is_file() and cand not in seen:
                seen.add(cand)
                text = cand.read_text(encoding="utf-8")
                for m in re.finditer(r"^[ \t]*from[ \t]+([\w.]+)[ \t]+import[ \t]+(\([^)]*\)|[\w, \t]+)", text, re.M):
                    base = m.group(1)
                    if base.startswith("."):
                        pkg = module.split(".") if cand.name == "__init__.py" else module.split(".")[:-1]
                        dots = len(base) - len(base.lstrip("."))
                        base = ".".join(pkg[: len(pkg) - dots + 1] + ([base.lstrip(".")] if base.lstrip(".") else []))
                    _first_party_files(base, roots, seen)
                    for name in re.split(r"[\s,()]+", m.group(2)):
                        if name:
                            _first_party_files(f"{base}.{name}", roots, seen)
                for m in re.finditer(r"^[ \t]*import[ \t]+([\w.]+)", text, re.M):
                    _first_party_files(m.group(1), roots, seen)
                return


def test_the_install_workflow_runs_when_the_try_it_code_changes():
    pr, push = _trigger_paths("pull_request"), _trigger_paths("push")
    assert pr == push, "pull_request and push to main should watch the same paths"
    assert "  push:\n    branches: [main]" in WORKFLOW, "the install test should also run on a push to main"

    try_it = install_blocks(README)[-1]
    files: set[Path] = set()
    for line in try_it.splitlines():
        m = re.search(r"(?:cd\s+(\S+)\s*&&\s*)?python -m (\S+)", line)
        if m:
            cwd = ROOT / m.group(1) if m.group(1) else ROOT
            # `python -m pkg` runs pkg/__main__.py; a dotted module runs that module.
            _first_party_files(m.group(2) + ".__main__", [cwd, ROOT], files)
            _first_party_files(m.group(2), [cwd, ROOT], files)
    rel = sorted(f.relative_to(ROOT).as_posix() for f in files)
    assert any(r.startswith("capture/live/") for r in rel) and any(r.startswith("knowledge/sessions/") for r in rel)
    missed = [r for r in rel if not _triggers(pr, r)]
    assert not missed, f"clean-install.yml would not run when these try-it files change: {missed}"
    # The filter still skips test-only changes, which is why it is not just `**`.
    assert not _triggers(pr, "capture/live/tests/test_capture.py")
    assert _triggers(pr, "README.md") and _triggers(pr, "evals/install/clean_install.sh")
