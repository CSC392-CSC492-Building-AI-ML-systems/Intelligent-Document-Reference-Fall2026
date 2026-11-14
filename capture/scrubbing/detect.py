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


def detect_known_tokens(text: str) -> list[Finding]:
    out = [Finding(m.start(), m.end(), TOKEN, m.group(), 0) for r in _TOKEN_RES for m in r.finditer(text)]
    out += [_f(m, 1, TOKEN, 0) for m in _AUTH_HEADER.finditer(text)]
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
    r"|private[_-]?key|client[_-]?secret|credentials?)"
)
_KEY_VALUE = re.compile(
    r"(?i)(?<![A-Za-z0-9])([A-Za-z0-9_.-]*" + _KEYWORD + r"[A-Za-z0-9_.-]*)[\"']?[ \t]*[=:][ \t]*[\"']?([^\s\"'&]{4,})"
)
_FLAG_VALUE = re.compile(
    r"(?i)(?<![\w-])--?([a-z-]*(?:password|passwd|token|secret|api-key))[= ]([^\s\"'-][^\s\"']{3,})"
)
# Quoted values may contain spaces and line breaks: DB_PASSWORD="correct horse
# battery staple" is replaced whole (bounded, so an unclosed quote can't swallow a page).
_QUOTED = r"""(?P<q>["'])((?:\\[\s\S]|(?!(?P=q))[^\\]){1,512})(?P=q)"""
_KEY_QUOTED = re.compile(
    r"(?i)(?<![A-Za-z0-9])([A-Za-z0-9_.-]*" + _KEYWORD + r"""[A-Za-z0-9_.-]*)["']?[ \t]*[=:][ \t]*""" + _QUOTED
)
_FLAG_QUOTED = re.compile(
    r"(?i)(?<![\w-])--?([a-z-]*(?:password|passwd|token|secret|api-key))[= ][ \t]*" + _QUOTED
)
_MYSQL_P = re.compile(r"(?<=\s)-p([^\s]{4,})")
_MYSQL_LINE = re.compile(r"\b(?:mysql|mariadb|mysqldump|mysqladmin)\b")
_NOT_A_VALUE = re.compile(r"(?i)^(?:true|false|null|none|yes|no|required|optional|\*+|x+)$")


def _value_kind(key: str) -> str:
    k = key.lower()
    return PASSWORD if ("pass" in k or "pwd" in k) else SECRET


def _real_value(v: str) -> bool:
    return not (v[0] in "$<{%*(" or _NOT_A_VALUE.match(v))


def detect_assignments(text: str) -> list[Finding]:
    out = []
    quoted: list[tuple[int, int]] = []
    for r in (_KEY_QUOTED, _FLAG_QUOTED):
        for m in r.finditer(text):
            quoted.append((m.start(3), m.end(3)))
            v = m.group(3)
            if len(v.strip()) >= 4 and _real_value(v.strip()):
                out.append(_f(m, 3, _value_kind(m.group(1)), 1))

    def in_quotes(pos: int) -> bool:
        # the unquoted patterns stop at the first space: inside a quoted value
        # they would learn (and then spread) only the first word
        return any(a <= pos < b for a, b in quoted)

    for r in (_KEY_VALUE, _FLAG_VALUE):
        for m in r.finditer(text):
            if _real_value(m.group(2)) and not in_quotes(m.start(2)):
                out.append(_f(m, 2, _value_kind(m.group(1)), 1))
    for line in re.finditer(r"[^\r\n]+", text):
        if _MYSQL_LINE.search(line.group()):
            for m in _MYSQL_P.finditer(line.group()):
                s = line.start() + m.start(1)
                out.append(Finding(s, s + len(m.group(1)), PASSWORD, m.group(1), 1))
    return out



