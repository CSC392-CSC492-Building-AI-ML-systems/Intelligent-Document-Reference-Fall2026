"""Canonical procedure -> automation script / Dockerfile (KAN-47, KAN-75).

Deterministic templates, no model: every generated line comes from a step
that was actually run successfully in a recorded session, and is commented
with the evidence ids it came from.

Safety rules for generated code (see docs/KAN-14-automation.md):
* scripts run with ``set -euo pipefail`` and support ``DRY_RUN=1``, under
  which nothing but ``echo`` runs;
* recorded text never becomes code by accident: every comment line is
  prefixed separately and stripped of control characters, and each command
  is passed to ``eval`` as one single-quoted string;
* scrubbed values (``<HOST_1>``) become required variables, never guesses.
  They expand once, inside ``eval``, always double-quoted, so a value is data
  (``$(...)`` in a password stays text) and is never printed: the step log
  shows ``${PASSWORD_1}``, not the password. That holds only for the shell
  that runs the step. Two things parse a value again whatever its quoting,
  and a step that does either is not automated (it becomes a comment):
  bash arithmetic (``declare -i``, ``$((...))``, ``[[ -eq ]]``, array
  subscripts), and any command that parses its arguments as code (``eval``,
  ``bash -c``, ``source``, ``xargs``, ``trap``, ``awk``, ``python -c``, ...).
  A value that could run code in arithmetic set up by an earlier step is
  also refused before any step runs (``check_value``);
* interactive programs (editors, pagers, htop, ssh) are never executed:
  they become comments;
* file edits are applied as patches that must apply exactly: every hunk at
  its recorded line with identical context (no offset, no fuzz), or the
  script stops before changing anything.
"""

from __future__ import annotations

import base64
import re
import unicodedata
from typing import Sequence

_PLACEHOLDER = re.compile(r"<([A-Z]+(?:_[A-Z]+)*)_(\d+)>")
INTERACTIVE = frozenset({"vim", "vi", "nvim", "nano", "emacs", "less", "more", "top", "htop", "man", "ssh", "tmux",
                         "screen", "watch", "python3 -i", "mysql", "psql",
                         # they ask the person something whatever their arguments (KAN-158: passwd and
                         # Alpine's setup-apkrepos sat in the mentors' sessions' scripts, waiting)
                         "passwd", "su", "visudo", "vipw", "telnet", "ftp", "sftp", "info", "lynx", "w3m", "links",
                         "mutt", "nmtui", "alsamixer", "dialog", "whiptail", "mosh", "pinentry", "btop", "iftop",
                         "crontab -e", "git rebase -i", "git add -p", "git add -i", "git add --patch",
                         "git add --interactive", "systemctl edit"})
# Read-eval-print programs: started with no script or code to run, they wait at their own prompt (bc, guile).
REPLS = frozenset({"python", "python2", "python3", "ipython", "node", "irb", "bc", "dc", "guile", "ghci", "lua", "R",
                   "sqlite3", "redis-cli", "mongo", "mongosh", "julia", "scala", "sbcl", "ocaml", "erl", "iex",
                   "gdb", "lldb", "php", "perl", "tclsh", "wish", "clojure", "racket", "swipl"})
