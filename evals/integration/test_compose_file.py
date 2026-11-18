"""KAN-51: the docker-compose stack, checked statically. No Docker needed, so it runs in CI.

What it guards: every service has a healthcheck and a restart policy (the stack stays up on its own), ports are
published on the host's loopback only, images are pinned (no `latest`, no bare name), no secret is written
into the file, the services share one network namespace so the code's loopback-only checks still hold, the
model server slot stays off by default, and the build context can't carry .env or recordings into an image.
Also: deploy/healthcheck.py against small local servers.
"""

import importlib.util
import json
import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
COMPOSE = ROOT / "docker-compose.yml"
HEALTHCHECK = ROOT / "deploy" / "healthcheck.py"
# The stack's port table rows (docs/KAN-133-settings-and-ports.md): what is published to the host.
PUBLISHED = {8000: "router", 8398: "dashboard", 8765: "knowledge MCP"}
SECRET_NAME = re.compile(r"(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL)", re.I)


def load(text: str | None = None) -> dict:
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8") if text is None else text)


def services(doc: dict) -> dict:
    return doc["services"]


def default_services(doc: dict) -> dict:
    return {n: s for n, s in services(doc).items() if not s.get("profiles")}


def parse_port(entry) -> tuple[str | None, int | None, int]:
    """(host_ip, host_port, container_port) from the short or the long port syntax."""
    if isinstance(entry, dict):
        return entry.get("host_ip"), int(entry["published"]) if entry.get("published") else None, int(entry["target"])
    parts = str(entry).split("/")[0].rsplit(":", 2)
    if len(parts) == 3:
        return parts[0].strip("[]"), int(parts[1]), int(parts[2])
    if len(parts) == 2:
        return None, int(parts[0]), int(parts[1])
    return None, None, int(parts[0])


def problems(doc: dict) -> list[str]:
    """Everything wrong with a compose document, as readable lines. Empty means it passes."""
    out = []
    for name, svc in services(doc).items():
        hc = svc.get("healthcheck")
        if not hc or hc.get("disable") or not hc.get("test"):
            out.append(f"{name}: needs a healthcheck")
        if svc.get("restart") not in ("unless-stopped", "always"):
            out.append(f"{name}: restart must be unless-stopped (or always), got {svc.get('restart')!r}")
        image = svc.get("image")
        if image is None and "build" not in svc:
            out.append(f"{name}: no image and no build")
        if image is not None:
            # a ${VAR:-default} image is judged by its default
            shown = re.sub(r"\$\{[A-Z0-9_]+:-([^}]*)\}", r"\1", str(image))
            tag = shown.rsplit("/", 1)[-1].partition(":")[2] if ":" in shown.rsplit("/", 1)[-1] else ""
            if "@sha256:" not in shown and (not tag or tag == "latest" or tag.startswith("$")):
                out.append(f"{name}: image {image!r} must be pinned to a version (no latest, no bare name)")
        if svc.get("privileged"):
            out.append(f"{name}: privileged is not allowed")
        if str(svc.get("network_mode", "")) == "host":
            out.append(f"{name}: network_mode host would bypass the loopback-only port bindings")
        for entry in svc.get("ports", []) or []:
            host_ip, host_port, target = parse_port(entry)
            if host_ip not in ("127.0.0.1", "::1"):
                out.append(f"{name}: port {entry!r} must be published on 127.0.0.1 only")
            if host_port != target:
                out.append(f"{name}: port {entry!r} must keep the same number on the host (the dashboard's Host check)")
        env = svc.get("environment") or {}
        items = env.items() if isinstance(env, dict) else (e.partition("=")[::2] for e in env)
        for key, value in items:
            if SECRET_NAME.search(str(key)) and value not in (None, ""):
                out.append(f"{name}: {key} is set inline; secrets go in .env")
        for env_file in svc.get("env_file", []) or []:
            path = env_file["path"] if isinstance(env_file, dict) else env_file
            if Path(path).name != ".env":
                out.append(f"{name}: env_file {path!r}: only the gitignored .env may hold settings")
    return out


def test_compose_file_passes_every_rule():
    assert problems(load()) == []


