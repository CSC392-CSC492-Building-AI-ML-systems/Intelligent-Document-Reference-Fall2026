# KAN-133 — Settings and ports

[KAN-133](https://alexsworkspace-43428909.atlassian.net/browse/KAN-133). Every port and setting the
whole system uses is listed here and in [`.env.example`](../.env.example). Before this, each folder
picked its own. Compose (KAN-51) and the docs use this table; don't add another copy.
[`evals/integration/test_settings_and_ports.py`](../evals/integration/test_settings_and_ports.py) checks
it against the code.

## Ports

All of them listen on 127.0.0.1 unless a flag says otherwise.

| Port | Service | Start it with | Default set in | Callers find it through |
|---|---|---|---|---|
| 8000 | model router | `uvicorn --factory model_router.app:create_app --port 8000` (from `runtime/`) | `runtime/model_router/client.py`, `runtime/bench_latency.py`, `evals/real_model/smoke.py`, `runtime/scripts/start-local.ps1` | `ROUTER_URL` |
| 8080 | local model server (llama.cpp serving Model 1) | `runtime/serve/model1.sh` (`llama-server ... --port 8080`) | `runtime/model_router/config.py`, `runtime/serve/model1.sh`, `runtime/scripts/start-local.ps1` | `LOCAL_BASE_URL` |
| 8081 | Model 0 boundary service (KAN-50) | `python -m model0` (from `runtime/`) | `runtime/model0/service.py`, `runtime/model0/client.py`, `evals/real_model/smoke.py`, `runtime/scripts/start-local.ps1` | `MODEL0_URL` |
| 8082 | llama.cpp server holding Model 0 (Phi-4 base + LoRA), behind the 8081 service | `runtime/serve/model0.sh` | `runtime/model0/config.py`, `runtime/serve/model0.sh` | `MODEL0_LLAMA_URL` |
| 8398 | dashboard | `python -m web.dashboard` | `web/dashboard/server.py`, `runtime/scripts/start-local.ps1` | browser |
| 8765 | knowledge MCP over HTTP: `agent.server`, or `idr.server` for the document tools alone. They're the same slot, so run one of them | `python -m agent.server FOLDER --http` (from `knowledge/`) | `knowledge/agent/server.py`, `knowledge/idr/server.py` | MCP client config |
| 8766 | router demo page | `python -m model_router.demo_web` or `scripts/start-demo.ps1` (from `runtime/`) | `runtime/model_router/demo_web.py`, `runtime/scripts/start-demo.ps1` | browser |
| 8767 | sessions MCP over HTTP | `python -m sessions.server --sessions runs/ --http` (from `knowledge/`) | `knowledge/sessions/server.py` | MCP client config |
| 8768 | hint API | `python -m copilot --sessions runs/ serve` (from `knowledge/`) | `knowledge/copilot/api.py`, `knowledge/copilot/hooks/autodocs-hints.bash`, `knowledge/copilot/hooks/autodocs-hints.zsh` | `AUTODOCS_HINTS_URL` |
| 8769 | Ask AutoDocs MCP over HTTP (loopback only) | `python -m capture.ask_autodocs --http` | `capture/ask_autodocs/server.py` | MCP client config |
| 11434 | Ollama, an alternative local model server (its own default) | `ollama serve` | Ollama | `LOCAL_BASE_URL=http://localhost:11434/v1` |
| 11436 | Jev-compatible classifier (Laya) | `LAYA_PORT=11436 ... laya-serve` or `scripts/start-demo.ps1` | `runtime/model_router/config.py`, `runtime/scripts/start-demo.ps1`, `runtime/scripts/start-local.ps1` | `JEV_BASE_URL` |
| any free | capture daemon | `python -m capture.live start` | `capture/live/daemon.py` binds port 0 and writes the port and a token to its spool folder | the shell hooks read that file |

Picking a port for a new service: take one that isn't in this table, add a row, and set the default in
code. If you leave the row out, or reuse a port that's taken, the test fails.

## Two decisions

**8766: the router demo keeps it, and the hint API moved to 8768.** The hint API and the router demo
page both defaulted to 8766 until KAN-99 (commit `6ff6cc9`, 5 Nov) moved the hint API, its hooks and its
README to 8768. The demo page, its start script and the presentation docs still say 8766, and no other
service uses 8766. No code change was needed. This doc records the result.

**`JEV_BASE_URL` defaults to 11436.** `runtime/model_router/config.py` said 11435, but nothing in the
repo starts a classifier there. Laya is the only local classifier the repo installs, and everything that
runs it uses 11436:
- `scripts/start-demo.ps1` (`LAYA_PORT=11436`),
- `HANDOVER.md` §2,
- `requirements-laya.txt`,
- `runtime/.env.example`, and
- the recorded eval runs in `runtime/eval/results/*.json` (`"base_url": "http://localhost:11436"`).

So the code default moved to 11436, and starting the router without a `.env` now finds the classifier
the docs tell you to start. `model_router/check_calls.py` flags 11436 like 11435 since #66.

The other Jev defaults had to work with Laya too. Checked in Laya's own code (laya 0.4.13 and 0.4.31,
`laya.serve._resolve_model`):
- **`JEV_MODEL=jev-latest` works.** Laya treats a Jev id it doesn't know as "let the router choose" and
  picks a checkpoint itself, falling back to `LAYA_DEFAULT_MODEL` (`english` in the demo). It refuses
  only a path or a Hugging Face id it can't load. So one default serves Laya and hosted Jev.
