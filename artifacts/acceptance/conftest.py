"""Shared fixtures for the KAN-73 acceptance suite.

Everything that needs Docker, a network, a GPU or model weights is reached
through a fixture here that skips with a reason naming the ticket or the
resource that would provide it.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

import generators
import spec

FIXTURES = Path(__file__).resolve().parent / "fixtures"
DOCKER = shutil.which("docker")

#: base image per procedure fixture
BASES = {"sandbox": "ubuntu:24.04", "python_env": "python:3.12-slim",
         "postgres": "ubuntu:24.04", "nginx": "ubuntu:24.04"}
TITLES = {"sandbox": "Acceptance sandbox procedure", "python_env": "Set up the search service",
          "postgres": "Install Postgres for the app", "nginx": "Deploy nginx with TLS"}
#: fixture name -> the mock session it was derived from (sandbox is synthetic)
FROM_MOCK = {"python_env": "s_2026-09-21_python-env", "postgres": "s_2026-09-28_postgres",
             "nginx": "s_2026-09-14_nginx"}


def pytest_report_header(config):
    gen = generators.resolve(FIXTURES)
    return [f"KAN-73 acceptance: mode={gen.mode} ({gen.label})",
            f"KAN-73 acceptance: docker={'yes' if _docker_ok() else 'no'}"]


def _docker_ok() -> bool:
    if not DOCKER:
        return False
    try:
        r = subprocess.run([DOCKER, "info", "--format", "{{.ServerVersion}}"],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0


@pytest.fixture(scope="session")
def root() -> Path:
    return spec.repo_root()


@pytest.fixture(scope="session")
def generator():
    return generators.resolve(FIXTURES)


@pytest.fixture(scope="session")
def procedures() -> dict[str, list[dict]]:
    """name -> procedure (the reviewed input fixtures)."""
    out = {}
    for f in sorted(FIXTURES.glob("*.procedure.json")):
        out[f.name.removesuffix(".procedure.json")] = json.loads(f.read_text(encoding="utf-8"))
    return out


@pytest.fixture(scope="session")
def rendered(generator, procedures) -> dict[str, str]:
    """name -> Dockerfile text, for every procedure this generator can render."""
    out = {}
    for name, proc in procedures.items():
        try:
            out[name] = generator.dockerfile(name, proc, base=BASES[name], title=TITLES[name])
        except generators.UnsupportedProcedure:
            continue
    return out


@pytest.fixture(scope="session")
def mock_events(root) -> dict[str, dict]:
    return spec.mock_events(root)


@pytest.fixture(scope="session")
def answer_key(root) -> dict:
    return spec.answer_key(root)


@pytest.fixture
def docker() -> str:
    """The docker binary, or a skip naming what is missing."""
    if not _docker_ok():
        pytest.skip("Docker daemon not available (the sandbox build/run needs it; CI provides it in KAN-107)")
    return DOCKER


@pytest.fixture
def build_context(tmp_path) -> Path:
    """A throwaway build context holding the files the sandbox procedure edits."""
    for f in sorted((FIXTURES / "context").iterdir()):
        shutil.copy2(f, tmp_path / f.name)
    return tmp_path


def skip_if_offline(r: subprocess.CompletedProcess) -> None:
    """A build that only failed because there is no network skips, it does not fail."""
    offline = ("Temporary failure resolving", "Could not resolve", "failed to resolve source metadata",
               "dial tcp", "no such host", "TLS handshake timeout", "i/o timeout")
    if r.returncode != 0 and any(s in (r.stderr or "") for s in offline):
        pytest.skip("no network to pull the base image or apt packages during the build")


def build(docker_bin: str, context: Path, dockerfile: str, tag: str, build_args: dict[str, str] | None = None):
    (context / "Dockerfile").write_text(dockerfile, encoding="utf-8", newline="\n")
    argv = [docker_bin, "build", "-q", "-t", tag]
    for k, v in (build_args or {}).items():
        argv += ["--build-arg", f"{k}={v}"]
    argv.append(str(context))
    return subprocess.run(argv, capture_output=True, text=True, timeout=spec.BUILD_TIMEOUT)


def run_sandboxed(docker_bin: str, tag: str, command: str):
    return subprocess.run([docker_bin, "run", *spec.SANDBOX_FLAGS, tag, "bash", "-c", command],
                          capture_output=True, text=True, timeout=spec.RUN_TIMEOUT)


def rmi(docker_bin: str, tag: str) -> None:
    subprocess.run([docker_bin, "rmi", "-f", tag], capture_output=True)