# Credentials passed inline, with no `key=value` shape (KAN-145).
#
# SQL: ALTER USER x WITH PASSWORD '...', CREATE ROLE x [ENCRYPTED] PASSWORD '...',
# CREATE USER 'x'@'%' IDENTIFIED [WITH plugin] BY '...', PostgreSQL $$...$$ and
# $tag$...$tag$ values, SET PASSWORD [FOR 'x'@'%'] = '...' or = PASSWORD('...').
# Quoted values only (PASSWORD NULL and PASSWORD_REUSE_TIME are settings, not
# secrets); the value may start on the next line and may contain a doubled
# quote ('it''s'). PASSWORD and IDENTIFIED BY count only inside a statement
# that starts with CREATE/ALTER USER|ROLE|GROUP|LOGIN <name> or GRANT, so prose
# such as grep "password 'reset'" is kept.
_SQL_Q = r"""(?P<q>['"])(?P<v>(?:(?P=q){2}|\\[\s\S]|(?!(?P=q))[^\\]){1,512})(?P=q)"""
_SQL_DOLLAR = r"\$(?P<tag>[A-Za-z_]*)\$(?P<v>[\s\S]{1,512}?)\$(?P=tag)\$"
_SQL_KEY = r"(?i)(?<![\w$])(?:PASSWORD|IDENTIFIED\s+(?:WITH\s+[\w'\"]+\s+)?BY)\s+"
_SQL_PASSWORD = (re.compile(_SQL_KEY + _SQL_Q), re.compile(_SQL_KEY + _SQL_DOLLAR))
_SQL_SET_PASSWORD = re.compile(
    r"(?i)(?<![\w$])SET\s+PASSWORD(?:\s+FOR\s+[^=;\r\n]{1,200}?)?\s*=\s*(?:PASSWORD\s*\(\s*)?" + _SQL_Q
)
_SQL_CONTEXT = re.compile(r"(?i)\b(?:(?:CREATE|ALTER)[ \t]+(?:USER|ROLE|GROUP|LOGIN)[ \t]+[^\s;]|GRANT\b)")


def _sql_statement_context(text: str, pos: int) -> bool:
    start = max(pos - 1000, 0)
    start = max(text.rfind(";", start, pos) + 1, start)
    return _SQL_CONTEXT.search(text, start, pos) is not None


# Command lines: curl -u/--user, docker/podman/... login -p, and (with the same
# parsing) sshpass -p, httpie -a/--auth, mysqladmin ... password VALUE and
# htpasswd -b FILE USER VALUE. A flag counts only when it is an argument of that
# command word, up to the next ; && || | & ( ) or line break, so `docker exec -u
# root:root web curl`, `docker login x && docker run -p 8080:80` and `ssh -p 2222`
# stay. A `\`-continued line is one command.
_LOGICAL_LINE = re.compile(r"(?:\\(?:\r\n|\n|\r)|[^\r\n])+")
_REGISTRY_TOOLS = frozenset({"docker", "podman", "nerdctl", "buildah", "skopeo", "helm", "oras"})
_COMMAND_HINT = re.compile(
    r"\b(?:curl|https?|xh|sshpass|mysqladmin|htpasswd|(?:" + "|".join(sorted(_REGISTRY_TOOLS)) + r")\b.*?\blogin)\b",
    re.S,
)
# (short options that take a value, the ones whose value is user:password, long ones)
# In a short-option cluster (curl -sSo file) the rest of the word, or else the next
# word, is the value of the first option in it that takes one.
_USER_PASS_OPTIONS = {
    "curl": (frozenset("AbcCdDeEFHKmoPQrtTuUwxXyYz"), "uU", ("--user", "--proxy-user")),
    "http": (frozenset("aAo"), "a", ("--auth",)),
    "https": (frozenset("aAo"), "a", ("--auth",)),
    "xh": (frozenset("aAo"), "a", ("--auth",)),
}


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


def _commands(line: str, base: int) -> list[list[_Word]]:
    """Split one logical line into simple commands made of shell words. An
    unclosed quote runs to the end of the line."""
    cmds: list[list[_Word]] = [[]]
    word: _Word | None = None
    i, n = 0, len(line)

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
            word = None
            i += 1
        elif c in ";|&()":
            word = None
            if cmds[-1]:
                cmds.append([])
            i += 2 if line[i : i + 2] in ("&&", "||") else 1
        elif c == "'":
            w, j = cur(), line.find("'", i + 1)
            j = n if j == -1 else j
            for k in range(i + 1, j):
                w.add(line[k], base + k, True)
            w.bare = False
            i = j + 1
        elif c == '"':
            w, k = cur(), i + 1
            while k < n and line[k] != '"':
                if line[k] == "\\" and k + 1 < n and line[k + 1] in '"\\$`':
                    k += 1
                w.add(line[k], base + k, True)
                k += 1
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
    return [c for c in cmds if c]


def _part(text: str, w: _Word, a: int, b: int, kind: str, priority: int) -> Finding:
    """Finding for w.text[a:b]. A value written partly inside quotes (bob:'pw'x)
    covers its whole source span, quotes included."""
    start, end = w.pos[a], w.pos[b - 1] + 1
    return Finding(start, end, kind, text[start:end], priority)


