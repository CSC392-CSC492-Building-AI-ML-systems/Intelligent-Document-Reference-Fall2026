"""KAN-133: one list of settings (.env.example) and one port table (docs/KAN-133-settings-and-ports.md).

The code is the source of truth. These tests read it (regexes and `ast`, standard library only, nothing
imported) and fail when a setting the code reads is missing from .env.example, when a default there
differs from the code, when a service's default port has no row in the table, or when two rows share a
port. That last case is how 8766 ended up used by both the hint API and the router demo.
"""

import ast
import re
from pathlib import Path

import pytest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
ENV_EXAMPLE = ROOT / ".env.example"
PORTS_DOC = ROOT / "docs" / "KAN-133-settings-and-ports.md"
ROUTER_CONFIG = ROOT / "runtime" / "model_router" / "config.py"

SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "data", "docs"}
# Provided by the OS or the shell, not AutoDocs settings.
NOT_SETTINGS = {"HOME", "USERPROFILE", "PATH", "PYTHONPATH", "SHELL", "COLUMNS", "LINES", "COMP_LINE",
                "HTTP_PROXY", "__CAPTURE_LOADED",
                "DISPLAY", "WAYLAND_DISPLAY"}  # set by a Linux desktop: the dashboard reads them to see if a terminal window can open
# Read by third-party libraries rather than our code, but still part of the setup.
THIRD_PARTY = {"HF_TOKEN"}

SH_READ = re.compile(r"\$\{?([A-Z][A-Z0-9_]*)(?:(?::?[-=])([^}]*)\})?")  # upper case: lower case are shell locals
PS_READ = re.compile(r"\$env:([A-Za-z_][A-Za-z0-9_]*)\b(?!\s*=[^=])")  # $env:X, not an assignment to it
URL_PORT = re.compile(r"^https?://(?:localhost|127\.0\.0\.1):(\d+)")
# Where a non-Python service sets the port it listens on (Python is read with ast, see _py_ports).
LISTEN = [re.compile(r"\[int\]\$Port\s*=\s*(\d+)"),
          re.compile(r'LAYA_PORT\s*=\s*"(\d+)"')]
# Shell names that belong to the shell or the terminal, not settings a user configures.
SHELL_INTERNAL = {"BASH_VERSION", "ZSH_VERSION", "BASH_SOURCE", "BASH_REMATCH", "PWD", "OLDPWD", "PPID", "UID",
                  "EUID", "HOSTNAME", "IFS", "PS1", "PS2", "PROMPT_COMMAND", "PIPESTATUS", "EPOCHREALTIME",
                  "SECONDS", "RANDOM", "LINENO", "FUNCNAME", "TERM", "TTY", "USER", "LANG", "TMPDIR", "OSTYPE",
                  "BASH_COMMAND", "HISTCMD", "HISTCONTROL", "HISTIGNORE", "HISTFILE", "HISTSIZE",
                  "LC_ALL", "LC_CTYPE"}  # the locale: the status line reads it to choose UTF-8 or ASCII
# Handed from `python -m capture.live start` (which exports them) to its own shell hooks: not user settings.
SET_BY_AUTODOCS = {"CAPTURE_DIR", "CAPTURE_PY"}
# Test harnesses that take their own parameters from the environment, such as KAN-142's clean_install.sh
# (REPO_URL, REF, WORK, GH_TOKEN). They configure the harness, not AutoDocs, so they stay out of .env.example.
NOT_SCANNED = ("evals/install/",)


def _files(*patterns: str, root: Path | None = None) -> list[Path]:
    root = root or ROOT
    found = []
    for pattern in patterns:
        for p in root.rglob(pattern):
            rel = p.relative_to(root)
            if not SKIP_DIRS.intersection(rel.parts) and not rel.as_posix().startswith(NOT_SCANNED):
                found.append(p)
    return sorted(set(found))


def _rel(path: Path, root: Path | None = None) -> str:
    return path.relative_to(root or ROOT).as_posix()


def _parse(path: Path) -> ast.Module | None:
    try:
        return ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError:
        return None


def _is_environ(node: ast.AST) -> bool:
    return (isinstance(node, ast.Name) and node.id == "environ") or \
           (isinstance(node, ast.Attribute) and node.attr == "environ")


