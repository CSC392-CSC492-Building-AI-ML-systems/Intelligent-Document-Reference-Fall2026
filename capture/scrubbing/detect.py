"""Detectors for secrets and PII in terminal text.

Every detector takes *clean* text (ANSI escape sequences and control
characters already removed, see ``strip_controls``) and returns a list of
``Finding`` objects with offsets into that clean text. ``core.Scrubber``
maps the offsets back to the raw text and decides which findings win
when they overlap.

Priorities: lower numbers win an overlap. Secrets come first, then
identifiers, then the high-randomness guess, which is the noisiest.
"""

from __future__ import annotations

import functools
import ipaddress
import math
import re
from collections import Counter
from dataclasses import dataclass

# Kinds. The placeholder text is "<KIND_n>".
PASSWORD = "PASSWORD"
SECRET = "SECRET"
TOKEN = "TOKEN"
PRIVATE_KEY = "PRIVATE_KEY"
USER = "USER"
HOST = "HOST"
IP = "IP"
NAME = "NAME"

SECRET_KINDS = frozenset({PASSWORD, SECRET, TOKEN, PRIVATE_KEY})


@dataclass(frozen=True)
class Finding:
    start: int
    end: int
    kind: str
    value: str
    priority: int = 5


def _f(m: re.Match, group: int, kind: str, priority: int) -> Finding:
    return Finding(m.start(group), m.end(group), kind, m.group(group), priority)


# ---------------------------------------------------------------------------
# Control-sequence stripping
# ---------------------------------------------------------------------------

_CONTROL = re.compile(
    r"\x1b\[[0-?]*[ -/]*[@-~]"  # CSI: colours, cursor movement
    r"|\x1b\](?P<osc>[^\x07\x1b]*)(?:\x07|\x1b\\)?"  # OSC: window title, hyperlink, clipboard
    r"|\x1b[@-Z\\-_]"  # two-byte escapes
    r"|[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]"  # other control chars (keep \t \n \r)
)


def strip_controls(raw: str) -> tuple[str, list[int]]:
    """Return (clean, index) where index[i] is the raw offset of clean[i].

    OSC payloads (window titles, hyperlinks, clipboard writes) are not shown
    as text but are stored in the recording, so the clean view keeps them on a
    line of their own: a secret that only appears in a title is still detected
    and replaced in place. The separating newlines map to the escape's bytes.
    """
    clean: list[str] = []
    index: list[int] = []
    pos = 0
    for m in _CONTROL.finditer(raw):
        clean.append(raw[pos : m.start()])
        index.extend(range(pos, m.start()))
        if m.group("osc"):
            a, b = m.start("osc"), m.end("osc")
            clean.append("\n" + raw[a:b] + "\n")
            index.append(m.start())
            index.extend(range(a, b))
            index.append(m.end() - 1)
        pos = m.end()
    clean.append(raw[pos:])
    index.extend(range(pos, len(raw)))
    return "".join(clean), index


# ---------------------------------------------------------------------------
# Allowlists: things that look like identifiers but are public or generic,
# and that a learner needs to see.
# ---------------------------------------------------------------------------

ALLOWED_USERS = frozenset(
    {
        "root", "git", "ubuntu", "debian", "centos", "fedora", "admin", "user",
        "nobody", "www-data", "postgres", "mysql", "redis", "daemon", "bin",
        "sys", "ec2-user", "runner", "docker", "jenkins", "shared", "public",
        "default", "default user", "all users",
    }
)

ALLOWED_HOST_SUFFIXES = (
    "localhost", "localdomain", "example.com", "example.org", "example.net",
    "github.com", "githubusercontent.com", "gitlab.com", "bitbucket.org",
    "ubuntu.com", "debian.org", "python.org", "pypi.org", "npmjs.org",
    "npmjs.com", "docker.io", "docker.com", "k8s.io", "kubernetes.io",
    "quay.io", "ghcr.io", "gcr.io", "golang.org", "go.dev", "rust-lang.org",
    "crates.io", "alpinelinux.org", "fedoraproject.org", "centos.org",
    "nixos.org", "haskell.org", "google.com", "googleapis.com",
    "cloudflare.com", "letsencrypt.org", "kernel.org", "gnu.org",
    "asciinema.org", "microsoft.com", "apple.com",
)


def host_allowed(host: str) -> bool:
    h = host.lower().rstrip(".")
    return any(h == s or h.endswith("." + s) for s in ALLOWED_HOST_SUFFIXES)


def ip_allowed(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if ip.is_loopback or ip.is_unspecified:
        return True
    if isinstance(ip, ipaddress.IPv4Address):
        n = int(ip)
        inverted = ~n & 0xFFFFFFFF
        if n and (inverted & (inverted + 1)) == 0:  # netmask or broadcast-all
            return True
    return False


def _parse_ip(text: str):
    try:
        return ipaddress.ip_address(text.split("%", 1)[0])
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# 1. Known secret formats
# ---------------------------------------------------------------------------

_TOKEN_RES = [
    re.compile(p)
    for p in (
        r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b",  # AWS access key id
        r"\bgh[pousr]_[A-Za-z0-9]{36,255}\b",  # GitHub
        r"\bgithub_pat_[A-Za-z0-9_]{22,255}\b",
        r"\bglpat-[A-Za-z0-9_-]{20,}",  # GitLab
        r"\bxox[abposr]-[A-Za-z0-9-]{10,}",  # Slack
        r"\bAIza[0-9A-Za-z_-]{35}",  # Google API key
        r"\b[sr]k_(?:live|test)_[0-9A-Za-z]{16,}",  # Stripe
        r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}",  # OpenAI / Anthropic style
        r"\bnpm_[A-Za-z0-9]{36}\b",
        r"\bhf_[A-Za-z0-9]{30,}\b",  # Hugging Face
        r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}",  # JWT
    )
]

_AUTH_HEADER = re.compile(
    r"(?i)\b(?:authorization:[ \t]*(?:bearer|basic|token)|bearer)[ \t]+([A-Za-z0-9._~+/-]{8,}=*)"
)


def _token_findings(pattern: re.Pattern, text: str) -> list[Finding]:
    return [Finding(m.start(), m.end(), TOKEN, m.group(), 0) for m in pattern.finditer(text)]


def _auth_findings(text: str) -> list[Finding]:
    return [_f(m, 1, TOKEN, 0) for m in _AUTH_HEADER.finditer(text)]


# A Slack incoming webhook: the last part of the address is the secret (KAN-174). Only that part is
# replaced; the team and channel ids before it stay readable.
_SLACK_WEBHOOK = re.compile(r"hooks\.slack\.com/services/T[A-Z0-9]+/B[A-Z0-9]+/([A-Za-z0-9]{20,})(?![A-Za-z0-9])")


def _slack_webhook_findings(text: str) -> list[Finding]:
    return [_f(m, 1, TOKEN, 0) for m in _SLACK_WEBHOOK.finditer(text)]


def detect_known_tokens(text: str) -> list[Finding]:
    out = [f for r in _TOKEN_RES for f in _token_findings(r, text)]
    out += _auth_findings(text)
    out += _slack_webhook_findings(text)
    return out


_PEM_BEGIN = re.compile(r"-----BEGIN ([A-Z0-9 ]*)PRIVATE KEY-----")
_B64_LINES = re.compile(r"(?:[ \t]*\r?\n)?(?:[ \t]*[A-Za-z0-9+/=:\- ]+[ \t]*\r*\n)+")


