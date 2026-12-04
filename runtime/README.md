# runtime/

Group 3 · Model Runtime: model serving, local/cloud router, voice interviewer. Heavy packages (torch, vLLM) stay in this folder's requirements.

**Jira:** KAN-8, KAN-9, KAN-10, KAN-104

**Start from:** [`host_pipeline.ipynb`](https://github.com/CSC392-CSC492-Building-AI-ML-systems/AutoDocs-Winter2026/blob/main/host_pipeline.ipynb) in https://github.com/CSC392-CSC492-Building-AI-ML-systems/AutoDocs-Winter2026

## Setup

Run from this folder, with Python 3.11 or newer:

```sh
python -m venv .venv
.venv/bin/pip install -r requirements.txt      # Windows: .venv\Scripts\pip
cp .env.example .env                           # then follow its header
python -m pytest tests                         # with the venv active; no network needed
```

## Serving the models on CPU (KAN-50)

Both models run quantized on the CPU with llama.cpp (`brew install llama.cpp`, or a release build). Weights
are downloaded into `$AUTODOCS_MODELS_DIR` (default `~/.autodocs/models`) and never go into git.

| What | Start it | Port | Reached through |
|---|---|---|---|
| Model 1 (annotator): Phi-4 14B, Q4_K_M GGUF, named `phi-4-q4_k_m` (the router's default `LOCAL_MODEL`) | `serve/model1.sh` | 8080 | the router only: `RouterClient`, or `model_router.integrations.model1.router_complete` |
| Model 0 (boundary classifier): the Phi-4 Q4_K_M base plus the `Jaiccc/model_0_streaming_timestamp` LoRA | `serve/model0.sh convert <llama.cpp checkout>` once, then `serve/model0.sh` | 8082 | the Model 0 service only |
| Model 0 service | `python -m model0` | 8081 | `POST /boundary`, `GET /health`; `model0.client.Model0Client` |

`docker compose --profile model --profile model0 up -d` runs the same three from the root compose file
(`deploy/README.md`).

Model 0 is not a chat call, so it does not go through the router (`docs/KAN-8-model-deployment.md` §2.1);
its one HTTP call to llama.cpp carries `# router-exempt: Model 0 boundary classifier`. The service rebuilds
the prompt exactly as the training data was written (`model0/prompt.py`; `python -m model0.dataset
train.jsonl` checks it against all 1374 published training rows), sends it greedy with a grammar that only
allows `<timestamp>, new event` or `<timestamp>, old event`, and answers with the decision, P(new), the
model and quantization labels, and the time taken. It never logs chunk text.

```sh
curl -s localhost:8081/boundary -H 'content-type: application/json' -d '{"window": [
  {"kind": "system_output", "timestamp": "0.5", "text": "demo@box:~$ "},
  {"kind": "user_input", "timestamp": "1.25", "text": "l"}]}'
```

The numbers measured so far, and what they do and don't show, are in
`eval/results/model0_cpu_jack-dev-mac-m5pro_20261117.json` and [HANDOVER.md](HANDOVER.md) §2.

#### Model 0 without the 14B model: `--backend light`

```sh
python -m model0 --backend light        # same service, same answers format; no llama.cpp, no GPU, no download
```

The fine-tuned Phi-4 needs an 8.9 GB model and took about 44 s per decision on a CPU. The question it
answers, "does this timestamp start a new event?", is mostly about the window's shape, so `model0/light.py`
answers it with a logistic regression over 30 facts about the same 15-chunk window: is the target typed or
printed, did a prompt just appear, how long was the pause, is the user mid-word. It never reads what the text
says. `model0/light_weights.json` holds the 30 feature names and their numbers, and nothing from a recording.

| | Fine-tuned Phi-4 (`llama`) | `light` |
|---|---|---|
| Needs | 8.9 GB base + adapter, llama.cpp | the standard library |
| One decision | 44.3 s (one timed decision, CPU, dev Mac) | 0.07 ms median, 0.12 ms p95 |
| Held-out accuracy | never measured | 0.929 (new-event precision 0.92, recall 0.86, F1 0.89) |

The `light` numbers are from `python -m model0.light eval train.jsonl` on the public training file
(1,374 rows, 34 recordings), with **whole recordings held out** in 5 folds; always answering "old event"
scores 0.667. They are saved in `eval/results/model0_light_heldout_20261119.json`.

What this does not show:

- That `light` matches the fine-tuned model. That model has no held-out score, so there is nothing to compare.
- That it holds on other shells. All 34 recordings come from one bash setup, and the prompt features lean on
  bash's bracketed-paste marker (`[?2004h`). The same limit applies to anything trained on this file.
- That the remaining 7% are all the model's fault. Some labels contradict the dataset's own definition (a
  keystroke in the middle of a word labelled "new event"), and no structural rule can learn those.

##### On whole recordings (KAN-153)

The scores above are on sampled windows, where one in three is a boundary. In a whole recording about one
chunk in 300 is. `python -m model0.whole <xml_dir> <time_dir>` judges every chunk of a labelled recording and
counts the boundaries. Run on the 39 labelled recordings in the mentors' public repository
(145,622 chunks, 484 labelled boundaries; the files stay under `data/private/`):

| Segmenter | Marks | Exact: precision / recall / F1 | Within 2 chunks: precision / recall / F1 |
|---|---|---|---|
| Rule: the first key typed after a prompt | 806 | 0.22 / 0.37 / 0.28 | 0.51 / 0.84 / 0.64 |
| Rule: every output that shows a prompt | 1,630 | 0.14 / 0.46 / 0.21 | 0.44 / 0.88 / 0.59 |
| `light`, threshold 0.5 | 4,814 | 0.09 / 0.90 / 0.16 | 0.21 / 0.89 / 0.34 |
| `light`, threshold 0.9 | 1,893 | 0.21 / 0.83 / 0.34 | 0.40 / 0.90 / 0.56 |
| `model0.steps`: every step the line reader finds | 725 | 0.24 / 0.36 / 0.29 | 0.53 / 0.80 / 0.64 |
| `model0.steps+groups`: the steps the grouper calls a start | 474 | 0.32 / 0.31 / 0.32 | 0.72 / 0.70 / 0.71 |

The last two rows (30 Nov 2026, report `eval/results/model0_whole_20261130.json`) are Model 0 as it is now, from
the recording to the marks: the line reader's command lines and the shells left with Ctrl-D, then the grouper
(section "Steps, groups and phases" below). They read the same XML as the other rows. Two changes made that day
count here: in the XML, a control key Parser 0 took out (Ctrl-R, an empty chunk) now starts its line, as it does
in the raw recording; and Ctrl-D at an empty shell prompt is a step (`lines.leaves`), which the labellers marked
20 of the 23 times it happens in the raw recordings. Before them `model0.steps+groups` scored F1 0.60 within 1
chunk (0.61 within 2). Not held out: the grouper was fitted on 29 of these recordings, and both changes were found by
reading where all 39 lost marks. On the 10 the grouper did not see, within 1 chunk: 0.63 now, 0.52 before.

**A blind check on new sessions** (`python -m model0.sessions`, [SYNTHETIC_sessions_v1](../data/samples/SYNTHETIC_sessions_v1/README.md)).
24 scripted working sessions (a source build with sudo, ssh to other hosts left with Ctrl-D, history search, vim,
nano, less, man, a Python REPL) in bash 5.0, bash 5.2 and zsh, with every step and every task and step-group start
written into the script before recording. Scored once, before any change: steps found 300 of 309 with none wrong;
against the 210 step-group starts, F1 within 1 chunk 0.82 for the grouper with its `step` weights, 0.71 for
`model0.steps+groups`, 0.61 for the first-key rule; against the 54 task starts, 0.46 at best. The 9 missed steps
were all Ctrl-D leaving a shell on another host, so `lines.leaves` now also takes a prompt that host's shell draws;
after that, 309 of 309 and 0.84 (reports: `eval/results/model0_sessions_SYNTHETIC_held_out_first_score_20261130.json`
and `model0_sessions_SYNTHETIC_held_out_20261130.json`; 0.85 with the v4 grouper of section 6b,
`model0_sessions_SYNTHETIC_held_out_20261201.json`, and with v5 of 6c). A second blind part, `held_out_2`, was
scored once with v3 and v4 before v5 was made from what it showed (its README has the scores). A third,
`held_out_3`, was scored once with v5 (section 6d). What it shows: steps are found almost perfectly on new sessions,
except in bash 5.0 when the prompt ends in the folder's name; step groups transfer when the labels follow the same
rules; tasks do not yet.

"Within 2 chunks" joins marks at most two chunks apart into one boundary and counts it right when a label is
within two chunks. It is there because the labels sit sometimes on the prompt and sometimes on the first key
after it. Which tolerance is the project's metric is not decided (`evals/rules.json`).

What this shows:

- **As shipped, `light` is worse than a one-line rule on whole recordings.** At 0.5 it marks ten times the
  labelled boundaries; about 3,000 of its marks are keys in the middle of a command or ordinary output
  (`by_kind_of_chunk` in the report).
- `light` was fitted to windows sampled from these same recordings, so these numbers are not held out and are,
  if anything, flattering.
- The rules stop near precision 0.5 because the labels are coarser than commands: 806 commands, 484 labelled
  events. Deciding which commands start a new event needs what the command says, not the window's shape.

The reports are `eval/results/model0_light_whole_20261125.json` and `model0_whole_20261130.json`: counts only, with a
hash of the inputs (the same in both).

##### Steps, groups and phases (KAN-153)

An audit of the 484 labels (25 Nov) found they mean three different things and that the same thing is marked
in two places: 18 recordings put it on the prompt, 17 on the first key. The three commands below take the
question apart. **The three kinds are a proposal, not the project's convention**: the mentors and the eval
owner have not agreed to them, and nothing here changes the labels, `contracts/` or the shipped model.

| Kind of mark | What it is | Where it sits |
|---|---|---|
| step | one command | its first key |
| group | a step that starts a new activity | on that step |
| phase | a stage inside one long command | the output line, or the key typed into the running program |

**1. The old labels, sorted by script.** `python -m model0.marks <xml_dir> <time_dir> --marks-out DIR` places
every label without anyone relabelling. On the 39 recordings (806 steps):

| The 484 labels became | Labels | Notes |
|---|---|---|
| group starts | 418 | on 403 steps. 211 steps had the label on the prompt, 179 on the first key, 2 between them, 11 had more than one |
| phases | 62 | 31 on a key typed into a running program, 31 on a line of output. 7 are within two chunks after a first key |
| unplaced | 4 | 2 before the first step, 2 on a prompt nothing was typed after |

So 403 of 806 steps start a group. The per-recording files name the recordings and stay under
`data/private/`; the report is `eval/results/model0_marks_20261126.json`.

**2. Grouping, asked once per command.** `python -m model0.grouper <xml_dir> <time_dir>` fits a small model
(first word, pause, what came before) on some recordings and scores it on the others:

| Answer | Says yes | Right | Accuracy | Precision / recall / F1 |
|---|---|---|---|---|
| Every step starts a group | 806 | 403 | 0.50 | 0.50 / 1.00 / 0.67 |
| Small model, held out by recording | 440 | 285 | 0.66 | 0.65 / 0.71 / 0.68 |
| The same model, told each recording's share of labelled steps | 426 | 339 | 0.81 | 0.80 / 0.84 / 0.82 |

- **This is the number to beat, not a model to ship.** It is right two times in three, and its F1 is level
  with saying yes every time. Counted the old way (within 2 chunks of any of the 484 labels) it scores F1 0.63
  against 0.64 for every step. No weights are saved.
- **Much of the error is the labellers, not the model.** Told only what share of a recording's steps were
  labelled, which nothing real could know, the same model reaches 0.81. Its accuracy is 0.54 on the 4
  recordings labelled 40% or less (166 steps), 0.68 on the 26 in between (609 steps) and 0.87 on the 9
  labelled 90% or more (31 steps).

The report is `eval/results/model0_grouper_baseline_20261126.json`.

**3. Finding the steps, checked against shell hooks.** In the old recordings a step is whatever the first-key
rule finds, and nothing says the rule is right. `data/samples/SYNTHETIC_steps_v1/` has scripted sessions typed
into real bash and zsh with AutoDocs' capture hooks loaded, so every command is known
([its README](../data/samples/SYNTHETIC_steps_v1/README.md)). `python -m model0.steps <part folder>` scores
splitters that see only the recording:

| Splitter | `tuned_on` (589 steps): found, wrong marks | `held_out` (212 steps): found, wrong marks |
|---|---|---|
| `rule.first_key`: the first key typed after a prompt | 472, 62 | 157, 40 |
| `rule.typed_line`: that key, kept when the line is finished with Enter and has something on it | 577, 3 | 193, 0 |
| `importer`: `capture.live.importer.segment` | 246, 17 | 72, 5 |

- **These are scripted sessions, not real work.** The awkward cases are there on purpose and in no realistic
  proportion, so the totals are not a forecast. Both reports carry `"synthetic": true`.
- `rule.typed_line` was shaped on `tuned_on`, so only its `held_out` column is a check. That part was
  recorded after the rule was fixed and scored once. All 19 steps it misses there are in the scenario that
  changes the prompt mid-session. 16 are on bash 4.4 and 5.0, where the rule learns how a prompt ends from the
  session's first one and loses it when the prompt changes. 3 are on bash 5.2: the prompt `work> `, after a
  command that printed nothing or one lowercase word, is taken for a continuation prompt. That one is a fault
  in the check; it is left in so the held-out number stays held out, and fixing it needs new held-out
  scenarios.
- On `tuned_on` it misses the 12 lines typed before the prompt was back, and its 3 wrong marks are comment
  lines in bash, which the hooks do not count as commands.
- `rule.first_key` is what the whole-recording table above uses and what `marks` builds steps from. Where the
  shell marks its prompts (bash from 5.1, zsh) it finds 289 of 295 steps with 42 wrong marks: empty lines,
  lines given up with Ctrl-C, and prompts reprinted in the middle of a line. On bash 4.4 and 5.0 it finds
  183 of 294, and none with the two prompt themes it has no pattern for. So the 806 steps counted in the old
  recordings are an estimate.
- `importer` is the splitter AutoDocs uses for old recordings (Group 1's code; scored here, not changed). It
  finds none of the 148 zsh steps in `tuned_on` and none with the two prompt themes outside its patterns. On
  bash 4.4 and 5.0 with a prompt it knows it finds 170 of 189. Matching its commands to the hooks' by text
  alone, with no times involved, gives the same picture: 259 of 589.
- **Since KAN-155** the importer learns each prompt from the bracketed-paste mark bash 5.1+ and zsh print with it,
  and knows three more prompt shapes for older bash. Rerun with the same command: `tuned_on` 527 found, 39 wrong
  (was 246, 17); `held_out`, scored once, 129 found, 12 wrong (was 72, 5). Reports:
  `eval/results/model0_steps_SYNTHETIC_*_20261126_KAN-155.json`. The table above is the KAN-153 run.
- `rule.typed_line` reads control keys (Ctrl-C, Ctrl-U), which Parser 0's XML has stripped, so it runs on raw
  recordings only and was not run on the 39 labelled ones.
- **One change after the held-out score, for a reason from other data.** On the mentors' 28 raw recordings
  (517 commands by a hand census of the typed lines, read by Claude; not committed) the rule marked 15 lines
  typed inside a full-screen program, 14 of them in emacs, which turns bracketed paste on when it starts. The
  rule now holds back lines typed while a program has the alternate screen and drops them when it gives the
  screen back, unless the program shows a second prompt mark (screen and tmux host a shell). On those
  recordings that leaves 2 such marks and the same 506 commands found. Both scripted parts score exactly as
  before, so the two reports are unchanged; the held-out part is still a check that the rule was not fitted to
  the 60, but the rule is no longer the one frozen before it was recorded.

Reports: `eval/results/model0_steps_SYNTHETIC_tuned_on_20261126.json` and `..._held_out_20261126.json`, each
with the same counts by scenario, by shell and by prompt theme.

**4. The grouper.** `python -m model0.groups` answers the question in 2 with a model that beats its baselines
on recordings it never saw. It reads about 100 facts about a command and the ones before it (most are which
kind of command followed which): the pause before
it, what kind of command it is (`cd` moves, `ls` looks, `emacs` edits, `git commit` changes history), how
like the previous commands it is (a retry with `sudo` added, the same file names), and whether the previous
command failed or ran long. Nothing after the command is used, so it can answer live.

| Answer | Dev accuracy (538 commands) | Test accuracy (160 commands) | Test F1 | Test ranking inside a recording | Test accuracy at the labeller's count |
|---|---|---|---|---|---|
| Every command starts a group | 0.533 | 0.456 | 0.63 | | |
| The baseline's facts, on the same commands | 0.647 | 0.600 | 0.64 | 0.77 | 0.76 |
| The grouper | 0.736 | 0.731 | 0.76 | 0.86 | 0.85 |

- **The tables in 4 and 5 show today's models (v2, see 6).** The test part was first scored once, blind, by the v1
  weights: 0.725 on the earlier marks, then 0.819 for step groups and 0.906 for tasks. It has been scored again
  since, so it is a check on the fitting and no longer a blind one.
- **The test column is the check.** `model0.groups_data` puts every fourth recording by size (10 of 39) in a
  test part before any score is made. The facts were chosen on the other 29, leaving one out at a time, and the
  test part was scored once, by the weights that are shipped. The majority answer there is right 54% of the time.
- **The commands are cleaner than in 2.** For the 28 labelled recordings that have a raw file, the commands
  come from a census: every typed line ending in Enter, read and marked as a shell command or not (by Claude,
  26 Nov; one reader, not hook truth), with the command line rebuilt from the raw echo. The other 11 have
  Parser 0 XML only and keep first-key steps, one per typed line. That gives 698 commands where 2 counted 806
  steps, and 381 of the 484 labels sit on one. The baseline's row is its eight facts refitted on these
  commands, so the two rows differ only in the facts and the per-recording offset.
- **The labellers do not agree on how fine a group is.** One marked 41 of 44 commands, another 3 of 18, and
  the one session that was labelled twice got different marks. So each training recording gets its own offset
  while the weights are fitted, and `--detail` is that offset at use: 0 is the average recording, above 0
  makes more groups, below 0 fewer. "Ranking inside a recording" is the chance that a real start is scored
  above a non-start (0.5 is a coin). "At the labeller's count" marks as many commands in each recording as its
  labeller did; no model can know that count, so it shows what the level of detail costs: 0.731 becomes 0.85.
- **What it does not show:** that these are the groups a reader of the documentation wants, or how it does
  outside bash sessions on a handful of machines. The test part is 160 commands, so its accuracy is good to
  about 7 points either way.

Try it on a session file: `python -m model0.groups show session.jsonl --detail -1.5` prints the commands with
the groups they fall into. Rebuild and rescore: `python -m model0.groups_data <files> --census census.json
--out commands.jsonl`, then `python -m model0.groups eval commands.jsonl`. The census and `commands.jsonl`
index or hold private recordings, so they stay under `data/private/`. `groups_weights.json` holds fact names
and numbers only. The report is `eval/results/model0_groups_20261126.json`.

**5. Two levels from one labeller.** In 4 the level of detail was the largest loss: on the dev recordings the
grouper is right 73.8% of the time at one setting and 89.6% with the best setting for each recording. So all 698
commands were labelled again by one labeller at two levels, from rules written down first
([GROUP_LABEL_RULES.md](model0/GROUP_LABEL_RULES.md)): a **task** is a stretch of work with one outcome, and a
**step group** is one immediate purpose inside it. The labeller is Claude (AI), reading each session's commands
without the earlier marks or the grouper's scores. The same facts, fitting and split as in 4:

| Answer learnt | Starts among the 698 commands | Dev accuracy | Test accuracy | Majority answer on test | Test F1 | Test ranking inside a recording |
|---|---|---|---|---|---|---|
| The earlier teams' marks (4) | 360 | 0.736 | 0.731 | 0.544 | 0.76 | 0.86 |
| Step groups | 385 | 0.840 | 0.869 | 0.538 | 0.88 | 0.93 |
| Tasks | 164 | 0.907 | 0.925 | 0.738 | 0.84 | 0.99 |

- **One consistent labeller is much easier to learn.** That is the whole gain: nothing in the model changed.
- **The new labels and the earlier marks agree on 76% of commands** at the step level (kappa 0.52) and 66% at the
  task level (kappa 0.33). So a second reader agrees with the earlier labellers about as often as the grouper in 4
  does, which says 4 was near what those labels allow.
- **What this does not show:** that a person would draw the same groups. The labeller also chose the grouper's
  facts, so the labels may lean towards what those facts can see, and no person has checked them. The test part
  is the same 10 recordings as in 4, so it is no longer unseen by the author, only by the fitting.

`python -m model0.groups show session.jsonl --label task` (or `step`) uses these models. Weights:
`groups_weights_task.json` and `groups_weights_step.json`, fitted on the dev part. Reports:
`eval/results/model0_groups_task_20261126.json` and `..._step_20261126.json`. Rebuild with
`python -m model0.groups_data <files> --census census.json --labels labels.json --out commands.jsonl`, then
`python -m model0.groups eval commands.jsonl --label task`. The labels file holds one letter per command and
indexes private recordings, so it stays under `data/private/` with the census.

**6. Stages of a job, and the mentors' layered sessions (v2).** The mentors' repository has five sessions that
were not used before (building GNU `hello`, `bc`, `m4`, `guile` and `help2man` on Alpine, in busybox `sh`), each
annotated by them in layers: overarching goals, subgoals, individual commands, and lines typed inside a program.

- **Finding the commands carried over.** All 110 of their individual commands land on a command the line-level
  first-key finder found, once the terminal's cursor answers are taken out (busybox asks where the cursor is at
  every prompt, and the answer is recorded as if typed). One step of ours was text typed inside `vi`. Their 5
  annotations of lines typed inside `bc` and Guile are not found at all: nothing here looks inside a program.
- **Grouping did not, at first.** The v1 task model, fitted on the older recordings only, said 11 goal starts and
  6 matched the mentors' 13 overarching goals. It cut on pauses, where their goals are stages of a job, and it
  split the loop they keep as one subgoal: configure fails, install the missing package, configure again.
- **v2 adds facts for that**: the stage a command belongs to (fetch, unpack, configure, build, install, check),
  whether the job moved to a new stage, and the fix-and-retry loop. The five sessions were labelled at the two
  levels of 5, following the mentors' goals and subgoals where they exist, and join the training data.

| Scored on | Tasks, v1 facts | Tasks, v2 | Step groups, v1 facts | Step groups, v2 |
|---|---|---|---|---|
| The five layered sessions, one left out (111 commands) | 0.802 | 0.883 | 0.910 | 0.919 |
| The older test part (160 commands) | 0.906 | 0.925 | 0.819 | 0.869 |
| The older dev part (538 commands) | 0.914 | 0.907 | 0.846 | 0.840 |

- The v1 column for the layered sessions is from a run with the layered sessions in training and the v1 facts; it
  is not in a committed report. Everything else is in the reports named in 4 and 5.
- **Against the mentors' own goal and subgoal starts** the v2 task model says 19 starts and 9 are theirs (they
  have 19). Its accuracy there, 0.82, is level with never saying start (0.83), so against their layers it ranks
  starts well (0.81) but does not yet place them. The labels it was fitted to agree with their starts on 85% of
  commands.
- **What this does not show:** a blind test. The stage facts were written after reading these five sessions, and
  five sessions of one kind of job is a small base. The next check has to be sessions nobody here has read.

`python -m model0.groups_data ... --layered <folder of *_session.annotated.xml>` adds them as a part of their own.

**6a. Where a host change counts (v3, 30 Nov).** `host_changed` fired on the first command at a new host's prompt,
also right after the `ssh` that went there, so the scripted sessions in
[SYNTHETIC_sessions_v1](../data/samples/SYNTHETIC_sessions_v1/README.md) got a second task start one step after
each ssh. v3 splits it: `host_changed_by_previous` when the step before opens a shell elsewhere (`ssh`, `mosh`,
`telnet`, `slogin`, `rsh`), `host_changed` for any other way (a shell left, a `screen` window switched). A shell
left with Ctrl-D (`lines.leaves`) now carries the host it was left on, so the command after it shows the move back.
Refitted on the same data, the per-command scores of 4 and 5 move by at most one command: the earlier teams' marks
test F1 0.750 (0.757 in v2), tasks on the layered sessions 0.708 (0.723), the rest equal (reports
`eval/results/model0_groups_20261130.json`, `model0_groups_step_20261130.json`, `model0_groups_task_20261130.json`).
End to end on the 39 recordings, 0.699 within 1 chunk (0.698); on the scripted sessions, task starts 0.45 (0.40).

- **The two label sets disagreed about ssh.** On the mentors' recordings both the `ssh` and the first command on
  the new host were task starts in 16 of 18 cases ("get onto the host" was a task of its own); in the scripted
  sessions only the `ssh` is, since each script says what the visit is for. One labeller, days apart. Settled in 6c:
  the scripted sessions' way, for all the data.

**6b. A fix stays with the job it fixes (v4, 1 Dec).** Use Case 1 asks that a learner see what was tried, what failed
and how it was fixed as one piece of work. The `step` weights split it: "configure fails, install what it lacked,
configure again" became two step groups, starting again at the install, because Claude's step labels on the mentors'
layered sessions marked 16 of the 20 such installs as a start. The mentors keep the whole loop as one subgoal, and
so do the scripted sessions. Rule 8 in [GROUP_LABEL_RULES.md](model0/GROUP_LABEL_RULES.md) now says so: an install
straight after a configure, build or install step, or after a run of such installs, continues that step's group.
`groups.fixes_a_job` is that test. The 16 labels were changed by script with it, and the grouper reads it as a new
fact, `fix_inside_a_job`. Refitted:

| | v3 | v4 |
|---|---|---|
| step groups, test part (160 commands, accuracy) | 0.869 | 0.875 |
| step groups against the mentors' own goal and subgoal starts (layered, 111 commands) | 17 of 19 found, 72 said, accuracy 0.486 | 17 of 19 found, 56 said, accuracy 0.631 |
| scripted sessions, step-group starts (F1 within 1 chunk) | 0.839 | 0.849 |
| the 39 recordings end to end (`model0.steps+groups`, within 1 chunk) | 0.699 | 0.699 |

Task scores and the earlier teams' marks score the same as in v3: no task label changed, and the earlier teams' marks
hold no fix inside a job, so that model's weight for the new fact is 0. In the three `build_from_source` sessions the failed
`./configure` now starts the group, and the install, the `sudo` install and the second `./configure` continue it.
Not blind: the rule was written after this case was seen, and the layered sessions are in the training data. Reports:
`eval/results/model0_groups_20261201.json`, `model0_groups_step_20261201.json`, `model0_groups_task_20261201.json`,
`model0_sessions_SYNTHETIC_held_out_20261201.json`.

**6c. One labelling convention for all the data (v5, 1 Dec).** The labels on the mentors' recordings and the
scripted sessions disagreed in two places, so fitting on one set and scoring on the other measured labelling habits
as much as the model. [GROUP_LABEL_RULES.md](model0/GROUP_LABEL_RULES.md) now settles both, and every label set
follows it:

- **Moving between hosts.** The `ssh` (or a `screen` reattach) starts the task done on the other host, and the first
  command there starts a step group, not a second task. Leaving that host is a step group of its own, and the first
  command back starts a task when it turns to something else. The labels on the mentors' recordings had marked both
  the move and the first command there as tasks. A script changed 36 of their marks, all in the dev and test parts:
  33 first commands on another host from `T` to `s`, 2 `exit`s from `T` to `s`, and 1 first command back from `.` to
  `T`. The scripted sessions were already marked this way. Why this way: a one-line summary names what was done on
  the host, not the login. The earlier teams' marks start a group at both commands (14 of 19), and an `s` keeps that.
- **Rule 8 covers any failed step**, not only a job's configure, build or install: "the script fails for want of a
  module, install it, run the script again" is one step group. No label changed, as no install in the mentors'
  recordings follows another kind of failed command; the scripted sessions were already marked this way.
- `test_the_scripted_marks_follow_the_label_rules` checks every committed scripted session against both: 15 logins,
  21 leavings, 24 fixes and reruns.

In the grouper, `fixes_a_job` now takes the failure flags, so an install after any failed command counts, and a new
fact, `retry_of_the_fixed_step`, finds the step run again. The task and step models apply rule 8 as a rule: a command
those two tests find never starts a group (`RULE_8` in `groups.py`). In the labels all 33 such commands continue a
group (20 fixes and 13 reruns, all in the layered sessions). As a weight alone the new fact got only -0.38, since it
fires together with the older retry facts, and the script's rerun still started a group. Refitted on the new labels:

| | v4 | v5 |
|---|---|---|
| step groups, test part (160 commands, accuracy) | 0.875 | 0.863 |
| step groups against the mentors' goal and subgoal starts (layered, 19 starts) | 17 found, 56 said | the same |
| tasks, test part: accuracy (majority answer), task starts | 0.925 (0.738), 42 | 0.919 (0.788), 34 |
| tasks, test part, F1 | 0.84 | 0.78 |
| tasks on the layered sessions (labels unchanged), F1 | 0.71 | 0.57 |
| tasks against the mentors' goal and subgoal starts (layered, 19 starts) | 9 found, 20 said | 8 found, 14 said |
| scripted `held_out`: step groups, tasks (F1 within 1 chunk) | 0.849, 0.450 | 0.847, 0.528 |
| scripted `held_out_2`: step groups, tasks | 0.799, 0.621 | 0.804, 0.615 |
| the 39 recordings end to end (`model0.steps+groups`, within 1 chunk) | 0.699 | 0.699 |

- **The step model, the one Use Case 1 reads, is unchanged within a command or two**, and now keeps the failed
  script, the installs and the rerun as one group in all three `report_needs_a_module` recordings, as it already did
  for the builds in `tally_build` and `build_from_source`.
- **Task scores on the mentors' recordings fall**, because the 33 easiest starts (the command after a login, which
  the change of host gives away) are no longer starts. The task model now says fewer starts (25 on the test part
  against 34 labelled) and misses more, on the layered sessions too. On the scripted sessions, which were written in
  this convention, task F1 rises on `held_out` (wrong starts 46 to 13) and holds on `held_out_2`. Tuning the task
  model's level of detail is the next step.
