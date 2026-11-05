"""Secret scrubbing applied before any text leaves the machine.

`RegexScrubber` is a minimal placeholder. The capture group's scrubber can replace it by
implementing the `Scrubber` protocol.
"""

import re
from typing import Any, Protocol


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
_KEYWORD_QUOTED = re.compile(r"""(?i)\b(password|passwd|passphrase|identified\s+by)(\s+)('[^']*'|"[^"]*")""")


class RegexScrubber:
    def scrub(self, text: str) -> str:
        text = _ASSIGNMENT.sub(lambda m: f"{m[1]}{m[2]}[REDACTED:secret]", text)
        text = _KEYWORD_QUOTED.sub(lambda m: f"{m[1]}{m[2]}[REDACTED:secret]", text)
        for kind, pattern in _PATTERNS:
            text = pattern.sub(f"[REDACTED:{kind}]", text)
        return text


def scrub_messages(scrubber: Scrubber, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Copy of an OpenAI-style message list with all text content scrubbed."""
    out = []
    for message in messages:
        message = dict(message)
        content = message.get("content")
        if isinstance(content, str):
            message["content"] = scrubber.scrub(content)
        elif isinstance(content, list):
            message["content"] = [
                {**part, "text": scrubber.scrub(part["text"])} if isinstance(part.get("text"), str) else part
                for part in content
            ]
        out.append(message)
    return out
