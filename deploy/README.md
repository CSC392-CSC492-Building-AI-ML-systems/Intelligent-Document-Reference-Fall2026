# deploy/

The AutoDocs pipeline's long-running services as one docker-compose stack on one machine, so they stay up
without a notebook, a tunnel or anyone's terminal session (objective 4).

**Jira:** [KAN-51](https://alexsworkspace-43428909.atlassian.net/browse/KAN-51) (epic KAN-8). Design:
[docs/KAN-8-model-deployment.md](../docs/KAN-8-model-deployment.md) §3.1 and DEP-5. Ports:
[docs/KAN-133-settings-and-ports.md](../docs/KAN-133-settings-and-ports.md) (PR #79).

| Path | What it is |
|---|---|
| [`../docker-compose.yml`](../docker-compose.yml) | The stack. Run every command from the repo root |
| `Dockerfile` | One image for the Python services: router, dashboard, knowledge MCP |
| `healthcheck.py` | The containers' healthchecks, standard library only (no curl in the image) |
| [`../.dockerignore`](../.dockerignore) | Build context allowlist: no `.env`, `runs/`, weights, `.git` or tests in the image |
| [`../evals/integration/test_compose_file.py`](../evals/integration/test_compose_file.py) | Checks the compose file's rules without Docker; runs in CI |

## Run it

You need Docker with Compose v2.24 or newer (`docker compose version`).

```sh
cp .env.example .env              # optional: router settings, folders; see "Settings" below
mkdir -m 700 -p ~/.config/autodocs  # the dashboard's privacy settings live here, shared with capture
mkdir -m 700 -p ~/.autodocs/sessions # the session store (KAN-124), or set AUTODOCS_SESSIONS
docker compose up -d --build      # build the image and start the stack in the background
docker compose ps                 # every service should reach "healthy"
```

| What | Where (host) | Service |
|---|---|---|
| Dashboard | http://127.0.0.1:8398/ | `dashboard` |
| Model router | http://127.0.0.1:8000 (`ROUTER_URL`'s default, so capture hooks and `RouterClient` find it) | `router` |
| Knowledge MCP | http://127.0.0.1:8765/mcp (streamable HTTP) | `knowledge` |

Use `127.0.0.1`, not `localhost`, if your machine resolves `localhost` to IPv6 first: the ports are published
on IPv4 loopback only.

Stop with `docker compose down` (the volumes stay; `down -v` deletes them). `restart: unless-stopped` brings
every service back after a crash, a reboot or a logout once the Docker daemon starts, until you stop it.
Logs: `docker compose logs -f router`.

Capture still runs on the host, in your shell (`python -m capture.live start ...`): it hooks your terminal,
so it can't run in a container. It reaches the router at 127.0.0.1:8000 as before, and writes finished
sessions to the session store (`$AUTODOCS_SESSIONS`, default `~/.autodocs/sessions`), which the stack mounts
into the dashboard and knowledge: a session captured on the host shows up in both without a restart.

## Services

| Service | Runs | Default | Notes |
|---|---|---|---|
| `pod` | sleeps; owns the shared network namespace and the published ports | on | see Layout |
| `router` | `uvicorn --factory model_router.app:create_app` (KAN-9) | on | `ROUTING_ENABLED=false`, `CLOUD_ALLOWED=false` unless `.env` says otherwise. Decision log in the `router-logs` volume |
| `dashboard` | `python -m web.dashboard` (KAN-111..115) | on | reads the session store, and writes Session review corrections into it (read-write mount); Ask searches the store and the docs folder (keyword search; answers only with `--answers` and a model); writes `privacy.json` to the host's settings folder |
| `knowledge` | `python -m agent.server --http` (KAN-94) | on | indexes the docs folder and the session store (read-only mount); the index is in `knowledge-index`, the embedding model in `model-cache` |
| `model1` | Model 1 server slot (llama.cpp) | **off** (profile `model`) | placeholder until KAN-50, see below |

**What runs where.** The stack runs the router, the dashboard and the knowledge MCP. It does **not** serve a
model: no Model 1 weights exist yet (KAN-50), so `model1` is an off-by-default slot, and without it the router
answers `/health` and refuses chat calls with a clean 502 while knowledge's `ask` falls back to search results.
Not in the stack: the **Model 0** boundary service (port 8081) doesn't exist yet (KAN-50); the **Laya**
routing classifier (11436) is only needed with `ROUTING_ENABLED=true`, and its image (torch, CPU wheels, model
download) is a follow-up; the router demo page, sessions MCP and hint API are developer tools.

## Layout: one network namespace

Every service joins the network namespace of `pod` (`network_mode: service:pod`), like the containers of a
Kubernetes pod. Inside it, services reach each other on `127.0.0.1` at their usual ports, so:

- the dashboard's `ROUTER_URL` stays `http://127.0.0.1:8000`, which its loopback-only check
  (`web/dashboard/router_policy.py`) accepts unchanged;
- the router's `LOCAL_BASE_URL` (127.0.0.1:8080) and `JEV_BASE_URL` (127.0.0.1:11436) defaults point at the
  `model1` and classifier slots, and `config.is_local_url` still sees them as local. KAN-8 §3.1 expected
  service names (`http://model1:8080/v1`) and therefore a change to `is_local_url` agreed with the router's
  owner; this layout doesn't need that change;
- `model1` binds 127.0.0.1 inside the namespace, so the router reaches it and the host doesn't (§3.1: "not
  published").

`pod` publishes 8000, 8398 and 8765, each on the host's `127.0.0.1` only. `pod` only sleeps, so it never
restarts under the others; a restart of `router`, `dashboard` or `knowledge` doesn't touch the namespace.

## Security decisions

- **Loopback only on the host.** Every published port is `127.0.0.1:<port>:<port>`; the test refuses any
  other binding, `network_mode: host`, and `privileged`.
- **`--host 0.0.0.0` only inside a container.** A server bound to 127.0.0.1 in a container can't be reached
  through a published port, so the dashboard and the knowledge server got a `--host` option. Both refuse a
  non-loopback address unless `/.dockerenv` (Docker) or `/run/.containerenv` (Podman) exists, so it can't put
  them on a LAN by accident. Default is still 127.0.0.1.
- **The dashboard's Host/Origin checks are unchanged.** `_allowed_hosts` is still `127.0.0.1`, `localhost`
  and `[::1]` at the server's own port; with a 0.0.0.0 bind a request must still be addressed to a loopback
  name and port 8398 (tested). That is why the host port must equal the container port.
- **The knowledge server keeps DNS-rebinding protection.** The MCP SDK enables it by itself only when bound to
  a loopback name; bound to 0.0.0.0 it would be off. `agent.server` now passes the same loopback rules
  explicitly, whatever the bind address (tested).
- **No secrets in files.** Settings come from the gitignored root `.env` (`env_file`, optional), given only
  to the router; nothing secret-named is set inline (tested). `.dockerignore` keeps every `.env`, `runs/` and
  weights out of the image, so `runtime/.env` is never baked in.
- **Least privilege.** Non-root user (uid 1000), read-only root filesystem with a tmpfs `/tmp`,
  `cap_drop: ALL`, `no-new-privileges`, `init: true`. The session store is read-only for knowledge; the
  dashboard needs it writable for Session review corrections (KAN-112). The docs folder is read-only.
- **One builder, no pulls.** Only `pod` builds `autodocs-app`; the others use `pull_policy: never`, so a
  registry image of the same name can't replace the local build, and parallel builds of one tag can't clash.
- **Healthchecks are loopback only**, never use a proxy, never follow a redirect, and the MCP check closes
  the session it opens.

## Settings

Compose reads the root `.env` for these (all optional; listed in `.env.example` with their defaults, which
`evals/integration/test_settings_and_ports.py` now also checks against `docker-compose.yml`). The ports are
the KAN-133 table's (`docs/KAN-133-settings-and-ports.md`): 8000, 8398 and 8765, nothing new.

| Variable | Default | What |
|---|---|---|
| `AUTODOCS_SESSIONS` | `$HOME/.autodocs/sessions` | the session store (KAN-124), the same setting capture uses; mounted at `/data/sessions` in the dashboard (read-write) and knowledge (read-only), where `AUTODOCS_SESSIONS=/data/sessions` |
| `AUTODOCS_DOCS_DIR` | `./docs` | documents the knowledge endpoint and Ask index (read-only) |
| `AUTODOCS_SETTINGS_DIR` | `$HOME/.config/autodocs` | host folder holding `privacy.json`, which host-side capture reads too |
| `AUTODOCS_EMBEDDER` | `bge-small` | `hash` starts with no download (lexical search only) |
| `AUTODOCS_IMAGE_TAG` | `dev` | tag of the locally built image |
| `MODEL1_IMAGE`, `MODEL1_GGUF` | see compose file | the Model 1 slot (KAN-50) |

The router reads its own settings (`ROUTING_ENABLED`, `CLOUD_ALLOWED`, `LOCAL_MODEL`, `CLOUD_*`, ...) from the
same root `.env`; their meaning is in `runtime/.env.example`. `runtime/.env` is **not** read by the stack.
`DECISION_LOG_PATH` is fixed to the `router-logs` volume. Since #79 every line of `.env.example` is commented
out, so `cp .env.example .env` changes nothing until you uncomment a line.

On Linux, the settings folder and the session store (and the docs folder, for reading) must be accessible to uid 1000,
the image's user. Docker Desktop on macOS and Windows maps ownership itself.

## The Model 1 slot (KAN-50)

`docker compose --profile model up -d` adds `model1`: a llama.cpp server reading
`/models/${MODEL1_GGUF}` from the `models` volume, on 127.0.0.1:8080 inside the namespace, where the router's
default `LOCAL_BASE_URL` already points. It is a **placeholder**: there are no weights yet, the image tag is
not verified, and KAN-50 decides the server (llama.cpp or vLLM), the model, the quantization, the image pin
and how weights reach the volume (KAN-8 §2.3: pulled from Hugging Face with `HF_TOKEN`). Without a model file
it exits and restarts; that is expected.

Until then the router is healthy but `POST /v1/chat/completions` answers 502 (no local model), and the
knowledge `ask` tool falls back to search results ("answered_by: search").

## Verified, and not

Verified (Nov 16, 2026, macOS, Docker Desktop, Compose v5.1.0), with a temporary session store holding one
imported sample session (`python -m capture.live import data/samples/golden/nginx-fix.cast ...`) and
`AUTODOCS_EMBEDDER=hash`:
- `docker compose build` (pip install of capture, runtime and knowledge requirements in the image) and
  `docker compose up -d`: pod, router, dashboard and knowledge all reach `healthy`, with the read-only root
  filesystem.
- From the host through the published ports: dashboard home lists the imported session, its review page
  renders, `/ask?q=nginx` returns results linking into the session; a foreign `Host` gets 421 and a foreign
  `Origin` 403, while `127.0.0.1:8398` and `localhost:8398` are accepted. Router `/health` and `/routing`
  answer 200; `POST /v1/chat/completions` answers 502 "local backend failed" (no model served). Knowledge MCP
  initializes, lists its 9 tools, `search("nginx")` returns the session's commands, `ask` falls back to
  search ("The local model isn't available"), and a foreign `Host` gets 421.
- The dashboard can write the mounted store; knowledge gets "Read-only file system".
- Killing the router's uvicorn: Docker restarts it and it is healthy again within a minute.
- The first build found two problems that static checks missed, both fixed: the dashboard imports
  `understanding/` and `artifacts/` since #71 (now copied, and a test checks every imported repo package is
  in the image), and three services building one tag in parallel failed with "image already exists" (now
  only `pod` builds).

**Not verified:**
- The knowledge service's first-start `bge-small` download inside the container (the run used `hash`).
- Restart after a reboot, and DEP-5 on a second machine or on Linux (uid 1000 ownership).
- The `model1` image tag, and anything that needs Model 1 or Model 0 weights (KAN-50), or Laya (11436).

To check, from a fresh clone:

```sh
docker compose config -q && echo config ok
docker compose up -d --build
docker compose ps                              # pod, router, dashboard, knowledge: "Up ... (healthy)"; knowledge can take minutes the first time
curl -s http://127.0.0.1:8000/health           # {"status":"ok","routing_enabled":false,"cloud_allowed":false,...}
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8398/                          # 200
curl -s -o /dev/null -w '%{http_code}\n' -H 'Host: evil.example' http://127.0.0.1:8398/  # 421
docker compose exec knowledge python /usr/local/bin/autodocs-healthcheck.py mcp http://127.0.0.1:8765/mcp   # ... ok (autodocs)
# crash the router (kill its uvicorn process from inside); the restart policy brings it back
docker compose exec router python -c "import os,signal; [os.kill(int(p), signal.SIGKILL) for p in os.listdir('/proc') if p.isdigit() and int(p) not in (1, os.getpid()) and b'uvicorn' in open(f'/proc/{p}/cmdline','rb').read()]"
sleep 45 && docker compose ps router           # "Up ... (healthy)" again, with a fresh start time
docker compose down
```

If a service exits with "Read-only file system", remove `read_only: true` from `x-app` and report which path
it wrote.