- **Not blind any more:** the script case came from `held_out_2`. Its first scores (v3 and v4) stay committed; a new
  blind check needs new sessions.

Reports: `eval/results/model0_groups_task_v5_20261201.json`, `model0_groups_step_v5_20261201.json`,
`model0_groups_v5_20261201.json` (the earlier teams' marks: the same as v4, as both new facts weigh 0 there),
`model0_sessions_SYNTHETIC_held_out_v5_20261201.json` and `model0_sessions_SYNTHETIC_held_out_2_v5_20261201.json`.

**6d. A third blind part, and a task offset that did not carry over (2 Dec).** v5's task model marks fewer task
starts than the labels have: 25 on the test part against 34, and 14 on the mentors' layered sessions against 28. The
grouper is fitted with an offset per recording, so at offset 0 it marks as many starts as the average training
recording. v6 (f17f885) picked the task model's offset on held-out scores: each dev and layered recording scored by a
model fitted without its session, and the offset from -1.0 to +2.0 (by 0.2) with the highest F1 over them. It chose
+0.6 for tasks and 0 for step groups. On the mentors' test part task F1 went from 0.780 to 0.794 (29 starts said, 25
right; `model0_groups_task_v6_20261202.json` in f17f885).

v6 was committed before the third blind part, `held_out_3` ([its README](../data/samples/SYNTHETIC_sessions_v1/README.md)),
was scored. There, and on the first two scripted parts, the offset did no good:

