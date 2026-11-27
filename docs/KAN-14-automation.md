# Automation scripts and Dockerfiles from recorded sessions

Jira: canonical procedures feed generation [KAN-47](https://alexsworkspace-43428909.atlassian.net/browse/KAN-47) · automation scripts from `file_edit` + procedures [KAN-75](https://alexsworkspace-43428909.atlassian.net/browse/KAN-75)
Code: [`artifacts/generate/`](../artifacts/generate) · Tests: [`artifacts/generate/tests/test_generate.py`](../artifacts/generate/tests/test_generate.py)
Related, not done here: recovering the old Model 2 / Dockerizer (KAN-73), session → Dockerfile with that model on approved data (KAN-74), and the full sandbox build suite (KAN-76).

## What it does

```bash
python -m artifacts.generate script     data/samples/schema_v1_sessions/mock-nginx-port*.events.jsonl -o fix-nginx.sh
python -m artifacts.generate dockerfile data/samples/schema_v1_sessions/mock-python-venv.events.jsonl --base python:3.12-slim
```

Without `--base`, the Dockerfile starts from the system the session ran on, read from the first package manager its steps use: `apk` gives `alpine:3.20` (with bash installed first, since Alpine has none), `apt`/`apt-get`/`dpkg` `ubuntu:24.04`, `dnf`/`yum` `fedora:40`, `pacman` `archlinux:latest`, `zypper` `opensuse/leap:15.6`, and none of them `ubuntu:24.04` (KAN-158). `patch`, needed for file edits, is installed with the same system's tool; with `--base`, the system is read from the image's name and tag (`python:3.12-alpine` and `node:20-alpine` are Alpine, `python:3.12-slim` is Debian). A `yum` session gets Fedora, which may differ from the CentOS or RHEL it ran on.

1. The sessions are merged into a canonical procedure ([procedures.md](KAN-7-procedures.md)). Failed steps and diagnostics are already gone.
2. The procedure is rendered with **deterministic templates, no model**. Every line comes from a step that succeeded in a recording, and every step is commented with its evidence ids.
3. **Imported recordings have no exit statuses** (KAN-158). Whether a step worked is then read from its output by the rule tagger: an error word on its own (`error:`, `failed`, `Permission denied`; not `lib/error.o`, `-Werror` or `0 failed`) or a rejected argument (`unrecognized option`, `Try '... --help'`, but not on a warning line such as autoconf's `WARNING: unrecognized options`) makes it a failure, which never reaches a script. So does a short answer that starts with its own `usage:` line, unless help was asked for (`-h`, `--help`, `-help`, `--help=…`) or the command only shows a file (`cat README.md`). A step with no exit status gets `(result read from its output)` on its comment line, or `(result unknown: no exit status or output)` when there was nothing to read, and the script and Dockerfile say how many steps that is at the top. Check those steps before running.
4. A command repeated with nothing kept in between (only looking around, or a failure) is written once, citing every run, unless it writes a file (two `echo … >> ~/.bashrc` stay two). A repeat with a real step in between stays: `apt install nodejs` again after adding a repository upgrades it.

## Safety rules for generated code

| Rule | How |
|---|---|
| Stop on the first error | `set -euo pipefail` (script) · `SHELL ["/bin/bash", "-euo", "pipefail", "-c"]` (Dockerfile) |
| See before you run | `DRY_RUN=1 bash script.sh` prints every step, including patches and `cd`, and changes nothing |
| Recorded text never becomes code | Titles, summaries, evidence ids and commented-out commands are written one `#` per line with control characters removed, so a newline in a summary can't start a command. Each command is passed to `eval` as one single-quoted string, exactly as recorded. |
| Never guess scrubbed values | `<HOST_1>` becomes `${HOST_1}`. The script refuses to start until it is set, and the Dockerfile declares an `ARG`. The reference is always double-quoted (also inside the recorded `'...'` quotes) and expands once, inside `eval`, so for the shell running the step a supplied value is data: `$(...)`, backticks or `;` in a password stay text. Two things parse a value again, whatever the quoting, and a step that does either is not automated: it becomes a comment to do by hand (script and Dockerfile). (1) Arithmetic: bash evaluates a value used in `declare -i`, `$((...))`, `let`, `[[ ... -eq ... ]]`, an array subscript or `${v:offset}` as an expression, so `a[$(cmd)]` would run `cmd`. (2) A command that parses its arguments as code: `eval`, `source`/`.`, a nested shell (`bash -c`, `sh -c`, `xargs sh -c`, `su -c`, `$SHELL -c`), `trap`, `alias`, `awk`, `sed`, or an interpreter's `-c`/`-e` (`python -c`, `perl -e`, ...). An integer variable set up by an earlier step can't be seen in a step's text, so before any step the script (and the Dockerfile's first `RUN`) also refuses a value that contains `[` together with `$(`, `${` or a backtick. A script that evals its own arguments can't be seen from the recorded command either; values reach it as data, and what it does with them is up to that script. |
| Secrets aren't logged | The step log prints the command as recorded, with `${PASSWORD_1}` unexpanded, in both normal and dry runs. |
| Interactive programs aren't automated | `vim`, `less`, `htop`, `ssh`, … become `# interactive, not automated: …`. So do programs that ask the person something (`passwd`, `su`, `visudo`, `ftp`, `telnet`, Alpine's `setup-*`, `crontab -e`, `git commit` with no message, `git rebase -i`, `git add -p`) and read-eval-print programs started with nothing to run (`bc`, `bc -l`, `python3`, `node`, `guile`, `irb`, `sqlite3 app.db`); `python3 app.py`, `bc < calc.bc` and `node --version` still run (KAN-158). |
| Edits are patches, not overwrites | The recorded unified diff is first applied with `patch --dry-run --fuzz=0`; if it doesn't apply, or patch reports an offset or fuzz (context lines differ, or the hunk would land on another line), the script stops **before changing anything**. Only then is it applied for real. This checks every hunk's context and position, not the whole file (we record diffs, not full files). `$` and backticks in the file stay literal. |
| Steps share state like a terminal | Script steps run with `eval` in one shell, so `source .venv/bin/activate`, `export` and `cd` carry forward. In a Dockerfile, venv activation becomes `ENV VIRTUAL_ENV/PATH` and `export` becomes `ENV`. |
| Containers aren't machines | `systemctl`, `service`, `docker`, … are commented out in Dockerfiles. Checks against `localhost` are left as comments. `sudo` is dropped together with its options; `sudo -u postgres cmd` becomes `USER postgres` / `RUN cmd` / `USER root`; sudo options a build can't reproduce (`-i`, `-A`, unknown ones) leave the step as a comment. A multi-line command becomes a comment. |
| Refuse unscrubbed input | The CLI exits 1 for a session with no `redaction` block. |

