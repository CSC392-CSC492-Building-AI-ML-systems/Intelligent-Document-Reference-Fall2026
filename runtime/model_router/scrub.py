"""Secret scrubbing applied before any text leaves the machine.

`CaptureScrubber` is the default: it runs capture's scrubber (KAN-34, `capture/scrubbing`), the
same one that cleans recordings, so the last check before text leaves the machine is as strong
as the first. `RegexScrubber` is the old placeholder, kept for tests and as a reference.
"""

import re
import sys
from pathlib import Path
from typing import Any, Protocol, Sequence

# runtime/model_router/scrub.py -> the repo root, which holds capture/
_REPO_ROOT = Path(__file__).resolve().parents[2]


class Scrubber(Protocol):
    def scrub(self, text: str) -> str: ...


_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S)),
    ("aws_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("token", re.compile(r"\b(?:sk|pk|rk)[-_](?:live|test|proj)?[-_]?[A-Za-z0-9_-]{16,}")),
    ("token", re.compile(r"\b(?:ghp|gho|ghs|github_pat|glpat|xox[abprs]|ts_live|ts_test)[-_][A-Za-z0-9_-]{10,}")),
    ("token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]{16,}=*")),
    ("url_credentials", re.compile(r"(?<=://)[^/\s:@]+:[^/\s@]+(?=@)")),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("ip", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")),
]
# KEY=value / key: value assignments whose name looks secret; keeps the name, drops the value.
_ASSIGNMENT = re.compile(
    r"(?i)\b([\w.-]*(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|credential)[\w.-]*)"
    r"(\s*[=:]\s*)(\"[^\"]*\"|'[^']*'|\S+)"
)
# SQL forms with no = or : before the quoted value: PASSWORD 'x', WITH PASSWORD "x", IDENTIFIED BY 'x'.
_KEYWORD_QUOTED = re.compile(r"""(?i)\b(password|passwd|passphrase|identified\s+by)(\s+)(?:E(?='))?('[^']*'|"[^"]*")""")


class RegexScrubber:
    def scrub(self, text: str) -> str:
        text = _ASSIGNMENT.sub(lambda m: f"{m[1]}{m[2]}[REDACTED:secret]", text)
        text = _KEYWORD_QUOTED.sub(lambda m: f"{m[1]}{m[2]}[REDACTED:secret]", text)
        for kind, pattern in _PATTERNS:
            text = pattern.sub(f"[REDACTED:{kind}]", text)
        return text


def _load_capture() -> tuple[type, type]:
    """capture's Scrubber and Finding, importing them from this repo's capture/ folder if needed."""
    try:
        from capture.scrubbing import Scrubber as CaptureCore
    except ImportError:
        if not (_REPO_ROOT / "capture" / "scrubbing").is_dir():
            raise ImportError(
                "capture's scrubber (capture/scrubbing) was not found. The router refuses to start "
                "without it; run it from a full checkout of the repo."
            ) from None
        sys.path.append(str(_REPO_ROOT))
        from capture.scrubbing import Scrubber as CaptureCore
    from capture.scrubbing.detect import Finding

    return CaptureCore, Finding


_PLACEHOLDER = re.compile(r"<[A-Z]+(?:_[A-Z]+)*_\d+>")
# Quoted values after "password" that are prose or examples, not secrets
# ("the password 'reset' link", curl -u user:password in docs).
_NOT_SECRET_VALUES = frozenset({
    "reset", "help", "policy", "change", "changed", "expired", "required", "incorrect", "invalid",
    "wrong", "forgot", "forgotten", "update", "updated", "manager", "field", "prompt", "strength",
    "hint", "none", "null", "empty", "hidden", "redacted",
    "password", "passwd", "passphrase", "secret", "changeme", "token", "mypassword", "yourpassword",
})


class CaptureScrubber:
    """capture's scrubber behind the router's `Scrubber` interface.

    Each call starts a fresh placeholder map, so original values never pile up in memory
    across requests. `scrub_many` scrubs the texts of one request together: a value found in
    one message is replaced in all of them, with the same placeholder.

    `extra_terms` are names to hide wherever they appear (customer or project names), as
    capture's `--term` option does.
    """

    def __init__(self, extra_terms: Sequence[str] = ()) -> None:
        self._core, self._finding = _load_capture()
        self.extra_terms = [t.strip() for t in extra_terms if t and t.strip()]

    def _keyword_passwords(self, text: str) -> list[Any]:
        """PASSWORD 'x', PASSPHRASE 'x', IDENTIFIED BY 'x' anywhere in the text.

        Capture finds these only inside a CREATE/ALTER USER or GRANT statement, so that a
        recording keeps prose such as grep "password 'reset'". The router sends text to a
        model that may be hosted, so it redacts them everywhere: gpg --passphrase 'x',
        -- IDENTIFIED BY 'x', a statement split over lines (review R6-scrub-7). Values under
        4 characters, placeholders and the common words above are kept. The quotes stay;
        the value becomes a <PASSWORD_n> placeholder."""
        out = []
        for m in _KEYWORD_QUOTED.finditer(text):
            start, end = m.start(3) + 1, m.end(3) - 1
            value = text[start:end]
            v = value.strip()
            if len(v) < 4 or _PLACEHOLDER.fullmatch(v) or v.lower() in _NOT_SECRET_VALUES:
                continue
            out.append(self._finding(start, end, "PASSWORD", value, 0))
        return out

    def scrub_many(self, texts: Sequence[str]) -> list[str]:
        texts = list(texts)
        core = self._core(self.extra_terms)
        spans = core.find_spans(texts, extra=[self._keyword_passwords(t) for t in texts])
        return [core.rewrite(t, [(0, len(t))], s)[0] for t, s in zip(texts, spans)]

    def scrub(self, text: str) -> str:
        return self.scrub_many([text])[0]


def scrub_messages(scrubber: Scrubber, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Copy of an OpenAI-style message list with all text content scrubbed."""
    out = [dict(message) for message in messages]
    # (message index, part index or None) for every text in the request
    slots: list[tuple[int, int | None]] = []
    texts: list[str] = []
    for i, message in enumerate(out):
        content = message.get("content")
        if isinstance(content, str):
            slots.append((i, None))
            texts.append(content)
        elif isinstance(content, list):
            message["content"] = list(content)
            for j, part in enumerate(content):
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    slots.append((i, j))
                    texts.append(part["text"])
    scrub_many = getattr(scrubber, "scrub_many", None)
    clean = scrub_many(texts) if scrub_many else [scrubber.scrub(t) for t in texts]
    for (i, j), text in zip(slots, clean):
        if j is None:
            out[i]["content"] = text
        else:
            out[i]["content"][j] = {**out[i]["content"][j], "text": text}
    return out