| Task starts, F1 | v5 | v6 |
|---|---|---|
| mentors' test part (per command) | 0.780 | 0.794 |
| scripted `held_out_3`, blind (within 1 chunk) | 0.486 | 0.475 |
| scripted `held_out` | 0.528 | 0.413 |
| scripted `held_out_2` | 0.615 | 0.533 |

The last two v6 scores are from a run on f17f885 and are not committed. So v6 was reverted, and the grouper stays v5.
The offset was set mostly by the layered sessions (dev F1 stayed between 0.67 and 0.70 from -1.0 to +0.6). In
`held_out_3` the extra marks were mostly wrong: 2 more right, 9 more wrong. The task model's weakness is not its
threshold. At v5 it finds 26 of the 63 task starts in `held_out_3`, so it needs facts that tell when work turns to
something else.

`held_out_3` also showed, at v5: step groups 0.862, the best first score of the three parts; and steps 253 of 279,
with all 26 missed in three bash 5.0 recordings whose prompt (`PS1='λ \W '`) ends in the folder's name. Without
bracketed paste a prompt is known by its last two characters (`steps.prompt_test`), so after the first `cd` no
prompt is known, and every line after a `cat` or `python3` reads as typed into it. Reports:
`eval/results/model0_sessions_SYNTHETIC_held_out_3_first_score_v5_20261202.json` and `..._v6_20261202.json`.