_SETUP_SCRIPT = re.compile(r"^setup-[a-z]+$")  # Alpine's setup-alpine, setup-apkrepos, setup-disk...
NOT_IN_CONTAINERS = frozenset({"systemctl", "service", "reboot", "shutdown", "journalctl", "docker", "podman"})
SAFE_HEREDOC = "CSC398_PATCH_EOF"
_WRAPPERS = ("sudo", "doas", "env", "time", "nohup")
# Every control and format character except tab and newline: C0 and C1 controls (an 8-bit CSI
# is \x9b), line and paragraph separators, bidi marks and overrides that make text display
# differently from what it holds (CVE-2021-42574, "Trojan Source"), and zero-width characters.
# Unicode categories Cc, Cf, Zl and Zp, the same set str.isprintable() rejects for hint lines.
_CONTROL = re.compile("[" + "".join(
    re.escape(c) for c in map(chr, range(0x110000))
    if c not in "\t\n" and unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp")) + "]")


def _words_after_wrappers(cmd: str) -> list[str]:
    words = cmd.split()
    while words and words[0] in _WRAPPERS:
        words = words[1:]
        # skip the wrapper's own options: sudo -u postgres psql -> psql
        while words and words[0].startswith("-"):
            opt = words.pop(0)
            if opt in ("-u", "-g", "-C", "-D", "-h", "-p", "-r", "-t", "-U") and words:
                words.pop(0)
    return words


def _head(cmd: str) -> str:
    words = _words_after_wrappers(cmd)
    return words[0] if words else ""


def variables(procedure: Sequence[dict]) -> list[str]:
    """Scrubbed placeholders the user must supply, e.g. HOST_1."""
    seen: list[str] = []
    for st in procedure:
        for text in (st.get("command"), st.get("path"), st.get("diff"), st.get("cwd")):
            for kind, n in _PLACEHOLDER.findall(text or ""):
                v = f"{kind}_{n}"
                if v not in seen:
                    seen.append(v)
    return seen


# -- quoting ---------------------------------------------------------------------


def comment(text: str) -> list[str]:
    """Recorded text as bash/Dockerfile comment lines: one ``#`` per line, no control characters."""
    lines = str(text).replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return ["# " + _CONTROL.sub("?", ln) for ln in lines] or ["#"]


def _one_line(text: str) -> str:
    return _CONTROL.sub("?", str(text).replace("\r", " ").replace("\n", " "))


def shell_vars(cmd: str) -> str:
    """<HOST_1> -> a reference to ${HOST_1} that is always double-quoted.

    Walks the recorded command's quoting: outside quotes the reference is
    wrapped in double quotes, inside double quotes it is used as is, and
    inside single quotes the single-quoted string is closed around it. The
    result is still unexpanded text: it expands once, when the command runs."""
    out: list[str] = []
    i, quote = 0, None
    while i < len(cmd):
        m = _PLACEHOLDER.match(cmd, i)
        if m:
            ref = "${" + f"{m.group(1)}_{m.group(2)}" + "}"
            out.append({None: f'"{ref}"', '"': ref, "'": f"'\"{ref}\"'"}[quote])
            i = m.end()
            continue
        ch = cmd[i]
        if ch == "\\" and quote != "'" and i + 1 < len(cmd):
            out.append(cmd[i : i + 2])
            i += 2
            continue
        if ch in "'\"" and quote in (None, ch):
            quote = None if quote == ch else ch
        out.append(ch)
        i += 1
    return "".join(out)


def _sq(s: str) -> str:
    """Single-quote for bash: nothing inside is expanded or parsed."""
    return "'" + s.replace("'", "'\\''") + "'"


def _cite(st: dict) -> str:
    return " ".join(_one_line(e) for e in st.get("evidence", []))


def _patch_target(st: dict) -> tuple[str, str]:
    """(directory to run patch in, -p level) for a file_edit step's diff (paths are a/<path without leading />)."""
    path = st["path"].replace("\\", "/")
    if path.startswith("/"):
        return "/", "1"
    return st.get("cwd") or ".", "1"


def _diff_body(st: dict) -> str:
    diff = _vars_in_patch(st["diff"])
    if SAFE_HEREDOC in diff:
        raise ValueError("diff contains the heredoc terminator")
    return diff if diff.endswith("\n") else diff + "\n"


def _diff_base64(st: dict) -> str:
    """A diff that holds control characters, as base64 lines: written raw, it would reach the
    terminal of whoever reads the script (OSC 52 writes the clipboard)."""
    diff = st["diff"] if st["diff"].endswith("\n") else st["diff"] + "\n"
    return base64.encodebytes(diff.encode("utf-8")).decode("ascii").rstrip("\n")


def _hidden_controls(st: dict) -> bool:
    """True if a step's command or directory holds control characters (an escape sequence, a bidi
    override). Those can't be written into a script or Dockerfile line without reaching the
    reader's terminal, so the step is not automated. A diff with them is encoded instead, unless
    it also uses a scrubbed value (encoded text can't take ${VAR})."""
    if _CONTROL.search(st.get("command") or "") or _CONTROL.search(st.get("cwd") or ""):
        return True
    diff = st.get("diff") or ""
    return bool(_CONTROL.search(diff) and _PLACEHOLDER.search(diff))


def _control_note(st: dict) -> str:
    where = f" (in {st['cwd']})" if st.get("cwd") else ""
    return f"contains terminal control characters, not automated: {st.get('command') or st.get('path')}{where}"


def _vars_in_patch(diff: str) -> str:
    # inside an unquoted heredoc ${VAR} expands (once, as data); everything else must stay literal
    escaped = diff.replace("\\", "\\\\").replace("$", "\\$").replace("`", "\\`")
    return _PLACEHOLDER.sub(lambda m: "${" + f"{m.group(1)}_{m.group(2)}" + "}", escaped)


# -- bash script -------------------------------------------------------------------

_PRELUDE = r"""# sh_run CMD: CMD is the step as recorded, still unexpanded. The log shows it
# that way (scrubbed values stay ${NAME}); eval expands each value once, as data.
# eval, not a subshell: `source`, `export` and `cd` in a step must affect the steps after it.
sh_run() { printf '+ %s\n' "$1" >&2; if [ "${DRY_RUN:-0}" != 1 ]; then eval "$1"; fi; }
# gnu_patch: the path of a GNU patch. Only GNU patch reports a hunk that lands on another
# line ("offset"); BSD patch (macOS) applies it there silently, so it is never used.
gnu_patch() {
  local p
  for p in gpatch patch; do
    p=$(command -v "$p" 2>/dev/null) || continue
    if "$p" --version 2>/dev/null | grep -q 'GNU patch'; then printf '%s\n' "$p"; return 0; fi
  done
  return 1
}
# apply_patch DIR LEVEL NAME SUDO [base64] < diff: refuse unless every hunk applies exactly as recorded.
apply_patch() {
  local diff out patch
  diff=$(cat)
  if [ "${5:-}" = base64 ]; then diff=$(printf '%s\n' "$diff" | base64 -d); fi
  printf '+ patch %s\n' "$3" >&2
  if [ "${DRY_RUN:-0}" = 1 ]; then return 0; fi
  if ! patch=$(gnu_patch); then
    echo "patch for $3 needs GNU patch to check it lands where recorded (macOS: brew install gpatch): refusing" >&2; return 1
  fi
  if ! out=$(printf '%s\n' "$diff" | "$patch" --dry-run --forward --fuzz=0 -p"$2" -d "$1" 2>&1); then
    printf '%s\n' "$out" >&2; echo "patch for $3 does not apply: the file differs from the recording" >&2; return 1
  fi
  if printf '%s\n' "$out" | grep -qiE 'offset|fuzz'; then
    printf '%s\n' "$out" >&2; echo "patch for $3 would land somewhere else than recorded: refusing" >&2; return 1
  fi
  if [ "$4" = 1 ]; then printf '%s\n' "$diff" | sudo "$patch" --forward --fuzz=0 -p"$2" -d "$1"
  else printf '%s\n' "$diff" | "$patch" --forward --fuzz=0 -p"$2" -d "$1"; fi
}"""


# The shell running a step expands a supplied value once, as data. Commands that
# parse their arguments again (eval, bash -c, source, ...) are refused per step
# (reparse_risk), and so are steps that use a value in arithmetic (arithmetic_risk).
# What no step's text shows: a variable made an integer by an earlier step, or by a
# flag held in a variable, evaluates a value assigned to it as arithmetic, and an
# array subscript inside the value then runs: x='a[$(cmd)]'. So the value itself
# is checked too. A subscript runs code only through '$(', '${' or '`' (a plain
# '$x' only reads a variable, and every supplied value is checked the same way).
_VALUE_GUARD = r"""check_value() {
  case "${!1}" in *\[*) case "${!1}" in *'$('*|*'${'*|*\`*)
    echo "$1 contains '[' with '\$(', '\${' or '\`': bash could run part of it as code. Do these steps by hand." >&2; exit 2;; esac;; esac
}""".splitlines()


def _one_line_function(lines: list[str]) -> str:
    """A multi-line bash function as one line (a Dockerfile RUN): the closing brace
    needs a ';' before it once the newline is gone."""
    body = " ".join(ln.strip() for ln in lines[:-1])
    return body + "; " + lines[-1].strip()


_ARITH = re.compile(
    r"\$\(\(|\(\(|\$\[|\blet\b|\[\["
    r"|\b(?:declare|typeset|local|readonly|export)\s+(?:-[A-Za-z]*\s+)*-[A-Za-z]*[iaA]"
    r"|[A-Za-z_][A-Za-z0-9_]*\[|\$\{[A-Za-z_][A-Za-z0-9_]*:[^-=?+]"
)


def arithmetic_risk(cmd: str) -> bool:
    """True if a scrubbed value in ``cmd`` could reach a context where bash
    evaluates it as an arithmetic expression: there a value like
    ``a[$(cmd)]`` runs ``cmd`` no matter how it is quoted."""
    return bool(_PLACEHOLDER.search(cmd)) and bool(_ARITH.search(cmd))


# Commands that parse their arguments (or their input) again as code: a value in
# them is code, not data, whatever the quoting. Matched as words after quotes and
# backslashes are removed, so "ba""sh", \eval and /bin/sh count too.
_REPARSE_WORDS = frozenset({
    "eval", "source", "alias", "trap", "xargs", "su", "runuser", "flock", "script", "parallel", "busybox",
    "sh", "bash", "zsh", "dash", "ksh", "mksh", "ash", "yash", "fish", "csh", "tcsh",
    "awk", "gawk", "mawk", "nawk", "sed",  # system(...) and sed's e command run shell
})
_INTERPRETER_CODE = re.compile(  # code given on the command line: python -c, perl -e, node -e, ...
    r"(?:^|/)(?:python[\d.]*|pypy[\d.]*|perl[\d.]*|ruby[\d.]*|node(?:js)?|php[\d.]*|lua[\d.]*|tclsh[\d.]*|"
    r"pwsh|powershell|osascript|Rscript)$")
_CODE_FLAG = re.compile(r"^-(?:c|e|E|r|-eval|-command|Command|-exec)$|^-[A-Za-z]*[ce]$")
_WORD_SPLIT = re.compile(r"[\s;&|(){}<>`]+|\$\(")


def reparse_risk(cmd: str) -> bool:
    """True if ``cmd`` hands a scrubbed value to something that parses it again
    as code (a nested shell, ``eval``, ``source``, an interpreter's ``-c``):
    there ``$(cmd)`` or ``; cmd`` in the value runs, whatever the quoting.
    Also true when the command word is itself a variable (``$SHELL -c``),
    since what it runs can't be read from the text."""
    if not _PLACEHOLDER.search(cmd):
        return False
    flat = re.sub(r"[\"'\\]", "", cmd)
    if re.search(r"(?:^|[;&|(`{]|\$\()\s*(?:\.\s|\$)", flat):  # `. file` or `$cmd ...` as a command
        return True
    words = [w for w in _WORD_SPLIT.split(flat) if w]
    for i, w in enumerate(words):
        base = w.rsplit("/", 1)[-1]
        if base in _REPARSE_WORDS or base.startswith("PROMPT_COMMAND="):
            return True
        if _INTERPRETER_CODE.search(w) and any(_CODE_FLAG.match(a) for a in words[i + 1:]):
            return True
    return False


def _interactive(cmd: str) -> bool:
    words = _words_after_wrappers(cmd)
    if not words:
        return False
    head = words[0].rsplit("/", 1)[-1]
    if head in INTERACTIVE or " ".join([head, *words[1:2]]) in INTERACTIVE or " ".join([head, *words[1:3]]) in INTERACTIVE:
        return True
    git = _git_subcommand(words) if head == "git" else None
    if _SETUP_SCRIPT.match(head) or (git and git[0] == "commit" and not _commit_message(git[1])):
        return True  # `git commit` (also `git -C repo commit`) with no message opens an editor
    # a REPL with only options (`bc -l`, `python3 -q`); `python3 app.py` and `bc < calc` run on their own
    if (head in REPLS or re.sub(r"[\d.]+$", "", head) in REPLS) and "<" not in cmd and "|" not in cmd:
        if any(w in ("-V", "--version", "-h", "--help", "-version") for w in words[1:]):
            return False  # asks the program about itself and exits
        if head == "sqlite3":  # sqlite3 app.db opens its prompt; sqlite3 app.db 'select 1' runs and exits
            return sum(1 for w in words[1:] if not w.startswith("-")) < 2
        return all(w.startswith("-") and w not in ("-c", "-e", "-m", "-f", "--eval", "--command") for w in words[1:])
    return False


def _git_subcommand(words: list[str]) -> tuple[str, list[str]] | None:
    """(subcommand, its arguments) past git's own options (`git -C repo -c k=v commit ...`)."""
    j = 1
    while j < len(words) and words[j].startswith("-"):
        j += 2 if words[j] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") else 1
    return (words[j], words[j + 1 :]) if j < len(words) else None


def _commit_message(args: list[str]) -> bool:
    """Does `git commit` get its message without an editor?"""
    return any(w in ("-m", "-F", "--file", "-C", "--reuse-message", "--no-edit", "--fixup")
               or w.startswith(("-m", "--message", "-F", "--file=", "--fixup=", "--reuse-message=", "-C"))
               or (w.startswith("-") and not w.startswith("--") and "m" in w[1:]) for w in args)


# A step whose recording had no exit status (an imported recording, KAN-158): say how its result was known.
_RESULT_FROM = {"output": "  (result read from its output)", "nothing": "  (result unknown: no exit status or output)"}


def unchecked_note(procedure: Sequence[dict]) -> list[str]:
    """Header lines when some steps' results were read from their output rather than an exit status."""
    n = sum(1 for st in procedure if st.get("result_from"))
    if not n:
        return []
    unknown = sum(1 for st in procedure if st.get("result_from") == "nothing")
    return [f"# {n} of {len(procedure)} steps were recorded without an exit status, so whether they worked was read "
            "from their output" + (f" ({unknown} had no output to read)" if unknown else "") + ". Check those steps."]


def to_script(procedure: Sequence[dict], title: str = "Recorded procedure") -> str:
    vs = variables(procedure)
    out = ["#!/usr/bin/env bash", *comment(title),
           "# Generated from recorded terminal sessions (python -m artifacts.generate script). Review before running.",
           "# Every step cites the events it came from. Run with DRY_RUN=1 to print the steps without running them.",
           *unchecked_note(procedure), "set -euo pipefail", ""]
    if vs:
        out.append("# Values that were scrubbed from the recording: you must provide them.")
        out += [f': "${{{v}:?set {v} (scrubbed from the recording)}}"' for v in vs]
        out += _VALUE_GUARD + [f"check_value {v}" for v in vs]
        out.append("")
    out += [_PRELUDE, ""]
    cwd = None
    for st in procedure:
        out += comment(f"Step {st['n']}" + (f": {st['why']}" if st.get("why") else "") + f"  [{_cite(st)}]"
                       + _RESULT_FROM.get(st.get("result_from"), ""))
        if _hidden_controls(st):
            out += comment(_control_note(st))
            out.append("")
            continue
        if st.get("cwd") and st["cwd"] != cwd and "command" in st:
            cwd = st["cwd"]
            out.append("sh_run " + _sq("cd " + shell_vars(_shell_path(cwd))))
        if "command" in st:
            cmd = st["command"]
            if _interactive(cmd):
                out += comment(f"interactive, not automated: {cmd}")
            elif arithmetic_risk(cmd):
                out += comment(f"uses a scrubbed value where bash evaluates arithmetic, do this by hand: {cmd}")
            elif reparse_risk(cmd):
                out += comment(f"passes a scrubbed value to a command that parses it again as code, do this by hand: {cmd}")
            else:
                out.append("sh_run " + _sq(shell_vars(cmd)))
        elif st.get("diff"):
            d, p = _patch_target(st)
            target = "/" if d == "/" else shell_vars(_shell_path(d))  # a shell word: ~ and ${VAR} expand, nothing else
            encoded = bool(_CONTROL.search(st["diff"]))
            out.append(f"apply_patch {target} {p} {_sq(_one_line(st['path']))} {1 if d == '/' else 0}"
                       f"{' base64' if encoded else ''} <<{SAFE_HEREDOC}")
            out.append(_diff_base64(st) if encoded else _diff_body(st).rstrip("\n"))
            out.append(SAFE_HEREDOC)
        else:
            out += comment(f"{st['path']} changed but no diff was recorded (binary or too large): do this by hand")
        out.append("")
    out.append('echo "done" >&2')
    return "\n".join(out) + "\n"


def _shell_path(path: str) -> str:
    """A recorded directory as a shell word: ~ stays expandable, the rest is quoted."""
    if path.startswith("~/"):
        return '"$HOME"/' + _quote_literal(path[2:])
    if path == "~":
        return '"$HOME"'
    return _quote_literal(path)


def _quote_literal(s: str) -> str:
    # placeholders are left in place for shell_vars; everything else is single-quoted
    parts = _PLACEHOLDER.split(s)
    out = []
    for i in range(0, len(parts), 3):
        if parts[i]:
            out.append(_sq(parts[i]))
        if i + 2 < len(parts):
            out.append(f"<{parts[i + 1]}_{parts[i + 2]}>")
    return "".join(out) or "''"


# -- Dockerfile ----------------------------------------------------------------------


def _docker_value(s: str) -> str:
    """For ENV/WORKDIR: Docker substitutes ${ARG} itself (once, never re-parsed)."""
    return _one_line(_PLACEHOLDER.sub(lambda m: "${" + f"{m.group(1)}_{m.group(2)}" + "}", s).replace("~", "/root"))


def _privilege(cmd: str) -> tuple[str | None, str | None]:
    """(user, command) for a command that starts with sudo/doas; (None, cmd) otherwise.

    ``sudo -u postgres psql`` -> ("postgres", "psql"); ``sudo apt install x`` ->
    (None, "apt install x"); an option we don't understand -> (None, None)."""
    words = cmd.split()
    if not words or words[0] not in ("sudo", "doas"):
        return None, cmd
    rest = cmd.split(None, 1)[1] if len(words) > 1 else ""
    user = None
    while True:
        m = re.match(r"\s*(-u|--user)(?:=|\s+)(\S+)\s+", rest) or re.match(r"\s*(-[EHnSkiA]+)\s+", rest)
        if not m:
            break
        if m.group(1) in ("-u", "--user"):
            user = m.group(2)
        elif re.search(r"[iA]", m.group(1)):
            return None, None  # login shell / askpass: not reproducible in a build
        rest = rest[m.end():]
    if rest.lstrip().startswith("-"):
        return None, None
    return user, rest.strip()


DEFAULT_BASE = "ubuntu:24.04"
# The system a session ran on, read from the package manager it used (KAN-158: the mentors' Alpine sessions
# got `FROM ubuntu:24.04`, where `apk` does not exist): (commands, image, how to install patch there).
_SYSTEMS = (
    (("apk",), "alpine:3.20", "apk add --no-cache patch"),
    (("apt", "apt-get", "dpkg", "add-apt-repository"), DEFAULT_BASE,
     "apt-get update && apt-get install -y --no-install-recommends patch && rm -rf /var/lib/apt/lists/*"),
    (("dnf", "yum", "microdnf"), "fedora:40", "dnf install -y patch && dnf clean all"),
    (("pacman",), "archlinux:latest", "pacman -Sy --noconfirm patch"),
    (("zypper",), "opensuse/leap:15.6", "zypper --non-interactive install patch"),
)


def base_image(procedure: Sequence[dict]) -> str:
    """The image matching the first package manager the steps use; Ubuntu when they use none."""
    for st in procedure:
        head = _head(st.get("command") or "")
        for heads, image, _ in _SYSTEMS:
            if head in heads:
                return image
    return DEFAULT_BASE


# The system inside an image named by hand, from its name and tag: python:3.12-alpine, node:20-alpine and
# registry:5000/alpine:3.20 are Alpine; most others (python:3.12-slim) are Debian-based.
_FAMILY = (("alpine", 0), ("fedora", 2), ("centos", 2), ("rockylinux", 2), ("almalinux", 2), ("ubi", 2),
           ("archlinux", 3), ("opensuse", 4), ("suse", 4))


def _family(base: str) -> int:
    """Index into _SYSTEMS of the system an image runs."""
    name = base.lower().rsplit("/", 1)[-1]
    return next((i for word, i in _FAMILY if re.search(rf"(?<![a-z]){word}(?![a-z])", name)), 1)


def _install_patch(base: str) -> str:
    return _SYSTEMS[_family(base)][2]


def to_dockerfile(procedure: Sequence[dict], base: str | None = None, title: str = "Recorded procedure") -> str:
    """``base`` None: the image the recorded system looks like (``base_image``)."""
    vs = variables(procedure)
    base = base or base_image(procedure)
    alpine = _family(base) == 0
    out = [
        "# syntax=docker/dockerfile:1",
        *comment(f"{title}: generated from recorded terminal sessions (python -m artifacts.generate dockerfile). Review before building."),
        *unchecked_note(procedure),
        f"FROM {_one_line(base)}",
        # Alpine has no bash: install it with the image's own sh before the steps switch to it
        *(["RUN apk add --no-cache bash"] if alpine else []),
        "SHELL [\"/bin/bash\", \"-euo\", \"pipefail\", \"-c\"]",
    ]
    out += [f"ARG {v}" for v in vs]
    if vs:
        # the same check as the script's: a build arg is a supplied value, and bash runs
        # the RUN steps, so one shaped like a[$(cmd)] is refused before any step
        out.append("RUN " + "; ".join([_one_line_function(_VALUE_GUARD), *(f"check_value {v}" for v in vs)]))
    if any(st.get("diff") for st in procedure):
        out.append("RUN " + _install_patch(base))
    cwd = next((st["cwd"] for st in procedure if st.get("cwd") and not _hidden_controls(st)), None)
    if cwd:
        # the recorded steps ran inside a project directory: build with that project as the context,
        # copied before any step so the first patch already has its file
        out.append(f"WORKDIR {_one_line(_docker_value(cwd))}")
        out.append("COPY . .")
    for st in procedure:
        out += comment(f"Step {st['n']}" + (f": {st['why']}" if st.get("why") else "") + f"  [{_cite(st)}]"
                       + _RESULT_FROM.get(st.get("result_from"), ""))
        if _hidden_controls(st):
            out += comment(_control_note(st))
            continue
        if st.get("cwd") and st["cwd"] != cwd and "command" in st:
            cwd = st["cwd"]
            out.append(f"WORKDIR {_one_line(_docker_value(cwd))}")
        if "command" in st:
            out += _docker_step(st["command"], cwd)
        elif st.get("diff"):
            out += _docker_patch(st)
    return "\n".join(out) + "\n"


def _docker_patch(st: dict) -> list[str]:
    """A file edit as two RUN steps, with the same rule as the script's apply_patch:
    a dry run first, refused on any offset or fuzz, before the file is touched.
    The directory is a quoted shell word (never raw text in the RUN line)."""
    d, p = _patch_target(st)
    target = "/" if d == "/" else shell_vars(_shell_path(d))
    f = f"/tmp/csc398-step-{int(st['n'])}.patch"
    check = (f"d={target}; out=$(patch --dry-run --forward --fuzz=0 -p{p} -d \"$d\" < {f} 2>&1) "
             f"|| {{ printf '%s\\n' \"$out\" >&2; echo 'patch does not apply: the file differs from the recording' >&2; exit 1; }}; "
             f"if printf '%s\\n' \"$out\" | grep -qiE 'offset|fuzz'; then printf '%s\\n' \"$out\" >&2; "
             f"echo 'patch would land somewhere else than recorded: refusing' >&2; exit 1; fi; "
             f"patch --forward --fuzz=0 -p{p} -d \"$d\" < {f} && rm -f {f}")
    if _CONTROL.search(st["diff"]):  # see _diff_base64
        return [f"RUN <<{SAFE_HEREDOC} base64 -d > {f}", _diff_base64(st), SAFE_HEREDOC, f"RUN {check}"]
    return [f"RUN <<{SAFE_HEREDOC} cat > {f}", _diff_body(st).rstrip("\n"), SAFE_HEREDOC, f"RUN {check}"]


def _docker_step(recorded: str, cwd: str | None) -> list[str]:
    if "\n" in recorded or _CONTROL.search(recorded):
        return comment(f"multi-line command, not automated: {recorded}")
    if arithmetic_risk(recorded):
        return comment(f"uses a scrubbed value where bash evaluates arithmetic, do this by hand: {recorded}")
    if reparse_risk(recorded):
        return comment(f"passes a scrubbed value to a command that parses it again as code, do this by hand: {recorded}")
    user, cmd = _privilege(recorded)
    if cmd is None:
        return comment(f"sudo with options that a build can't reproduce, not automated: {recorded}")
    head = _head(cmd)
    if head in INTERACTIVE or _interactive(cmd):
        return comment(f"interactive, not automated: {cmd}")
    if head in NOT_IN_CONTAINERS:
        return comment(f"not available in containers: {cmd}")
    if head in ("curl", "wget") and ("localhost" in cmd or "127.0.0.1" in cmd):
        return comment(f"verification against a running service, see HEALTHCHECK idea: {cmd}")
    venv = _activate(cmd)
    if venv:
        venv = venv if venv.startswith("/") else f"{(cwd or '/').rstrip('/')}/{venv}"
        venv = _docker_value(venv)
        return [f"ENV VIRTUAL_ENV={venv} PATH={venv}/bin:$PATH"]
    if re.match(r"^export\s+[A-Za-z_][A-Za-z0-9_]*=", cmd):
        return ["ENV " + _docker_value(cmd.split(None, 1)[1])]
    if head == "cd":
        return [f"WORKDIR {_docker_value(cmd.split(None, 1)[1]) if ' ' in cmd else '/root'}"]
    if user:
        return [f"USER {user}", f"RUN {shell_vars(cmd)}", "USER root"]
    return [f"RUN {shell_vars(cmd)}"]


_ACTIVATE = re.compile(r"^\s*(?:source|\.)\s+(\S+)/bin/activate\s*$")


def _activate(cmd: str) -> str | None:
    """The venv directory if ``cmd`` activates a Python virtual environment."""
    m = _ACTIVATE.match(cmd)
    return m.group(1) if m else None
