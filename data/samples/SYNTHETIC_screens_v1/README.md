# SYNTHETIC_screens_v1: scripted visits to full-screen programs where every action is known (synthetic)

**Nobody typed these sessions.** A script typed them into real shells and real programs in a container, as user
`dev` on host `devbox`, in a throwaway home folder holding the same small made-up project as
[SYNTHETIC_steps_v1](../SYNTHETIC_steps_v1/README.md). There are no real hosts, users, keys or passwords. The one
address that is not made up, `help-nano@gnu.org`, is printed by nano's man page.

## Why it exists

`python -m model0.screens` (KAN-153) says what was done inside an editor, a pager or a process list: which file was
saved, what was searched for, which process was killed. The mentors' recordings have emacs and man visits but no
vim, nano, less, htop or top, and nobody wrote down what was done in them. Here the script knows what each key
does, and the recorder checks the files on disk afterwards.

## What is in it

| Part | Recordings | Visits | Actions in the truth | Use |
|---|---|---|---|---|
| `tuned_on/` | 12: 6 scenarios in bash 5.2 and zsh | 24 | 32 | `model0.screens` was written while looking at these |
| `held_out/` | 10: 5 scenarios in bash 5.0 and zsh | 16 | 28 | written and recorded before the reader; scored once, then used to fix it |
| `held_out_2/` | 10: 5 scenarios in bash 5.2 and zsh | 16 | 30 | written and recorded after those fixes; scored once, then one fault fixed |

**Neither held-out part is held out any more.** Their one score each is kept in
`runtime/eval/results/model0_screens_SYNTHETIC_*_first_score_20261127.json`. Record new scenarios for the next check.

Each recording is the same two files as in the step set (`.cast` and `.truth.json`, named
`<scenario>-<shell>-<prompt theme>`), with two additions to the truth:

| In `.truth.json` | Meaning |
|---|---|
| `does` on a `program` row | what those keys do in the program, from the script: `["save", "todo.txt"]`, `["discard"]`, `["search", "line 60"]`, `["end"]`, `["sort", "memory"]`, `["tree"]`, `["kill", "sleep"]` |
| `files` | every file in the home folder (outside `.git`) that was created, modified or deleted while recording |

A visit's truth is every `does` between its command and the next one. `["end"]` is scored in a pager only, where
it means reading to the end. A kill is checked by the session: `kill -0 %1` fails after it.

## Scenarios

| `tuned_on/` | What it has |
|---|---|
| `vim_edits` | a new file written with `:wq`; a search, a change written with `:w`, a later change thrown away with `:q!` |
| `vim_read_only` | `vim -R` searched; busybox `vi` writing a new file |
| `nano_edits` | a new file written with Ctrl-O; a change thrown away by answering No at Ctrl-X |
| `pagers` | less searched and read to the end; a man page searched; git's pager, which keeps the normal screen |
| `process_lists` | htop sorted by memory, searched, a process killed with F9; procps top sorted by CPU (also on the normal screen) |
| `emacs_edits` | a line added at the end and saved with C-x C-s |

| `held_out/` | What it has |
|---|---|
| `vim_other_keys` | `ZZ` writes a new file; `:30`, a change, `:q!` |
| `nano_other_keys` | a Ctrl-W search, a change written with Ctrl-S |
| `pager_other_keys` | less over two files with `:n`, `G`, a backward `?` search; a man page read to the end with `G` |
| `htop_other_keys` | htop sorted by CPU, tree view, an F3 search, `k` to kill; top sorted by memory |
| `emacs_other_keys` | a new file saved; a later change thrown away by answering `n` and `yes` on the way out |

| `held_out_2/` | What it has |
|---|---|
| `vim_third_keys` | `:x` writes a new file; `:w app2.py` to another name; a later change thrown away |
| `nano_third_keys` | a cut line saved by answering Yes at Ctrl-X |
| `pager_third_keys` | less: `>` to the end, a backward search; man: a `/` search, then `G` |
| `htop_third_keys` | htop sorted by time, tree view, a `/` search, F9 to kill; top sorted by time |
| `emacs_third_keys` | a C-s search ended with Enter; C-x C-w to a new file name |

## What it is not

- **Not a sample of real work.** Short visits, typed by one imaginary user at a script's pace, in Alpine's builds
  of vim 9, nano 9, less, mandoc's man, htop, procps top and emacs. A total over this set is not a forecast for
  real sessions. Every report made from it carries `"synthetic": true` and `"counts_as_result": false`.
- **The script is the truth for what keys do.** It says what the person meant; the reader is scored on reading
  that from the screen. Saves are also checked on disk.
- **One recording had vim start late**, so its first keys were typed before vim drew its screen (they still went
  to vim, as they would for a person). That is kept: it is how type-ahead looks.

## Regenerate

Needs Docker. From the repository root:

```sh
docker build -f runtime/eval/step_set/Dockerfile.screens -t autodocs-screenset runtime/eval/step_set
docker run --rm --hostname devbox -v "$PWD:/repo:ro" -v "$PWD/data/samples/SYNTHETIC_screens_v1/tuned_on:/out" \
    autodocs-screenset python3 /repo/runtime/eval/step_set/record.py --set screens --part tuned_on --out /out --jobs 1
```

and the same with `held_out` and `held_out_2`. Keep `--jobs 1`: the htop scenarios kill a `sleep` by name, and a
session running beside it could have one too. Then rewrite the reports (from `runtime/`):

```sh
python -m model0.screens eval ../data/samples/SYNTHETIC_screens_v1/tuned_on --out eval/results/model0_screens_SYNTHETIC_tuned_on_<date>.json
```

`runtime/tests/test_model0_screens.py` checks that each part matches the plan in
`runtime/eval/step_set/screen_scenarios.py`, that each truth row's `does` is the script's, that the step finder
marks no line typed inside a program, that nothing names a real person or machine, and that the committed reports
are what the reader scores on the committed files.