## Tests

* Scripts from every fixture pass `bash -n`.
* **A real run in a sandbox directory:** a generated script patches a config file (with `$5` and backticks in it), exports a variable, `cd`s into a new directory and writes a file. All of these effects are checked.
* `DRY_RUN=1` changes nothing. A missing variable stops the script with a clear message. A drifted file, a file whose context differs by one line, or one where the hunk moved makes the script stop with the file unchanged.
* **Hostile input, run in real bash:** a newline in a summary, title, evidence id or interactive command never executes (also under `DRY_RUN=1`); supplied values with `$(...)`, backticks, `;`, newlines and quotes are written as data in three quoting styles; a supplied password never appears in the log.
* Dockerfile rules: venv → `ENV`, no `RUN source`, no docker-in-docker, systemctl commented out, `ARG` for placeholders. A file edit becomes two `RUN` steps: the diff is written to a file, then applied with the same dry-run / no-offset / no-fuzz check as the script, with the directory as a quoted shell word (a recorded folder name can't add commands).

### Sandbox (KAN-76, `artifacts/generate/tests/test_sandbox.py`, skipped without Docker)

* A generated **Dockerfile is built** (BuildKit heredoc patches included) and **run** with `--network none --read-only --cap-drop ALL --security-opt no-new-privileges --memory 256m --pids-limit 128`. The test checks that the patch applied literally (`$5` and backticks intact) and that `ENV`/`WORKDIR` from `export`/`cd` took effect.
* A generated **script runs** as an unprivileged user in a throwaway container with no network, against a mounted copy of the project.
* The project context is copied **before** the first step (fixed: a procedure that started with an edit used to patch a file that wasn't there yet).
* The build may fetch the base image and `patch`. With no network the tests skip instead of failing. Test images are removed afterwards.
