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