- **`JEV_COMPRESSION` now defaults to `false`.** Laya has no request decompression, and typesafe-sdk
  zstd-compresses any body of 1 KB or more whenever zstd is available (Python 3.14+, or the sdk's
  `zstd` extra). With the old `true`, every longer classification sent to Laya on Python 3.14 would
  fail and fall back to local. Hosted Jev accepts zstd, so set `JEV_COMPRESSION=true` there.

`JEV_TIMEOUT_S=2.0` and `JEV_MAX_CHARS=8000` are still tuned for hosted Jev. Laya on CPU answers in about
1 s and reads about 512 tokens, so they work but aren't ideal; `runtime/.env.example` has Laya's values.

**Decision D7 (16 Nov, [decisions-2026-11-16.md](decisions-2026-11-16.md)): `JEV_MODEL` and the Laya
demo.** The code defaults stay the hosted-Jev values (root `.env.example`: `# JEV_MODEL=jev-latest`). A
Laya demo must use the values in `runtime/.env.example` (`JEV_MODEL=english`, `JEV_COMPRESSION=false`,
`JEV_MAX_CHARS=1500`). That happens only if `runtime/.env` was copied from `runtime/.env.example`:
`runtime/scripts/start-demo.ps1` sets only the `LAYA_*` variables, and the router reads `runtime/.env`.
No code change. Untested here: nobody on the team can run Laya at the moment.

## Settings

[`.env.example`](../.env.example) lists every environment variable the code reads, grouped by stage,
with the default used when it's unset. The router's own `runtime/.env.example` is still the router's
template. It holds working values for the Laya demo (`JEV_MODEL=english`, `JEV_TIMEOUT_S=10`, ...)
rather than the code defaults.

What the test checks:
1. Every variable the code reads is listed in `.env.example`, and nothing in the file is unused. `docker-compose.yml`
   counts as code: its `${NAME:-default}` reads are scanned like a shell script's (KAN-51). Python is
   read with `ast`: `os.environ.get`, `os.getenv`, `os.environ.setdefault`/`.pop`, `os.environ[...]`,
   `"NAME" in os.environ`, an `*_ENV = "NAME"` constant, and a name held in a constant
   (`NAME = "X"; os.getenv(NAME)`). Shell scripts: `$NAME`, `${NAME}`, `${NAME:-default}` and
   `${NAME:=default}` (upper-case names, minus the shell's own). PowerShell: `$env:NAME` reads, minus the
   ones the script sets itself. Every router `Settings` field (and its alias) counts too.
2. Where the code's default is a literal, the file shows the same value.
3. Every port a service listens on by default, and every port in a default URL, has a row in the table
   above, and that row names the file. A listen default is a `port=<int>` keyword in any call, the
   `default=` of an `add_argument` for `--port` or `-p`, a `(host, <int>)` address given to a
   `*Server(...)` class, a module constant whose name contains `PORT`, or the `else` of an
   `int(sys.argv[1]) if ... else <int>` (port 0, any free port, doesn't count). No two rows share a port. Every file a row names contains its
   port.

Not listed in `.env.example`: variables the OS or shell provides (`HOME`, `SHELL`, `COLUMNS`, `PYTHONPATH`,
...), `DRY_RUN` (read by generated scripts, not by AutoDocs), Laya's own `LAYA_*` settings, which
`scripts/start-demo.ps1` sets, `CAPTURE_DIR` and `CAPTURE_PY`, which `python -m capture.live start`
exports for its own hooks, and the parameters of test harnesses under `evals/install/` (KAN-142's
`clean_install.sh` takes `REPO_URL`, `REF`, `WORK` and `GH_TOKEN`). Those configure the harness, not
AutoDocs, so that folder isn't scanned.
