# TA guide: ask Claude or ChatGPT about AutoDocs

The repo contains an MCP server, `ask-autodocs`, that lets an AI assistant answer questions about this project from its own manual (the READMEs and everything in `docs/`) and from the real secret scrubber. It runs on your computer. It needs no account with us, no API key and no model download, and all its tools are read-only.

Setup takes about 5 minutes. Do step 1, then **one** of steps 2A to 2D.

| You use | Do | Works on |
|---|---|---|
| Claude Code (terminal) | [2A](#2a-claude-code) | macOS, Linux, Windows |
| Claude desktop app | [2B](#2b-claude-desktop-app) | macOS, Windows |
| ChatGPT account, through Codex or the ChatGPT desktop app | [2C](#2c-chatgpt-codex-cli-or-the-desktop-app) | macOS, Linux, Windows |
| chatgpt.com in a browser | [2D](#2d-chatgptcom-in-a-browser) | Harder: needs a tunnel and account permissions. Use 2C if you can |

claude.ai in a browser also cannot start a program on your computer. Use 2A or 2B.

## 1. Get the code and install

You need git and Python 3.11 or newer (3.12 is what we tested).

macOS, Linux or WSL:

```bash
git clone https://github.com/CSC392-CSC492-Building-AI-ML-systems/Intelligent-Document-Reference-Fall2026.git autodocs
cd autodocs
python3.12 -m venv .venv
.venv/bin/pip install -r capture/requirements.txt "mcp>=2.3,<3"
```

Windows (PowerShell):

```powershell
git clone https://github.com/CSC392-CSC492-Building-AI-ML-systems/Intelligent-Document-Reference-Fall2026.git autodocs
cd autodocs
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r capture/requirements.txt "mcp>=2.3,<3"
```

This is all the MCP server needs. To run the whole project, use the install in the [README](../README.md#install) instead; the MCP server works from that venv too.

Check that the server loads (run from the `autodocs` folder):

```bash
.venv/bin/python -m capture.ask_autodocs --help
```

```powershell
.venv\Scripts\python -m capture.ask_autodocs --help
```

It should print a usage message. You do not need to start the server: in 2A to 2C the assistant starts and stops it.

## 2A. Claude Code

From the `autodocs` folder. macOS, Linux or WSL:

```bash
claude mcp add autodocs --env PYTHONPATH="$PWD" -- "$PWD/.venv/bin/python" -m capture.ask_autodocs
claude mcp list
```

Windows PowerShell:

```powershell
claude mcp add autodocs --env "PYTHONPATH=$PWD" -- "$PWD\.venv\Scripts\python.exe" -m capture.ask_autodocs
claude mcp list
```

The list should show `autodocs ... Connected`. Then run `claude` in that same folder, and type `/mcp` to see the server. Keep the name (`autodocs`) before `--env`: `--env` takes every value after it.

By default the entry applies to this folder only. Add `--scope user` right after the name to have it in every folder.

## 2B. Claude desktop app

1. Open Settings > Developer > Edit Config. This opens `claude_desktop_config.json`.
2. Add the server, with the full path to your clone. If the file already has `mcpServers`, add only the `autodocs` entry inside it.

macOS:

```json
{
  "mcpServers": {
    "autodocs": {
      "command": "/Users/YOU/autodocs/.venv/bin/python",
      "args": ["-m", "capture.ask_autodocs"],
      "env": {"PYTHONPATH": "/Users/YOU/autodocs"}
    }
  }
}
```

Windows (forward slashes are fine, and avoid escaping):

```json
{
  "mcpServers": {
    "autodocs": {
      "command": "C:/Users/YOU/autodocs/.venv/Scripts/python.exe",
      "args": ["-m", "capture.ask_autodocs"],
      "env": {"PYTHONPATH": "C:/Users/YOU/autodocs"}
    }
  }
}
```

3. Quit the app completely (not just the window) and open it again. `autodocs` should be in the list of connectors or tools for a new chat.

## 2C. ChatGPT: Codex CLI or the desktop app

Both run local MCP servers and share one config file, `~/.codex/config.toml`, so either option below sets up the other. Sign in with your ChatGPT account.

**Codex CLI**, from the `autodocs` folder. macOS, Linux or WSL:

```bash
codex mcp add autodocs --env PYTHONPATH="$PWD" -- "$PWD/.venv/bin/python" -m capture.ask_autodocs
codex mcp list
```

Windows PowerShell:

```powershell
codex mcp add autodocs --env "PYTHONPATH=$PWD" -- "$PWD\.venv\Scripts\python.exe" -m capture.ask_autodocs
codex mcp list
```

Then run `codex` and ask a question.

**ChatGPT desktop app**: Settings > MCP servers > Add server, choose **STDIO**, and enter:

| Field | Value |
|---|---|
| Name | `autodocs` |
| Command | `/full/path/to/autodocs/.venv/bin/python` (Windows: `C:\full\path\to\autodocs\.venv\Scripts\python.exe`) |
| Arguments | `-m` and `capture.ask_autodocs` |
| Environment variable | `PYTHONPATH` = `/full/path/to/autodocs` |

Save, then select Restart. Type `/mcp` in the composer to see the server. Field labels may differ between app versions. ([OpenAI's instructions](https://learn.chatgpt.com/docs/extend/mcp))

## 2D. chatgpt.com in a browser

ChatGPT in a browser cannot reach a server on your computer directly. OpenAI's way to connect one is [Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels). You need an OpenAI Platform organization where you can create tunnels, an API key for the tunnel client, and an account or workspace allowed to add custom MCP servers. Which plans can do this is in [OpenAI's help page](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt).

1. Create a tunnel in the Platform tunnel settings, linked to your ChatGPT workspace, and note its `tunnel_id`.
2. Install [`tunnel-client`](https://github.com/openai/tunnel-client/releases). From the `autodocs` folder:

```bash
export CONTROL_PLANE_API_KEY="sk-..."      # your own key; keep it out of files
export PYTHONPATH="$PWD"
tunnel-client init --sample sample_mcp_stdio_local --profile autodocs --tunnel-id tunnel_YOUR_ID --mcp-command "$PWD/.venv/bin/python -m capture.ask_autodocs"
tunnel-client doctor --profile autodocs --explain
tunnel-client run --profile autodocs       # leave it running
```

3. On chatgpt.com: Plugins > plus button > Add custom MCP server. Choose **Tunnel** under Connection, pick the tunnel, choose no authentication, accept the warning, and select Create as a plugin.
4. Install the plugin, start a new chat, type `@` and select it.

Do not put `python -m capture.ask_autodocs --http` behind a public tunnel such as ngrok. It has no login, and it refuses requests addressed to any name but this machine (HTTP 421).

## 3. Try it

Paste these one at a time. If the assistant answers from general knowledge, start the question with "Using the autodocs MCP".

| Ask | Tool it should call |
|---|---|
| What does AutoDocs do, and what is the flow from a recording to a document? | `project_guide` |
| Walk me through trying it on the bundled sample. | `project_guide` |
| How do I open the dashboard with the sample sessions? | `project_guide` |
| If I run `DB_PASSWORD=fakePw7731 ./run.sh`, will the recording hide the password? | `check_command`: should say yes, it becomes `<PASSWORD_1>` |
| If I run `./deploy summer2024`, is the value hidden? | `check_command`: finds nothing. This is a documented gap |
| What does the scrubber miss? | `list_rules` |
| Show me how one scrubber rule works, with its code. | `explain_rule` |
| How does the model router decide between local and cloud? | `search_docs`, `read_doc` |
| How is Model 0 evaluated, and what are its limits? | `search_docs`, `read_doc` |
| What was not finished? | `read_doc` on `docs/handover/M4-package.md` |
| Which ports does the system use? | `search_docs` on `docs/KAN-133-settings-and-ports.md` |

Use made-up passwords only. What you type goes to the assistant's provider like any other chat.

## 4. What it can and cannot answer

| Can | Cannot |
|---|---|
| How to install, run, record, generate, search, deploy and test, with the exact commands | Run any of those for you |
| How a part works and why, from the design docs, citing the file | Read source code, except the scrubber rules through `explain_rule` |
| Whether a secret would be hidden, by running the real scrubber | Prove a secret is safe: "nothing found" is not proof |
| Known gaps and results, as the docs state them | Read git history or Jira, so not who wrote what |

For source code and contributions, open Claude Code or Codex inside the clone. It can read the files and run `git log` itself, next to the MCP server.

Each call adds a line to `~/.autodocs/mcp/audit.log` on your computer with the tool name, time, outcome and size, plus any error message, never the arguments. All tools: [ask-autodocs-mcp.md](ask-autodocs-mcp.md).

## 5. If it does not work

| You see | Do |
|---|---|
| `No module named capture` | `PYTHONPATH` is missing or wrong. It must be the full path of the clone |
| `No module named mcp` or `pyte` | The command is not the venv's Python, or step 1's install did not finish |
| `Invalid environment variable format: autodocs` | The server name came after `--env`. Put it before, as in 2A |
| `autodocs` already exists | `claude mcp remove autodocs` or `codex mcp remove autodocs`, then add again |
| Listed but failed to connect | Run the `--help` check from step 1 and read the error |
| Desktop app does not show it | Check the JSON for a missing comma, use full paths, quit and reopen the app |
| `Too many calls` | More than 60 calls in a minute. Wait a minute |
| Assistant does not use the tools | Name them: "Using the autodocs MCP, ..." |

To remove it: `claude mcp remove autodocs`, `codex mcp remove autodocs`, or delete the entry from the desktop config. Then delete the clone.

## What was tested

On 2 Dec 2026, on Windows 11 with Python 3.12: the server over stdio (all 8 tools listed, calls answered), Claude Code 2.1.335 and Codex CLI 0.169.1 each answering real questions through it, and the HTTP server refusing a foreign host. Not tested: the Claude desktop app, the ChatGPT desktop app and the 2D tunnel. Those steps follow our existing doc and OpenAI's pages as of that date.