def detect_private_keys(text: str) -> list[Finding]:
    """Replace the body of a PEM private key; keep the BEGIN/END lines."""
    out = []
    for m in _PEM_BEGIN.finditer(text):
        end_marker = f"-----END {m.group(1)}PRIVATE KEY-----"
        end = text.find(end_marker, m.end(), m.end() + 20000)
        if end != -1:
            body_start, body_end = m.end(), end
        else:  # truncated on screen: take the base64 lines that follow
            b = _B64_LINES.match(text, m.end())
            if not b:
                continue
            body_start, body_end = b.start(), b.end()
        # keep surrounding line breaks so the block keeps its shape
        while body_start < body_end and text[body_start] in "\r\n":
            body_start += 1
        while body_end > body_start and text[body_end - 1] in "\r\n \t":
            body_end -= 1
        if body_end > body_start:
            out.append(Finding(body_start, body_end, PRIVATE_KEY, text[body_start:body_end], 0))
    return out


# ---------------------------------------------------------------------------
# 2. key=value, flags and connection strings
# ---------------------------------------------------------------------------

_KEYWORD = (
    r"(?:pass(?:word|wd|phrase)?|pwd|secret|token|api[_-]?key|apikey|access[_-]?key"
    r"|private[_-]?key|client[_-]?secret|credentials?"
    # Wi-Fi keys (KAN-157): psk= in wpa_supplicant.conf and .nmconnection files, nmcli's
    # 802-11-wireless-security.psk, WIFI_PSK=, wep-key0=, WIFI_KEY=, network_key=. Only as a name
    # of its own, at the start or after _ . - and with nothing after it: "psk" inside random base64
    # (...apskD9...) is not a key, nor are wpa_key_mgmt, wpa_psk_file or tls-psk-identity.
    r"|(?<![A-Za-z0-9])(?:psk|wep[_-]?key\d?|(?:wi-?fi|wlan|wpa2?|wireless|network|pre[_-]?shared|shared)[_-]?key)"
    r"(?![A-Za-z0-9_-]))"
)
_KEY_VALUE = re.compile(
    r"(?i)(?<![A-Za-z0-9])([A-Za-z0-9_.-]*" + _KEYWORD + r"[A-Za-z0-9_.-]*)[\"']?[ \t]*[=:][ \t]*[\"']?([^\s\"'&]{4,})"
)
_FLAG_VALUE = re.compile(
    r"(?i)(?<![\w-])--?([a-z-]*(?:password|passwd|passphrase|token|secret|api-key|psk))[= ]([^\s\"'-][^\s\"']{3,})"
)
# Quoted values may contain spaces and line breaks: DB_PASSWORD="correct horse
# battery staple" is replaced whole (bounded, so an unclosed quote can't swallow a page).
_QUOTED = r"""(?P<q>["'])((?:\\[\s\S]|(?!(?P=q))[^\\]){1,512})(?P=q)"""
_KEY_QUOTED = re.compile(
    r"(?i)(?<![A-Za-z0-9])([A-Za-z0-9_.-]*" + _KEYWORD + r"""[A-Za-z0-9_.-]*)["']?[ \t]*[=:][ \t]*""" + _QUOTED
)
_FLAG_QUOTED = re.compile(
    r"(?i)(?<![\w-])--?([a-z-]*(?:password|passwd|passphrase|token|secret|api-key|psk))[= ][ \t]*" + _QUOTED
)
_MYSQL_P = re.compile(r"(?<=\s)-p([^\s]{4,})")
_MYSQL_LINE = re.compile(r"\b(?:mysql|mariadb|mysqldump|mysqladmin)\b")
_NOT_A_VALUE = re.compile(r"(?i)^(?:true|false|null|none|yes|no|required|optional|\*+|x+"
                          r"|present|absent|wpa2?-psk|wpa-eap|sae|ft-psk)$")  # Wi-Fi settings, not keys (KAN-157)


_WIFI_KEY_NAME = re.compile(r"psk|wep[_-]?key|(?:wi-?fi|wlan|wpa2?|wireless|network)[_-]?key")


def _value_kind(key: str) -> str:
    k = key.lower()
    return PASSWORD if ("pass" in k or "pwd" in k or _WIFI_KEY_NAME.search(k)) else SECRET


def _real_value(v: str) -> bool:
    return not (v[0] in "$<{%*(" or _NOT_A_VALUE.match(v))


def _value_findings(pattern: re.Pattern, text: str) -> list[Finding]:
    """Unquoted key=value and --flag values; detect_assignments then drops those inside a quoted value."""
    return [_f(m, 2, _value_kind(m.group(1)), 1) for m in pattern.finditer(text) if _real_value(m.group(2))]


def _mysql_findings(text: str) -> list[Finding]:
    out = []
    for line in re.finditer(r"[^\r\n]+", text):
        if _MYSQL_LINE.search(line.group()):
            for m in _MYSQL_P.finditer(line.group()):
                s = line.start() + m.start(1)
                out.append(Finding(s, s + len(m.group(1)), PASSWORD, m.group(1), 1))
    return out


def detect_assignments(text: str, lines: "_Lines | None" = None) -> list[Finding]:
    """``lines`` is the same text split into lines, with what the line passes found in each
    (``detect_lines``): the unquoted values are then taken from there instead of searched for again."""
    out = []
    quoted: list[tuple[int, int]] = []
    for r, which in ((_KEY_QUOTED, _KEYQ), (_FLAG_QUOTED, _FLAGQ)):
        for m in (lines.quoted(r, which) if lines is not None else r.finditer(text)):
            quoted.append((m.start(3), m.end(3)))
            v = m.group(3)
            if len(v.strip()) >= 4 and _real_value(v.strip()):
                out.append(_f(m, 3, _value_kind(m.group(1)), 1))

    def in_quotes(pos: int) -> bool:
        # the unquoted patterns stop at the first space: inside a quoted value
        # they would learn (and then spread) only the first word
        return any(a <= pos < b for a, b in quoted)

    for r in (_KEY_VALUE, _FLAG_VALUE):
        found = lines.gather(_value_pass(r)) if lines is not None else _value_findings(r, text)
        out += [f for f in found if not in_quotes(f.start)]
    out += lines.gather(_mysql_findings) if lines is not None else _mysql_findings(text)
    return out



# Credentials passed inline, with no `key=value` shape (KAN-145).
#
# SQL: ALTER USER x WITH PASSWORD '...', CREATE ROLE x [ENCRYPTED] PASSWORD '...',
# CREATE USER 'x'@'%' IDENTIFIED [WITH plugin] BY '...', PostgreSQL $$...$$,
# $tag$...$tag$ and E'...' values, SET PASSWORD [FOR 'x'@'%'] = '...' or
# = PASSWORD('...'). Quoted values only (PASSWORD NULL and PASSWORD_REUSE_TIME
# are settings, not secrets); the value may start on the next line and may
# contain a doubled quote ('it''s'). PASSWORD and IDENTIFIED BY count only inside
# a statement that starts with CREATE/ALTER USER|ROLE|GROUP|LOGIN <name> or GRANT
# (the keywords may be split over lines, and the name may be quoted and hold a ;),
# so prose such as grep "password 'reset'" is kept.
_SQL_Q = r"""(?P<q>['"])(?P<v>(?:(?P=q){2}|\\[\s\S]|(?!(?P=q))[^\\]){1,512})(?P=q)"""
_SQL_DOLLAR = r"\$(?P<tag>[A-Za-z_]*)\$(?P<v>[\s\S]{1,512}?)\$(?P=tag)\$"
_SQL_KEY = r"(?i)(?<![\w$])(?:PASSWORD|IDENTIFIED\s+(?:WITH\s+[\w'\"]+\s+)?BY)\s+"
_SQL_PASSWORD = (re.compile(_SQL_KEY + r"(?:E(?='))?" + _SQL_Q), re.compile(_SQL_KEY + _SQL_DOLLAR))
_SQL_SET_PASSWORD = re.compile(
    r"(?i)(?<![\w$])SET\s+PASSWORD(?:\s+FOR\s+[^=;\r\n]{1,200}?)?\s*=\s*(?:PASSWORD\s*\(\s*)?" + _SQL_Q
)
_SQL_CONTEXT = re.compile(r"(?i)\b(?:(?:CREATE|ALTER)\s+(?:USER|ROLE|GROUP|LOGIN)\s+[^\s;]|GRANT\b)")
# CREATE USER "a;b" ...: a quoted name may hold a ; (the statement starts before it)
_SQL_QUOTED_NAME_HEAD = re.compile(
    r"(?i)\b(?:CREATE|ALTER)\s+(?:USER|ROLE|GROUP|LOGIN)\s+(?:IF\s+(?:NOT\s+)?EXISTS\s+)?"
    r"(?:\"[^\"\r\n]{1,128}\"|'[^'\r\n]{1,128}'|`[^`\r\n]{1,128}`)(?:@\S{1,128})?\s+(?:WITH\s+)?(?:ENCRYPTED\s+)?\Z"
)


