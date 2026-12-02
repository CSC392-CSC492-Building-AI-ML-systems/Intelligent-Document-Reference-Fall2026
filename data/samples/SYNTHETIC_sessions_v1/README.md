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
added for what the mentors' recordings showed: leaving a host with Ctrl-D is a step group of its own. Since 1 Dec
that rule and the rest of how these sessions mark a move to another host are written into the rules' section
"Moving between hosts", and the labels on the mentors' recordings follow them too. One person's reading (Claude's),
not the mentors': the same caveat as the two-level labels.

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

## held_out_2: the next blind check (1 Dec 2026)

`held_out/` had been used to change Model 0, so 8 more sessions were written on 1 Dec: other jobs, other prompt themes
(bash: a clock, `[06:54] dev@devbox ~$`, which changes from minute to minute, and `proj ➜`; zsh: `➜  proj` and
`[dev@devbox proj]%`), and two more stand-ins, `pip` (refuses a system-wide install, lets `--user` through) and a
`make` for the `tally` package (its build needs `zlib.h`). The script with its marks was committed (d0ad119) before
anything was recorded; the 24 recordings were committed (531a817) before any reader was run on them; then they were
scored once with the grouper on main (v3) and once with the v4 grouper of PR #166.

| In the truth | Count |
|---|---|
| Steps | 255: 204 lines the shell hooks ran (24 of them the `exit` that ends a recording), 48 lines typed at a shell on another host, 3 Ctrl-D presses leaving that shell |
| Step-group starts (`T` or `s`) | 150 |
| Task starts (`T`) | 30 |

| Session | What it has |
|---|---|
| `report_needs_a_module` | a script fails for want of a Python module; `pip install` refused, then `--user`; the script again; note it in `requirements.txt`, commit |
| `tally_build` | unpack and configure a source package; `make` fails for want of `zlib.h`; `sudo apk add zlib-dev`; `make` again, `make check`, run it |
| `db_logs_compress` | ssh to `db1`: `df`, `du`, a batch of `gzip`, check, leave with `exit`; a note at home |
| `search_and_replace` | `grep`, a narrowed `grep`, `sed -i`, a check, `git diff --stat`, commit |
| `disk_cleanup` | `du`, `find`, a batch of `rm`, `git status`, commit, `du` again |
| `remote_restart_with_sudo` | ssh to `web2`: status, errors, a restart refused then with sudo, check, leave with Ctrl-D; other work at home |
| `typos_and_retries` | `gti`, `sl`, a misspelt file name, a missing script, each typed again; one line recalled with Up and changed |
| `archive_and_copy` | `tar`, a check, a copy to `~/usb`, `sha256sum` of both, remove the local copy |

The marks follow the same rules, rule 8 included, and Use Case 1 where the rules are silent: the step that failed,
its fix and the retry are one step group whatever the job. Rule 8 names only configure, build and install steps, so
`report_needs_a_module` checks whether that reading carries over to a script run.

First scores, F1 within 1 chunk (right, wrong, missed in brackets):

| | v3 (main, d9daa13) | v4 (PR #166) |
|---|---|---|
| Steps found where they start | 255 of 255, 0 wrong | the same |
| Step-group starts: grouper with the `step` weights | 0.781 (123, 42, 27) | 0.799 (127, 41, 23) |
| Step-group starts: `model0.steps+groups` (the `group` weights) | 0.701 | 0.701 |
| Step-group starts: rule, the first key after a prompt | 0.613 | 0.613 |
| Task starts: grouper with the `task` weights | 0.614 (27, 31, 3) | 0.621 (27, 30, 3) |

What it shows:

- **Steps transfer.** Every step was found where it starts, in prompt themes no reader was shaped on, the clock
  prompt included.
- **Step groups transfer about as well as on `held_out`** (0.80 here, 0.82 there at its first score).
- **Use Case 1 holds for a build, not yet for a script.** In all three `tally_build` recordings v4 keeps the failed
  `make`, `sudo apk add zlib-dev` and the second `make` as one group, as marked; v3 started a group at the install.
  In all three `report_needs_a_module` recordings both versions start groups at `pip install tabulate` and again at
  the second `python3 report.py`: the fix-inside-a-job fact only knows configure, build and install steps.
- **Tasks:** 0.62, against 0.46 on `held_out` at its first score. 27 of 30 found, about one wrong start per right one.
- The `exit` that ends each recording is a step with no mark; the grouper often starts a group there.

Reports: `runtime/eval/results/model0_sessions_SYNTHETIC_held_out_2_first_score_v3_20261201.json` and
`..._first_score_v4_20261201.json`. A change made because of what this part shows makes it no longer held out; keep
these two first scores and say so.

**No longer held out (1 Dec 2026).** The v5 grouper (section 6c of `runtime/README.md`) widened rule 8 to any failed
step because of `report_needs_a_module`, so this part has now been used to change Model 0. The two first scores above
stay as they are. With v5: steps 255 of 255; step groups 0.804 (125 right, 36 wrong, 25 missed); tasks 0.615 (24,
24, 6). The failed script, both installs and the rerun are one group in all three `report_needs_a_module` recordings.
Report: `runtime/eval/results/model0_sessions_SYNTHETIC_held_out_2_v5_20261201.json`. No mark in this part changed:
it was written to the conventions that `GROUP_LABEL_RULES.md` now states, and
`test_the_scripted_marks_follow_the_label_rules` checks both parts against them.

## held_out_3: the third blind check (2 Dec 2026)

`held_out_2` had been used to change Model 0 (v5), so 8 more sessions were written on 2 Dec, with more task starts in
each: 21 per shell, against 18 in `held_out` and 10 in `held_out_2`. Other prompt themes (bash: `devbox:proj dev$`
and `λ proj`; zsh: `~/proj ❯` and `devbox%`), and one more stand-in, `scp`, which copies into the host's folder and
prints one progress line. The script with its marks was committed (8c4e835) before anything was recorded; the 24
recordings were committed (111e541) before any reader was run on them; then they were scored once with the grouper on
main (v5) and once with a v6 frozen before the scoring (f17f885, section 6d of `runtime/README.md`).

| In the truth | Count |
|---|---|
| Steps | 279: 219 lines the shell hooks ran (24 of them the `exit` that ends a recording), 57 lines typed at a shell on another host, 3 Ctrl-D presses leaving that shell |
| Step-group starts (`T` or `s`) | 201 |
| Task starts (`T`) | 63 |
| Lines typed into programs (vim, `deploy.sh`'s questions, sudo's password) | 39 |

| Session | What it has |
|---|---|
| `release_day` | change `app.py` in vim, run it, commit; `build.sh`; `deploy.sh` with its four questions; tag the release |
| `one_host_two_jobs` | ssh to `web1`: read why requests time out, then delete old logs (another job on the same host); leave with `exit`; a note at home |
| `breaks` | edit notes in vim; a break of over two minutes, then the next step of the same change; another such break, then the build |
| `failing_test` | a test fails; fix the code in vim; the test again; commit; then add a row to `data.csv` and commit it |
| `ship_to_host` | `tar`, a check, `scp` to `web1`; unpack and run it there; leave with `exit`; clear out `~/dl` |
| `small_jobs` | raise a version pin and commit; archive the run logs, remove them and commit; set the editor in `~/.profile` |
| `match_the_port` | read the port on `web2` and leave with Ctrl-D; on `buildhost` set the same port, restart with sudo, check, leave with `exit`; note it at home |
| `report_then_docs` | a script fails for want of a module, `pip install --user`, the script again; then a line in the README, commit |

The marks follow `GROUP_LABEL_RULES.md` as it stood after v5, "Moving between hosts" included;
`test_the_scripted_marks_follow_the_label_rules` checks this part too. Two cases the first parts did not have: another
job on the same host starts a task (task rule 2, after the first command there), and after a long break the next step
of the same change starts only a step group (task rule 4 asks for something that is not the next step).

First scores, F1 within 1 chunk (right, wrong, missed in brackets):

| | v5 (main, e090423) | v6 (f17f885, reverted) |
|---|---|---|
| Steps found where they start | 253 of 279, 0 wrong | the same |
| Step-group starts: grouper with the `step` weights | 0.862 (168, 21, 33) | the same |
| Step-group starts: `model0.steps+groups` (the `group` weights) | 0.770 | the same |
| Step-group starts: rule, the first key after a prompt | 0.630 | the same |
| Task starts: grouper with the `task` weights | 0.486 (26, 18, 37) | 0.475 (28, 27, 35) |

What it shows:

- **Steps: a prompt that ends in the folder's name is lost in bash 5.0.** Every step in bash 5.2 and zsh was found.
  All 26 missed steps are in three bash 5.0 recordings with the `λ proj` prompt: every line after the first `cat` or
  `python3` read as typed into that program. Without bracketed paste (bash before 5.1) a prompt is known by its last
  two characters, and `PS1='λ \W '` ends in the folder's name, which changes at the first `cd`. Ubuntu 20.04's bash is
  5.0.
- **Step groups transfer:** 0.86, against 0.82 and 0.80 for the first two parts at their first scores (v4 for the
  second).
- **Tasks do not yet:** the task model finds 26 of the 63 task starts. v6 marked more starts and did no better (0.475
  against 0.486), so it was reverted.

Reports: `runtime/eval/results/model0_sessions_SYNTHETIC_held_out_3_first_score_v5_20261202.json` and
`..._first_score_v6_20261202.json`. A change made because of what this part shows makes it no longer held out; keep
these two first scores and say so.

**No longer held out for steps (2 Dec 2026).** `steps.prompt_test` now also knows a prompt by how the first one
starts (`λ ` in `λ ~ `), because of the three bash 5.0 recordings above. With it: steps 279 of 279; step groups 0.897
(183, 24, 18); `model0.steps+groups` 0.794; tasks 0.491 (27, 20, 36). Nothing changed on `held_out`, `held_out_2` or
the mentors' 39 recordings. The grouper has not been fitted or tuned on this part; it only decided against v6. Report:
`runtime/eval/results/model0_sessions_SYNTHETIC_held_out_3_v5_20261202.json`.

## The exit that ends a session (v7, 2 Dec 2026)

Every session here ends with an `exit` marked `.`, as rule 5 of "Moving between hosts" asks. At v5 the step model
called it a new step group in 63 of the 72 sessions. v7 applies rule 5 as a rule (section 6e of `runtime/README.md`),
so all three parts were used to change Model 0 here. With v7, F1 within 1 chunk (right, wrong, missed):

| | Step groups, v5 | Step groups, v7 | Tasks, v5 | Tasks, v7 |
|---|---|---|---|---|
| `held_out` | 0.847 (183, 39, 27) | 0.891 (183, 18, 27) | 0.528 (24, 13, 30) | 0.565 (24, 7, 30) |
| `held_out_2` | 0.804 (125, 36, 25) | 0.874 (128, 15, 22) | 0.615 (24, 24, 6) | 0.762 (24, 9, 6) |
| `held_out_3` | 0.897 (183, 24, 18) | 0.946 (183, 3, 18) | 0.491 (27, 20, 36) | 0.563 (27, 6, 36) |

No mark changed. Reports: `runtime/eval/results/model0_sessions_SYNTHETIC_<part>_v7_20261202.json`.

## held_out_4: the fourth blind check (2 Dec 2026)

All three parts before it had been used to change Model 0, so 8 more sessions were written as the blind check for
work on task starts: 22 task starts per shell, new prompt themes (bash: a two-line Kali-style prompt, `┌──(dev㉿devbox)-[~/proj]`
then `└─$`, and `proj$`; zsh: `14:03:22 proj %` with the time to the second, and the folder on a line of its own), and
no new stand-in. The script was committed (871ba2c) before anything was recorded; the 24 recordings were committed
(1cfd25c) before any reader was run on them; v8 was committed (50ca2f5) before the part was scored; then it was scored
once with v7 (main, 78a03da) and once with v8.

| In the truth | Count |
|---|---|
| Steps | 279: 237 lines the shell hooks ran (24 of them the `exit` that ends a recording), 36 lines typed at a shell on another host, 6 Ctrl-D presses leaving that shell |
| Step-group starts (`T` or `s`) | 213 |
| Task starts (`T`) | 66 |
| Lines typed into programs (vim, `deploy.sh`'s questions, sudo's password) | 39 |

| Session | What it has |
|---|---|
| `tidy_then_build` | remove two run logs and commit; build; read the README, then add a line to it in vim and commit |
| `test_then_report` | a test fails; fix it in vim, test again, commit; the report script wants a module, `pip install --user`, again; note it and commit |
| `logs_on_two_hosts` | `web1`: count timeouts, leave with `exit`; `db1`: disk use, gzip a log, leave with Ctrl-D; a note in the project |
| `break_then_package` | edit notes; a break of over two minutes, then the next step of the same change; another, then build a source package that needs `sudo apk add` |
| `one_folder_three_jobs` | add a row to the data; raise a version pin; build: one folder, no commit between them |
| `deploy_and_check` | deploy with the script's questions answered; check the service on `web2`, leave with Ctrl-D; `git tag` (the first command back carries on the deploy, so it starts only a step group); a line in `CHANGES` |
| `copy_off_and_clear` | `tar`, a check, `scp` to `db1`; look at it there, leave with `exit`; clear out `~/dl` and check the space |
| `three_small_changes` | the app's total, a name in the data, a file to ignore: three changes in one folder with `sed` and `echo`, no commit |

First scores, F1 within 1 chunk (right, wrong, missed):

| | v7 (main, 78a03da) | v8 (50ca2f5) |
|---|---|---|
| Steps found where they start | 279 of 279, 0 wrong | the same |
| Step-group starts: grouper with the `step` weights | 0.934 (192, 6, 21) | the same |
| Step-group starts: `model0.steps+groups` (the `group` weights) | 0.816 | 0.803 |
| Step-group starts: rule, the first key after a prompt | 0.764 | the same |
| Task starts: grouper with the `task` weights | 0.529 (27, 9, 39) | 0.703 (39, 6, 27) |

What it shows:

- **The new task facts carry over** (section 6f of `runtime/README.md`): 12 more task starts found, 3 fewer wrong.
- **Still missed, per shell:** five changes of subject with no commit between them, the first command after leaving a
  host twice, and one start after a commit. `./configure` and `make` in the source build are wrongly called task
  starts.
- **Steps and step groups hold** on prompts no reader was shaped on, two-line ones included.

Reports: `runtime/eval/results/model0_sessions_SYNTHETIC_held_out_4_first_score_v7_20261202.json` and
`..._first_score_v8_20261202.json`. A change made because of what this part shows makes it no longer held out; keep
these two first scores and say so.

## Recording it again

Needs Docker and the screen set's image. From the repository root:

```sh
docker build -f runtime/eval/step_set/Dockerfile.screens -t autodocs-screenset runtime/eval/step_set
docker run --rm --hostname devbox -v "$PWD:/repo:ro" -v "$PWD/data/samples/SYNTHETIC_sessions_v1/held_out:/out" \
    autodocs-screenset python3 /repo/runtime/eval/step_set/record.py --set sessions --part held_out --out /out --jobs 3
```

For the other parts, put `held_out_2` or `held_out_3` in place of `held_out` in both places.

The pauses between keys are random, so a new recording differs in its timing and chunk numbers, not in its truth.
