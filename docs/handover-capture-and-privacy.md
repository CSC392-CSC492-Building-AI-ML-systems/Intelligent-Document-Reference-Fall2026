# Handover: capture, file edits and scrubbing (Group 1)

Covers [KAN-2](https://alexsworkspace-43428909.atlassian.net/browse/KAN-2) live capture, [KAN-3](https://alexsworkspace-43428909.atlassian.net/browse/KAN-3) file-edit context and [KAN-4](https://alexsworkspace-43428909.atlassian.net/browse/KAN-4) scrubbing. Handover tickets: KAN-28 (capture) and KAN-32 (file edits).
Audience: someone who didn't build this and has to run, fix or extend it.

## 1. Setup (5 minutes)

```bash
git clone https://github.com/pyturtle/autodocs && cd autodocs
python3 --version            # 3.11+ (the repo README); CI runs 3.11 and 3.12
pip install pytest "pydantic>=2.7" jsonschema   # test-only: the cross-group checks load Group 2's schema and Group 6's loader
python -m pytest -q capture contracts understanding/modelio understanding/streaming understanding/procedures \
    understanding/review understanding/interview artifacts evals web   # this pipeline's tests (plain `pytest` also collects other groups' tests, which need their own requirements)
```

* **No runtime dependencies.** The pipeline uses the Python standard library. Optional external tools: `asciinema` (to record output alongside the hooks, used by `python -m capture.live record`), `bash` or `zsh`, and `patch`.
* **Line endings:** `.gitattributes` forces LF for the hook scripts, `.cast` and `.jsonl` files. If a hook fails on Linux with `$'\r': command not found`, the checkout ignored it. Run `git add --renormalize .`.

## 2. Daily use

| Task | Command |
|---|---|
| Record a new session (hooks + asciinema) | `python -m capture.live record --dir runs/s1 --source <machine> --consent recorded-by-owner --license CC-BY-SA-4.0` |
| Hooks only, in the current shell | `eval "$(python -m capture.live start --dir runs/s1 --source … --consent … --license …)"`, then work, then `python -m capture.live stop --dir runs/s1`. Runs the in-memory capture daemon; add `--annotate rules` to tag events as they stream. |
| Delete a crashed capture's raw data | `python -m capture.live purge --dir runs/s1` |
| Convert an old recording | `python -m capture.live import old.cast -o old.events.jsonl --cast-out old.clean.cast --source … --consent … --license …` |
| Scrub a cast without converting it | `python -m capture.scrubbing in.cast -o out.cast --source … --consent … --license …` |
| Check files against the schema | `python -m capture.live validate runs/*/session.events.jsonl` |
| Always scrub customer or project names | the dashboard's Privacy page, or `~/.config/autodocs/privacy.json` → `extra_terms` (also `--term NAME` per run) |

**What ends up on disk:** `session.events.jsonl` (schema v1, including annotations and corrections made while it ran), `session.cast` (scrubbed) and `live.events.jsonl` (the scrubbed live stream). All carry `provenance` and `redaction`. No raw data stays behind after `stop`; if it can't be deleted, `stop` says which files and exits 1.

## 3. How it fits together

```
shell hooks (bash DEBUG trap / zsh preexec+precmd)
   └─ python -m capture.live hook pre|post ──► capture daemon on 127.0.0.1 (state + PlaceholderMap in memory)
                                                 └─ each closed command scrubbed ──► live.events.jsonl
                                     (--spool or no daemon: .spool/state.json instead, 0700, raw, deleted at stop)
asciinema rec --stdin ─────────────────► .spool/raw.cast   (raw, deleted at stop)
python -m capture.live stop
   └─ one PlaceholderMap: scrub cast → commands/cwds → outputs (from cast) → file_edit diffs
      └─ session.events.jsonl (+ live annotations/corrections) + session.cast
```

| Module | Responsibility | Where to start reading |
|---|---|---|
| `capture/scrubbing/` | find secrets/PII, assign `<KIND_n>` placeholders, rewrite casts | `capture/scrubbing/core.py` (`Scrubber`), `capture/scrubbing/detect.py` (detectors), `capture/scrubbing/cast.py` |
| `capture/fileedit/` | which files a command edits; before/after snapshots; diffs (cross-session history is `get_file_history` in `knowledge/sessions/tools.py`, KAN-141) | `capture/fileedit/detect.py` (`targets_for_command`), `capture/fileedit/snapshot.py` |
| `capture/live/` | hooks, the capture daemon, stop-time scrubbing, importer | `capture/live/daemon.py`, `capture/live/session.py`, `capture/live/importer.py` |
| `contracts/` | the schema everything writes | `contracts/events.py` |

## 4. Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| Hook prints nothing and no events are recorded | `CAPTURE_DIR`/`CAPTURE_PY` aren't set in that shell (use `eval "$(… start …)"`, not `start` alone), or `PYTHONPATH` doesn't include the repo. Run `"$CAPTURE_PY" -m capture.live hook post --dir "$CAPTURE_DIR"` by hand; errors print their type only. |
| `a capture is already running` | A previous session crashed. Run `python -m capture.live stop --dir <dir>` to scrub and finish it (a cast cut off mid-line is fine). If you don't need the session, `python -m capture.live purge --dir <dir>` deletes the raw data. |
| Every command is recorded twice, or empty Enter creates events | Another tool replaced or wraps the bash `DEBUG` trap in a way the hook doesn't expect. The hook joins bash-preexec's `preexec_functions`/`precmd_functions` when bash-preexec is loaded first, and otherwise keeps any DEBUG trap already set (KAN-135, `evals/integration/test_hooks_together.py`). Load the other tool first, or move it to bash-preexec's hook arrays. |
| A command is missing from the session | Not recorded on purpose: a line typed with a leading space, and (bash) a line history didn't keep: `set +o history`, a `HISTIGNORE` match, or a repeated subshell `( … )` under `ignoredups`. Repeated ordinary commands under `ignoredups`/`ignoreboth` and subshells are recorded. Without bash-preexec the bash DEBUG trap is installed at the first prompt after `start` and runs any DEBUG trap set before it; one set later replaces it. |
| Imported cast has 0 commands | The prompt shape isn't recognised. Pass `--prompt '^(?P<p>your-prompt-regex )'`. |
| A secret survived scrubbing | **Add it to the planted set first** (`capture/scrubbing/planted_set.py`) or as a regression in `capture/scrubbing/tests/test_scrubber.py`, watch the test fail, then fix the detector, and bump `REDACTION_VERSION` in `capture/scrubbing/core.py`. Recordings with an older version should be re-scrubbed (re-scrubbing is a no-op on what's already replaced). |
| `file_edit` missing for an edit | See the supported tools in `docs/KAN-3-file-edit.md` §3. Programs that write files themselves (`make`, IDEs) and remote edits over ssh aren't detected in v1. |

## 5. Tests that guard this area

| Test | Guards |
|---|---|
| `capture/scrubbing/tests/test_planted_secrets.py` | scrubber recall 84/84, no over-scrubbing (A1–A7) |
| `capture/live/tests/test_privacy_pipeline.py` | planted secrets never reach stored files or logs, through import **and** live capture |
| `capture/fileedit/tests/test_file_edit_acceptance.py`, `capture/fileedit/tests/test_file_edit_snapshots.py` | command parsing (Part A), end-to-end edit scenarios (Part B) |
| `capture/live/tests/test_capture.py` | importer, session flow, suspended editors, a **real interactive bash run** of the hooks |
| `contracts/tests/test_contracts.py` | output stays valid on broken recordings |
| `contracts/tests/test_cross_group.py`, `contracts/tests/test_annotation_v1.py` | Group 2's AnnotationStandard schema and Group 6's loader accept what we write |
| `capture/live/tests/test_daemon.py` | live streaming, split secrets, crash recovery, nothing lost at stop |
| `evals/golden/test_golden.py` | the whole pipeline on three sessions, including Group 6's search |

## 6. Open issues (what's not done)

1. **Real recordings (KAN-28, KAN-32):** everything has been tested on synthetic recordings only. The integration checks on the mentors' real DocStream recordings still need running. Permission to use those recordings is given (KAN-101, 3 Dec 2026); they stay under `data/private/`, out of git. Expect prompt-shape misses in the importer; see the `--prompt` row above.
2. **zsh hooks:** `test_zsh_hooks_end_to_end` runs in CI (`.github/workflows/ci.yml` installs zsh) and skips on machines without zsh.
3. **Raw data after a crash.** By default the capture daemon keeps state in memory, so between hooks only asciinema's `raw.cast` is on disk (it has to be). A crash leaves that, and in `--spool` mode `.spool/state.json`, until `stop` or `purge`. The daemon's one limit: a value recognised as secret only later (for example typed in a command, then entered at a password prompt) can't be pulled back from events already streamed; the final files are re-scrubbed. `.gitignore` doesn't ignore capture directories yet (see `docs/KAN-2-live-capture.md`).
4. **Remote edits** (`ssh` then vim on the server) aren't captured. The options are in `docs/KAN-3-file-edit.md` §9.
5. **Full-screen programs:** since KAN-146 (PR #68) the scrubber renders the alternate screen (vim, less, htop) with a terminal emulator and scans it after every redraw (`docs/KAN-4-scrubbing.md` §2). What is still not covered: cursor-drawn output on the normal screen, a secret drawn and erased within one event, and the keystroke (`i`) events of a value typed into vim in pieces (`docs/KAN-4-scrubbing.md` §6, item 2).
6. **Team decisions still pending:** the list in `docs/KAN-4-scrubbing.md` §7 (private IP ranges, the domain allowlist, consistency across recordings, the consent and license vocabulary).
