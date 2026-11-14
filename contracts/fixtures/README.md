# Shared fixtures (KAN-106)

Mock sessions and recorded model replies that every group can test against without real recordings or a model.

| File | What's in it |
|---|---|
| `data/samples/schema_v1_sessions/mock-nginx-port.events.jsonl` | Move nginx to port 8080. A typo (missing `;`) fails `nginx -t`, then gets fixed. Has a config `file_edit` with diffs, mistakes, and a human `correction`. |
| `data/samples/schema_v1_sessions/mock-nginx-port-rerun.events.jsonl` | The same task done cleanly in another session, for merging repeated runs (1.1.10). |
| `data/samples/schema_v1_sessions/mock-python-venv.events.jsonl` | `pip install` blocked by PEP 668, recovered with a venv. |
| `data/samples/schema_v1_sessions/mock-git-conflict.events.jsonl` | `git pull` conflict resolved in vim. |
| `data/samples/schema_v1_sessions/mock-docker-build.events.jsonl` | `docker build` fails on a file-name typo in the Dockerfile, then gets fixed. |
| `data/samples/schema_v1_sessions/mock-resize-htop.events.jsonl` | Terminal resizes around a full-screen program. |
| `data/samples/schema_v1_sessions/model_replies.jsonl` | Recorded `annotate` / `summarize` / `answer` replies, keyed by task + evidence ids. |

All sessions follow event schema v1 (`contracts/events.py`); their annotations are AnnotationStandard v1.0 labels (mistake categories, `depth`). Each session starts on its own day, so cross-session histories have a real order. Identifiers are already placeholders (`<USER_1>`, `<HOST_1>`), as if scrubbed.

```python
from contracts.fixtures import load_sessions, ReplayModel
sessions = load_sessions()                 # {session_id: (header, events)}
model = ReplayModel()
model.complete("annotate", ["mock-docker-build#c2"])   # recorded JSON reply, KeyError if none
```

To change a fixture, edit `contracts/fixtures/build.py`, then run `python -m contracts.fixtures build`. `contracts/fixtures/tests/test_contract_fixtures.py` fails if the committed files are stale.
