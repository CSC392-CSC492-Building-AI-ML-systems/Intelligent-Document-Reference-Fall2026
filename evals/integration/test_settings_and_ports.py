"""KAN-133: one list of settings (.env.example) and one port table (docs/KAN-133-settings-and-ports.md).

The code is the source of truth. These tests read it (regexes and `ast`, standard library only, nothing
imported) and fail when a setting the code reads is missing from .env.example, when a default there
differs from the code, when a service's default port has no row in the table, or when two rows share a
port. That last case is how 8766 ended up used by both the hint API and the router demo.
"""

import ast
import re
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
ENV_EXAMPLE = ROOT / ".env.example"
PORTS_DOC = ROOT / "docs" / "KAN-133-settings-and-ports.md"
ROUTER_CONFIG = ROOT / "runtime" / "model_router" / "config.py"

SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "data", "docs"}
# Provided by the OS or the shell, not AutoDocs settings.
NOT_SETTINGS = {"HOME", "USERPROFILE", "PATH", "PYTHONPATH", "SHELL", "COLUMNS", "LINES", "COMP_LINE",
                "HTTP_PROXY", "__CAPTURE_LOADED"}
# Read by third-party libraries rather than our code, but still part of the setup.
THIRD_PARTY = {"HF_TOKEN"}

PY_READ = re.compile(r'(?:environ\.get|getenv)\(\s*"([A-Z][A-Z0-9_]*)"(?:\s*,\s*"([^"]*)")?|'
                     r'environ\[\s*"([A-Z][A-Z0-9_]*)"\s*\]|'
                     r'^\s*[A-Z_]*_ENV\s*=\s*"([A-Z][A-Z0-9_]*)"', re.M)
SH_READ = re.compile(r"\$\{([A-Z_][A-Z0-9_]*):-([^}]*)\}")  # upper case only: lower case are shell internals
URL_PORT = re.compile(r"^https?://(?:localhost|127\.0\.0\.1):(\d+)")
# Where a service sets the port it listens on.
LISTEN = [re.compile(r'add_argument\(\s*"--port"[^)]*?default=(\d+)'),
          re.compile(r"^\s*DEFAULT_PORT\s*=\s*(\d+)", re.M),
          re.compile(r"sys\.argv\[1\]\).*\belse (\d+)"),
          re.compile(r"\[int\]\$Port\s*=\s*(\d+)"),
          re.compile(r'LAYA_PORT\s*=\s*"(\d+)"')]


def _files(*patterns: str) -> list[Path]:
    found = []
    for pattern in patterns:
        found += [p for p in ROOT.rglob(pattern) if not SKIP_DIRS.intersection(p.relative_to(ROOT).parts)]
    return sorted(set(found))


def _rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def router_settings() -> dict[str, object]:
    """Env name -> literal default (None when not a literal) for every router Settings field.

    A field with `validation_alias=AliasChoices(a, b)` is stored under "A|B": either name counts."""
    tree = ast.parse(ROUTER_CONFIG.read_text(encoding="utf-8"))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Settings")
    out: dict[str, object] = {}
    for node in cls.body:
        if not (isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)):
            continue
        name, value = node.target.id.upper(), node.value
        if isinstance(value, ast.Call) and getattr(value.func, "id", "") == "Field":
            for kw in value.keywords:
                if kw.arg == "validation_alias" and isinstance(kw.value, ast.Call):
                    name = "|".join(a.value.upper() for a in kw.value.args)
            value = next((kw.value for kw in value.keywords if kw.arg == "default"), None)
        try:
            out[name] = ast.literal_eval(value) if value is not None else None
        except ValueError:
            out[name] = None
    return out


def code_settings() -> dict[str, list[tuple[str, object]]]:
    """Env name -> [(file, literal default or None)] for every setting the code reads."""
    reads: dict[str, list[tuple[str, object]]] = {}
    for path in _files("*.py"):
        for m in PY_READ.finditer(path.read_text(encoding="utf-8", errors="replace")):
            name = m.group(1) or m.group(3) or m.group(4)
            reads.setdefault(name, []).append((_rel(path), m.group(2)))
    for path in _files("*.bash", "*.zsh", "*.sh"):
        for m in SH_READ.finditer(path.read_text(encoding="utf-8", errors="replace")):
            reads.setdefault(m.group(1), []).append((_rel(path), m.group(2)))
    for name, default in router_settings().items():
        reads.setdefault(name, []).append((_rel(ROUTER_CONFIG), default))
    return {k: v for k, v in reads.items() if k not in NOT_SETTINGS}


