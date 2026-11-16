# End-to-end suite (KAN-22)

The definition of "works" (handoff §6A): each test runs the real CLIs as subprocesses, the way a user types
them, and checks what they leave behind. No mocks except the model: there is none, `ROUTER_URL` points at a
closed port.

## Run it

```bash
.venv/bin/python -m pytest -m e2e evals/e2e        # this suite only (about 20-40 s)
.venv/bin/python -m pytest evals                  # CI's `tests (evals)` job, which includes it
```

Needs bash. The zsh case skips where zsh isn't installed, and the pty tests skip on Windows. Nothing reaches
the network, and nothing touches your own `~/.autodocs`: every test gets its own temp `HOME`,
`$AUTODOCS_SESSIONS` (the store, which the CLIs must create) and working folder, with the proxy variables
removed and no `PYTHONPATH`. Every subprocess has a timeout, and waits are on conditions (a prompt on the pty,
a line in a log, a search result), not sleeps.

## What each test proves

| Test | Handoff §7 | Proves |
|---|---|---|
| `test_e2e_install_path.py` | 1 | The README path: `capture.live import` puts the golden nginx recording in the store; `sessions.tools search "nginx -t"` run from `knowledge/` finds it with no `--sessions`; `artifacts.generate script` writes a script that passes `bash -n` and runs end to end under `DRY_RUN=1`. |
| `test_e2e_live_capture.py` (bash, zsh) | 2 | `capture.live start` starts the daemon; a real interactive shell on a pty loads what it printed and runs `echo hi`, `export API_TOKEN=<planted>`, `ls`, an echo of the planted value, a failure, a pty resize (TIOCSWINSZ, so the shell gets SIGWINCH), `clear`, `make -n \|\| true`, `exit`. `capture.live stop` leaves exactly one valid session in the store, removes the capture folder, stops the daemon; every command is there in order with its exit code and output, the resize is an event and the shell saw the new size, the streaming annotator tagged it, and the planted value is in no file. |
| `test_e2e_review_round_trip.py` | 3 | `understanding.review correct` on a live capture's first annotation renames the post-mortem's incident (`artifacts.postmortem`, newest session) and makes `sessions.tools search` find the session by the corrected goal's words; the correction is in the file with its author. |
| `test_e2e_postmortem_trainrec.py` | 4 | With an import and then a live capture in the store, `artifacts.postmortem` (no argument) reports the newest session's failure with citations, and `artifacts.trainrec export` writes non-empty valid JSON lines from the store; the planted value is in neither. |
| `test_e2e_knowledge_server.py` | 6 (KAN-136) | `sessions.server --http --port 0` (default store) answers a real MCP client; a recording imported while it runs is found by the same process, without a restart. |
| `test_e2e_demo.py` | 7 | `python -m evals.demo --out <tmp>` exits 0 with no failed step (B3 skips without a model). |
| `test_e2e_dashboard.py` | 5 (KAN-143) | `python -u -m web.dashboard --port 0` on a live capture's store, driven over HTTP (no proxy, no redirects followed): Sessions home links the session; Session review's correction form, posted like a browser (all its fields, the page's CSRF token, same Host and Origin), answers 303 to the same step, appends exactly one `correction` line to the session file (the old lines untouched; a wrong Origin or token is 403 and writes nothing) and shows the goal as "corrected" on reload; Generate previews and downloads the post-mortem (200, `text/markdown`, attachment) named after the corrected goal; Ask for a word one step printed cites that command first, and its link opens Session review with that step in the detail pane. The planted value is in no page served and no file. |

## How the live capture is driven

`conftest.py` (`E2E.live_capture`) forks a pty, starts the shell with an rc file made of exactly what
`capture.live start` printed plus a recognisable prompt, types each line and waits for the next prompt after
its echo. The test is the terminal emulator, so it also plays asciinema's part: it writes what the pty shows,
plus an `r` event for the resize, to the raw `.cast` path that `start` names for asciinema, as
`capture.live record` would (asciinema is not a dependency of the repo). If anything fails before `stop`
finishes, the daemon is killed and the capture folder purged.

Planted secrets are made at run time (`planted_secret()`); never commit a token-looking literal here.
