"""The KAN-73 acceptance specification for the artifact generator, as data.

`docs/KAN-14-dockerfile.md` is the prose; this module is the machine-readable
copy that the tests and later tickets import, so the D-ids never drift.

Nothing here imports a generator. `CHECKS` says which ticket or resource
provides each check, and `test_acceptance.py` skips (never fails) a check
whose provider is not here yet.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

# --- what "the artifact generator works" means -----------------------------

#: id -> (one-line criterion, what has to exist for the check to run)
CHECKS: dict[str, tuple[str, str]] = {
    "D1": ("A Dockerfile rendered from a procedure builds with BuildKit (exit 0).", "Docker"),
    "D2": ("The image runs under the locked-down sandbox flags and the recorded effects are visible.", "Docker"),
    "D3": ("A file_edit step becomes a `patch --forward` heredoc; `$` and backticks stay literal.", "none"),
    "D3b": ("Every diff handed to the renderer carries `--- a/<path>` / `+++ b/<path>` headers.", "none"),
    "D4": ("Mistake-tagged events and read-only diagnostics never become RUN lines.", "none"),
    "D5": ("Interactive programs and host-only commands become comments, never RUN lines.", "none"),
    "D6": ("Scrubbed placeholders become build arguments; the build refuses to guess a value.", "none"),
    "D7": ("Bad input exits 1 with a message and no traceback.", "KAN-74 (the dockerize CLI)"),
    "D8": ("Every emitted step cites the evidence ids it came from.", "none"),
    "D9": ("Model-written output is rejected unless D1-D8 still hold.", "KAN-65 (GPU) + the Model 2 adapter"),
    "D10": ("The sandbox flag list is the privacy boundary and is asserted, not assumed.", "none"),
    "D11": ("Secret-tagged events never reach the output.", "none"),
}

#: The run-time sandbox. Changing this list changes the privacy boundary, so
#: D10 asserts it verbatim. Keep in step with the reference `tests/test_sandbox.py`.
SANDBOX_FLAGS: tuple[str, ...] = (
    "--rm",
    "--network", "none",
    "--read-only",
    "--cap-drop", "ALL",
    "--security-opt", "no-new-privileges",
    "--memory", "256m",
    "--pids-limit", "128",
    "--tmpfs", "/tmp:rw,size=16m",
)

BUILD_TIMEOUT = 600
RUN_TIMEOUT = 120
HEREDOC = "AUTODOCS_PATCH_EOF"
#: Terminators a generator may use for a patch heredoc. The reviewed fixtures use HEREDOC; the shipped
#: renderer (artifacts/generate, KAN-75) uses CSC398_PATCH_EOF.
HEREDOCS = (HEREDOC, "CSC398_PATCH_EOF")

# --- the input contract ----------------------------------------------------

#: A procedure step. `command` xor (`path` + `diff`). See docs/KAN-14-dockerfile.md.
STEP_REQUIRED = ("n", "action", "support", "evidence")

#: Commands that only look around. A runbook may show them; executable
#: artifacts must not run them. Copied from the reference `postmortem.core._READ_ONLY`
#: so the port can be diffed against it.
READ_ONLY = frozenset({
    "ls", "cat", "less", "more", "head", "tail", "grep", "rg", "find", "which", "ps", "top", "htop", "df", "du",
    "pwd", "man", "history", "file", "stat", "tree", "env", "printenv", "id", "whoami", "uptime", "free",
    "git status", "git log", "git diff", "git show", "git branch", "docker ps", "docker images", "docker logs",
    "kubectl get", "kubectl describe", "kubectl logs", "systemctl status", "journalctl",
})

#: Tags on a mock event that disqualify it from becoming an executable step.
EXCLUDING_TAGS = frozenset({"mistake", "discovery", "secret"})

#: Programs that want a terminal. They are never executed by generated code.
INTERACTIVE = frozenset({"vim", "vi", "nvim", "nano", "emacs", "less", "more", "top", "htop", "man", "ssh",
                         "tmux", "screen", "watch", "mysql", "psql"})

#: Non-interactive switches that make an otherwise interactive client scriptable.
#: Without this the reference renderer turns `psql -c "SELECT 1;"` - a real
#: verification step - into a comment (defect G2 in docs/KAN-14-dockerfile.md).
BATCH_FLAGS = ("-c", "-e", "-f", "--command", "--execute", "--file")

#: Commands that only make sense on a machine, not in an image layer.
NOT_IN_CONTAINERS = frozenset({"systemctl", "service", "reboot", "shutdown", "journalctl", "docker", "podman"})

EVIDENCE_ID = re.compile(r"^[^#\s]+#[^#\s]+$")
PLACEHOLDER = re.compile(r"<([A-Z]+(?:_[A-Z]+)*)_(\d+)>")

# --- the old Model 2, as assessed on 2026-11-05 ----------------------------

#: Facts recorded by KAN-73. `test_model2.py` checks them against a local
#: adapter only when one is provided; nothing here downloads anything.
MODEL2 = {
    "called_by_previous_team": "Model 3 (Dockerizer)",
    "hf_repo": "bria7801/model-3",
    "hf_revision": "417a7b0228279f2515614d9810b8860db488b6ad",
    "licence": "apache-2.0",
    "kind": "LoRA adapter only (no merged weights, no GGUF)",
    "adapter_bytes": 167832240,
    "base_model": "unsloth/deepseek-r1-distill-llama-8b-unsloth-bnb-4bit",
    "peft_type": "LORA",
    "r": 16,
    "lora_alpha": 16,
    "target_modules": ("q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"),
    "max_seq_length": 10240,
    "training_pairs": 6,
    "training_data": "CSC392-CSC492-Building-AI-ML-systems/educational-AI-agent@main:data/model_3/{inputs,outputs}",
    "input_shape": "<recording><annotations><layer><annotation> plus keystroke-level <user_input>/<system_output>",
    "response_split": "### Response:",
}

#: Environment variable a reviewer sets to point the Model 2 checks at a
#: locally downloaded adapter directory. Unset here on purpose: KAN-73 does
#: not download weights (shared brief rule 4).
ADAPTER_ENV = "AUTODOCS_MODEL2_ADAPTER"


# --- helpers shared by the tests ------------------------------------------


def repo_root(start: Path | None = None) -> Path:
    here = (start or Path(__file__)).resolve()
    for p in (here, *here.parents):
        if (p / "data" / "samples" / "mock_events").is_dir():
            return p
    raise RuntimeError("cannot find the autodocs checkout from " + str(here))


def mock_sessions(root: Path) -> dict[str, dict]:
    """session_id -> session, for every Group 6 mock session (read only)."""
    out = {}
    for f in sorted((root / "data" / "samples" / "mock_events" / "sessions").glob("*.json")):
        s = json.loads(f.read_text(encoding="utf-8"))
        out[s["session_id"]] = s
    return out


def mock_events(root: Path) -> dict[str, dict]:
    """evidence id (`session#event`) -> the mock event it names."""
    out = {}
    for sid, s in mock_sessions(root).items():
        for e in s["events"]:
            out[f"{sid}#{e['id']}"] = e
    return out


def answer_key(root: Path) -> dict:
    return json.loads((root / "data" / "samples" / "mock_events" / "answer_key.json").read_text(encoding="utf-8"))


def head(command: str) -> str:
    """The program a recorded command runs, with shell noise stripped."""
    words = command.split()
    while words and words[0] in ("sudo", "doas", "env", "time", "nohup"):
        words = words[1:]
    return words[0] if words else ""


def is_read_only(command: str) -> bool:
    h = head(command)
    two = " ".join(command.split()[:2])
    return h in READ_ONLY or two in READ_ONLY or " ".join(command.split()[1:3]) in READ_ONLY


def is_interactive(command: str) -> bool:
    """True when the command wants a terminal, so generated code must not run it."""
    words = command.split()
    h = head(command)
    if h not in INTERACTIVE and " ".join(words[:2]) not in INTERACTIVE:
        return False
    return not any(f in words for f in BATCH_FLAGS)


def is_host_only(command: str) -> bool:
    """True when the command manages a machine and cannot work in an image layer."""
    return head(command) in NOT_IN_CONTAINERS


def step_ids(procedure: list[dict]) -> list[str]:
    return [eid for st in procedure for eid in st["evidence"]]


def run_lines(dockerfile: str) -> list[str]:
    """The shell commands a Dockerfile actually runs, heredoc bodies excluded."""
    out, in_heredoc, terminator = [], False, HEREDOC
    for line in dockerfile.splitlines():
        if in_heredoc:
            in_heredoc = line.strip() != terminator
            continue
        if not line.startswith("RUN "):
            continue
        body = line[4:].strip()
        for terminator in HEREDOCS:
            if body.startswith(f"<<{terminator}"):
                in_heredoc = True
                body = body[len(terminator) + 2:].strip()
                break
        out.append(body)
    return out


def step_headers(dockerfile: str) -> list[tuple[str, list[str]]]:
    """(header comment, evidence ids) for every `# Step N ... [ids]` line."""
    out = []
    for line in dockerfile.splitlines():
        m = re.match(r"^# Step \d+.*?\[(?P<ids>[^\]]*)\]\s*$", line)
        if m:
            out.append((line, m.group("ids").split()))
    return out
