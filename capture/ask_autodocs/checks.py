"""Run text through the real capture scrubber and say what it hid and what it left.

``check_command`` builds a small in-memory recording the way capture sees a command: a prompt, the
command echoed, its output, and optionally keystrokes typed at a prompt with echo off. The recording
goes through ``scrub_recording`` (the function the importer, the recorder and the live daemon call),
and the command text goes through the same scrubber's ``find_spans``/``rewrite`` with the same
placeholder map (what ``Session.stop`` does for each command event). Nothing is written to disk.

The result never holds an original value in a field that is meant to be safe: ``hidden`` gives
offsets, kinds and placeholders only. ``still_visible`` is a second, looser look at the *scrubbed*
text for things that still look like secrets; those values are visible in the scrubbed text anyway,
so they are reported masked, with their offsets.
"""

from __future__ import annotations

import inspect
import math
import re
from collections import Counter
from pathlib import Path

from capture.scrubbing import REDACTION_VERSION, Recording, Scrubber, scrub_recording
from capture.scrubbing import cast as cast_mod
from capture.scrubbing import core as core_mod
from capture.scrubbing import detect as detect_mod
from capture.scrubbing import screen as screen_mod
from capture.scrubbing.core import PLACEHOLDER
from capture.scrubbing.detect import PLACEHOLDER_PASSWORDS

ROOT = Path(__file__).resolve().parents[2]
SCRUB_DOC = ROOT / "docs" / "KAN-4-scrubbing.md"

MAX_COMMAND = 8_000
MAX_OUTPUT = 32_000
MAX_TYPED = 1_000
MAX_TERMS = 20
PROMPT = "$ "


class CheckError(ValueError):
    """A request the tools refuse. The message never contains the caller's arguments."""


# ---------------------------------------------------------------------------
# check_command
# ---------------------------------------------------------------------------


def _kind(placeholder: str) -> str:
    return placeholder[1:-1].rsplit("_", 1)[0]


def _aligned_spans(raw: str, clean: str) -> list[dict] | None:
    """Where in ``raw`` each placeholder run of ``clean`` came from.

    The scrubber copies every character it does not replace, so ``clean`` is raw text with some
    ranges swapped for placeholders. Matching the copied text back gives each replaced range.
    Returns None if the two can't be lined up (then only kinds and counts are reported)."""
    parts = PLACEHOLDER.split(clean)
    marks = PLACEHOLDER.findall(clean)
    if not marks:
        return []
    # adjacent placeholders (merged full-screen covers) are one replaced range
    runs: list[list[str]] = []
    literals = [parts[0]]
    for ph, after in zip(marks, parts[1:]):
        if runs and literals[-1] == "":
            runs[-1].append(ph)
            literals[-1] = after
        else:
            runs.append([ph])
            literals.append(after)
    pattern = re.escape(literals[0]) + "".join("(.*?)" + re.escape(lit) for lit in literals[1:])
    m = re.fullmatch(pattern, raw, re.S)
    if m is None:
        return None
    out = []
    for i, run in enumerate(runs, 1):
        a, b = m.span(i)
        if raw[a:b] == "".join(run):
            continue  # a placeholder that was already in the input: nothing was replaced here
        out.append({"start": a, "end": b, "length": b - a, "placeholders": run, "kind": _kind(run[0])})
    return out


_LOOSE_KEY = re.compile(
    r"(?i)(?<![A-Za-z0-9])(?:[A-Za-z0-9_.-]*?)"
    r"(pass(?:word|wd|phrase)?|pwd|psk|secret|token|api[_-]?key|apikey|access[_-]?key|credentials?|\bpin\b|otp)"
    r"[\"']?(?:[ \t]*[=:][ \t]*|[ \t]+)[\"']?([^\s\"'<>&|;]{4,})"
)
_WORDISH = re.compile(r"(?i)^(?:for|from|with|this|that|your|file|again|required|optional|true|false|null|none|"
                      r"yes|no|auth(?:entication)?|prompt|stdin|manager|reset|policy|expired?|changed?|"
                      r"incorrect|invalid|denied|updated|length|strength|hash(?:es)?|store|ask)$")
_TOKEN = re.compile(r"(?<![A-Za-z0-9+/_.=-])[A-Za-z0-9+/_.!@#%^*=-]{8,}(?![A-Za-z0-9+/_.=-])")
_HEX = re.compile(r"[0-9a-fA-F-]+")


def _entropy(s: str) -> float:
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in Counter(s).values())


def _mask(value: str) -> str:
    return value[:2] + "*" * max(len(value) - 4, 1) + value[-2:] if len(value) > 4 else "*" * len(value)