def documented() -> dict[str, str]:
    """NAME -> value for each `NAME=value` or `# NAME=value` line in .env.example."""
    text = ENV_EXAMPLE.read_text(encoding="utf-8")
    return {m.group(1): m.group(2).strip() for m in re.finditer(r"^#?[ \t]*([A-Z][A-Z0-9_]*)=(.*)$", text, re.M)}


def same_value(shown: str, default: object) -> bool:
    if isinstance(default, bool):
        return shown.lower() == str(default).lower()
    if isinstance(default, (int, float)):
        return float(shown) == float(default)
    return shown == str(default)


def port_table() -> list[dict]:
    rows = []
    for line in PORTS_DOC.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 5 and cells[0].isdigit():
            rows.append({"port": int(cells[0]), "service": cells[1],
                         "files": set(re.findall(r"`([\w./-]+\.\w+)`", cells[3]))})
    return rows


def code_ports() -> dict[int, set[str]]:
    """Port -> files that set it as a default: listen defaults and the ports in default URLs."""
    ports: dict[int, set[str]] = {}
    for path in _files("*.py", "*.ps1"):
        if path.name.startswith("test_") or "tests" in path.parts:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for pattern in LISTEN:
            for m in pattern.finditer(text):
                ports.setdefault(int(m.group(1)), set()).add(_rel(path))
    for name, reads in code_settings().items():
        for file, default in reads:
            m = URL_PORT.match(str(default)) if default is not None else None
            if m:
                ports.setdefault(int(m.group(1)), set()).add(file)
    return ports


# -- .env.example ---------------------------------------------------------------------------------------


def test_every_setting_the_code_reads_is_in_env_example():
    listed = set(documented())
    missing = sorted(name for name in code_settings() if not listed.intersection(name.split("|")))
    assert missing == [], f"add these to .env.example with their defaults: {missing}"


def test_env_example_lists_nothing_the_code_does_not_read():
    read = {n for name in code_settings() for n in name.split("|")}
    assert sorted(set(documented()) - read - THIRD_PARTY) == []


def test_env_example_shows_the_code_defaults():
    shown = documented()
    wrong = []
    for name, reads in code_settings().items():
        key = next((n for n in name.split("|") if n in shown), None)
        for file, default in reads:
            if key is not None and default is not None and not same_value(shown[key], default):
                wrong.append(f"{key}: .env.example says {shown[key]!r}, {file} says {default!r}")
    assert wrong == []


def test_the_scan_finds_the_settings_the_ticket_names():
    """Guards the regexes: if they stop matching, the tests above pass on nothing."""
    names = {n for name in code_settings() for n in name.split("|")}
    assert {"ROUTER_URL", "MODEL0_URL", "LOCAL_BASE_URL", "CLOUD_ALLOWED", "AUTODOCS_SETTINGS",
            "JEV_BASE_URL", "AUTODOCS_HINTS_URL", "AUTODOCS_MODEL2_ADAPTER"} <= names


# -- ports ----------------------------------------------------------------------------------------------


def test_no_two_services_share_a_port():
    rows = port_table()
    seen: dict[int, str] = {}
    for row in rows:
        assert row["port"] not in seen, f"port {row['port']}: {seen[row['port']]} and {row['service']}"
        seen[row["port"]] = row["service"]
    assert len(rows) >= 10, "the port table did not parse"


def test_every_default_port_in_the_code_has_its_row():
    by_port = {row["port"]: row for row in port_table()}
    problems = []
    for port, files in sorted(code_ports().items()):
        row = by_port.get(port)
        if row is None:
            problems.append(f"{port} ({', '.join(sorted(files))}) has no row in {PORTS_DOC.name}")
        elif files - row["files"]:
            problems.append(f"{port} is {row['service']}'s port, but {sorted(files - row['files'])} also "
                            "default to it: pick a free port, or add the file to that row if it is the same service")
    assert problems == []


def test_every_file_the_table_names_has_that_port():
    stale = [f"{row['port']}: {f}" for row in port_table() for f in sorted(row["files"])
             if (ROOT / f).is_file() and str(row["port"]) not in (ROOT / f).read_text(encoding="utf-8")]
    missing = [f for row in port_table() for f in row["files"] if not (ROOT / f).is_file()]
    assert stale == [] and missing == []


def test_the_scan_finds_the_known_services():
    """Guards the regexes: each of these is a service default the ticket lists."""
    assert {8000, 8080, 8398, 8765, 8766, 8767, 8768, 11436} <= set(code_ports())
