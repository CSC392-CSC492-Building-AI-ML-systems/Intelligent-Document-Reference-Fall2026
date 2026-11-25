"""ci_local.sh runs what ci.yml runs (KAN-107): the two must not drift apart.

The script exists for when GitHub Actions cannot run. If a job's command changes in the workflow and
not in the script, a local "all passed" would mean less than a green CI run, so these tests read both
files and compare the commands.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "requirements-dev.txt").is_file())
SCRIPT = ROOT / "evals" / "install" / "ci_local.sh"
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
BASH = shutil.which("bash")

# One line from each CI job that the script must run too. $PY stands for the workflow's `python`.
SHARED_COMMANDS = [
    "-m pytest -q -rs -p no:cacheprovider",
    "-m model_router.check_calls .. --exclude .",
    "-m evals.bench baseline --gold",
    "-m evals.retrieval.score --searcher unified --embedder hash --floor --targets --by source,difficulty,kind",
    "-m evals.retrieval.score --searcher keyword --floor --targets --by source,difficulty,kind",
    "-m evals.retrieval.score --searcher empty --floor --floor-of keyword",
    "-m pytest evals/real_model/tests -q",
]


def _flat(text: str) -> str:
    """Line continuations and runs of spaces removed, so a command reads the same in YAML and in bash."""
    return re.sub(r"\s+", " ", text.replace("\\\n", " "))


def _help_modules(text: str) -> list[str]:
    found = re.search(r"for m in (.*?); do", _flat(text))
    assert found, "no `for m in ...; do` loop"
    return found.group(1).split()


def test_the_script_runs_every_command_the_workflow_runs():
    script, workflow = _flat(SCRIPT.read_text(encoding="utf-8")), _flat(WORKFLOW.read_text(encoding="utf-8"))
    for command in SHARED_COMMANDS:
        assert command in workflow, f"ci.yml no longer runs `{command}`: update SHARED_COMMANDS and ci_local.sh"
        assert command in script, f"ci_local.sh does not run `{command}`, which ci.yml does"


def test_the_help_check_covers_the_same_commands():
    assert _help_modules(SCRIPT.read_text(encoding="utf-8")) == _help_modules(WORKFLOW.read_text(encoding="utf-8"))


def test_a_missing_tool_is_reported_as_skipped_never_as_passed():
    text = SCRIPT.read_text(encoding="utf-8")
    assert 'skip_step "gitleaks"' in text and "SKIPPED" in text
    assert "mktemp -d" in text and "runs/" not in text  # reports go to a temporary folder, not into the repo


@pytest.mark.skipif(BASH is None, reason="needs bash")
def test_the_script_is_valid_bash_and_refuses_to_run_outside_the_repo(tmp_path):
    assert subprocess.run([BASH, "-n", str(SCRIPT)], capture_output=True).returncode == 0
    elsewhere = subprocess.run([BASH, str(SCRIPT), "--fast"], cwd=tmp_path, capture_output=True, text=True)
    assert elsewhere.returncode == 2 and "repo root" in elsewhere.stdout


def test_the_rule_is_written_where_people_and_agents_will_see_it():
    """While Actions is blocked the local run is the check, so the template, the agent file and the README name it."""
    template = (ROOT / ".github" / "pull_request_template.md").read_text(encoding="utf-8")
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert "evals/install/ci_local.sh" in template and "## Local CI" in template
    assert "bash evals/install/ci_local.sh" in agents and "FAILED and SKIPPED" in agents
    assert (ROOT / "CLAUDE.md").read_text(encoding="utf-8").strip() == "@AGENTS.md"  # Claude Code reads CLAUDE.md
    assert "evals/install/ci_local.sh" in (ROOT / "README.md").read_text(encoding="utf-8")
    for link in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", agents):  # every file AGENTS.md points at exists
        assert link.startswith("http") or (ROOT / link).exists(), link