def _still_visible(text: str, field: str) -> list[dict]:
    """A looser look than the scrubber's for what still looks like a secret in scrubbed ``text``."""
    out: dict[tuple[int, int], dict] = {}

    def add(a: int, b: int, reason: str) -> None:
        value = text[a:b]
        if PLACEHOLDER.search(value) or value[0] in "$({%" or any(x < b and a < y for x, y in out):
            return  # a placeholder, a variable, or already reported (the first reason found wins)
        out[(a, b)] = {"field": field, "start": a, "end": b, "length": b - a, "masked": _mask(value),
                       "reason": reason}

    for m in _LOOSE_KEY.finditer(text):
        v = m.group(2)
        if v.lower() in PLACEHOLDER_PASSWORDS or _WORDISH.match(v) or v.startswith("-"):
            continue
        add(m.start(2), m.end(2), f"follows the word '{m.group(1).lower()}' but was not replaced")
    for m in _TOKEN.finditer(text):
        t = m.group()
        if _HEX.fullmatch(t) or t[0] in "/.~-" or "/" in t or "=" in t.rstrip("="):
            continue  # SHAs, UUIDs, paths, options, key=value (the keyword pass reads those)
        if re.search(r"[a-z]", t) and re.search(r"[A-Z]", t) and re.search(r"\d", t) and _entropy(t) >= 2.8:
            add(m.start(), m.end(), "mixes upper case, lower case and digits like a password, and was not replaced")
    # the rest of a value that went on after a line break: KEY=<PASSWORD_1>\n7731
    for m in re.finditer(r"(<[A-Z]+(?:_[A-Z]+)*_\d+>)\r?\n([A-Za-z0-9+/=_-]{2,})(?=\r?\n|$)", text):
        add(m.start(2), m.end(2), "a short line right after a replaced value: it may be the rest of that value, wrapped")
    return sorted(out.values(), key=lambda x: x["start"])


def _cast(command: str, output: str, typed: str) -> Recording:
    events = [[0.0, "o", PROMPT], [0.5, "o", command + "\r\n"]]
    t = 1.0
    if output:
        events.append([t, "o", output])
    if typed:
        for ch in typed:
            t += 0.05
            events.append([round(t, 3), "i", ch])
        events.append([round(t + 0.05, 3), "i", "\r"])
    return Recording({"version": 2, "width": 120, "height": 40}, events)


def _join(events: list, code: str) -> list[str]:
    return [ev[2] for ev in events if len(ev) >= 3 and ev[1] == code and isinstance(ev[2], str)]


