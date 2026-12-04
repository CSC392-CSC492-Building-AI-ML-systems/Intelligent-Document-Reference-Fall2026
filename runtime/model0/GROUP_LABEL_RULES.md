# Two-level group labels: the rules (fixed before labelling, 26 Nov 2026)

Labeller: Claude (AI), reading each session's command list. One label per command, from three:

- `T` the command starts a new **task** (and so a new step group too)
- `s` the command starts a new **step group** inside the current task
- `.` the command continues the current step group

What the labeller sees: each command's text, the pause before it, how many lines it printed, whether it failed, and when
the host in the prompt changes. Not shown: the human labels and the grouper's scores.

## A task (coarse)

A stretch of work with one outcome a person would name in a summary: "fix the service's config on the build host",
"change the package list and commit it", "build the image", "copy the image off", "clear out old images",
"set up the backend". A new task starts when the outcome being worked towards changes:

1. The first command of a session.
2. Work turns to a different thing: another file or component to change, another job (build, copy, clean up, install).
3. Moving to another host to do something there, or coming back from one to do something else.
4. Resuming after a long break (minutes) on something that is not the next step of the same job.

Looking before acting belongs to the task it serves: going to a folder, listing it and reading a file, then editing and
committing that file, is one task. A commit belongs to the task whose change it records. Checking the result of a job
(listing the output, testing the service) belongs to that job.

## A step group (fine)

A run of commands with one immediate purpose inside a task. A new step group starts when the immediate purpose changes:

1. Getting somewhere and looking around: `cd`, `ls`, `pwd` in a row are one group.
2. Reading: one or more commands that show the same file or the same thing.
3. Editing a file: opening it in an editor, including opening it again straight after.
4. Recording a change: `git diff` or `git status` to review, then `git add` / `git rm` / `git mv`, then `git commit`
   are one group when they follow each other for the same change.
5. A command and its retries: the same command again after a typo, with `sudo` added, or with a flag changed.
6. A batch: the same command repeated over several targets (`rm a`, `rm b`, `rm c`).
7. Running a job (build, install, copy to another machine) is its own group; checking its result is another.
8. A fix and its retry (added 1 Dec 2026, after labelling; widened the same day): a package installed straight after a
   step that failed, or after a job's configure, build or install step, or after a run of such installs, continues
   that step's group, and so does the step run again. "Configure fails, install what it lacked, configure again" is
   one group, as the mentors keep it as one subgoal in their layered sessions, and so is "the script fails for want of
   a module, install it, run the script again". An install anywhere else (setting up before any job) still starts its
   own group by rule 7.

## Moving between hosts (added 1 Dec 2026)

1. Going: the command that opens a shell on another host (`ssh`, `mosh`, `telnet`, or a `screen` or `tmux` reattach
   that lands there, typed or recalled from history) starts the task done there (`T`), by task rule 3. The first
   command on that host starts a step group (`s`), not a second task: it is the first step of the work the move was
   made for. A later command there starts a task only by task rule 2 or 4.
2. An `ssh` that failed and is typed again continues (`.`): a retry never starts anything.
3. Leaving: `exit`, `logout` or Ctrl-D that leaves the other host is a step group of its own (`s`) inside that host's
   task.
4. Coming back: the first command back starts a task (`T`) when it turns to something else, by task rule 3, and a step
   group (`s`) when it carries on the job the trip was part of.
5. The `exit` that ends the recording continues the last group (`.`).

Why: a one-line summary names what was done on the host, not the login, so the login and the work there are one task.
The earlier teams' marks start a group at both the `ssh` and the first command after it (14 of 19 times in the
mentors' recordings), and an `s` keeps that at the step-group level.

## Ties

- A retry never starts anything, however long the pause.
- When unsure between `T` and `s`, ask: would a one-line summary of the session mention this as its own item? If yes, `T`.
- When unsure between `s` and `.`, prefer `.` for commands of the same kind on the same target.
- A command whose text is unreadable (garbled history recall in the XML-only recordings) is judged from what can be read,
  the pause and the output size.

## Changes after labelling

- 1 Dec 2026, rule 8: applied to the existing labels by a script that uses `groups.fixes_a_job`, the same test the
  grouper's fact `fix_inside_a_job` uses. 16 labels changed from `s` to `.`, all in the mentors' layered sessions; none
  in the dev or test parts. Task labels are unchanged.
- 1 Dec 2026, rule 8 widened from a job's steps to any step that failed: no label changed, as no install in the
  mentors' recordings follows a failed command other than a job's step. The scripted sessions in
  `data/samples/SYNTHETIC_sessions_v1` were already marked this way. The grouper's fact follows it from v5.
- 1 Dec 2026, moving between hosts: applied by a script (private, beside the labels). 36 marks changed, all in the dev
  and test parts: 33 first commands on another host from `T` to `s`, 2 `exit`s leaving a host from `T` to `s`, and 1
  first command back from `.` to `T`. The scripted sessions were already marked this way, so none of their marks
  changed. The task example "get onto the build host and into the project" was replaced, since rule 1 of that section
  puts the move with the work done on the host.
- 2 Dec 2026, moving between hosts, rule 5 (the exit that ends the recording continues): applied by a script (private,
  beside the labels). Two of the mentors' recordings end with an exit; one was marked `T` and is now `.` (dev part).
  The scripted sessions were already marked this way. From v7 the task and step models apply the rule too (`RULE_5`
  in `groups.py`).
- 2 Dec 2026, moving between hosts, rule 1 (a login starts the task done there): no label changed. From v8 the task
  and step models apply it as a rule (`RULE_1` in `groups.py`). One label on the mentors' recordings differs: an `ssh`
  after two failed `scp` to the same host is marked `s`, kept with the copy. It was left as the labeller judged it.
- 3 Dec 2026, moving between hosts, rules 3 and 5 (no exit starts a task) and step rule 1 (`cd`, `ls`, `pwd` are one
  group; the first other command after a `cd` starts the work there): no label changed. From v10 the task model
  applies the first as a rule (`RULE_3` in `groups.py`) and the grouper has two facts for the second. Two scripted
  sessions written earlier (`git_branch` in `held_out`, `release_day` in `held_out_3`) mark `git status` straight
  after a `cd` as continuing; the labels on the mentors' recordings and the later scripts make such a command a
  step-group start (39 of 43). Their marks were left as recorded.
- Open: whether each stage of a source build is a task. The labels on the mentors' recordings make a build after a
  configure a new task 5 times of 6 (task rule 2 names a build as a job); the scripted sessions keep unpack,
  configure, build, test and install of one package as one task with a step group per stage.