def test_only_the_namespace_owner_publishes_and_everything_joins_it():
    """One shared network namespace: the router, dashboard and knowledge talk on 127.0.0.1, so the code's
    loopback checks (dashboard ROUTER_URL, router classifier URL) hold without being weakened."""
    svcs = services(load())
    owners = [n for n, s in svcs.items() if s.get("ports")]
    assert owners == ["pod"]
    assert "network_mode" not in svcs["pod"]
    for name, svc in svcs.items():
        if name != "pod":
            assert svc.get("network_mode") == "service:pod", name
            assert svc["depends_on"]["pod"]["condition"] == "service_healthy", name
    published = {parse_port(p)[2] for p in svcs["pod"]["ports"]}
    assert published == set(PUBLISHED)


def test_default_stack_is_router_dashboard_knowledge_and_the_model_slot_is_off():
    doc = load()
    assert set(default_services(doc)) == {"pod", "router", "dashboard", "knowledge"}
    assert services(doc)["model1"]["profiles"] == ["model"]
    # Model 1 stays inside the namespace on loopback; it is not published (KAN-8 section 3.1)
    cmd = services(doc)["model1"]["command"]
    assert cmd[cmd.index("--host") + 1] == "127.0.0.1"


def test_services_bind_all_interfaces_only_where_the_code_allows_it():
    """--host 0.0.0.0 is passed only to servers that refuse it outside a container."""
    svcs = services(load())
    for name in ("dashboard", "knowledge"):
        cmd = svcs[name]["command"]
        assert cmd[cmd.index("--host") + 1] == "0.0.0.0", name
    for name in ("dashboard", "knowledge"):
        assert svcs[name]["environment"]["ROUTER_URL"] == "http://127.0.0.1:8000", name


def test_dashboard_and_knowledge_share_the_session_store_and_state_is_in_named_volumes():
    """Both read the one session store (KAN-124, $AUTODOCS_SESSIONS on the host, ~/.autodocs/sessions by default),
    at the same path inside, with AUTODOCS_SESSIONS pointing there. Knowledge only reads it; the dashboard writes
    review corrections into session files (KAN-112), so its mount is read-write."""
    doc = load()
    svcs = services(doc)
    store = "${AUTODOCS_SESSIONS:-$HOME/.autodocs/sessions}:/data/sessions"
    assert store in svcs["dashboard"]["volumes"]
    assert store + ":ro" in svcs["knowledge"]["volumes"]
    for name in ("dashboard", "knowledge"):
        assert svcs[name]["environment"]["AUTODOCS_SESSIONS"] == "/data/sessions", name
        cmd = svcs[name]["command"]
        assert cmd[cmd.index("--sessions") + 1] == "/data/sessions", name
    named = set(doc["volumes"])
    assert {"router-logs", "knowledge-index", "model-cache"} <= named
    assert "router-logs:/data/router" in svcs["router"]["volumes"]
    assert svcs["router"]["environment"]["DECISION_LOG_PATH"].startswith("/data/router/")


def test_the_session_store_default_matches_the_code():
    """The host side defaults to the same folder contracts/store.py uses when AUTODOCS_SESSIONS is unset."""
    sys.path.insert(0, str(ROOT))
    from contracts import store

    text = COMPOSE.read_text(encoding="utf-8")
    default = re.search(r"\$\{AUTODOCS_SESSIONS:-([^}]*)\}", text).group(1)
    assert store.ENV == "AUTODOCS_SESSIONS"
    assert default.replace("$HOME", str(Path.home())) == str(Path.home() / ".autodocs" / "sessions")


def test_no_secret_shaped_literal_in_the_file():
    text = COMPOSE.read_text(encoding="utf-8")
    for pattern in (r"\bsk-[A-Za-z0-9]{16,}", r"\bhf_[A-Za-z0-9]{16,}", r"\bghp_[A-Za-z0-9]{16,}",
                    r"\bts_[A-Za-z0-9]{16,}", r"(?i)(?:api_key|token|secret|password)\s*[:=]\s*['\"]?[A-Za-z0-9/+]{8,}"):
        assert not re.search(pattern, text), pattern
    assert "ngrok" not in text and "colab" not in text.lower()  # DEP-5: no external session anywhere


def test_dockerignore_keeps_secrets_and_recordings_out_of_the_image():
    lines = [line.strip() for line in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()]
    rules = [line for line in lines if line and not line.startswith("#")]
    assert rules[0] == "*", "the build context must be an allowlist"
    for must in ("**/.env", "**/.env.*", "**/*.gguf", "**/*.db"):
        assert must in rules, must
    allowed = {r[1:].rstrip("/") for r in rules if r.startswith("!")}
    assert not allowed & {"runs", ".env", ".git", "data", "data/private", "data/raw"}