def check_command(command: str, output: str = "", typed_input: str = "", terms: list[str] | None = None) -> dict:
    if not isinstance(command, str) or not command.strip():
        raise CheckError("command is required")
    if len(command) > MAX_COMMAND or len(output or "") > MAX_OUTPUT or len(typed_input or "") > MAX_TYPED:
        raise CheckError(f"too long: command up to {MAX_COMMAND}, output up to {MAX_OUTPUT}, "
                         f"typed_input up to {MAX_TYPED} characters")
    terms = [t for t in (terms or []) if isinstance(t, str) and t.strip()]
    if len(terms) > MAX_TERMS:
        raise CheckError(f"at most {MAX_TERMS} terms")
    output, typed_input = output or "", typed_input or ""

    # 1. the recording, through the same function capture uses
    raw = _cast(command, output, typed_input)
    clean, scrubber = scrub_recording(raw, extra_terms=terms)
    raw_out, clean_out = _join(raw.events, "o"), _join(clean.events, "o")
    echo_clean = clean_out[1][: -2] if clean_out[1].endswith("\r\n") else clean_out[1]
    output_clean = clean_out[2] if output else ""

    # 2. the command event's text, with the recording's map (Session.stop / the daemon's _scrub)
    spans = scrubber.find_spans([command])[0]
    command_clean = scrubber.rewrite(command, [(0, len(command))], spans)[0]

    hidden: list[dict] = []
    for a, b, kind, value in spans:
        ph = value if kind is None else scrubber.map.lookup(value)
        phs = PLACEHOLDER.findall(ph or "")
        hidden.append({"field": "command", "start": a, "end": b, "length": b - a,
                       "kind": kind or (_kind(phs[0]) if phs else "SCREEN"), "placeholders": phs})
    notes: list[str] = []
    for field, r, c in (("output", output, output_clean), ("typed_input", typed_input + ("\r" if typed_input else ""),
                                                           "".join(_join(clean.events, "i")))):
        if not r:
            continue
        found = _aligned_spans(r, c)
        if found is None:
            notes.append(f"Could not line up the scrubbed {field} with the original; see placeholders for what was "
                         f"replaced there.")
            continue
        hidden += [{"field": field, **h} for h in found]

    if echo_clean != command_clean:
        notes.append("The command as drawn on screen (scrubbed_screen) and the command event (scrubbed_command) "
                     "came out different; both are stored, so read both.")
    still = _still_visible(command_clean, "command") + _still_visible(output_clean, "output")
    if echo_clean != command_clean:
        still += _still_visible(echo_clean, "screen_command")
    typed_clean = ""
    if typed_input:
        typed_clean ="".join(_join(clean.events, "i")).rstrip("\r")
        still += _still_visible(typed_clean, "typed_input")
        if not PLACEHOLDER.search(typed_clean):
            notes.append("typed_input was kept: it is only hidden when the output just before it ends in a password-"
                         "style prompt (Password:, passphrase, [sudo] password for ...).")

    placeholders = sorted({ph for h in hidden for ph in h["placeholders"]} |
                          set(PLACEHOLDER.findall(command_clean + output_clean + typed_clean)),
                          key=lambda p: (_kind(p), int(p[1:-1].rsplit("_", 1)[1])))
    if still:
        verdict = "partly_visible" if hidden else "visible"
        summary = (f"{len(still)} thing(s) that look like secrets are NOT hidden"
                   + (f"; {len(hidden)} other value(s) are replaced." if hidden else "."))
    elif hidden:
        verdict, summary = "hidden", f"{len(hidden)} value(s) replaced; nothing else looked like a secret."
    else:
        verdict, summary = "nothing_found", "The scrubber replaced nothing and nothing looked like a secret."
        notes.append("Nothing replaced is not proof nothing is secret: a plain value with no keyword, prompt or known "
                     "format (./deploy summer2024) is not detected (docs/KAN-4-scrubbing.md section 6, item 3).")
    return {
        "verdict": verdict,
        "summary": summary,
        "hidden": sorted(hidden, key=lambda h: (h["field"], h["start"])),
        "placeholders": {p: _kind(p) for p in placeholders},
        "scrubbed_command": command_clean,
        "scrubbed_output": output_clean,
        "scrubbed_typed_input": typed_clean,
        "scrubbed_screen": PROMPT + echo_clean + ("\r\n" + output_clean if output else ""),
        "still_visible": still,
        "offsets": "hidden[].start/end index the original field you passed; still_visible[].start/end index "
                   "scrubbed_<field> (screen_command: the command as drawn in scrubbed_screen, after the prompt).",
        "notes": notes,
        "how_checked": (f"capture.scrubbing.scrub_recording on an in-memory recording (prompt, command, output"
                        f"{', typed keystrokes' if typed_input else ''}), then Scrubber.find_spans/rewrite on the "
                        f"command with the same placeholder map. Scrubber {REDACTION_VERSION}. still_visible is a "
                        f"looser heuristic over the scrubbed text, not part of capture."),
        "redaction_version": REDACTION_VERSION,
    }


# ---------------------------------------------------------------------------
# list_rules / explain_rule
# ---------------------------------------------------------------------------