So `prompt_test` now also knows a prompt by how the first one starts, when that is a short mark with no ASCII letter
or digit, then a space, then more (`λ ` in `λ ~ `; `steps.prompt_start`): output whose last line begins with the mark
and ends in a space. A prompt like `$ ` or `dev@box:~$ ` has no such start and is read as before. With it, `held_out_3`
finds 279 of 279 steps; step groups 0.897 and tasks 0.491 (`model0_sessions_SYNTHETIC_held_out_3_v5_20261202.json`).
Nothing changed on the mentors' 39 recordings, on `held_out` or on `held_out_2`. `held_out_3` is no longer blind for
steps.

**6e. The exit that ends a recording (v7, 2 Dec).** At v5 the step model called the `exit` that ends a scripted
session a new step group in 63 of the 72 sessions, and the task model called it a new task in 34. Rule 5 of "Moving
between hosts" in [GROUP_LABEL_RULES.md](model0/GROUP_LABEL_RULES.md) says it continues the last group, and every
script marks it so. Only 2 of the 44 labelled recordings the grouper is fitted on end with an exit, so the weights read
a final exit like any other, and `exit` shares its class (`remote`) with `ssh`. In `held_out_3` these exits were 21 of
the 24 wrong step-group starts.

v7 applies rule 5 as a rule in the task and step models, as v5 did rule 8 (`RULE_5` in `groups.py`): the last command
does not start a group when it is `exit`, `logout` or Ctrl-D and the caller says the recording ended
(`scores(..., ended=True)`). The scorers, `show` and the dashboard read finished sessions and pass it; a live caller
would pass it once the shell has closed. Counting the shells opened before an exit is not enough: one of the mentors'
recordings begins on another host, and its first `exit` leaves that host. One label changed to follow the rule: the
final exit of one dev recording, from `T` to `.`; the other already had `.`. The task and step models were refitted.
The earlier teams' model has no rule, and its weights are the same.