def _sql_statement_context(text: str, pos: int) -> bool:
    """Does the statement that holds pos (looking back at most 1000 chars) start
    with CREATE/ALTER USER|ROLE|GROUP|LOGIN <name> or GRANT?"""
    start = max(pos - 1000, 0)
    start = max(text.rfind(";", start, pos) + 1, start)
    return (_SQL_CONTEXT.search(text, start, pos) is not None
            or _SQL_QUOTED_NAME_HEAD.search(text[max(pos - 400, 0) : pos]) is not None)


# Command lines: curl -u/--user (and -E cert:pass, --pass), docker/podman/...
# login -p, and (with the same parsing) sshpass -p, httpie -a/--auth,
# mysqladmin ... password VALUE and htpasswd -b FILE USER VALUE. A flag counts
# only when it is an argument of that command word, up to the next ; && || | &
# ( ) ` or line break, so `docker exec -u root:root web curl`, `docker login x
# && docker run -p 8080:80` and `ssh -p 2222` stay. For the registry tools, -p
# counts only after the `login` (or `registry login`) subcommand itself, so
# `docker exec -it login psql -p 5432` stays. A `\`-continued line is one
# command, and so is a quoted value that runs over several lines (curl -d '{
# ... }' -u ...).
_LOGICAL_LINE = re.compile(r"(?:\\(?:\r\n|\n|\r)|[^\r\n])+")
_REGISTRY_TOOLS = frozenset({"docker", "podman", "nerdctl", "buildah", "skopeo", "helm", "oras"})
# A line is parsed only if it has one of these words. Each alternative is a plain
# word, so the search is linear (a "tool ... login" pattern is quadratic on a
# long line with many tool words and no login: review R6-scrub-5).
_COMMAND_HINT = re.compile(r"\b(?:curl|https?|xh|sshpass|mysqladmin|htpasswd|login|nmcli|wpa_passphrase|wpa_cli|set_network)\b")
# Wi-Fi tools that take the key as a plain word (KAN-157). nmcli: `... password VALUE`,
# `wifi-sec.psk VALUE`, `802-1x.password VALUE`, `wifi-sec.wep-key0 VALUE`; a property named
# after -g/-f is a field to print, not a value to set. wpa_cli (and its own prompt):
# `set_network 0 psk '"VALUE"'`, `password 0 VALUE`. wpa_passphrase SSID VALUE.
_NMCLI_SECRET = re.compile(r"(?:^|\.)(?:password|psk|wep-key[0-3]|leap-password|private-key-password|pin)$")
_NMCLI_FIELD_OPTIONS = frozenset({"-g", "--get-values", "-f", "--fields"})
# nmcli's own words: never a password, so `nmcli -s con show ... password` can't learn them
_NMCLI_WORDS = frozenset({"connection", "con", "c", "device", "dev", "d", "wifi", "connect", "show", "up", "down",
                          "modify", "mod", "add", "ifname", "name", "type", "ssid", "hidden", "yes", "no", "bssid",
                          "hotspot", "rescan", "list", "general", "radio", "networking", "--ask", "--show-secrets"})
_WPA_CLI_SECRET = frozenset({"psk", "password", "sae_password", "wep_key0", "wep_key1", "wep_key2", "wep_key3"})
# A quoted value may run over at most this many characters of following lines.
_MULTILINE_QUOTE_LIMIT = 8192
# (short options that take a value, the ones whose value is user:password, long ones)
# In a short-option cluster (curl -sSo file) the rest of the word, or else the next
# word, is the value of the first option in it that takes one.
_USER_PASS_OPTIONS = {
    "curl": (frozenset("AbcCdDeEFHKmoPQrtTuUwxXyYz"), "uU", ("--user", "--proxy-user")),
    "http": (frozenset("aAo"), "a", ("--auth",)),
    "https": (frozenset("aAo"), "a", ("--auth",)),
    "xh": (frozenset("aAo"), "a", ("--auth",)),
}
# curl options whose value is a password, or CERT[:password]
_CURL_PASSWORD_OPTIONS = ("--pass", "--proxy-pass")
_CURL_CERT_SHORTS, _CURL_CERT_LONGS = "E", ("--cert", "--proxy-cert")
# Global options of the registry tools that take the next word as their value
# (so that word is not read as the subcommand).
_REGISTRY_GLOBAL_VALUE_OPTIONS = frozenset({
    "-c", "--context", "--config", "-H", "--host", "-l", "--log-level", "--tlscacert", "--tlscert",
    "--tlskey", "--connection", "--url", "--root", "--runroot", "--storage-driver", "--storage-opt",
    "--identity", "--tmpdir", "--kube-context", "--kubeconfig", "-n", "--namespace", "--registry-config",
    "--repository-config", "--repository-cache", "--kube-apiserver", "--kube-token", "--kube-as-user",
})
# Words that run the next word as a command: a quoted or backslashed command
# word (\curl skips an alias, "curl") counts only right after one of these, after
# VAR=value, or at the start of a command.
_LAUNCHERS = frozenset({"sudo", "doas", "command", "exec", "time", "env", "nohup", "nice", "xargs", "builtin",
                        "then", "do", "else", "!"})
_ASSIGNMENT_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
# Example values from docs and prompts. An inline flag's value is learned and then
# replaced everywhere in the recording, so learning `password` from
# `curl -u user:password` would rewrite "Current password:" too (review R6-scrub-6).
PLACEHOLDER_PASSWORDS = frozenset({
    "password", "passwd", "pass", "passphrase", "secret", "changeme", "token", "mypassword",
    "yourpassword", "your_password", "your-password", "my_password", "my-password", "pass123",
    "caffeine",  # the nmcli man pages' example Wi-Fi password
})


class _Word:
    """A shell word: its text with quotes removed, and the offset of each char."""

    __slots__ = ("chars", "text", "pos", "bare")

    def __init__(self) -> None:
        self.chars: list[str] = []
        self.pos: list[int] = []
        self.text, self.bare = "", True

    def add(self, ch: str, at: int, quoted: bool = False) -> None:
        self.chars.append(ch)
        self.pos.append(at)
        self.bare = self.bare and not quoted


