"""Which generator the acceptance suite is pointed at.

The suite is deliberately generator-agnostic: KAN-73 writes the criteria,
KAN-74 writes the generator, and the same checks must run against both the
reviewed fixtures and the real renderer without being rewritten.

Two modes:

* **fixture** - the renderer does not exist yet. Rendered output comes from
  the reviewed goldens in ``fixtures/``. This proves the criteria are
  executable and satisfiable (a real Dockerfile really builds and really
  runs under the sandbox flags), not that any autodocs code is correct.
* **module** - a renderer is importable: ``artifacts.generate.core`` (KAN-75,
  on main) or ``artifacts/dockerize`` (KAN-74). The same checks run against
  its output, and a golden also acts as a diff target.

``AUTODOCS_ACCEPTANCE_MODE=fixture|module|auto`` overrides the choice;
the default is ``auto`` (module when importable, else fixture).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Protocol


class UnsupportedProcedure(Exception):
    """The current generator cannot render this procedure (the test skips)."""


class Generator(Protocol):
    mode: str
    label: str

    def dockerfile(self, name: str, procedure: list[dict], *, base: str, title: str) -> str: ...

    def cli(self) -> list[str] | None:
        """argv prefix for the generator CLI, or None when there isn't one yet."""


class FixtureGenerator:
    """Reviewed, checked-in output. See ``fixtures/README`` in the acceptance README."""

    mode = "fixture"
    label = "reviewed fixtures (no generator in the repo yet - KAN-74)"

    def __init__(self, fixtures: Path) -> None:
        self._fixtures = fixtures

    def dockerfile(self, name: str, procedure: list[dict], *, base: str, title: str) -> str:
        f = self._fixtures / f"{name}.Dockerfile"
        if not f.is_file():
            raise UnsupportedProcedure(
                f"no reviewed Dockerfile fixture for {name!r}; a renderer is needed (KAN-74)")
        return f.read_text(encoding="utf-8")

    def cli(self) -> list[str] | None:
        return None


class ModuleGenerator:
    """The real renderer once KAN-74 has landed ``artifacts/dockerize``."""

    mode = "module"

    def __init__(self, render, label: str, cli: list[str] | None) -> None:
        self._render = render
        self.label = label
        self._cli = cli

    def dockerfile(self, name: str, procedure: list[dict], *, base: str, title: str) -> str:
        return self._render(procedure, base=base, title=title)

    def cli(self) -> list[str] | None:
        return self._cli


def _import_render():
    """``to_dockerfile`` from the shipped renderer (``artifacts/generate``, KAN-75) or KAN-74's port.

    The repository root goes on ``sys.path`` first, so the mode does not depend on the directory pytest was
    started from (the README runs it from ``artifacts/``, where ``artifacts.generate`` is not otherwise
    importable and the suite would silently fall back to fixtures).
    """
    import importlib
    import sys

    root = str(Path(__file__).resolve().parents[2])
    if root not in sys.path:
        sys.path.insert(0, root)

    for mod, cli in (("artifacts.generate.core", ["-m", "artifacts.generate", "dockerfile"]),
                     ("artifacts.dockerize.render", ["-m", "artifacts.dockerize"]),
                     ("dockerize.render", ["-m", "dockerize"])):
        try:
            m = importlib.import_module(mod)
        except ImportError:
            continue
        fn = getattr(m, "to_dockerfile", None)
        if fn is None:
            continue
        return fn, mod, cli
    return None


def resolve(fixtures: Path) -> Generator:
    want = os.environ.get("AUTODOCS_ACCEPTANCE_MODE", "auto")
    if want not in ("auto", "fixture", "module"):
        raise SystemExit(f"AUTODOCS_ACCEPTANCE_MODE={want!r}: expected auto, fixture or module")
    if want != "fixture":
        found = _import_render()
        if found is not None:
            fn, mod, cli = found
            def render(procedure, *, base, title, _fn=fn):
                # keep working whether KAN-74 keeps the reference's positional
                # signature or moves to keywords
                try:
                    return _fn(procedure, base=base, title=title)
                except TypeError:
                    return _fn(procedure, base, title)
            return ModuleGenerator(render, f"{mod}.to_dockerfile", cli)
        if want == "module":
            raise SystemExit("AUTODOCS_ACCEPTANCE_MODE=module but artifacts/dockerize is not importable (KAN-74)")
    return FixtureGenerator(fixtures)
