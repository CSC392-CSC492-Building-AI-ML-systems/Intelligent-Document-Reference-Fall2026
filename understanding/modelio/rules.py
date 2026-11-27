"""A rule-based annotator that speaks the runtime interface (no model needed).

Uses only the event in the prompt: exit code and error words decide
result/mistake, the command decides the tool, and a short template makes
the summary. It's the floor any real Model 1 must beat on the benchmark,
and it makes end-to-end tests deterministic.
"""

from __future__ import annotations

import json
import re

from contracts.events import normalize_tool

# Error words, as words of their own: `CC lib/error.o`, `error.c`, `-Werror` and `error_log` are file
# names and flags, and "0 failed" / "no errors" report success (KAN-158: a build of GNU hello was
# dropped from its script because make printed lib/error.o). A program that rejects its arguments
# ("unrecognized option '--helpt'", "Try 'hello --help'") failed too, whatever its exit code was.
_ERR = re.compile(
    r"(?i)(?<![\w./-])(?<!\b0 )(?<!\bno )"
    r"(error|failed|failure|fatal|emerg|denied|not found|no such|conflict|traceback|refused|invalid|cannot)"
    r"(?![\w/-]|\.\w)"
    r"|unrecognized option|unknown option|illegal option|missing operand|extra operand"
    r"|^Try '[^'\n]{1,80} --help'"  # GNU: "Try 'tar --help' or 'tar --usage' for more information."
)
# A program that answers with its own usage line was called wrongly, unless help is what was asked for.
_USAGE_LINE = re.compile(r"(?i)^\s*usage:")
_ASKS_FOR_HELP = re.compile(r"(?:^|\s)(?:--help|-h|-\?|help|--usage)(?:\s|$)")
_WRAP = {"sudo", "env", "time", "nohup", "doas"}
_NAVIGATION = {"cd", "pwd", "clear", "exit", "history"}


def _target(prompt: str) -> dict:
    for line in reversed(prompt.strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            return json.loads(line)
    raise ValueError("no target event in prompt")


def _words(cmd: str) -> list[str]:
    words = [w for w in cmd.split() if "=" not in w or w.startswith("-")]
    wrappers = []
    while words and words[0] in _WRAP:
        wrappers.append(words[0])
        words = words[1:]
    return wrappers + words[:1]


def _tool_name(word: str | None) -> str:
    # AnnotationStandard: lowercase executable, no path or version (python3 -> python, pip3 -> pip)
    name = normalize_tool(word)
    return re.sub(r"^(python|pip|node|ruby|perl|php)[0-9][0-9.]*$", r"\1", name)


# AnnotationStandard mistake categories, from the first error line.
_CAUSES = (
    ("permission", re.compile(r"(?i)permission denied|operation not permitted|must be run as root|are you root")),
    ("missing_dependency", re.compile(r"(?i)command not found|no module named|no such file|not installed|cannot find|could not open requirements")),
    ("version_mismatch", re.compile(r"(?i)unsupported (engine|version)|requires (python|node)|incompatible|version mismatch")),
    ("environment", re.compile(r"(?i)externally-managed|environment variable|\.env\b|not set|connection refused")),
    ("wrong_usage", re.compile(r"(?i)usage:|invalid (option|argument|parameter)|unrecognized option|unknown option")),
)


def _mistake(errors: list[str]) -> str:
    text = "\n".join(errors)
    return next((cat for cat, rx in _CAUSES if rx.search(text)), "other")


class RuleAnnotator:
    name = "rules-v2"

    def complete(self, task: str, evidence_ids: list[str], prompt: str) -> str:
        if task != "annotate":
            raise KeyError(task)
        ev = _target(prompt)
        if ev["type"] == "file_edit":
            name = ev["path"].replace("\\", "/").rsplit("/", 1)[-1]
            return json.dumps({"goal": f"Edit {name}", "tool": _tool_name(ev.get("tool")), "subtools": [],
                               "result": "success", "mistake": "none",
                               "summary": f"{ev['change'].capitalize()} {name}" + (" (config file)." if ev.get("is_config") else "."),
                               "depth": 0})
        cmd = ev.get("command") or ""
        if (cmd.split() or [""])[0] in _NAVIGATION:
            raise KeyError("navigation only")  # nothing to teach; don't let `cd` become a goal-tree root
        out = ev.get("output") or ""
        code = ev.get("exit_code")
        errors = [ln.strip() for ln in out.splitlines() if _ERR.search(ln)]
        if not errors and not _ASKS_FOR_HELP.search(cmd):
            errors = [ln.strip() for ln in out.splitlines() if _USAGE_LINE.match(ln)][:1]
        failed = (code not in (None, 0, 130)) or (code is None and bool(errors))
        words = _words(cmd)
        tool = _tool_name(words[-1]) if words else "none"
        subtools = [_tool_name(w) for w in words[:-1]]
        summary = f"`{cmd}` failed: {errors[0][:120]}" if failed and errors else (
            f"`{cmd}` failed with exit {code}." if failed else f"Ran `{cmd}`.")
        # With no exit status and no output (an imported `sed -i`) nothing says how it went. The tag stays
        # "success": contracts.group6 drops an unknown step that has no exit code, and search would lose the
        # fix. The procedure marks such steps instead (procedures.core, result_from "nothing", KAN-158).
        result = "failure" if failed else ("success" if code is not None or out or not errors else "unknown")
        return json.dumps({"goal": f"Use {tool}" if tool != "none" else "Run a command", "tool": tool,
                           "subtools": subtools, "result": result,
                           "mistake": _mistake(errors) if failed else "none",
                           "summary": summary, "depth": 0})