def _commands(line: str, base: int, multiline: bool = False) -> tuple[list[list[_Word]], int, bool]:
    """Split shell text into simple commands made of shell words.

    Returns (commands, end, unclosed). Without ``multiline`` the text is one
    logical line and an unclosed quote runs to its end. With ``multiline`` a line
    break inside quotes is part of the word and an unquoted one ends the text
    (``end`` is its offset). ``unclosed`` says a quote was still open at the end.
    """
    cmds: list[list[_Word]] = [[]]
    word: _Word | None = None
    i, n, unclosed = 0, len(line), False

    def cur() -> _Word:
        nonlocal word
        if word is None:
            word = _Word()
            cmds[-1].append(word)
        return word

    while i < n:
        c = line[i]
        if c == "\\" and i + 1 < n and line[i + 1] in "\r\n":  # line continuation
            word = None
            i += 3 if line[i + 1 : i + 3] == "\r\n" else 2
        elif c in " \t\r\n":
            if multiline and c in "\r\n":
                n = i
                break
            word = None
            i += 1
        elif c in ";|&()`":
            word = None
            if cmds[-1]:
                cmds.append([])
            i += 2 if line[i : i + 2] in ("&&", "||") else 1
        elif c == "'" or (c == "$" and line[i + 1 : i + 2] == "'"):  # '...' and ANSI-C $'...'
            w, k = cur(), i + (2 if c == "$" else 1)
            while k < n and line[k] != "'":
                if c == "$" and line[k] == "\\" and k + 1 < n:
                    k += 1
                w.add(line[k], base + k, True)
                k += 1
            unclosed = unclosed or k >= n
            w.bare = False
            i = k + 1
        elif c == '"' or (c == "$" and line[i + 1 : i + 2] == '"'):  # "..." and $"..."
            w, k = cur(), i + (2 if c == "$" else 1)
            while k < n and line[k] != '"':
                if line[k] == "\\" and k + 1 < n and line[k + 1] in '"\\$`':
                    k += 1
                w.add(line[k], base + k, True)
                k += 1
            unclosed = unclosed or k >= n
            w.bare = False
            i = k + 1
        elif c == "\\" and i + 1 < n:
            cur().add(line[i + 1], base + i + 1, True)
            i += 2
        else:
            cur().add(c, base + i)
            i += 1
    for cmd in cmds:
        for w in cmd:
            w.text = "".join(w.chars)
    return [c for c in cmds if c], min(i, n), unclosed


def _part(text: str, w: _Word, a: int, b: int, kind: str, priority: int) -> Finding:
    """Finding for w.text[a:b]. A value written partly inside quotes (bob:'pw'x)
    covers its whole source span, quotes included."""
    start, end = w.pos[a], w.pos[b - 1] + 1
    return Finding(start, end, kind, text[start:end], priority)


def _inline_value(v: str) -> bool:
    """Is v a value worth learning: not too short, not a variable, not an example."""
    return len(v) >= 4 and _real_value(v) and v.lower() not in PLACEHOLDER_PASSWORDS


def _expansion_end(s: str, i: int) -> int:
    """End of a ${...} or $(...) that starts at s[i], or i if there is none."""
    if s[i : i + 2] not in ("${", "$("):
        return i
    close, depth = "}" if s[i + 1] == "{" else ")", 0
    for j in range(i + 1, len(s)):
        if s[j] == s[i + 1]:
            depth += 1
        elif s[j] == close:
            depth -= 1
            if depth == 0:
                return j + 1
    return i


def _user_pass(text: str, vw: _Word, off: int) -> list[Finding]:
    s = vw.text
    colon = s.find(":", _expansion_end(s, off))  # "${API_USER:-bob}:pw": the user's own colon
    if colon == -1:  # no password: the client prompts for it
        return []
    user, pw = s[off:colon], s[colon + 1 :]
    if not _inline_value(pw):
        return []  # too short, a variable or an example value
    out = [_part(text, vw, colon + 1, len(s), PASSWORD, 1)]
    # a variable user ("$USER:pw") still hides a literal password
    if user and _real_value(user) and user.lower() not in ALLOWED_USERS:
        out.append(_part(text, vw, off, colon, USER, 2))
    return out


def _cert_password(text: str, vw: _Word, off: int) -> list[Finding]:
    """curl -E/--cert CERT[:password]; a drive letter (C:\\...) is not a password."""
    s = vw.text
    colon = s.find(":", off + 2 if s[off + 1 : off + 3] in (":\\", ":/") else off)
    return _password_value(text, vw, colon + 1) if colon != -1 else []


def _user_pass_options(text: str, words: list[_Word], k: int) -> list[Finding]:
    """curl -u / httpie -a style options of the command at words[k]."""
    name = words[k].text.rsplit("/", 1)[-1]
    with_value, user_shorts, user_longs = _USER_PASS_OPTIONS[name]
    curl = name == "curl"
    out: list[Finding] = []
    j = k + 1
    while j < len(words):
        t = words[j].text
        value: tuple[_Word, int] | None = None  # (word, offset of the value in it)
        handler = _user_pass
        if t.startswith("--"):
            opt, eq, _ = t.partition("=")
            if opt in user_longs or (curl and (opt in _CURL_PASSWORD_OPTIONS or opt in _CURL_CERT_LONGS)):
                if curl and opt in _CURL_PASSWORD_OPTIONS:
                    handler = _password_value
                elif curl and opt in _CURL_CERT_LONGS:
                    handler = _cert_password
                if eq:
                    value = (words[j], len(opt) + 1)
                elif j + 1 < len(words):
                    j += 1
                    value = (words[j], 0)
        elif t.startswith("-") and len(t) > 1:
            for at in range(1, len(t)):
                if t[at] not in with_value:
                    continue
                wanted = t[at] in user_shorts or (curl and t[at] in _CURL_CERT_SHORTS)
                if curl and t[at] in _CURL_CERT_SHORTS:
                    handler = _cert_password
                if at + 1 < len(t):  # -ubob:pw, -sSubob:pw
                    if wanted:
                        value = (words[j], at + 1)
                elif j + 1 < len(words):  # -u bob:pw, -ksSu bob:pw
                    j += 1
                    if wanted:
                        value = (words[j], 0)
                break
        if value:
            out += handler(text, *value)
        j += 1
    return out


def _password_value(text: str, vw: _Word, off: int = 0) -> list[Finding]:
    v = vw.text[off:]
    return [_part(text, vw, off, len(vw.text), PASSWORD, 1)] if _inline_value(v) else []


def _dash_p_options(text: str, words: list[_Word], j: int, skip: tuple[str, ...]) -> list[Finding]:
    """-p VALUE, -pVALUE, -p=VALUE, --password[=]VALUE among words[j:]; ``skip``
    lists options whose value is the next word (a user name, a file)."""
    out: list[Finding] = []
    while j < len(words):
        t = words[j].text
        if t in ("-p", "--password"):
            if j + 1 < len(words):
                j += 1
                out += _password_value(text, words[j])
        elif t.startswith("--password="):
            out += _password_value(text, words[j], len("--password="))
        elif t.startswith("-p"):  # docker -pVALUE, podman -p=VALUE
            out += _password_value(text, words[j], 3 if t.startswith("-p=") else 2)
        elif t in skip:
            j += 1
        j += 1
    return out


def _htpasswd_batch(text: str, words: list[_Word], k: int) -> list[Finding]:
    """htpasswd -b[c...] FILE USER PASSWORD (with -n there is no FILE)."""
    flags, args, j = "", [], k + 1
    while j < len(words):
        t = words[j].text
        if t.startswith("-") and len(t) > 1 and not args:
            flags += t[1:]
            if t[-1] in "Cr":  # -C cost, -r rounds
                j += 1
        else:
            args.append(words[j])
        j += 1
    i = 1 if "n" in flags else 2
    return _password_value(text, args[i]) if "b" in flags and len(args) > i else []


