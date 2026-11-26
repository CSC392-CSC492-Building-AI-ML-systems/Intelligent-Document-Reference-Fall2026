# SYNTHETIC_steps_v1: scripted terminal sessions where every command is known (synthetic)

**Nobody typed these sessions.** A script typed them into real shells in a container, as user `dev` on host
`devbox`, in a throwaway home folder holding a small made-up project. There are no real hosts, users, keys or
passwords. The one password typed (`correct-horse-demo`, at a prompt that hides it) is made up too.

The shells are real, so the output is what bash and zsh print: prompts, echoes, redraws, escape sequences.

## Why it exists

A *step* is one command, marked at the first key typed for it. In the earlier teams' recordings nobody knows
where the commands are: a person labelled activities, not commands, and no shell hooks were running. So a
step splitter could not be checked. Here the shell had AutoDocs' own capture hooks loaded
(`capture/live/hooks/capture.bash` and `capture.zsh`, unchanged), and each recording comes with the list of
lines those hooks reported. That list is the truth a splitter is scored against (`python -m model0.steps`,
KAN-153).

## What is in it

| Part | Recordings | Typed lines | Steps (lines the hooks reported) | Use |
|---|---|---|---|---|
| `tuned_on/` | 60: 15 scenarios in 4 shells | 792 | 589 | `rule.typed_line` in `runtime/model0/steps.py` was shaped while looking at these |
| `held_out/` | 16: 4 other scenarios in 4 shells, other prompts | 252 | 212 | recorded after that rule was fixed; scored once |

**Do not change a splitter to fit `held_out/` and then quote `held_out/` as held out.** Record new scenarios
for that.

Each recording is two files, named `<scenario>-<shell>-<prompt theme>`:

- `.cast`: asciicast v2 with the keys typed (`i`), everything printed (`o`) and window resizes (`r`). This is
  the shape of the earlier teams' recordings; one typed or printed event is one Parser 0 chunk.
- `.truth.json`: one row per typed line.

| Field in a truth row | Meaning |
|---|---|
| `chunk`, `end_chunk` | the line's first and last typed event, counting typed and printed events from 0 |
| `t` | the first key's time in the recording |
| `where` | `shell`: typed at the hooked shell's prompt. `program`: typed into a running program. `nested shell`: typed at the prompt of a shell started inside the session. `terminal reply`: not a key at all, the terminal answering a program's question |
| `ran` | the hooks reported this line as a command. These rows are the steps |
| `command`, `exit_code` | what the hooks reported |
| `how` | how the line was entered: typed, from history, completed with Tab, pasted, typed ahead, over several lines |
| `unhooked` | the line ran, and the hooks leave it out on purpose (it starts with a space) |

`manifest.json` lists the recordings, the shell versions and a hash of each hook file.

Lines in a nested shell and `unhooked` lines are not counted for or against a splitter: the hooks say nothing
about them.

## Shells and prompts

bash 4.4.23, bash 5.0.18, bash 5.2.37 and zsh 5.9. Bash from 5.1 and zsh turn bracketed paste on at every
prompt, which lets a splitter see a prompt of any shape; bash 4.4 and 5.0 do not, so there the prompt's own
text is all there is. Half the recordings are of each kind.

`tuned_on/` uses nine prompt themes (five bash, four zsh): Debian's default, a bare `$ `, `[user@host dir]$ `,
a two-line prompt ending in an arrow, one that shows the last exit code and ends in `> `, and zsh's default,
an arrow-and-folder prompt, one with a right-hand prompt and a `user@host dir %` one. `held_out/` uses four
others. Each recording has one theme, rotated so every theme meets several scenarios.

## Scenarios

| `tuned_on/` | What it has |
|---|---|
| `plain` | ordinary commands, one after another |
| `typos` | mistyped commands, fixed before or after Enter |
| `history` | commands brought back with the arrow keys, `!!` and Ctrl-R |
| `completion` | Tab completion, including the list of choices that reprints the prompt |
| `empty_and_abandoned` | lines that never run: an empty Enter, Ctrl-C, a comment, a leading space |
| `long_output` | long and slow output, and output that looks like a prompt |
| `questions` | programs that ask: a name, a hidden password, yes or no |
| `repl` | lines typed into Python and into `cat`, not the shell |
| `pager_editor` | keys typed into `less`, `vi` and git's pager |
| `multiline` | one command over several lines: a heredoc, an open quote, a loop |
| `typeahead_paste` | typing before the prompt is back, and pasted lines |
| `background` | background jobs, Ctrl-Z and Ctrl-C on a running command |
| `nested_shells` | a shell started inside the session, where the hooks do not reach |
| `redraw` | the screen cleared or the window resized in the middle of a line |
| `git_work` | a short git task from branch to merge |

| `held_out/` | What it has |
|---|---|
| `mixed_day` | an ordinary mix: an edit in `vi`, a rerun from history, a command stopped with Ctrl-C |
| `watching` | programs that keep printing: `tail -f`, `top`, a loop, a background writer |
| `prompt_changes` | the prompt is changed mid-session, and output that looks like this user's prompt |
| `tools` | functions, aliases, substitutions, here-strings, a one-line `read` |

## What it is not

- **Not a sample of real work.** The awkward cases are here on purpose and in no realistic proportion, typed
  by one imaginary user at a script's pace. A total over this set is not a forecast for real sessions. Every
  report made from it carries `"synthetic": true` and `"counts_as_result": false`.
- **Not every shell.** No fish, no PowerShell, no tmux, no ssh to another machine. AutoDocs has hooks for bash
  and zsh only, so only those can be recorded with truth.
- **The hooks are the truth, including their choices.** A comment line is a command to zsh's hook and not to
  bash's; a line starting with a space is left out by both.

## Regenerate

Needs Docker. From the repository root:

```sh
docker build -t autodocs-stepset runtime/eval/step_set
docker run --rm --hostname devbox -v "$PWD:/repo:ro" -v "$PWD/data/samples/SYNTHETIC_steps_v1/tuned_on:/out" \
    autodocs-stepset python3 /repo/runtime/eval/step_set/record.py --part tuned_on --out /out
```

and the same with `held_out` in both places. A rerun types the same lines, with new timings, so event numbers
move and the truth files are rewritten with them. Then rewrite the reports (from `runtime/`):

```sh
python -m model0.steps ../data/samples/SYNTHETIC_steps_v1/tuned_on --out eval/results/model0_steps_SYNTHETIC_tuned_on_<date>.json
```

`runtime/tests/test_model0_steps.py` checks that the set matches the plan in
`runtime/eval/step_set/scenarios.py`, that every step is a typed event, that nothing in it names a real
person or machine, and that the committed reports are what the rules score on the committed files.