| | v5 | v7 |
|---|---|---|
| step groups, test part (160 commands): accuracy, F1 | 0.863, 0.872 | 0.875, 0.884 |
| tasks, test part: accuracy, F1 | 0.919, 0.780 | the same |
| tasks, dev part (one session held out at a time), F1 | 0.682 | 0.674 |
| tasks on the layered sessions, F1 | 0.571 | 0.605 |
| scripted `held_out`: step groups, tasks (F1 within 1 chunk) | 0.847, 0.528 | 0.891, 0.565 |
| scripted `held_out_2`: step groups, tasks | 0.804, 0.615 | 0.874, 0.762 |
| scripted `held_out_3`: step groups, tasks | 0.897, 0.491 | 0.946, 0.563 |
| the 39 recordings end to end (`model0.steps+groups`, within 1 chunk) | 0.699 | 0.699 |

- **Wrong step-group starts in the three scripted parts fell from 39, 36 and 24 to 18, 15 and 3.** Right ones stayed
  the same, except in `held_out_2` (125 to 128).
- **Task recall did not change.** In `held_out_3` the task model still finds 27 of the 63 task starts; the gain is
  fewer wrong ones (20 to 6). New facts about when work turns to something else are still the next step for tasks.
- **On the 39 recordings every number is the same** as in `eval/results/model0_whole_20261130.json` (a run on 2 Dec).
  The rule is not in the model scored there.
- **Not blind:** the problem was found by reading all three scripted parts, and the rule is scored on them.

Reports: `eval/results/model0_groups_task_v7_20261202.json`, `model0_groups_step_v7_20261202.json`,
`model0_groups_v7_20261202.json`, and `model0_sessions_SYNTHETIC_held_out_v7_20261202.json`, `..._held_out_2_v7_...`
and `..._held_out_3_v7_...`.

**6f. What ends a task, and a login starts one (v8, 2 Dec).** At v7 the task model found almost no task start after
a session's first command in the scripted parts (3 of 75), and 23 of the 34 task starts on the mentors' test part. Two
things stood out. On the mentors' recordings the command after a `git commit` starts a task 40 of 42 times, but no
fact said "the previous command was a commit", only "the previous command was a git command", which `git diff` and
`git status` are too. And a move between hosts, which the label rules make a task start, is rare in the mentors'
recordings: 20 logins, 5 of them after a session's first command, and 5 exits.

v8 adds three facts: `previous_was_commit`; `previous_left_a_shell` (`exit`, `logout`, Ctrl-D); and
`opens_a_shell_elsewhere` (`ssh` with a host and no command to run there, `mosh`, `telnet`; not a retry of a login just
before it, by host rule 2). The task and step models apply host rule 1 as a rule (`RULE_1`): such a login starts the
task done there. The labels have it 19 of 20 times on the mentors' recordings; the other is an `ssh` after two failed
`scp` to the same host, which the labeller kept with the copy. All three models were refitted on the same labels.

Fitting the scripted parts as well was tried and left out: it raised the scripted scores (task F1 0.79, 0.91 and 0.80
on the three parts, each scored by a model fitted without it) but lowered task F1 on the mentors' test part from 0.871
to 0.793 (per command, without the rule, from a run on 2 Dec, not committed). The facts were chosen on the mentors' dev part and the first three scripted parts;
the blind part below was scored once, after v8 was frozen.

| | v7 | v8 |
|---|---|---|
| tasks, test part (per command): accuracy, F1 | 0.919, 0.780 | 0.950, 0.871 |
| tasks, dev part (one session held out at a time), F1 | 0.674 | 0.723 |
| tasks on the layered sessions, F1 | 0.605 | 0.571 |
| step groups, test part: accuracy, F1 | 0.875, 0.884 | 0.875, 0.885 |
| step groups, dev part, F1 | 0.861 | 0.871 |
| the earlier teams' marks, test part, F1 | 0.750 | 0.764 |
| the 39 recordings end to end (`model0.steps+groups`, within 1 chunk) | 0.699 | 0.706 |
| scripted `held_out`, `held_out_2`, `held_out_3`: tasks (F1 within 1 chunk) | 0.565, 0.762, 0.563 | 0.600, 0.762, 0.778 |
| scripted `held_out_2`: step groups | 0.874 | 0.866 |
| **`held_out_4`, blind: tasks** | **0.529 (27, 9, 39)** | **0.703 (39, 6, 27)** |
| `held_out_4`, blind: step groups | 0.934 | the same |

- **Task recall rose on the blind part from 27 to 39 of 66 starts**, with fewer wrong ones (9 to 6).
- **Still missed in `held_out_4`, per shell:** five changes of subject with no commit between them (a `sed` on the data
  after running the app, a build after changing a version pin), two first commands after leaving a host, and one after
  a commit. Two wrong starts: `./configure` and `make` in a source build. A first command back from a host that carries
  on the job (`git tag` after checking a deploy) is rightly left inside it.
- **The layered sessions lost one task start** (13 to 12 right), and the step model two right marks in `held_out_2`.

Reports: `eval/results/model0_groups_task_v8_20261202.json`, `model0_groups_step_v8_20261202.json`,
`model0_groups_v8_20261202.json`, `model0_sessions_SYNTHETIC_held_out_v8_20261202.json` (and `_2_`, `_3_`), and the
blind part's first scores `model0_sessions_SYNTHETIC_held_out_4_first_score_v7_20261202.json` and `..._v8_...`. The 39
recordings: a run on 2 Dec, not committed (counts only, like `model0_whole_20261130.json`).

**6g. A second stage for one weight (v9, 3 Dec).** After v8, the first command after a shell on another host is left
was still missed. Host rule 4 makes it a task start unless it carries on the same job, and it is one 42 of 45 times in
the first four scripted parts. The labelled recordings have 3 such commands, so the weight of `previous_left_a_shell`
came out near zero (-0.17).

Fitting every weight on the scripted sessions as well was tried again, this time leaving out their pause facts (their
pauses are a script's, not a person's): the scripted parts rose to between 0.79 and 0.94, but task F1 on the mentors'
test part fell from 0.871 to 0.781 and on the layered sessions from 0.571 to 0.462. So v9 fits one weight there and
nothing else. `groups.second_stage` takes the model fitted on the labelled recordings, holds its score fixed, and fits
an extra weight for the facts in `SECOND_STAGE` (one: `previous_left_a_shell`) on the scripted parts `held_out` to
`held_out_4`; a bias is fitted with it and thrown away, so the level of detail stays what the labelled recordings
gave. The extra weight is +4.25. `python -m model0.groups train commands.jsonl --label task --scripted <parts>` does
it, and the weights file says which parts were used. The step and earlier-teams models are the same as v8: a second
stage for the step model changed no answer.