def _registry_login(words: list[_Word], k: int) -> int | None:
    """Index of the word after `<tool> [global options] [registry] login`, or None
    when the tool's subcommand is something else (docker exec, docker run ...)."""
    j, registry = k + 1, False
    while j < len(words):
        t = words[j].text
        if t.startswith("-") and len(t) > 1:
            j += 2 if t in _REGISTRY_GLOBAL_VALUE_OPTIONS else 1
            continue
        if not words[j].bare:
            return None
        if t == "login":
            return j + 1
        if t == "registry" and not registry:
            registry = True
            j += 1
            continue
        return None
    return None


def _command_name(words: list[_Word], k: int) -> str | None:
    """The command name words[k] names, if it is a command word: any bare word
    (sudo curl, xargs curl, docker exec web curl), or a quoted or backslashed one
    where a command starts."""
    w = words[k]
    if not w.bare:
        prev = words[k - 1] if k else None
        if prev is not None and not (prev.bare and (prev.text in _LAUNCHERS or _ASSIGNMENT_WORD.match(prev.text))):
            return None
    return w.text.rsplit("/", 1)[-1]


def _command_credentials(text: str, words: list[_Word]) -> list[Finding]:
    out: list[Finding] = []
    # A tool word whose options were read to the end of the command covers any
    # later word with the same name (curl -d curl ...), which is then skipped: a
    # long line of repeated tool words costs linear time, not quadratic.
    done: set[str] = set()
    for k in range(len(words)):
        name = _command_name(words, k)
        if not name or name in done:
            continue
        if name in _USER_PASS_OPTIONS:
            out += _user_pass_options(text, words, k)
            done.add(name)
        elif name == "sshpass":
            out += _dash_p_options(text, [words[k], *_sshpass_options(words, k)], 1, ("-f", "-d", "-P"))
        elif name == "mysqladmin":
            pw = next((i for i in range(k + 1, len(words) - 1) if words[i].bare and words[i].text == "password"), None)
            if pw is not None:
                out += _password_value(text, words[pw + 1])
            done.add(name)
        elif name == "htpasswd":
            out += _htpasswd_batch(text, words, k)
            done.add(name)
        elif name in _REGISTRY_TOOLS:
            login = _registry_login(words, k)
            if login is not None:
                out += _dash_p_options(text, words, login, ("-u", "--username"))
                done.add(name)
        elif name == "nmcli":
            out += _nmcli_secrets(text, words, k)
            done.add(name)
        elif name in ("wpa_cli", "set_network"):
            out += _wpa_cli_secrets(text, words, k)
            done.add(name)
        elif name == "wpa_passphrase":
            args = [w for w in words[k + 1 :] if not w.text.startswith("-")]
            if len(args) >= 2:  # wpa_passphrase SSID PASSPHRASE (without it, it reads the key from stdin)
                out += _password_value(text, args[1])
            done.add(name)
    return out


def _unquoted_value(text: str, w: _Word) -> list[Finding]:
    """A value word, without the double quotes wpa_cli wants inside it ('"secret"')."""
    s = w.text
    if len(s) > 2 and s[0] == s[-1] == '"':
        return [_part(text, w, 1, len(s) - 1, PASSWORD, 1)] if _inline_value(s[1:-1]) else []
    return _password_value(text, w)


def _nmcli_secrets(text: str, words: list[_Word], k: int) -> list[Finding]:
    out: list[Finding] = []
    for j in range(k + 1, len(words) - 1):
        name, value = words[j].text, words[j + 1]
        if not (words[j].bare and _NMCLI_SECRET.search(name.lower().lstrip("+-"))):
            continue
        if words[j - 1].text in _NMCLI_FIELD_OPTIONS or "," in name:  # -g 802-11-wireless-security.psk: a field to print
            continue
        if value.text.startswith("-") or value.text.lower() in _NMCLI_WORDS:
            continue
        out += _password_value(text, value)
    return out


def _wpa_cli_secrets(text: str, words: list[_Word], k: int) -> list[Finding]:
    out: list[Finding] = []
    for j in range(k, len(words)):
        t = words[j].text
        if t == "set_network" and j + 3 < len(words) and words[j + 2].text in _WPA_CLI_SECRET:
            out += _unquoted_value(text, words[j + 3])  # set_network ID FIELD VALUE
        elif t in ("password", "passphrase", "new_password") and j + 2 < len(words) and words[j + 1].text.isdigit():
            out += _unquoted_value(text, words[j + 2])  # password ID VALUE
    return out


def _sshpass_options(words: list[_Word], k: int):
    """sshpass's own options: the words up to the command it runs."""
    j = k + 1
    while j < len(words) and words[j].text.startswith("-"):
        yield words[j]
        if words[j].text in ("-p", "-f", "-d", "-P") and j + 1 < len(words):
            j += 1
            yield words[j]
        j += 1


def detect_inline_credentials(text: str, commands: dict | None = None, lines: "_Lines | None" = None) -> list[Finding]:
    """``commands`` remembers what each command line held (``_line_credentials``) and ``lines`` says where
    each pass can start (``_Lines``), for a caller that checks many texts with the same lines in them
    (``detect_lines``). Neither changes what is found."""
    out = []
    for r, which in ((_SQL_PASSWORD[0], _SQL), (_SQL_PASSWORD[1], _SQL), (_SQL_SET_PASSWORD, _SET)):
        for m in (lines.started(r, which) if lines is not None else r.finditer(text)):
            v = m.group("v")
            if len(v.strip()) >= 4 and _real_value(v.strip()) and (
                    r is _SQL_SET_PASSWORD or _sql_statement_context(text, m.start())):
                out.append(Finding(m.start("v"), m.end("v"), PASSWORD, v, 1))
    if lines is not None and lines.plain:
        logical = lines.hinted()  # every logical line is a line, and the line says whether it has a command word
    else:
        logical = [(m.start(), m.group()) for m in _LOGICAL_LINE.finditer(text) if _COMMAND_HINT.search(m.group())]
    scanned_to = 0  # multi-line scans never overlap, so their total cost is linear
    for at, ln in logical:
        if commands is None:
            cmds, _, unclosed = _commands(ln, at)
            for words in cmds:
                out += _command_credentials(text, words)
        else:
            found, unclosed = _line_credentials(ln, commands)
            out += [_shifted(f, at) for f in found]
        if unclosed and at >= scanned_to:
            # a quoted value that goes on over the next lines: curl -d '{ ... }' -u ...
            start = at
            window = text[start : at + len(ln) + _MULTILINE_QUOTE_LIMIT]
            cmds, end, unclosed = _commands(window, start, multiline=True)
            scanned_to = start + end
            if not unclosed:
                for words in cmds:
                    out += _command_credentials(text, words)
    return out


def _line_credentials(line: str, memo: dict) -> tuple[tuple[Finding, ...], bool]:
    """What ``detect_inline_credentials`` finds in one logical line on its own (offsets from the line's
    start), and whether a quote is still open at its end; remembered per line text in ``memo``. A
    command's words and values all lie inside its line, so the findings are those of the whole text,
    moved by where the line starts."""
    hit = memo.get(line)
    if hit is None:
        cmds, _, unclosed = _commands(line, 0)
        hit = (tuple(f for words in cmds for f in _command_credentials(line, words)), unclosed)
        if len(memo) >= LINE_MEMO_MAX:
            memo.clear()
        memo[line] = hit
    return hit


_CONN = re.compile(
    r"\b[a-zA-Z][a-zA-Z0-9+.-]{1,20}://([^\s:/@'\"]*)(?::([^\s@/'\"]+))?@([A-Za-z0-9._-]+|\[[0-9a-fA-F:.]+\])"
)


