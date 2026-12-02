# For coding agents working in this repository

People on this team use coding agents (Claude Code, Cursor and others). These rules apply to any agent that
changes files here. The person you are working for stays responsible for what you produce.

## Before you open or update a pull request

GitHub Actions runs again since 1 Dec 2026 (it could not start any job from 16 Nov to 30 Nov; see
[docs/KAN-22-testing-and-ci.md](docs/KAN-22-testing-and-ci.md)). Run the same checks on your machine as well: they
catch failures before you push, and the person who merges runs them on the merge result.

1. From the repo root, in an environment with `requirements-dev.txt` installed, run:

   ```sh
   bash evals/install/ci_local.sh          # anything that changes code, tests, settings or data
   bash evals/install/ci_local.sh --fast   # only when nothing but .md files changed
   ```

   It needs Linux or macOS. On Windows, run it inside WSL on a clone made inside WSL, so files have LF line
   endings.
2. Paste the block it prints at the end ("Local CI for ...") into the pull request under **Local CI**, exactly as
   printed. Keep the FAILED and SKIPPED lines.
3. If you could not run it, write that in the same section and say why. Never write that tests pass unless the
   pasted block shows it.

A FAILED line does not always block a pull request (a test may need a tool your machine lacks), but it must be
there and explained, so the person who merges can decide.

## What you do not do

- Do not push to `main`. Do not merge a pull request unless the person you work for tells you to merge that one;
  then run the local checks on the merge result first and say in the pull request what you ran.
- Do not commit recordings, secrets, model weights or anything under `data/private/`. The safety rules are in
  [README.md](README.md#safety-rules). If git ignores a file you want to commit, ask before changing `.gitignore`.
- Do not change `contracts/` unless the person asked for that change. It needs agreement from the Group 1 and
  Group 2 owners ([contracts/README.md](contracts/README.md)).
- Do not fill in a decision. Thresholds, pass rules and the `chosen` column in
  [evals/flywheel/DECISIONS.md](evals/flywheel/DECISIONS.md) take a value only from a named person with a date.
  You may list options and evidence.
- Do not report a number you did not get from a run or a committed result file, and say which it was.

## Branches and commits

One branch per Jira ticket, named `KAN-<number>-<short-name>`. Start each commit message with the ticket key.
Open the pull request into `main`.
