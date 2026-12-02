# capture/

Group 1 · Capture & Privacy: live capture, file-edit context, scrubbing

**Jira:** KAN-2, KAN-3, KAN-4

**Start from:** Parser 0 ([`models/model_0/scripts/parser_0.py`](https://github.com/CSC392-CSC492-Building-AI-ML-systems/educational-AI-agent/blob/main/models/model_0/scripts/parser_0.py)) in https://github.com/CSC392-CSC492-Building-AI-ML-systems/educational-AI-agent

## What's here

| Path | What | Jira | Design |
|---|---|---|---|
| `scrubbing/` | secrets/PII → consistent placeholders (`<PASSWORD_1>`), planted-secret set (84/84) | KAN-33, KAN-34, KAN-35 | [KAN-4](../docs/KAN-4-scrubbing.md) |
| `fileedit/` | which files a command edits; `file_edit` events with unified diffs (file history across sessions: `get_file_history` in `knowledge/sessions`) | KAN-30, KAN-31 | [KAN-3](../docs/KAN-3-file-edit.md) |
| `live/` | bash/zsh hooks, session recorder, `.cast` importer, capture daemon (live streaming) | KAN-26, KAN-27, KAN-35, KAN-36 | [KAN-2](../docs/KAN-2-live-capture.md) |
| `ask_autodocs/` | MCP server for Claude: how to use autodocs task by task, whether a command's secrets are hidden (the real scrubber), and the repo docs | KAN-161 | [ask-autodocs-mcp](../docs/ask-autodocs-mcp.md) |

```bash
pip install -r capture/requirements.txt && python -m pytest capture
python -m capture.live import old.cast -o old.events.jsonl --source S --consent C --license L
eval "$(python -m capture.live start --dir runs/s1 --source S --consent C --license L)"   # ... work ...
python -m capture.live stop --dir runs/s1
python -m capture.live list [--json]   # sessions in the store (newest first, with their stage) and captures not stopped yet (KAN-166)
python -m capture.scrubbing in.cast -o out.cast --source S --consent C --license L
```

Output follows the shared event format in [`contracts/`](../contracts). Handover: [docs/handover-capture-and-privacy.md](../docs/handover-capture-and-privacy.md).