def test_every_compose_variable_is_documented_in_env_example():
    text = COMPOSE.read_text(encoding="utf-8")
    used = set(re.findall(r"\$\{([A-Z0-9_]+)", text)) - {"HOME"}
    documented = set(re.findall(r"^#?[ \t]*([A-Z0-9_]+)=", (ROOT / ".env.example").read_text(encoding="utf-8"), re.M))
    assert used - documented == set()


def test_only_pod_builds_the_image_and_the_others_never_pull_it():
    """Several services building one tag at once fail ("image already exists"); and a service that may pull
    autodocs-app from a registry could run someone else's image of that name."""
    svcs = services(load())
    builders = [n for n, s in svcs.items() if "build" in s]
    assert builders == ["pod"]
    for name in ("router", "dashboard", "knowledge", "model0"):
        assert svcs[name]["image"] == svcs["pod"]["image"], name
        assert svcs[name]["pull_policy"] == "never", name


def test_model_slots_are_off_by_default_on_loopback_and_read_weights_from_the_models_folder():
    """KAN-50: Model 1 (profile model) and Model 0 (profile model0) bind 127.0.0.1 inside the namespace, read the
    GGUFs runtime/serve/*.sh download into $AUTODOCS_MODELS_DIR, read-only, and stay on the CPU."""
    svcs = services(load())
    models = "${AUTODOCS_MODELS_DIR:-$HOME/.autodocs/models}:/models:ro"
    for name, port in (("model1", "8080"), ("model0-llama", "8082"), ("model0", "8081")):
        cmd = svcs[name]["command"]
        assert svcs[name]["profiles"] == (["model"] if name == "model1" else ["model0"]), name
        assert cmd[cmd.index("--host") + 1] == "127.0.0.1" and cmd[cmd.index("--port") + 1] == port, name
    for name in ("model1", "model0-llama"):
        assert svcs[name]["volumes"] == [models], name
        cmd = svcs[name]["command"]
        assert cmd[cmd.index("--device") + 1] == "none" and cmd[cmd.index("-ngl") + 1] == "0", name
    assert "--lora" in svcs["model0-llama"]["command"]
    # the router asks for LOCAL_MODEL; the server must answer to that name
    assert svcs["model1"]["command"][svcs["model1"]["command"].index("--alias") + 1] == "${LOCAL_MODEL:-phi-4-q4_k_m}"


def test_the_image_has_every_repo_package_the_services_import():
    """The dashboard imports understanding/ and artifacts/ (since #71); a package missing from the image only
    shows up as a crash loop at `docker compose up`. Every top-level package that copied code imports is copied."""
    dockerfile = (ROOT / "deploy" / "Dockerfile").read_text(encoding="utf-8")
    copied = set(re.findall(r"^COPY\s+([\w-]+)/\s", dockerfile, re.M))
    packages = {p.name for p in ROOT.iterdir() if p.is_dir() and (p / "__init__.py").exists() or
                p.is_dir() and any(p.glob("*/__init__.py")) and p.name not in {"data", "docs", "evals"}}
    needed: dict[str, str] = {}
    for top in copied:
        for path in (ROOT / top).rglob("*.py"):
            if "tests" in path.parts or path.name.startswith("test_") or ".venv" in path.parts:
                continue
            for m in re.finditer(r"^\s*(?:from|import)\s+([a-z_]+)", path.read_text(encoding="utf-8", errors="replace"), re.M):
                if m.group(1) in packages:
                    needed.setdefault(m.group(1), path.relative_to(ROOT).as_posix())
    missing = {pkg: by for pkg, by in needed.items() if pkg not in copied}
    assert missing == {}, f"COPY these into deploy/Dockerfile (and allow them in .dockerignore): {missing}"
    allowed = {line.strip()[1:].rstrip("/") for line in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
               if line.strip().startswith("!")}
    assert copied <= allowed


# -- the rules themselves catch what they should ---------------------------------------------------