def _host_finding(start: int, host: str, priority: int) -> Finding | None:
    bare = host.strip("[]")
    ip = _parse_ip(bare)
    if ip is not None:
        if ip_allowed(ip):
            return None
        off = start + (1 if host.startswith("[") else 0)
        return Finding(off, off + len(bare), IP, bare, priority)
    if host_allowed(host):
        return None
    return Finding(start, start + len(host), HOST, host, priority)


def detect_connection_strings(text: str) -> list[Finding]:
    out = []
    for m in _CONN.finditer(text):
        user, pw, host = m.group(1), m.group(2), m.group(3)
        if user and user.lower() not in ALLOWED_USERS:
            out.append(_f(m, 1, USER, 2))
        if pw:
            out.append(_f(m, 2, PASSWORD, 0))
        h = _host_finding(m.start(3), host, 2)
        if h:
            out.append(h)
    return out


# ---------------------------------------------------------------------------
# 3. Network identifiers: IPs, hostnames, user@host, home directories
# ---------------------------------------------------------------------------

_IPV4 = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?!\w|\.\d)")
_IPV6 = re.compile(r"(?<![\w:])(?:[0-9A-Fa-f]{0,4}:){2,7}[0-9A-Fa-f]{0,4}(?:%[\w.]+)?(?![\w:])")


def detect_ips(text: str) -> list[Finding]:
    return _ipv4_findings(text) + _ipv6_findings(text)


def _ipv4_findings(text: str) -> list[Finding]:
    out = []
    for m in _IPV4.finditer(text):
        ip = _parse_ip(m.group())
        if ip is not None and not ip_allowed(ip):
            out.append(Finding(m.start(), m.end(), IP, m.group(), 2))
    return out


def _ipv6_findings(text: str) -> list[Finding]:
    out = []
    for m in _IPV6.finditer(text):
        s = m.group()
        if "::" not in s and s.count(":") != 7:
            continue  # times (12:30:45) and MAC addresses
        ip = _parse_ip(s)
        if ip is not None and not ip_allowed(ip):
            out.append(Finding(m.start(), m.end(), IP, s, 2))
    return out


_TLDS = (
    "com|net|org|io|ca|dev|app|cloud|ai|co|us|uk|de|eu|fr|nl|info|biz|me|tech"
    "|local|internal|lan|corp|intra|home|localdomain|cluster|svc"
)
_FQDN = re.compile(
    r"(?i)(?<![\w@.-])((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:" + _TLDS + r"))(?![\w-]|\.[a-z0-9])"
)


def detect_hostnames(text: str) -> list[Finding]:
    return [
        Finding(m.start(), m.end(), HOST, m.group(), 3)
        for m in _FQDN.finditer(text)
        if not host_allowed(m.group())
    ]


_USER_AT_HOST = re.compile(
    r"(?:^|(?<=[\s\[(:'\"<,]))([A-Za-z_][A-Za-z0-9_.-]{0,31})@([A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?)",
    re.M,
)


def detect_user_at_host(text: str) -> list[Finding]:
    """Shell prompts (alice@devbox:~$), ssh targets and e-mail addresses."""
    out = []
    for m in _USER_AT_HOST.finditer(text):
        user, host = m.group(1), m.group(2)
        if host.lower() in ("sha256", "sha512") or re.fullmatch(r"[\d.]+", host) and _parse_ip(host) is None:
            continue  # image@sha256:..., package@1.2.3
        if user.lower() not in ALLOWED_USERS:
            out.append(_f(m, 1, USER, 2))
        h = _host_finding(m.start(2), host, 2)
        if h:
            out.append(h)
    return out


_HOME = re.compile(r"(?:/home/|/Users/|(?i:[a-z]:\\Users\\))([A-Za-z0-9_][A-Za-z0-9_. -]*?)(?=[/\\\s:'\"]|$)", re.M)


def detect_home_dirs(text: str) -> list[Finding]:
    return [_f(m, 1, USER, 2) for m in _HOME.finditer(text) if m.group(1).lower() not in ALLOWED_USERS]


# ---------------------------------------------------------------------------
# 4. High-randomness strings (catches secrets with no known format)
# ---------------------------------------------------------------------------

_CANDIDATE = re.compile(r"(?<![A-Za-z0-9+/_.-])[A-Za-z0-9+/_.-]{20,}={0,2}(?![A-Za-z0-9+/_.=-])")
_HEXISH = re.compile(r"[0-9a-fA-F-]+")
_LONG_RUN = re.compile(r"[A-Za-z0-9]{16}")


def shannon_entropy(s: str) -> float:
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in Counter(s).values())


def looks_random(tok: str) -> bool:
    if _HEXISH.fullmatch(tok):
        return False  # git SHAs, image digests, UUIDs: common and not secret
    if not (re.search(r"[a-z]", tok) and re.search(r"[A-Z]", tok) and re.search(r"\d", tok)):
        return False
    if tok[0] in "/.~" or ("/" in tok and max(len(p) for p in tok.split("/")) < 16):
        return False  # file paths
    threshold = 3.9 if len(tok) < 32 else 4.2
    return shannon_entropy(tok.rstrip("=")) >= threshold


def detect_high_entropy(text: str) -> list[Finding]:
    out = []
    for m in _CANDIDATE.finditer(text):
        tok = m.group()
        if looks_random(tok):
            out.append(Finding(m.start(), m.end(), SECRET, tok, 4))
        elif "/" in tok:
            # A URL or path taken as one candidate (//hooks.example.com/services/.../<token>) is refused
            # whole as a file path; a long random part of it is still a secret on its own (KAN-174).
            # Short parts are left to the path rule above, and so is a name joined from short words
            # (models--Qwen--Qwen2.5-Coder-1.5B-Instruct): a token has a long unbroken run of letters
            # and digits.
            pos = m.start()
            for part in tok.split("/"):
                if len(part) >= 20 and _LONG_RUN.search(part) and looks_random(part):
                    out.append(Finding(pos, pos + len(part), SECRET, part, 4))
                pos += len(part) + 1
    return out


# ---------------------------------------------------------------------------
# 5. Values shown without a key in front (KAN-157)
# ---------------------------------------------------------------------------

# The shell's answer to a line it couldn't run, one per shell: bash (and -bash at login),
# zsh, sh/dash ("sh: 1: x: not found"), busybox ash, ksh, fish, tcsh, and Debian/Ubuntu's
# command-not-found handler. Only the forms an interactive shell prints: "./run.sh: line 3:
# x: command not found" comes from a script, not from something typed.
_NOT_FOUND = re.compile(
    r"(?m)^[ \t\r]*(?:"  # bash's "\x1b[?2004l\r" (bracketed paste off) leaves a carriage return first
    r"-?(?:ba|z|k|da|a|mk|tc|c)?sh: (?:\d+: )?(?P<a>\S+?): (?:command )?not found[ \t\r]*$"  # \S+?: a : may be in it
    r"|(?P<b>\S+?): (?:command not found|Command not found\.)[ \t\r]*$"
    r"|zsh: command not found: (?P<c>\S+)[ \t\r]*$"
    r"|fish: Unknown command:? '?(?P<d>[^\s']+)'?[ \t\r]*$"
    r"|Command '(?P<e>[^'\s]+)' not found\b"
    r")"
)


@dataclass(frozen=True)
class NotFound:
    """The shell's answer to a line it couldn't run, in clean text."""

    word: str
    start: int  # the word inside the answer
    end: int
    echo: int | None  # where the word starts in the line before, when that line ends with it
    block: tuple[int, int]  # the line before and the answer: the word is "used elsewhere" outside these