# name -> (code object, kinds it produces, KAN-4 section 2 table row(s) that describe it)
_RULES = {
    "private_keys": (detect_mod.detect_private_keys, ["PRIVATE_KEY"], ["Private keys"]),
    "known_tokens": (detect_mod.detect_known_tokens, ["TOKEN"], ["Tokens and API keys"]),
    "connection_strings": (detect_mod.detect_connection_strings, ["USER", "PASSWORD", "HOST", "IP"],
                           ["Connection strings"]),
    "assignments": (detect_mod.detect_assignments, ["PASSWORD", "SECRET"], ["Secrets in assignments and flags"]),
    "inline_credentials": (detect_mod.detect_inline_credentials, ["PASSWORD", "USER"], ["Inline credentials"]),
    "user_at_host": (detect_mod.detect_user_at_host, ["USER", "HOST", "IP"], ["Usernames", "Hostnames"]),
    "home_dirs": (detect_mod.detect_home_dirs, ["USER"], ["Usernames"]),
    "ips": (detect_mod.detect_ips, ["IP"], ["IP addresses"]),
    "hostnames": (detect_mod.detect_hostnames, ["HOST"], ["Hostnames"]),
    "high_entropy": (detect_mod.detect_high_entropy, ["SECRET"], ["High-randomness strings"]),
    "typed_at_prompt": (cast_mod.prompted_input, ["PASSWORD", "USER"], ["Typed passwords", "Typed usernames"]),
    "full_screen": (screen_mod.scan_alt_screens, ["any", "SCREEN"], ["Secrets shown in full-screen programs"]),
    "header_secret_keys": (cast_mod._string_leaves, ["PASSWORD", "SECRET"], []),
    "extra_terms": (core_mod.Scrubber._detect, ["NAME"], ["Extra terms"]),
    "learn_once_replace_everywhere": (core_mod.Scrubber._propagate, ["same kind as where it was learned"], []),
}
_ALLOWLISTS = {
    "user_at_host": {"allowed_users": sorted(detect_mod.ALLOWED_USERS),
                     "allowed_host_suffixes": list(detect_mod.ALLOWED_HOST_SUFFIXES)},
    "home_dirs": {"allowed_users": sorted(detect_mod.ALLOWED_USERS)},
    "hostnames": {"allowed_host_suffixes": list(detect_mod.ALLOWED_HOST_SUFFIXES)},
    "connection_strings": {"allowed_users": sorted(detect_mod.ALLOWED_USERS)},
    "inline_credentials": {"example_values_not_learned": sorted(PLACEHOLDER_PASSWORDS)},
    "typed_at_prompt": {"password_prompt_regex": cast_mod.PASSWORD_PROMPT.pattern,
                        "user_prompt_regex": cast_mod.USER_PROMPT.pattern},
}
MAX_SOURCE = 12_000


def _doc_text() -> str:
    try:
        return SCRUB_DOC.read_text(encoding="utf-8")
    except OSError:
        return ""


def _doc_rows(names: list[str]) -> list[str]:
    rows = []
    for line in _doc_text().splitlines():
        m = re.match(r"\|\s*\*\*(.+?)\*\*", line)
        if m and any(m.group(1).startswith(n) for n in names):
            cells = [c.strip() for c in line.strip().strip("|").split(" | ")]
            rows.append(" | ".join(cells[:4]))
    return rows


def _first_line(fn) -> str:
    doc = inspect.getdoc(fn) or ""
    return doc.split("\n\n")[0].replace("\n", " ")


def _known_gaps() -> list[str]:
    """The "Not covered" paragraph and the numbered known limitations of docs/KAN-4-scrubbing.md."""
    text = _doc_text()
    gaps = []
    m = re.search(r"^\*\*Not covered by the inline rule\*\*.*$", text, re.M)
    if m:
        gaps.append(m.group().replace("**", ""))
    sec = re.search(r"^## 6\. Known limitations\n(.*?)(?=^## )", text, re.M | re.S)
    if sec:
        gaps += [re.sub(r"\*\*", "", ln.strip())[:1500] for ln in sec.group(1).splitlines() if re.match(r"\d+\.", ln.strip())]
    return gaps


def list_rules() -> dict:
    rules = []
    for name, (fn, kinds, rows) in _RULES.items():
        doc_rows = _doc_rows(rows)
        rules.append({"name": name, "kinds": kinds, "code": f"{fn.__module__}.{fn.__qualname__}",
                      "summary": _first_line(fn) or (doc_rows[0].split(" | ")[1] if doc_rows else "")})
    return {"redaction_version": REDACTION_VERSION, "rules": rules,
            "detector_order": [d.__name__ for d in detect_mod.DETECTORS],
            "overlaps": _first_line(core_mod._resolve),
            "placeholder_format": "<KIND_n>, numbered per kind in order of first appearance; the same value always "
                                  "gets the same placeholder within one recording.",
            "known_gaps": _known_gaps(),
            "design_doc": "docs/KAN-4-scrubbing.md"}


def explain_rule(name: str) -> dict:
    key = (name or "").strip().lower().removeprefix("detect_").replace("-", "_").replace(" ", "_")
    if key not in _RULES:
        raise CheckError("unknown rule; call list_rules for the names")
    fn, kinds, rows = _RULES[key]
    try:
        source = inspect.getsource(fn)
    except (OSError, TypeError):
        source = ""
    truncated = len(source) > MAX_SOURCE
    return {"name": key, "kinds": kinds, "code": f"{fn.__module__}.{fn.__qualname__}",
            "file": Path(inspect.getsourcefile(fn) or "").resolve().relative_to(ROOT).as_posix(),
            "docstring": inspect.getdoc(fn) or "", "design_doc_rows": _doc_rows(rows),
            "allowlists": _ALLOWLISTS.get(key, {}),
            "source": source[:MAX_SOURCE], "source_truncated": truncated,
            "design_doc": "docs/KAN-4-scrubbing.md"}
