# SYNTHETIC_sessions_v1: scripted working sessions with their event starts written in (synthetic)

**Nobody typed these sessions.** A script typed them into real shells in a container, as user `dev` on host
`devbox`, in a throwaway home folder holding the same small made-up project as
[SYNTHETIC_steps_v1](../SYNTHETIC_steps_v1/README.md). There are no real hosts, users, keys or passwords: `buildhost`
and `web1` are folders, `ssh`, `sudo`, `apk`, `make`, `systemctl` and `greet` are stand-ins (below), and the sudo
password `tide-pool-42` is made up.

## Why it exists

The step and screen sets check one reading at a time: is this typed line a command, what was done inside vim. The
mentors' labelled recordings check Model 0 from end to end (find the steps, then say which starts a new event), but
the rules were written while reading them, so they are no longer a blind check. These sessions are: every event
start was written into the script on 2026-11-30, before anything was recorded, and the recordings were scored once
before anything was changed.

## What is in it

`held_out/`: 24 recordings, 8 sessions each typed into bash 5.0, bash 5.2 and zsh, in prompt themes no reader was
shaped on. 10,609 chunks.

| In the truth | Count |
|---|---|
| Steps | 309: 237 lines the shell hooks ran, 63 lines typed at a shell on another host, 9 Ctrl-D presses leaving that shell |
| Step-group starts (`T` or `s`) | 210 |
| Task starts (`T`) | 54 |
| Lines and keys typed into programs (vim, nano, less, man, the Python REPL, sudo's password, `cat`) | 60 |

Each recording is a `.cast` and a `.truth.json`, named `<session>-<shell>-<prompt theme>`, as in the step set, with
two more fields on a row:

| In `.truth.json` | Meaning |
|---|---|
| `mark` | from the script: `T` a task starts at this line, `s` a step group starts, absent for neither |
| `ended_with` | `enter`, `ctrl-c`, `ctrl-d` or `other` (a key with no Enter, such as `q` in a pager) |

The marks follow [`runtime/model0/GROUP_LABEL_RULES.md`](../../../runtime/model0/GROUP_LABEL_RULES.md), with one rule
added for what the mentors' recordings showed: leaving a host with Ctrl-D is a step group of its own. One person's
reading (Claude's), not the mentors': the same caveat as the two-level labels.

## Sessions

| Session | What it has |
|---|---|
| `build_from_source` | unpack a source package; configure fails for want of a library; `apk add` refused, then with sudo (password asked); build, test, install refused then with sudo; check the result |
| `remote_config_fix` | ssh to `buildhost`: read a log, edit a config in vim, restart with sudo, check, leave with Ctrl-D; note the change in git at home |
| `history_day` | short jobs run again from history: Ctrl-R, the Up arrow, a recalled line edited |
| `logs_and_manuals` | grep across logs, a search in less, a search in `man nano`, `sed` and `awk` |
| `python_venv` | a virtual environment (the prompt grows a prefix), the Python REPL, an edit in nano |
| `two_hosts` | `web1`: a batch of deletions, left with Ctrl-D; `buildhost`: left with `exit` |
| `git_branch` | a branch, an edit in vim, a diff, a merge, a push with nowhere to go |
| `nested_shells_left` | shells started inside the session, left with Ctrl-D and with `exit`; Ctrl-D ending `cat` |

The stand-ins (`runtime/eval/step_set/session_scenarios.py`, installed by `tools/fakes.sh` before recording): `ssh
HOST` prints a login banner, runs busybox `sh` with the host's prompt in the host's folder, then prints `logout` and
`Connection to HOST closed.`; `sudo` asks for the password once per host with echo off, then runs the command;
`apk add` needs sudo; `make` prints compile and test lines and `make install` needs sudo.

## First score, and what changed after it

`python -m model0.sessions ../data/samples/SYNTHETIC_sessions_v1/held_out` (from `runtime/`). F1 within 1 chunk:

| | First score (code of PR #162) | After the fix below |
|---|---|---|
| Steps found where they start | 300 of 309, 0 wrong | 309 of 309, 0 wrong |
| Step-group starts: grouper with the `step` weights | 0.823 | 0.839 |
| Step-group starts: `model0.steps+groups` (the `group` weights) | 0.714 | 0.740 |
| Step-group starts: rule, the first key after a prompt | 0.610 | 0.610 |
| Task starts: grouper with the `task` weights | 0.455 | 0.403 (0.450 with the v3 weights, 6a in `runtime/README.md`) |

The 9 missed steps were all Ctrl-D leaving a shell on another host: `lines.leaves` knew only the prompt of the
recording's own shell. It now also takes a screen line that ends the way a shell's prompt does, as `classify` does.
That changed nothing on the mentors' 39 recordings. **So this part is not held out any more.** The first score is
kept in `runtime/eval/results/model0_sessions_SYNTHETIC_held_out_first_score_20261130.json`. Write and record new
sessions for the next blind check.

## Recording it again

Needs Docker and the screen set's image. From the repository root:

```sh
docker build -f runtime/eval/step_set/Dockerfile.screens -t autodocs-screenset runtime/eval/step_set
docker run --rm --hostname devbox -v "$PWD:/repo:ro" -v "$PWD/data/samples/SYNTHETIC_sessions_v1/held_out:/out" \
    autodocs-screenset python3 /repo/runtime/eval/step_set/record.py --set sessions --part held_out --out /out --jobs 3
```

The pauses between keys are random, so a new recording differs in its timing and chunk numbers, not in its truth.