def not_found_answers(text: str) -> list[NotFound]:
    """Every "command not found" answer, with the echoed line before it when that line ends with
    the word: a line with arguments (``terraform plan``) names a program, not a password."""
    if "not found" not in text and "Unknown command" not in text:
        return []
    out = []
    for m in _NOT_FOUND.finditer(text):
        g = next(x for x in "abcde" if m.group(x) is not None)
        word = m.group(g)
        line_start = text.rfind("\n", 0, m.start()) + 1
        prev_start = text.rfind("\n", 0, max(line_start - 1, 0)) + 1 if line_start else 0
        prev = text[prev_start : max(line_start - 1, prev_start)]
        echo = re.search(r"(?:^|(?<=[\s$#%>❯»:]))" + re.escape(word) + r"[ \t\r]*$", prev) if line_start else None
        out.append(NotFound(word, m.start(g), m.end(g), prev_start + echo.start() if echo else None, (prev_start, m.end())))
    return out


def used_elsewhere(text: str, word: str, answers: list[NotFound]) -> bool:
    """Does ``word`` appear in ``text`` anywhere but where it was typed and where the shell answered it? The
    rest of the echoed line counts: a prompt showing ~/rails-app makes `rails` a name the session uses."""
    own = sum(1 + (a.echo is not None) for a in answers if a.word == word)
    return text.count(word) > own


def used_as_command(text: str, word: str) -> bool:
    """Does ``word`` start a command with arguments somewhere (after a prompt sign, or at a line start), or is it
    installed? Then it is a program that wasn't installed yet (`s3cmd`, `Rscript`), whatever its letters."""
    w = re.escape(word)
    return bool(re.search(r"(?m)(?:^|[$#%>❯»][ \t]?)[ \t]*" + w + r"[ \t]+[^\s:]", text)
                or re.search(r"\b(?:install|add|-S|-Sy)\b[^\r\n]{0,200}?(?<![\w.@/-])" + w + r"(?![\w.@/-])", text))


def detect_unknown_commands(text: str) -> list[Finding]:
    """A one-word line the shell answered with "command not found": the word in the echoed
    line and in the shell's answer, unless it is a command name (``typed.hide_unknown_command``).
    When the echo was edited (a backspace on the way), only the keystrokes show the line was the
    word alone: ``cast.scrub_recording`` checks those."""
    from .typed import hide_unknown_command

    answers = not_found_answers(text)
    out = []
    decided: dict[str, bool] = {}  # once per word: a session can answer the same word many times
    for a in answers:
        if a.echo is None:
            continue
        if a.word not in decided:
            decided[a.word] = hide_unknown_command(a.word, used_elsewhere=used_elsewhere(text, a.word, answers),
                                                   used_as_command=used_as_command(text, a.word))
        if decided[a.word]:
            out.append(Finding(a.echo, a.echo + len(a.word), PASSWORD, a.word, 1))
            out.append(Finding(a.start, a.end, PASSWORD, a.word, 1))
    return out


# Commands that print a stored Wi-Fi or keychain password on its own line: macOS
# `security find-generic-password -w`, `nmcli -s -g 802-11-wireless-security.psk con show X`. Each part is
# checked on its own on one line (a pattern that spans the line backtracks badly on hostile output), and the
# value is the next line that shows anything: after Enter, bash 5.1+ prints ESC[?2004l and a carriage
# return, zsh an empty line too.
_SECURITY_W = re.compile(r"\bsecurity\s+find-(?:generic|internet)-password\b")
_W_FLAG = re.compile(r"(?:^|\s)-[A-Za-z]*w[A-Za-z]*(?=\s|$)")
_NMCLI = re.compile(r"\bnmcli\b")
_NMCLI_GET_KEY = re.compile(r"(?:^|\s)(?:-g|--get-values)\s+\S*(?:psk|password|wep-key)")
# Windows `netsh wlan show profile X key=clear` prints the key as "Key Content : VALUE".
_KEY_CONTENT = re.compile(r"(?mi)^[ \t\r]*Key Content[ \t]*:[ \t]*(?P<v>[^\r\n]*?\S)[ \t\r]*$")
# A Wi-Fi tool's prompt with the key echoed after it ("Wi-Fi key for HomeNet: VALUE"). The keystrokes
# show it too, but text without them (a model prompt built from the screen, the router) has only this.
# Only these four names: netsh's own "Security key : Present" and "Shared key rotation: docs/x" are
# settings and prose, not keys.
_KEY_PROMPT_ECHO = re.compile(
    r"(?mi)^[^\r\n:]{0,40}?\b(?:network|wi-?fi|wireless|wlan)[ _-]?key\b[^\r\n:=]{0,60}:[ \t]+"
    r"(?P<v>\S[^\r\n]{3,127}?)[ \t\r]*$")
_ERRORISH = re.compile(r"(?i)error|not found|could not|couldn't|no such|usage|denied|unknown|invalid|[$#%>] ?$")
# What a key line says when it shows no key
_NOT_A_KEY = re.compile(r"(?i)^(?:present|absent|none|open|hidden|enabled|disabled|on|off|yes|no|required|"
                        r"not set|not present|wpa2?-psk|wpa-eap|sae|\(hidden\)|\*+|-+)$")
_LINES_AFTER = 3  # the key is the first line after the command that shows anything, within this many


def _printed_after(text: str) -> list[Finding]:
    """The line a key-printing command printed: the part after its last carriage return, as shown."""
    out = []
    lines = text.split("\n")
    starts, pos = [], 0
    for ln in lines:
        starts.append(pos)
        pos += len(ln) + 1
    for i, ln in enumerate(lines):
        if not ((_SECURITY_W.search(ln) and _W_FLAG.search(ln)) or (_NMCLI.search(ln) and _NMCLI_GET_KEY.search(ln))):
            continue
        for j in range(i + 1, min(i + 1 + _LINES_AFTER, len(lines))):
            body = lines[j].rstrip("\r")
            cut = body.rfind("\r") + 1  # a carriage return inside the line: what follows it is what shows
            shown = body[cut:]
            if not shown.strip():
                continue
            lead = len(shown) - len(shown.lstrip())
            v = shown.strip()
            if 4 <= len(v) <= 128:
                at = starts[j] + cut + lead
                out.append(Finding(at, at + len(v), PASSWORD, v, 1))
            break
    return out


def detect_printed_keys(text: str) -> list[Finding]:
    found = []
    if ("security" in text or "nmcli" in text) and "\n" in text:
        found += _printed_after(text)
    lower = text.lower() if "ey" in text or "EY" in text else ""
    for r, hint in ((_KEY_CONTENT, "key content"), (_KEY_PROMPT_ECHO, "key")):
        if hint in lower:
            found += [Finding(m.start("v"), m.end("v"), PASSWORD, m.group("v"), 1) for m in r.finditer(text)]
    return [f for f in found if len(f.value) >= 4 and not _ERRORISH.search(f.value) and _real_value(f.value)
            and not _NOT_A_KEY.match(f.value)]


DETECTORS = (
    detect_private_keys,
    detect_known_tokens,
    detect_connection_strings,
    detect_assignments,
    detect_inline_credentials,
    detect_unknown_commands,
    detect_printed_keys,
    detect_user_at_host,
    detect_home_dirs,
    detect_ips,
    detect_hostnames,
    detect_high_entropy,
)


def detect_all(clean: str) -> list[Finding]:
    found: list[Finding] = []
    for d in DETECTORS:
        found.extend(d(clean))
    return found


