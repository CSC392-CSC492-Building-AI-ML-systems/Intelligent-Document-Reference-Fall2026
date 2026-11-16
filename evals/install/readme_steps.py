"""The install steps in the root README, as a shell script (KAN-142).

    python evals/install/readme_steps.py README.md > steps.sh

Prints every ```bash block under the README's "## Install" heading, in order, so the
clean-machine test runs exactly what a new teammate would copy, not a private copy of
it that could drift. Exits 1 if the section or its code blocks are missing.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

HEADING = "## Install"


def install_blocks(readme: str) -> list[str]:
    """The ```bash blocks between "## Install" and the next "## " heading."""
    lines = readme.splitlines()
    try:
        start = next(i for i, ln in enumerate(lines) if ln.strip() == HEADING)
    except StopIteration:
        return []
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    section = "\n".join(lines[start + 1:end])
    return [m.group(1).strip("\n") for m in re.finditer(r"^```(?:bash|sh)\n(.*?)^```", section, re.M | re.S)]


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    readme = Path(args[0] if args else "README.md").read_text(encoding="utf-8")
    blocks = install_blocks(readme)
    if not blocks:
        print(f"no ```bash blocks under {HEADING!r} in the README", file=sys.stderr)
        return 1
    print("\n\n".join(blocks))
    return 0


if __name__ == "__main__":
    sys.exit(main())