def _literal(node: ast.AST | None) -> object:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, (str, int, float, bool)) else None


def py_reads(tree: ast.Module) -> list[tuple[str, object]]:
    """(name, literal default or None) for every environment read in a module.

    os.environ.get / os.getenv / os.environ.setdefault / os.environ.pop, os.environ[...] (read),
    "NAME" in os.environ, and a constant named *_ENV that holds a variable name. The name can be a
    string literal in either quote style or a constant holding one (NAME = "X"; os.getenv(NAME))."""
    consts = {t.id: n.value.value for n in ast.walk(tree) if isinstance(n, ast.Assign)
              and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)
              for t in n.targets if isinstance(t, ast.Name)}

    def name_of(node: ast.AST | None) -> str | None:
        v = node.value if isinstance(node, ast.Constant) else consts.get(node.id) if isinstance(node, ast.Name) else None
        return v if isinstance(v, str) and re.fullmatch(r"[A-Z][A-Z0-9_]*", v) else None

    out: list[tuple[str, object]] = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and n.args:
            f = n.func
            env_method = isinstance(f, ast.Attribute) and f.attr in ("get", "setdefault", "pop") and _is_environ(f.value)
            getenv = (isinstance(f, ast.Attribute) and f.attr == "getenv") or (isinstance(f, ast.Name) and f.id == "getenv")
            if (env_method or getenv) and name_of(n.args[0]):
                default = n.args[1] if len(n.args) > 1 else next((k.value for k in n.keywords if k.arg == "default"), None)
                out.append((name_of(n.args[0]), _literal(default)))
        elif isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Load) and _is_environ(n.value) and name_of(n.slice):
            out.append((name_of(n.slice), None))
        elif isinstance(n, ast.Compare) and any(isinstance(o, (ast.In, ast.NotIn)) for o in n.ops) \
                and any(_is_environ(c) for c in n.comparators) and name_of(n.left):
            out.append((name_of(n.left), None))
        elif isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id.endswith("_ENV") for t in n.targets) \
                and name_of(n.value):
            out.append((name_of(n.value), None))
    return out


def shell_reads(text: str) -> list[tuple[str, object]]:
    """$X, ${X}, ${X:-default}, ${X:=default} with an upper-case name, minus the shell's own names."""
    return [(m.group(1), m.group(2)) for m in SH_READ.finditer(text) if m.group(1) not in SHELL_INTERNAL]


def powershell_reads(text: str) -> list[tuple[str, object]]:
    """$env:X reads in a PowerShell script. A variable the script sets itself ($env:X = ...) is its own."""
    own = set(re.findall(r"\$env:([A-Za-z_][A-Za-z0-9_]*)\s*=[^=]", text))
    return [(m.group(1), None) for m in PS_READ.finditer(text) if m.group(1) not in own]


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


def code_settings(root: Path | None = None) -> dict[str, list[tuple[str, object]]]:
    """Env name -> [(file, literal default or None)] for every setting the code reads."""
    root = root or ROOT
    reads: dict[str, list[tuple[str, object]]] = {}
    for path in _files("*.py", root=root):
        tree = _parse(path)
        for name, default in py_reads(tree) if tree else []:
            reads.setdefault(name, []).append((_rel(path, root), default))
    # docker-compose.yml interpolates ${NAME:-default} like a shell, so its variables are settings too (KAN-51)
    for path in _files("*.bash", "*.zsh", "*.sh", "docker-compose*.yml", root=root):
        for name, default in shell_reads(path.read_text(encoding="utf-8", errors="replace")):
            reads.setdefault(name, []).append((_rel(path, root), default))
    for path in _files("*.ps1", root=root):
        for name, default in powershell_reads(path.read_text(encoding="utf-8", errors="replace")):
            reads.setdefault(name, []).append((_rel(path, root), default))
    if root == ROOT:
        for name, default in router_settings().items():
            reads.setdefault(name, []).append((_rel(ROUTER_CONFIG), default))
    return {k: v for k, v in reads.items() if k not in NOT_SETTINGS | SET_BY_AUTODOCS}


