# KAN-20 · Proactive terminal copilot (2.2.32)

Group 6 · Knowledge & Assistance. Stories: [KAN-97](https://alexsworkspace-43428909.atlassian.net/browse/KAN-97) (this design), [KAN-98](https://alexsworkspace-43428909.atlassian.net/browse/KAN-98) (hook and hint), [KAN-99](https://alexsworkspace-43428909.atlassian.net/browse/KAN-99) (real events, controls), [KAN-100](https://alexsworkspace-43428909.atlassian.net/browse/KAN-100) (latency, usefulness, handover).

Code: [`knowledge/copilot/`](../knowledge/copilot) · Tests: [`knowledge/tests/`](../knowledge/tests) (`test_copilot.py`, `test_live_hints.py`, `test_checks.py`) · Install and use: [`knowledge/README.md`](../knowledge/README.md)

Status: design from October, updated 18 Nov 2026 to match what is on `main`. What is still open is under [Open questions](#open-questions).

## Goal

When a command fails with something that was fixed before, say what worked, in one line, without getting in the way. This is the "working terminal" surface in the proposal's UX section and part of Use Case 3.

It never runs anything. It only prints.

## How it works

```
command fails → shell hook → background call → local API → search past sessions → one line above the prompt
```

1. **Hook.** Zsh uses `preexec` and `precmd`. Bash uses bash-preexec when it's loaded, and otherwise reads the last history entry, which misses commands that history skips.
2. **Background call.** On a non-zero exit, the hook starts `curl` in the background, so the prompt returns straight away. The command goes through stdin, not arguments, so it stays out of the process list.
3. **Match.** Hooks never see a command's output, so the match starts from the command, exit code and directory. If live capture has just recorded this failure, its error text sharpens the match: the same error from a different command line counts, and a different error from the same command doesn't.
4. **Fix.** From the matching past mistake, take the same command working later in that subgoal, or else the next success that does more than look at things, plus the steps in between.
5. **Print.** One line above the prompt, with the cursor put back, so anything already typed is kept. It fits the terminal width, and session text is stripped of control characters so it can't send escape codes.

The API ([`knowledge/copilot/api.py`](../knowledge/copilot/api.py)) listens on `127.0.0.1:8768`. It reads the session store and notices new, changed and removed sessions without a restart (KAN-136).

## Latency target

**The 95th percentile from request to hint is at most 200 ms**, measured at the API with `python -m copilot.checks latency`, which exits 1 over the target. The prompt itself never waits, so a slow hint arrives late and delays nothing.

## Hint wording

```
autodocs: typo in the certificate path (exmaple). What worked: ls /etc/ssl/certs | grep -i example; edit ...  [session s_2026-09-14_nginx @ 13:13:40Z]
```

It gives the reason if an annotation recorded one, what worked, and which session it came from, so a person can check it. When space runs out the steps are shortened first, then the citation is dropped.

There is no hint unless a past mistake is close enough (`MIN_CONFIDENCE = 0.6`) and something later fixed it. A wrong hint costs more than a missing one.

## Controls

| Command | Effect |
|---|---|
| `hints on` | A hint after any failure that matches a past fix |
| `hints quiet` | Only when the same command fails twice in a row |
| `hints off` | Nothing is sent at all |
| `hints mute [folder]`, `hints unmute [folder]` | Nothing is sent from a folder or anything under it |
| `hints` | Show the settings |

A setting applies to every open shell. The API also limits hints to one every 10 s, and the same fix to once every 5 minutes (`--min-gap`, `--same-hint-gap`).

## Privacy

- A command typed with a leading space is never sent.
- The API listens on 127.0.0.1 only, refuses anything a browser could send, and logs nothing, because a command can contain a secret.
- It reads only scrubbed session files, never capture's spool.
- Secret-tagged events are never indexed or used as steps.

## Acceptance test

In `knowledge/tests/`, with real bash and zsh:

| # | Check | Where | State |
|---|---|---|---|
| 1 | **Hint.** A failed command gets one line, sent in the background | `test_a_failed_command_prints_one_hint` | Passing |
| 2 | **No delay.** A slow or stopped API doesn't delay the prompt | `test_a_slow_api_does_not_delay_the_prompt`, `test_the_prompt_is_unaffected_when_the_api_is_down` | Passing |
| 3 | **Silence.** A command that worked, an unknown failure and a failure never fixed all get nothing | `test_a_command_that_works_sends_nothing`, `test_no_hint_when_there_is_nothing_useful_to_say` | Passing |
| 4 | **Controls.** `hints off`, `quiet`, `mute` and the rate limit each do what the table says | `test_hints_off_sends_nothing_and_on_turns_them_back_on`, `test_quiet_waits_for_the_same_command_to_fail_twice_in_a_row`, `test_a_muted_folder_and_its_subfolders_send_nothing`, `test_the_api_applies_the_rate_limit` | Passing |
| 5 | **Real terminal.** The hint reaches a real pty | `test_the_hint_reaches_a_real_terminal` | Passing |
| 6 | **Latency.** Within the 200 ms target | `python -m copilot.checks latency` (add `--events 10000 --live` for a big store) | A command to run on your own machine; no result is committed |
| 7 | **Usefulness.** Each labeled failure gets the right hint or the right silence | `python -m copilot.checks usefulness`, `usefulness_cases.json` | Passing, but see the first open question |
| 8 | **With capture.** Capture's hooks and the hint hooks loaded in one shell, in either order, give one capture event and at most one hint per failure | [`evals/integration/test_hooks_together.py`](../evals/integration/test_hooks_together.py) (KAN-135) | Passing on Linux |

## Open questions

- **Nobody outside the team has used it.** The usefulness cases were labeled by the person who wrote the matching code, so they catch regressions but don't show that hints help anyone. That needs people using it on their own work, and the rate-limit defaults need the same test.
- **For the mentors:** is a shell hook acceptable inside their recording VMs? It runs alongside capture's own hooks.
- **Error text depends on live capture.** A hint only uses a failure's error text when capture has recorded that failure in time and attributed its output to the right command. Without capture running, the match is on the command, exit code and directory alone.
- **Prior art we looked at:** Atuin (SQLite shell history), and thefuck, whose approach of re-running the command we avoid.

## Plan by sprint

| Sprint | Story | Done when | State |
|---|---|---|---|
| 1 (Oct 15) | KAN-97 | This doc is agreed | Done |
| 2 (Oct 29) | KAN-98 | Hook, API and one hint on mock events | Done |
| 3 (Nov 12) | KAN-99 | Real events and error text; on/off/quiet, mute, rate limit | Done |
| 4 (Nov 19) | KAN-100 | Latency and usefulness checks; install steps written | Done |