Two kinds of fact for a change of subject were also tried, on the labelled recordings and as second-stage weights, and
left out: "changes another file than the last one changed" and "reads another file than the last one changed". They
found no more task starts in the scripted parts and lowered the mentors' dev or test scores. In the scripted sessions
a change of subject with no commit before it has nothing to lift it: the task model starts at -2.3, and a long pause
is one of the things it reads. The scripts pause for a second or two, so the guess was that the scripted parts
understate how the model does on this case in a person's session. `held_out_6` (6h) tested that guess, and it was
mostly wrong.

| | v8 | v9 |
|---|---|---|
| the mentors' recordings: tasks dev, layered, test (F1); step groups; the earlier teams' marks | 0.723, 0.571, 0.871 | the same, every count |
| **`held_out_5`, blind: tasks** (F1 within 1 chunk; right, wrong, missed) | **0.771 (47, 6, 22)** | **0.828 (53, 6, 16)** |
| `held_out_5`, blind: steps; step groups | 258 of 258; 0.921 | the same |
| scripted `held_out` to `held_out_4`: tasks (now fitted on for that weight) | 0.600, 0.762, 0.778, 0.703 | 0.765, 0.870, 0.872, 0.750 |

- **v8's gain held on a second blind part** (47 of 69 task starts found), and v9 found 6 more with no more wrong ones.
- **The four fitted parts score the same when the weight is fitted without them** (0.765, 0.870, 0.872, 0.750 per
  command, each part left out in turn; a run on 3 Dec, not committed): the weight does not depend on which parts.
- **Still missed in `held_out_5`, per shell:** five changes of subject with no commit before them (and in zsh a
  backup started after a commit). Wrong: `make` after a 95-second break in a source build (the next step of the same
  job), and one `exit` leaving a host.

Reports: `eval/results/model0_groups_task_v9_20261203.json` (with the second stage fitted after every first-stage
fit), `model0_groups_step_v9_20261203.json`, `model0_groups_v9_20261203.json`,
`model0_sessions_SYNTHETIC_held_out_v9_20261203.json` (and `_2_`, `_3_`, `_4_`), and the blind part's first scores
`model0_sessions_SYNTHETIC_held_out_5_first_score_v8_20261203.json` and `..._v9_...`.

**6h. An exit never starts a task; work after a `cd`; and a part paced like a person (v10, 3 Dec).** Read over the
first five scripted parts, v9's errors had two patterns that the label rules already settle.

- **An `exit` was called a task start** 6 times. By host rules 3 and 5, leaving a host is a step group and the last
  exit continues, so no exit starts a task; none of the 5 in the labelled recordings does. The task model now applies
  that as a rule (`RULE_3`).
- **The first work after a `cd` was missed as a step-group start** 27 times (`cd proj`, then `grep`, `echo` or `git`).
  Step rule 1 groups `cd`, `ls` and `pwd`; the grouper's class `look` also holds `cat`, `grep` and `echo`. In the
  labelled recordings `ls` or `pwd` after a `cd` starts a step group 0 of 59 times, and any other command that is not
  a `cd` 39 of 43 times. Two facts now tell them apart: `looks_around_after_nav` and `work_after_nav`.

All three models were refitted on the same labels; the task model's second stage is as in v9.

`held_out_6` is the blind part, and the first paced like a person. The pause before each line is drawn from the
pauses in the mentors' test part for lines of the same mark (nine deciles per mark in `session_scenarios.py`, cut at
130 s). In that part 4 in 10 task starts follow a pause of over 30 s, and 1 in 20 of the commands that continue.

| | v9 | v10 |
|---|---|---|
| **`held_out_6`, blind: step groups** (F1 within 1 chunk; right, wrong, missed) | **0.930 (172, 3, 23)** | **0.947 (178, 3, 17)** |
| **`held_out_6`, blind: tasks** | **0.796 (45, 8, 15)** | **0.818 (45, 5, 15)** |
| `held_out_6`, blind: steps | 249 of 249 | the same |
| the mentors' recordings, tasks: dev, layered, test (F1) | 0.723, 0.571, 0.871 | 0.739, 0.571, 0.871 |
| the mentors' recordings, step groups: dev, layered, test | 0.871, 0.891, 0.885 | 0.875, 0.881, 0.886 |
| the earlier teams' marks: dev, test | 0.784, 0.764 | 0.784, 0.771 |
| the 39 recordings end to end (`model0.steps+groups`, within 1 chunk) | 0.706 | 0.706 |
| scripted `held_out` to `held_out_5`, step groups (not blind) | 0.891, 0.866, 0.946, 0.934, 0.921 | 0.879, 0.885, 0.938, 0.955, 0.954 |
| scripted `held_out` to `held_out_5`, tasks (not blind) | 0.765, 0.870, 0.872, 0.750, 0.828 | 0.765, 0.870, 0.895, 0.750, 0.857 |

- **Both changes carried over to the blind part:** 6 more step-group starts found, 3 fewer wrong task starts.
- **The guess in 6g about pauses was mostly wrong.** With a person's pauses the task model still misses five task
  starts per shell, all changes of subject with no commit before them, several after a pause of over two minutes
  (`wc -l notes.txt` after work on the data, `sh build.sh`, `vim README.md` after a deploy). After a pause of over
  30 s it found 13 of 23 task starts, after a shorter one 8 of 13. A pause of over two minutes adds about 2.0 to a
  score that starts at -2.3, and in the mentors' test part a pause of over 30 s comes before 13 commands that are not
  task starts and 10 that are. So this miss is the model's, not the scripts': it does not read what a command is about.
  The tagger's goal for each step is the nearest thing in the pipeline that does.
- **Two step-group scores fell** (`held_out` and `held_out_3`): those two scripts mark `git status` straight after a
  `cd` as continuing, where the labelled recordings and the later scripts make such a command a start. The marks were
  left as recorded.
- **The wrong task starts that remain** are stages of a source build (`make` after `./configure`). The labels on the
  mentors' recordings make a build after a configure a new task 5 times of 6; the scripts keep a whole source build
  as one task. Which is right is a question about the convention, and it is open.

Reports: `eval/results/model0_groups_task_v10_20261203.json`, `model0_groups_step_v10_20261203.json`,
`model0_groups_v10_20261203.json`, `model0_sessions_SYNTHETIC_held_out_v10_20261203.json` (and `_2_` to `_5_`), and
the blind part's first scores `model0_sessions_SYNTHETIC_held_out_6_first_score_v9_20261203.json` and `..._v10_...`.
The 39 recordings: a run on 3 Dec, not committed (0.7056; v9 0.7064).

**7. What each typed line is.** A step is one command, but people also type into the programs commands start:
answers to their questions, passwords, lines at a program's own prompt (Python, Guile, `bc`), keys in an editor or
a pager. The mentors annotate the third kind in a layer of its own. `python -m model0.lines show recording.cast`
gives every typed line one of six kinds (`command`, `empty`, `secret`, `answer`, `program`, `full_screen`) and
sums up, per command, what was typed into it ("3 answers to its questions, 1 password (not shown)"). It reads the
screen as a terminal would: the alternate screen a full-screen program switches to (and `screen` or `tmux`, which
hold it to show a shell), the terminal's answers to an editor, a pager's or editor's status line, a password prompt,
whether what was typed was echoed, and a shell prompt coming back part way through a line. The text of a line typed
at a password prompt, or typed and not echoed, is never kept, whatever kind the line gets.

| Scored on | Lines | Right | What the truth is |
|---|---|---|---|
| `SYNTHETIC_steps_v1/tuned_on` (60 scripted sessions) | 716 | 716 | shell hooks for commands; the scenario script for what was typed into a program |
| `SYNTHETIC_steps_v1/held_out` (16) | 220 | 220 | the same; 215 before any rule was tuned, and only 8 of its lines are not commands |
| The mentors' 28 raw recordings | 889 | 887 | Claude's reading of every typed line (517 commands, 57 passwords, 9 answers, 300 lines of keys in full-screen programs, 3 lines in a program, 3 blank); not committed |
| The mentors' five layered sessions | 5 of their annotations of lines inside a program | 3 found | their own layer; the 2 missed are the Ctrl-D that leaves the program, which Parser 0's XML does not keep |

- **The rules were written and tuned on the first and third rows**, so those are not checks. The fourth row is
  the outside one, and it is small: 4 lines we call `program` there, all inside one of the mentors' annotations; all
  10 answers to `setup-apkrepos`'s question and the keys typed in busybox `vi` are told apart from them.