def _user_pass(text: str, vw: _Word, off: int) -> list[Finding]:
    colon = vw.text.find(":", off)
    if colon == -1:  # no password: the client prompts for it
        return []
    user, pw = vw.text[off:colon], vw.text[colon + 1 :]
    if len(pw) < 4 or not _real_value(pw) or not _real_value(user or "-"):
        return []  # too short, or a variable
    out = [_part(text, vw, colon + 1, len(vw.text), PASSWORD, 1)]
    if user and user.lower() not in ALLOWED_USERS:
        out.append(_part(text, vw, off, colon, USER, 2))
    return out


def _user_pass_options(text: str, words: list[_Word], k: int) -> list[Finding]:
    """curl -u / httpie -a style options of the command at words[k]."""
    with_value, user_shorts, user_longs = _USER_PASS_OPTIONS[words[k].text.rsplit("/", 1)[-1]]
    out: list[Finding] = []
    j = k + 1
    while j < len(words):
        t = words[j].text
        value: tuple[_Word, int] | None = None  # (word, offset of the value in it)
        if t.startswith("--"):
            name, eq, _ = t.partition("=")
            if name in user_longs:
                if eq:
                    value = (words[j], len(name) + 1)
                elif j + 1 < len(words):
                    j += 1
                    value = (words[j], 0)
        elif t.startswith("-") and len(t) > 1:
            for at in range(1, len(t)):
                if t[at] not in with_value:
                    continue
                if at + 1 < len(t):  # -ubob:pw, -sSubob:pw
                    if t[at] in user_shorts:
                        value = (words[j], at + 1)
                elif j + 1 < len(words):  # -u bob:pw, -ksSu bob:pw
                    j += 1
                    if t[at] in user_shorts:
                        value = (words[j], 0)
                break
        if value:
            out += _user_pass(text, *value)
        j += 1
    return out


def _password_value(text: str, vw: _Word, off: int = 0) -> list[Finding]:
    v = vw.text[off:]
    return [_part(text, vw, off, len(vw.text), PASSWORD, 1)] if len(v) >= 4 and _real_value(v) else []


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


def _command_credentials(text: str, words: list[_Word]) -> list[Finding]:
    out: list[Finding] = []
    for k, w in enumerate(words):
        if not w.bare:
            continue
        name = w.text.rsplit("/", 1)[-1]
        if name in _USER_PASS_OPTIONS:
            out += _user_pass_options(text, words, k)
        elif name == "sshpass":
            out += _dash_p_options(text, words[: k + 1] + list(_sshpass_options(words, k)), k + 1, ("-f", "-d", "-P"))
        elif name == "mysqladmin":
            pw = next((i for i in range(k + 1, len(words) - 1) if words[i].bare and words[i].text == "password"), None)
            if pw is not None:
                out += _password_value(text, words[pw + 1])
        elif name == "htpasswd":
            out += _htpasswd_batch(text, words, k)
        elif name in _REGISTRY_TOOLS:
            login = next((i for i in range(k + 1, len(words)) if words[i].bare and words[i].text == "login"), None)
            if login is not None:
                out += _dash_p_options(text, words, login + 1, ("-u", "--username"))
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


def detect_inline_credentials(text: str) -> list[Finding]:
    out = []
    for r in (*_SQL_PASSWORD, _SQL_SET_PASSWORD):
        for m in r.finditer(text):
            v = m.group("v")
            if len(v.strip()) >= 4 and _real_value(v.strip()) and (
                    r is _SQL_SET_PASSWORD or _sql_statement_context(text, m.start())):
                out.append(Finding(m.start("v"), m.end("v"), PASSWORD, v, 1))
    for line in _LOGICAL_LINE.finditer(text):
        ln = line.group()
        if _COMMAND_HINT.search(ln):
            for words in _commands(ln, line.start()):
                out += _command_credentials(text, words)
    return out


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
    out = []
    for m in _IPV4.finditer(text):
        ip = _parse_ip(m.group())
        if ip is not None and not ip_allowed(ip):
            out.append(Finding(m.start(), m.end(), IP, m.group(), 2))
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
    return [Finding(m.start(), m.end(), SECRET, m.group(), 4) for m in _CANDIDATE.finditer(text) if looks_random(m.group())]


DETECTORS = (
    detect_private_keys,
    detect_known_tokens,
    detect_connection_strings,
    detect_assignments,
    detect_inline_credentials,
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
