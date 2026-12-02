# Two-level group labels: the rules (fixed before labelling, 26 Nov 2026)

Labeller: Claude (AI), reading each session's command list. One label per command, from three:

- `T` the command starts a new **task** (and so a new step group too)
- `s` the command starts a new **step group** inside the current task
- `.` the command continues the current step group

What the labeller sees: each command's text, the pause before it, how many lines it printed, whether it failed, and when
the host in the prompt changes. Not shown: the human labels and the grouper's scores.

## A task (coarse)

A stretch of work with one outcome a person would name in a summary: "get onto the build host and into the project",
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
8. A fix inside a job (added 1 Dec 2026, after labelling): a package installed straight after the job's configure, build
   or install step, or after a run of such installs, continues that step's group, and so does the step run again.
   "Configure fails, install what it lacked, configure again" is one group, as the mentors keep it as one subgoal in
   their layered sessions. An install anywhere else (setting up before any job) still starts its own group by rule 7.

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