- **Some knowledge is put in by hand**: the prompts of common interactive programs, the status lines of common
  pagers and editors, and which programs read lines from a person. A program outside those lists is judged by the
  general rules only.
- **Not done:** marking a program line as its own step in the session file, which needs a change to `contracts/`
  agreed with Groups 1 and 2; and the Ctrl-D or `exit` that leaves a program, as a step of its own. What was done
  inside a full-screen program is in 8.
- **Fixed while building 8**, each found on the screen recordings and checked against their hooks: vim 9's
  bracketed-paste mark and its ruler ("37%") no longer read as a shell prompt; a command typed straight after
  quitting a pager starts at its own first key; a Tab-completed command is named as the screen shows it
  (`Line.command`); keys typed before an editor has drawn its screen go to the editor. The four rows above are
  unchanged by these fixes.
- **The importer takes its commands from here** (KAN-153, `capture/live/importer.py`), when the typed keys were
  recorded. For that, a line completed with Tab, recalled from history, found with Ctrl-R or edited with the arrow
  keys is read back from the screen (`_typed_line`): moves left and right, a list of completions under the line,
  zsh's right prompt, a long line the terminal wrapped (`classify(..., width=)`), the echo of the last key arriving
  after Enter over a slow link. In a scrubbed recording a placeholder is wider or narrower than the value it
  replaced, and the shell counted its moves in the old columns. The importer passes each placeholder's old width
  (`classify(..., cells=)`, lengths only, taken from the scrubber's map and never stored), so a placeholder takes
  the columns its value took and every move lands where it did. Without them, a move to a column counted from the
  left edge is placed by the narrowest such move seen at that prompt. Either way a prompt drawn again is cut where
  the first one ended. A prompt holding `<PASSWORD_1>` (the scrubber's mark for a name that is also a
  password) is not a password question. All 80 command lines in `SYNTHETIC_steps_v1` typed with control keys now
  read as the hooks recorded them, but for a directory's trailing slash. The four rows above are unchanged.
- **Two gaps found by scoring end to end** (30 Nov, `model0.whole`'s `model0.steps+groups` row). In Parser 0's XML a
  control key typed first at an empty line (Ctrl-R, for one) is an empty chunk, since Parser 0 took the character out;
  the line now starts there, as in the raw recording, where it started three or more chunks later before. A key
  that a prompt follows starts nothing. And a shell left with Ctrl-D at an empty prompt (an ssh session, `su`) is
  a step of its own: `lines.leaves` finds it, the key in a raw recording, an empty key that the shell answers with
  `exit` or `logout` in the XML. `classify` is unchanged for raw recordings, and leaves are not lines, so the
  importer and the four rows above are unchanged. A prompt for `leaves` is the recording's own (`steps.prompt_test`)
  or a screen line that ends like a shell's prompt, as `classify` reads one: a shell on another host draws its own.
- **A command typed over several lines is one step** (30 Nov). `groups.from_chunks`, which makes the steps for the
  grouper and `model0.whole`, joined nothing: a heredoc, a loop or a `\` continuation gave a step for every line
  (19 steps in `SYNTHETIC_steps_v1`'s `multiline` sessions, where the hooks ran 12). It now asks the importer's
  `more_of` whether a line typed at a continuation prompt is more of the command above, so both read it the same
  way. The 39 labelled recordings and the scripted sessions score as before: none of their steps was cut this way.

Reports: `eval/results/model0_lines_SYNTHETIC_tuned_on_20261127.json` and `..._held_out_20261127.json`, counts only.

**8. What was done inside a full-screen program.** `python -m model0.screens show recording.cast` says, for each
command that opened an editor, a pager or a process list, what was done there, for example
`vim app.py: saved app.py, searched for 'total', left without saving the last changes (23 keys)`. A program like
that redraws the screen with cursor moves, so its output read as text is a jumble. `model0.screens` replays it
through a terminal emulator (pyte, the one capture's scrubber uses, now also in `requirements.txt`) and reads the
screen as the person saw it at each key:

- a prompt the program drew, when Enter ends it: vim's `:` and `/` lines, less's `/`, nano's `Search:` and
  `Write to File:`, emacs's `Find file:` and `Query replace`, htop's `Search:`;
- the answer to a question on the screen, such as `n` at nano's `Save modified buffer?`;
- the program's message after an action (`"todo.txt" [New] 2L, 18B written`, `Wrote /home/dev/notes.txt`). A save
  asked for by keys waits for that message, and a message drawn again with no key pressed since is not a new save;
- a single key from the program's own table (`G` in less, `M` in htop, `ZZ` in vim). For htop's kill key, the
  process is the row it had selected;
- an emacs search, counted when its `I-search:` prompt goes away;
- a pager's place when it was left, from its status line ("stopped at line 47").

The per-command summary (`lines.describe`, and `screens.inside` for a whole recording) uses this in place of "N
lines of keys in a full-screen program".

| Scored on | Visits | Every action right | Actions: real / said / right |
|---|---|---|---|
| `SYNTHETIC_screens_v1/tuned_on` (12 scripted sessions) | 24 | 24 | 32 / 32 / 32 |
| `held_out` (10), scored once by the first draft | 16 | 10 | 28 / 26 / 24 |
| `held_out_2` (10), written after the fixes it showed, scored once | 16 | 14 | 30 / 28 / 28 |
| both held-out parts, with the code now | 32 | 32 | 58 / 58 / 58 |
| the mentors' raw recordings: 27 visits to emacs and man | 27 | 27 | 27 / 27 / 27 |

- **The truth** in the screen set is the script's: what its keys do there (save, discard, search, go to the end,
  sort, tree, kill). Each save is also checked against the disk: every save said, in every part, is of a file that
  changed.
- **The held-out scores are the second and third rows.** After the first, four faults it showed were fixed (vim's
  `ZZ` counted twice; vim's ruler read as a shell prompt, which cut a `:q!` off its visit; a pager status line that
  is a `/tmp` path read as a search being typed; less's `:n` read as an open prompt). `held_out_2` was then written
  and recorded, and scored once: it missed two saves where nano 9 asks `Write to File:` with a capital F, fixed
  since. Neither part is held out any more.
- **The mentors' row is not a check.** Claude labelled those visits from their keys and status rows before the
  reader ran on them, then wrote the emacs rules while reading the same rows, and corrected one label after the
  reader disagreed (a "Wrote" message emacs erased before the next key). No person has checked the labels. Their
  recordings have no vim, nano, less or htop visits.
- **Not covered:** a program inside `screen` or `tmux` (the recording holds their redraws, not the program's own
  output); Parser 0's XML (its escape characters are gone, so no screen can be replayed); htop's F6 sort menu and
  top's kill (which asks for a process number); what changed in a file beyond its name; and showing this on the
  dashboard, which needs the recording at import time or a field in the session format.

Reports: `eval/results/model0_screens_SYNTHETIC_{tuned_on,held_out,held_out_2}_20261127.json` (the code now) and
`..._held_out_first_score_...` and `..._held_out_2_first_score_...` (the one score each part got while held out).

Retrain after changing a feature: `python -m model0.light train train.jsonl` (about a second). The training
file is `Jaiccc/model0_boundary_predict_streaming` on Hugging Face (MIT); it is not in git, so keep it under
`data/private/`.
Checking a quantization's speed and quality before serving it: `python eval/quant_eval.py` (KAN-52), see
[HANDOVER.md](HANDOVER.md) §11.

## Local/cloud router (KAN-9)

Every model call in the pipeline goes through `model_router`. It answers simple work with the local model and
sends hard work to a cloud model only when policy allows, and it logs every decision. The policy, the
decision log and the acceptance tests are in [docs/KAN-9-llm-router.md](../docs/KAN-9-llm-router.md).
To set it up from scratch, connect your stage, or check the privacy guarantee, start with [HANDOVER.md](HANDOVER.md).

Built in four stories: KAN-53 policy (#9), KAN-54 router (#10), KAN-55 every call through it (#11), and
KAN-56 test set, deployment test and handover (#12).

| Path | What it is | Jira |
|---|---|---|
| `model_router/policy.py` | The routing rules: pure functions, no I/O | KAN-53 |
| `model_router/config.py` | Settings from `.env`, with startup checks for the privacy rules | KAN-53 |
| `model_router/schemas.py` | Request, signals and decision types | KAN-53 |
| `.env.example` | Every setting, labeled required, secret or optional, and which keys each mode needs | KAN-53 |
| `model_router/router.py` | Classify, decide, scrub, call the model, fall back, log | KAN-54 |
| `model_router/classifier.py` | One Jev `system_one` call: complexity, sensitivity, task type | KAN-54 |
| `model_router/scrub.py` | `Scrubber` interface; `CaptureScrubber` (capture's KAN-34 scrubber, the default) plus SQL password literals | KAN-54, KAN-131 |
| `model_router/backends.py` | OpenAI-compatible chat backend, used for both the local and the cloud model | KAN-54 |
| `model_router/log.py` | Decision log: one JSON line per request, prompt hash only | KAN-54 |
| `model_router/app.py` | The router as an HTTP service | KAN-54 |
| `model_router/demo.py`, `demo_web.py` | Routing-stage demo in the terminal and the browser | KAN-54 |
| `model_router/client.py` | `RouterClient`: how every other group calls a model | KAN-55 |
| `model_router/integrations/model1.py` | `router_complete(prompt, schema)` for Group 2's Model 1 runner | KAN-55 |
| `model_router/check_calls.py` | Flags model calls that bypass the router | KAN-55 |
| `eval/routing_test_set.jsonl` | 69 requests from the mock sessions, labeled local or cloud from the policy | KAN-56 |
| `eval/route_eval.py`, `eval/results/` | Accuracy and secret-leak report against a live classifier, and the Laya results | KAN-56 |
| `tests/test_router_acceptance.py`, `tests/test_deployment.py` | AT-1 to AT-4, and DT-1 (the section 7 deployment test) | KAN-56 |
| `HANDOVER.md` | Set up, run, connect and check the router from scratch | KAN-56 |

Out of the box nothing leaves the machine: `ROUTING_ENABLED` and `CLOUD_ALLOWED` both default to `false`.

### Run the router

```sh
uvicorn --factory model_router.app:create_app --port 8000      # from runtime/, with .env filled in
```

| Endpoint | What it does |
|---|---|
| `POST /v1/chat/completions` | OpenAI-compatible. Add `"task"` (what the stage is doing) and optionally `"local_only": true`. The response says where it went in `x-route-target`, `x-route-rule`, `x-route-model` and `x-route-fallback`. |
| `POST /route` | Dry run: the decision and the classifier's grades, without calling a model |
| `GET` / `PUT /routing` | Read or change `routing_enabled`, `cloud_allowed` and `cloud_tasks` without a restart |
| `GET /health` | Liveness and the current policy |

The router needs a local model behind an OpenAI-compatible API (llama.cpp server, Ollama or vLLM), and, once
routing is on, a classifier. The classifier is either hosted Jev, or Laya on this machine (below).

### Local stack on Windows

`scripts/start-local.ps1` starts the local model, Laya, the router and (with `-Dashboard`) the dashboard, each in
its own minimized window. Anything that already answers on its port is left alone.

```powershell
powershell -ExecutionPolicy Bypass -File runtime\scripts\start-local.ps1 -Dashboard
```

It serves **Phi-4-mini** (3.8B, Q4_K_M, 2.5 GB) by default, on the GPU. That is a stand-in, not Model 1: Phi-4
(14B, 8.9 GB) does not fit a 6 GB laptop GPU, so the small model runs the real model path end to end. Pass `-Model`
and `-ModelName` for another GGUF, and `-GpuLayers 0` for CPU. One-time setup, from the repo root:

```powershell
# 1. llama.cpp: unzip a Windows release from github.com/ggml-org/llama.cpp (the vulkan-x64 build runs on any GPU)
#    into ~\.autodocs\tools\llama.cpp\<build>\, or put llama-server on PATH.
# 2. The model:
mkdir $HOME\.autodocs\models -Force
curl.exe -L -o $HOME\.autodocs\models\Phi-4-mini-instruct-Q4_K_M.gguf https://huggingface.co/unsloth/Phi-4-mini-instruct-GGUF/resolve/main/Phi-4-mini-instruct-Q4_K_M.gguf
# 3. Python for the router and the dashboard:
python -m venv $HOME\.autodocs\tools\venv
& $HOME\.autodocs\tools\venv\Scripts\pip install -r requirements-dev.txt
# 4. Laya in its own venv (it pulls in torch, and downloads about 2 GB on first start):
python -m venv $HOME\.autodocs\tools\laya-venv
& $HOME\.autodocs\tools\laya-venv\Scripts\pip install -r runtime\requirements-laya.txt
```

Checked on 19 Nov 2026 on a laptop with an RTX 3060 (6 GB), llama.cpp b12400 (Vulkan build) and Laya 0.5.0:

- `python -m evals.real_model --require-model` passed its four router stages: tagging (8 steps in 11.6 s, every
  reply matching the annotation schema), interviewer, runbook and ask. Numbers are in
  [`evals/results/real_model/`](../evals/results/real_model/).
- `python -m evals.demo` passed all 13 steps, including the routing step that needs the classifier.
- Model 0 was not run: it needs the 8.9 GB Phi-4 base.

### Routing demo

A page where you type a request and see its sensitivity and complexity grades, where it would go and why, and
the censored text when sensitivity is over the limit. It needs only the classifier, not a chat model.

```sh
python -m venv .venv-laya                                # Laya's own venv; it pulls in torch
.venv-laya/bin/pip install -r requirements-laya.txt      # Windows: .venv-laya\Scripts\pip
powershell -ExecutionPolicy Bypass -File scripts/start-demo.ps1   # starts Laya on 11436, opens http://localhost:8766
python -m model_router.demo --samples                    # the same grading in the terminal
```

The demo gets Laya's `JEV_*` values (`JEV_MODEL=english`, `JEV_COMPRESSION=false`, `JEV_MAX_CHARS=1500`)
only from `runtime/.env`, so copy it from `.env.example` first (Setup above); `start-demo.ps1` sets only
the `LAYA_*` variables ([decision D7](../docs/decisions-2026-11-16.md)).

On macOS/Linux, start Laya yourself and then the page:
`LAYA_PORT=11436 LAYA_MODELS=english LAYA_DEFAULT_MODEL=english .venv-laya/bin/laya-serve`, then `python -m model_router.demo_web 8766`.

### Calling a model from your group's code

Call the router, not a model. Install it into your folder's venv once, then use `RouterClient`:

```sh
pip install -e ../runtime                      # from your group's folder
```

```python
from model_router.client import RouterClient

llm = RouterClient()                           # ROUTER_URL, default http://localhost:8000
reply = llm.chat(messages, task="summarize", temperature=0.2)
reply.text, reply.target, reply.rule           # the answer, "local" or "cloud", and which rule decided
```

Always pass `task` (`tag_event`, `summarize`, `generate_artifact`, `qa` or `other`): cloud approval is per task.
Pass `local_only=True` for anything that must never leave the machine.

| Group | Model calls | How they go through the router |
|---|---|---|
| 2 · Understanding | Model 1 tagging (`understanding/tagging/model1.py`, PR #8), vLLM loaded in-process | Pass `router_complete` from `model_router.integrations.model1` to `annotate_recording`. It keeps the JSON-schema constrained output and declares `task="tag_event"`. |
| 5 · Artifacts | Dockerfiles, scripts, post-mortems (not written yet) | `RouterClient().chat(..., task="generate_artifact")` |
| 6 · Knowledge | Q&A and the terminal copilot (not written yet) | `RouterClient().chat(..., task="qa")` |
| 4 · Evals | Teacher rationales (not written yet) | `RouterClient().chat(..., task="other")`, with the cloud approved for that task only if the teacher model is |

Embeddings, the Model 0 boundary classifier and Whisper aren't chat calls, so they don't go through the router.
Mark such a line with `# router-exempt: <reason>`.

**Check for bypasses** before a merge, from `runtime/`:

```sh
python -m model_router.check_calls .. --exclude .
```

It fails on hosted model URLs, ngrok or Colab endpoints, direct local model ports, LLM SDK clients and models loaded
in-process (vLLM, llama.cpp, `transformers` text generation), unless the line carries `# router-exempt: <reason>`.

### Test set and evaluation

```sh
python -m pytest tests/test_router_acceptance.py tests/test_deployment.py   # nothing reaches the cloud without approval
python eval/make_test_set.py                                         # rebuild the routing test set
python eval/route_eval.py                                            # live: needs the classifier running
```

`test_deployment.py` starts the real service on loopback with a classifier that calls every request complex and
harmless. It replays the routing test set under each policy and checks the cloud is reached only when approved,
and only with scrubbed text. The live Laya results and what they show are in [HANDOVER.md](HANDOVER.md), section 6.