def documented() -> dict[str, str]:
    """NAME -> value for each `NAME=value` or `# NAME=value` line in .env.example."""
    text = ENV_EXAMPLE.read_text(encoding="utf-8")
    return {m.group(1): m.group(2).strip() for m in re.finditer(r"^#?[ \t]*([A-Z][A-Z0-9_]*)=(.*)$", text, re.M)}


def same_value(shown: str, default: object) -> bool:
    if isinstance(default, bool):
        return shown.lower() == str(default).lower()
    if isinstance(default, (int, float)):
        try:
            return float(shown) == float(default)
        except ValueError:
            return False
    return shown == str(default)


def port_table() -> list[dict]:
    rows = []
    for line in PORTS_DOC.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 5 and cells[0].isdigit():
            rows.append({"port": int(cells[0]), "service": cells[1],
                         "files": set(re.findall(r"`([\w./-]+\.\w+)`", cells[3]))})
    return rows


def _int(node: ast.AST | None) -> int | None:
    return node.value if isinstance(node, ast.Constant) and type(node.value) is int else None


def _py_ports(tree: ast.Module) -> list[int]:
    """Ports a Python module listens on by default:
    * a `port=<int>` keyword in any call (uvicorn.run(app, port=8398));
    * `default=<int>` in an add_argument call for --port or -p, in either quote style;
    * a `(host, <int>)` address given to a *Server(...) class;
    * a module-level constant whose name contains PORT (PORT = 8000, DEFAULT_PORT = 8765);
    * `int(sys.argv[1]) if ... else <int>`."""
    found: list[int] = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call):
            found += [p for k in n.keywords if k.arg == "port" and (p := _int(k.value)) is not None]
            f = n.func
            fname = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""
            if fname == "add_argument" and any(_literal(a) in ("--port", "-p") for a in n.args):
                found += [p for k in n.keywords if k.arg == "default" and (p := _int(k.value)) is not None]
            if fname.endswith("Server") and n.args and isinstance(n.args[0], ast.Tuple) and len(n.args[0].elts) == 2:
                found += [p for p in [_int(n.args[0].elts[1])] if p is not None]
        elif isinstance(n, ast.IfExp) and "argv" in ast.dump(n.body) and _int(n.orelse) is not None:
            found.append(_int(n.orelse))
    for n in tree.body:
        if isinstance(n, (ast.Assign, ast.AnnAssign)):
            targets = n.targets if isinstance(n, ast.Assign) else [n.target]
            if any(isinstance(t, ast.Name) and "PORT" in t.id.upper() for t in targets) and _int(n.value) is not None:
                found.append(_int(n.value))
    return found


def code_ports(root: Path | None = None) -> dict[int, set[str]]:
    """Port -> files that set it as a default: listen defaults and the ports in default URLs."""
    root = root or ROOT
    ports: dict[int, set[str]] = {}

    def skip(path: Path) -> bool:
        return path.name.startswith("test_") or "tests" in path.relative_to(root).parts

    for path in _files("*.py", root=root):
        tree = None if skip(path) else _parse(path)
        for port in _py_ports(tree) if tree else []:
            if port == 0:  # bind any free port: no fixed default to collide with
                continue
            ports.setdefault(port, set()).add(_rel(path, root))
    for path in _files("*.ps1", root=root):
        if skip(path):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for pattern in LISTEN:
            for m in pattern.finditer(text):
                ports.setdefault(int(m.group(1)), set()).add(_rel(path, root))
    for name, reads in code_settings(root).items():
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
            "JEV_BASE_URL", "AUTODOCS_HINTS_URL", "AUTODOCS_MODEL2_ADAPTER", "AUTODOCS_IMAGE_TAG"} <= names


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


# -- the scanners themselves (review R6-ci-6, R6-ci-7, R6-ci-8) -------------------------------------------


def _plant(root: Path, rel: str, text: str) -> None:
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text(text, encoding="utf-8")