@pytest.mark.parametrize("change, expected", [
    (lambda s: s["router"].pop("healthcheck"), "router: needs a healthcheck"),
    (lambda s: s["router"].update(restart="no"), "router: restart"),
    (lambda s: s["pod"].update(ports=["8000:8000"]), "published on 127.0.0.1 only"),
    (lambda s: s["pod"].update(ports=["0.0.0.0:8000:8000"]), "published on 127.0.0.1 only"),
    (lambda s: s["pod"].update(ports=["127.0.0.1:9398:8398"]), "same number on the host"),
    (lambda s: s["model1"].update(image="ghcr.io/ggml-org/llama.cpp:latest"), "must be pinned"),
    (lambda s: s["model1"].update(image="ghcr.io/ggml-org/llama.cpp"), "must be pinned"),
    (lambda s: s["model1"].update(image="${MODEL1_IMAGE:-llama.cpp:latest}"), "must be pinned"),
    (lambda s: s["router"]["environment"].update(CLOUD_API_KEY="abc123"), "set inline"),
    (lambda s: s["router"].update(env_file=["runtime/secrets.env"]), "only the gitignored .env"),
    (lambda s: s["router"].update(network_mode="host"), "network_mode host"),
])
def test_the_rules_catch_a_broken_file(change, expected):
    doc = load()
    change(services(doc))
    assert any(expected in p for p in problems(doc)), problems(doc)


def test_docker_compose_config_accepts_the_file_when_docker_is_installed():
    """The same file through Compose's own parser, when the docker CLI is present (it is not in CI)."""
    try:
        out = subprocess.run(["docker", "compose", "-f", str(COMPOSE), "config", "-q"], capture_output=True,
                             text=True, timeout=60, cwd=ROOT)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pytest.skip("docker CLI not available")
    if out.returncode != 0 and ("not a docker command" in out.stderr or "unknown" in out.stderr.lower()):
        pytest.skip("docker compose plugin not available")
    assert out.returncode == 0, out.stderr


# -- deploy/healthcheck.py ---------------------------------------------------------------------------


def _healthcheck():
    spec = importlib.util.spec_from_file_location("autodocs_healthcheck", HEALTHCHECK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def stub():
    """A loopback server whose answers each test sets: {(method, path): (status, headers, body)}."""
    answers, seen = {}, []

    class Handler(BaseHTTPRequestHandler):
        def _answer(self):
            n = int(self.headers.get("Content-Length") or 0)
            seen.append((self.command, self.path, self.headers, self.rfile.read(n)))
            status, headers, body = answers.get((self.command, self.path), (404, {}, b""))
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST = do_DELETE = _answer

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", answers, seen
    srv.shutdown()


def test_healthcheck_http(stub):
    hc = _healthcheck()
    base, answers, _ = stub
    answers[("GET", "/health")] = (200, {}, json.dumps({"status": "ok"}).encode())
    assert hc.main(["http", base + "/health", "--expect-json", "status=ok"]) == 0
    assert hc.main(["http", base + "/health", "--expect-json", "status=degraded"]) == 1
    assert hc.main(["http", base + "/missing"]) == 1
    answers[("GET", "/moved")] = (302, {"Location": "http://example.com/"}, b"")
    assert hc.main(["http", base + "/moved"]) == 1  # redirects are refused, not followed
    assert hc.main(["http", "http://127.0.0.1:9/health"]) == 1  # nothing listens


def test_healthcheck_mcp_opens_and_closes_a_session(stub):
    hc = _healthcheck()
    base, answers, seen = stub
    init = {"jsonrpc": "2.0", "id": 1, "result": {"serverInfo": {"name": "autodocs", "version": ""}}}
    answers[("POST", "/mcp")] = (200, {"Content-Type": "text/event-stream", "mcp-session-id": "abc"},
                                 f"event: message\ndata: {json.dumps(init)}\n\n".encode())
    answers[("DELETE", "/mcp")] = (200, {}, b"")
    assert hc.main(["mcp", base + "/mcp"]) == 0
    assert [(m, p) for m, p, *_ in seen] == [("POST", "/mcp"), ("DELETE", "/mcp")]
    assert seen[1][2].get("mcp-session-id") == "abc"
    answers[("POST", "/mcp")] = (200, {}, b'{"jsonrpc": "2.0", "id": 1, "result": {}}')
    assert hc.main(["mcp", base + "/mcp"]) == 1  # answered, but not as an MCP server


def test_healthcheck_refuses_non_loopback_urls():
    hc = _healthcheck()
    for url in ("http://example.com/health", "http://10.0.0.5:8000/health", "http://router:8000/health"):
        assert hc.main(["http", url]) == 1


def test_healthcheck_runs_as_a_script_with_the_standard_library_only():
    out = subprocess.run([sys.executable, "-I", str(HEALTHCHECK), "http", "http://127.0.0.1:9/"],
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 1 and "127.0.0.1:9" in out.stdout