# ---------------------------------------------------------------------------
# 5. The same findings, line by line (KAN-160)
# ---------------------------------------------------------------------------
#
# A full-screen program's screen is checked after every event that changed it (screen.py), and from one
# screen to the next most rows hold the same text: the screen scrolled. The passes below never match
# across a line break, and what they check around a match (\b, a lookbehind or lookahead, ^ and $ under
# re.M) comes out the same at a line break as at the start or end of a text. So each line is checked on
# its own and what it held is remembered: detect_lines(text, memo) is detect_all(text), every finding in
# the same order (tests/test_detect_lines.py compares the two). The other passes still read the whole
# text: a private key's body, a quoted value, an SQL statement and a quote that runs over several lines
# can all cross a line break.

LINE_MEMO_MAX = 50_000  # lines remembered at most; past that the memo starts again

_TOKEN_PASSES = tuple(functools.partial(_token_findings, r) for r in _TOKEN_RES)
_KEY_VALUE_PASS = functools.partial(_value_findings, _KEY_VALUE)
_FLAG_VALUE_PASS = functools.partial(_value_findings, _FLAG_VALUE)
_LINE_PASSES = (
    *_TOKEN_PASSES, _auth_findings, _slack_webhook_findings,  # detect_known_tokens
    detect_connection_strings,
    _KEY_VALUE_PASS, _FLAG_VALUE_PASS, _mysql_findings,  # the unquoted part of detect_assignments
    detect_user_at_host,
    detect_home_dirs,
    _ipv4_findings, _ipv6_findings,  # detect_ips
    detect_hostnames,
    detect_high_entropy,
)
_PASS_INDEX = {id(p): i for i, p in enumerate(_LINE_PASSES)}

# The passes that can cross a line break still run on the whole text, but only from where a match can
# start, and each line says where that is. A quoted value's key, its = or : and its opening quote are on
# one line, and the value runs on for at most _QUOTED_REACH characters past that line's end: searching a
# line with the text cut that far after it finds the same match as searching the whole text. An SQL
# PASSWORD / IDENTIFIED BY / SET PASSWORD match starts on its first keyword, so the pattern is tried there.
_KEY_QUOTED_HEAD = re.compile(
    r"(?i)(?<![A-Za-z0-9])[A-Za-z0-9_.-]*" + _KEYWORD + r"""[A-Za-z0-9_.-]*["']?[ \t]*[=:][ \t]*["']""")
_FLAG_QUOTED_HEAD = re.compile(
    r"""(?i)(?<![\w-])--?[a-z-]*(?:password|passwd|passphrase|token|secret|api-key|psk)[= ][ \t]*["']""")
_QUOTED_REACH = 2 * 512 + 64  # a value of 512 escaped characters, both quotes, and room to spare
_SQL_START = re.compile(r"(?i)(?<![\w$])(?:PASSWORD|IDENTIFIED)")
_SQL_SET_START = re.compile(r"(?i)(?<![\w$])SET")
_FEW = 0  # a line no pass found anything in and no whole-text pass can start in: one shared answer


def _value_pass(pattern: re.Pattern):
    return _KEY_VALUE_PASS if pattern is _KEY_VALUE else _FLAG_VALUE_PASS


def _shifted(f: Finding, by: int) -> Finding:
    return f if by == 0 else Finding(f.start + by, f.end + by, f.kind, f.value, f.priority)


class LineMemo:
    """What ``detect_lines`` found in each line, kept from one call to the next. It holds unscrubbed text,
    so it lives in memory only, for one scan, like the placeholder map."""

    def __init__(self) -> None:
        self.lines: dict[str, tuple] = {}
        self.commands: dict[str, tuple] = {}  # logical command lines, for detect_inline_credentials


def _line_entry(line: str):
    """What one line holds: each line pass's findings, then where the whole-text passes may start in it."""
    hits = tuple(tuple(p(line)) for p in _LINE_PASSES)
    starts = (bool(_COMMAND_HINT.search(line)), bool(_KEY_QUOTED_HEAD.search(line)),
              bool(_FLAG_QUOTED_HEAD.search(line)), tuple(m.start() for m in _SQL_START.finditer(line)),
              tuple(m.start() for m in _SQL_SET_START.finditer(line)))
    if not any(hits) and not any(starts):
        return _FEW
    return hits, starts


_HINT, _KEYQ, _FLAGQ, _SQL, _SET = range(5)


class _Lines:
    """A text cut at its line breaks, with what each line pass found in each line."""

    def __init__(self, text: str, memo: dict[str, tuple]) -> None:
        self.text = text
        # (where the line starts, the line, what it holds) for every line that holds anything
        self.parts: list[tuple[int, str, tuple]] = []
        pos = 0
        for line in text.split("\n"):
            entry = memo.get(line)
            if entry is None:
                entry = _line_entry(line)
                if len(memo) >= LINE_MEMO_MAX:
                    memo.clear()
                memo[line] = entry
            if entry is not _FEW:
                self.parts.append((pos, line, entry))
            pos += len(line) + 1
        # logical lines are the lines themselves: no carriage return, no backslash at the end of a line
        self.plain = "\r" not in text and "\\\n" not in text

    def gather(self, line_pass) -> list[Finding]:
        """What one pass found, over the whole text, in text order."""
        i = _PASS_INDEX[id(line_pass)]
        return [_shifted(f, start) for start, _, (hits, _) in self.parts for f in hits[i]]

    def quoted(self, pattern: re.Pattern, which: int):
        """``pattern.finditer(text)`` for a quoted-value pattern whose head is on one line (_KEY_QUOTED,
        _FLAG_QUOTED): only lines that have the head are searched, each with the text cut _QUOTED_REACH
        past its end."""
        text, pos = self.text, 0
        for start, line, (_, starts) in self.parts:
            end = start + len(line)
            if not starts[which] or end < pos:
                continue
            s = max(start, pos)
            while s <= end:
                m = pattern.search(text, s, min(len(text), end + 1 + _QUOTED_REACH))
                if m is None or m.start() > end:
                    break
                yield m
                pos = s = m.end()

    def started(self, pattern: re.Pattern, which: int):
        """``pattern.finditer(text)`` for a pattern whose matches start where the line says (an SQL keyword)."""
        text, pos = self.text, 0
        for start, _, (_, starts) in self.parts:
            for off in starts[which]:
                if start + off < pos:
                    continue
                m = pattern.match(text, start + off)
                if m is not None:
                    yield m
                    pos = m.end()

    def hinted(self):
        """(start, line) for each line with a command word in it, when lines are the logical lines."""
        return [(start, line) for start, line, (_, starts) in self.parts if starts[_HINT]]


def detect_lines(clean: str, memo: LineMemo) -> list[Finding]:
    """``detect_all(clean)``, finding for finding and in the same order, for many texts that share lines."""
    lines = _Lines(clean, memo.lines)
    found = detect_private_keys(clean)
    for p in _TOKEN_PASSES:
        found += lines.gather(p)
    found += lines.gather(_auth_findings)
    found += lines.gather(_slack_webhook_findings)
    found += lines.gather(detect_connection_strings)
    found += detect_assignments(clean, lines)
    found += detect_inline_credentials(clean, memo.commands, lines)
    # these read the line before or after a match (KAN-157), and return at once when their words are absent
    found += detect_unknown_commands(clean)
    found += detect_printed_keys(clean)
    found += lines.gather(detect_user_at_host)
    found += lines.gather(detect_home_dirs)
    found += lines.gather(_ipv4_findings) + lines.gather(_ipv6_findings)
    found += lines.gather(detect_hostnames)
    found += lines.gather(detect_high_entropy)
    return found