def test_the_settings_scan_sees_every_way_to_read_the_environment(tmp_path):
    """R6-ci-6: each of these reads a setting; a guard that misses one passes on a missing setting."""
    _plant(tmp_path, "knowledge/plantpkg/planted.py", "\n".join([
        "import os", "from os import environ, getenv",
        "A = os.environ.get('FAKE_SINGLE_QUOTED', 'x')",
        'NAME = "FAKE_CONST_NAME"', "B = os.getenv(NAME)",
        'C = os.environ.setdefault("FAKE_SETDEFAULT", "y")',
        'D = "FAKE_MEMBERSHIP" in os.environ',
        'E = os.environ.get("FAKE_INT_DEFAULT", 5)',
        'F = os.getenv("FAKE_DOUBLE_QUOTED", "z")',
        'G = environ["FAKE_SUBSCRIPT"]', 'H = getenv("FAKE_BARE_GETENV")', 'I = os.environ.pop("FAKE_POP", None)',
        'os.environ["FAKE_ONLY_SET"] = "1"', ""]))
    _plant(tmp_path, "knowledge/plantpkg/planted.bash",
           'echo "${FAKE_SH_ASSIGN:=1}" "$FAKE_SH_PLAIN" "${FAKE_SH_BRACED}" "${FAKE_SH_COLON_MINUS:-q}" "$PWD" "$lower"\n')
    _plant(tmp_path, "runtime/scripts/planted.ps1",
           '$env:FAKE_PS_OWN = "1"\n$port = if ($env:FAKE_PS_READ) { $env:FAKE_PS_READ } else { 9999 }\n')
    found = code_settings(tmp_path)
    expected = {"FAKE_SINGLE_QUOTED", "FAKE_CONST_NAME", "FAKE_SETDEFAULT", "FAKE_MEMBERSHIP", "FAKE_INT_DEFAULT",
                "FAKE_DOUBLE_QUOTED", "FAKE_SUBSCRIPT", "FAKE_BARE_GETENV", "FAKE_POP", "FAKE_SH_ASSIGN",
                "FAKE_SH_PLAIN", "FAKE_SH_BRACED", "FAKE_SH_COLON_MINUS", "FAKE_PS_READ"}
    assert set(found) == expected, set(found) ^ expected  # a value only set, $PWD, lower case: not settings
    assert found["FAKE_INT_DEFAULT"][0][1] == 5 and found["FAKE_SH_ASSIGN"][0][1] == "1"
    assert found["FAKE_SH_COLON_MINUS"][0][1] == "q" and found["FAKE_SH_PLAIN"][0][1] is None


def test_test_harness_parameters_are_not_settings(tmp_path):
    """R6-ci-8: evals/install/clean_install.sh (KAN-142) takes REPO_URL, REF, WORK and GH_TOKEN for itself."""
    _plant(tmp_path, "evals/install/clean_install.sh", 'REF="${REF:-main}"\nWORK="${WORK:-$(mktemp -d)}"\n')
    _plant(tmp_path, "evals/other/run.sh", 'echo "${FAKE_REAL_SETTING:-1}"\n')
    assert set(code_settings(tmp_path)) == {"FAKE_REAL_SETTING"}


@pytest.mark.parametrize("source,port", [
    ('import uvicorn\ndef main(app):\n    uvicorn.run(app, host="127.0.0.1", port=8398)\n', 8398),
    ("import argparse\np = argparse.ArgumentParser(); p.add_argument('--port', type=int, default=8765)\n", 8765),
    ('import argparse\np = argparse.ArgumentParser(); p.add_argument("-p", "--port", type=int, default=8767)\n', 8767),
    ("PORT = 8000\n", 8000),
    ('from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler as H\n'
     'def serve(): ThreadingHTTPServer(("127.0.0.1", 8768), H).serve_forever()\n', 8768),
    ("DEFAULT_PORT = 8765\n", 8765),
    ("import sys\nport = int(sys.argv[1]) if len(sys.argv) > 1 else 8766\n", 8766),
])
def test_the_port_scan_sees_every_way_to_set_a_listen_port(tmp_path, source, port):
    """R6-ci-7: a new service defaulting to a taken port must show up, whichever way it sets it."""
    _plant(tmp_path, "knowledge/plantsvc/server.py", source)
    assert code_ports(tmp_path) == {port: {"knowledge/plantsvc/server.py"}}


def test_binding_any_free_port_is_not_a_default_port(tmp_path):
    _plant(tmp_path, "capture/live/plant.py", 'import socket\ns = socket.create_server(("127.0.0.1", 0))\n'
                                              "def serve(app): app.run(port=0)\n")
    assert code_ports(tmp_path) == {}
