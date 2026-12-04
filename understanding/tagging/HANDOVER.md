# Handover: AnnotationStandard tagging (KAN-5)

Stories KAN-37, KAN-38, KAN-40. Design summary: [`docs/KAN-5-tagging.md`](../../docs/KAN-5-tagging.md).
State as of Nov 5, 2026. **Updated 16 Nov 2026** for Decision D11 (see §5a).

## 1. What it is

Model 1 (`openai/gpt-oss-20b` through vLLM) reads one Parser 1 event and writes one record that matches
`schema/annotation_v1.schema.json`: `goal`, `tool`, `result`, `mistake`, plus the old `summary` and
`depth`. Scores are mean macro-F1 over `tool`, `result` and `mistake`. `goal` isn't scored.

| Piece | Status |
|---|---|
| Schema v1.0 | Frozen Nov 1 with Groups 3–6. Changes mean v1.1 and a notice to every group |
| 19 reviewed labels, split by session | Done. One annotator; a second-labeller check (KAN-105) hasn't started |
| Rule baseline | 0.390 on test. Permission for the recordings was given by the mentors (KAN-101, 25 Nov, restated 3 Dec) |
| Model 1 tags | Test 0.742, dev 0.603, prompt frozen at `642b542` |
| KAN-40 comparison | +0.352 over the baseline, interval [+0.000, +0.434], verdict **provisional** (2 sessions) |

## 2. Rules that keep the score honest

1. **Tune on dev only.** Never change the prompt, the rules or the labels because of test outputs.
2. **Score test once per frozen prompt.** Rerunning the same commit on another machine is a measurement,
   not tuning. Report both runs, and don't pick whichever is higher.
3. **Fix the pass rule before new test labels are scored.** Once `data/pass_rule_v1.json` says
   `"status": "agreed"`, don't edit it. A different rule is `pass_rule_v2.json`, with the reason written in it.
4. **No real data in git.** Event XML, prompts and predictions can hold passwords and hostnames from the
   recordings. They live under `data/private/` at the repo root, which git ignores. Results files hold
   scores and the three scored tags only, never `goal` or notes.

## 3. Set up

From `understanding/`, with Python 3.11 or newer:

```sh
pip install -r requirements.txt
python -m pytest tagging        # 54 tests; the ones needing event XML or predictions skip without them
```

Put the `*_parsed.xml` files in `data/private/model_1/inputs/` at the repo root, or set
`AUTODOCS_EVENT_XML_DIR`. Ask Group 2 for them, and keep them on university machines until KAN-101 is
confirmed.

**GPU.** The Nov 5 runs used lab machine `dh2026pc15` (RTX 4080, 16 GB) with the venv and model cache in
`/virtual/hoangha5` (local disk, not backed up). The longest test event is about 127k tokens. On 16 GB it
only fits with 5 GB of weights offloaded to system RAM:

```sh
export HF_HOME=/virtual/<you>/hf MAX_MODEL_LEN=131072 GPU_UTIL=0.96 ENFORCE_EAGER=1 \
       MAX_NUM_SEQS=1 MAX_NUM_BATCHED_TOKENS=2048 CPU_OFFLOAD_GB=5 \
       PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
```

On a GPU with 24 GB or more, leave everything except `HF_HOME` unset. Offload changes the numbers slightly:
on dev, one event flips and the score drops from 0.637 to 0.603. Always report the setup next to the score.

**Backend.** `generate` calls Model 1 through the KAN-9 router by default (`pip install -e ../runtime`, see
`runtime/README.md`), as task `tag_event` with the same temperature, seed, token limit and schema. The
environment variables above only apply to `--backend vllm`, which loads vLLM in this process. The results
in §1 were made that way; report the backend next to the score too.

## 4. Run it

```sh
python -m tagging.baseline                                   # rule and majority baselines -> results/baseline_v1.json
python -m tagging.model1 generate --split test --out ../data/private/tagging/model1_preds_test_<commit>.jsonl
python -m tagging.model1 generate --backend vllm ...         # in-process vLLM, as the Nov 5 runs were made
python -m tagging.score --gold tagging/data/labels_v1.jsonl --pred <preds.jsonl> --split test
python -m tagging.compare --pred <preds.jsonl> --split test --out tagging/results/kan40_vN.json
python -m tagging.score --agreement labels_a.jsonl labels_b.jsonl   # KAN-105: Cohen's kappa per field
```

**A new split.** Set `AUTODOCS_TAG_SPLIT=tagging/data/split_v2.json` (or any path). The runner, the prompt's
check that refuses test-split examples, the scorer and the comparison then all read the same file, and the
comparison report records it as `split_file`. New labels go in a new file such as `labels_v2.jsonl`; pass
it to `compare` with `--gold`.

## 5. Closing KAN-40

Jira's "done when" asks for tag macro-F1 that beats the week-1 baseline by the margin set at M1, checked
through the Group 4 benchmark. Here is what is still missing, in order:

| # | Step | Who | Blocks |
|---|---|---|---|
| 1 | Sign off the margin (0.10) and the pass rule, then set `"status": "agreed"`. Settle the two gaps in §7 at the same time | Jack, Group 4 | Everything below |
| 2 | Choose test sessions against the coverage floor in System Card 4.3: at least 4 sessions per user, and no task, host or operator over half. The draft `split_v2.json` (old repo, `tagging/data/`) breaks this rule, because 10 of its 14 sessions are one operator's FAI work | Group 2 | 3 |
| 3 | Label until test has ≥12 sessions. A second labeller should label part of it independently, aiming for kappa ≥ 0.6 per field (KAN-105) | Group 2 | 4 |
| 4 | Run Model 1 at prompt `642b542` on the new test split once, then `compare` into `results/kan40_v2.json` | Group 2 | 5 |
| 5 | Rerun through the benchmark (KAN-62, in review as pyturtle/autodocs#23, `evals/bench/`). Its Model 1 pass rules are placeholders (KAN-64); set them from `pass_rule_v1.json` or have it call `compare()` | Group 4 | 6 |
| 6 | Record the verdict on KAN-40. Close it only on **pass** | Group 2 | — |

If steps 2–4 aren't finished by Nov 19, the honest status is "provisional +0.352 on 2 sessions; rule
agreed; N of 12 test sessions labelled".

## 5a. Decision D11 (16 Nov) — how to report without a GPU / larger set

[`docs/decisions-2026-11-16.md`](../../docs/decisions-2026-11-16.md) D11: tickets that need a trained or served
model, a GPU or real recordings are not started for a new real run. If there is no model by **19 Nov**, report them as
**built and tested on fixtures; real run not done**.

| Ticket | What is on `main` | Honest status at cutoff (if no new GPU / labels) |
|---|---|---|
| **KAN-38** | Prompt, constrained schema, runner, recorded lab scores (`results/model1_v1.json`: test macro-F1 **0.742**) | Built and tested on fixtures + one lab GPU run; **served-model / router path not the closing claim** |
| **KAN-40** | `compare.py`, proposed pass rule, handover; provisional **+0.352** on **2** test sessions | Built and tested on fixtures; **held-out claim not closed** (needs ≥12 sessions + agreed margin) |

Do **not** close KAN-40 on the provisional number. Keep Jira In Progress (or move to a "blocked / report" comment)
until steps in §5 finish or the team explicitly accepts the D11 wording as the final M3 report for these stories.

KAN-105 (two human labellers) is still required for agreement; it does not unlock KAN-40's session count by itself.

## 5b. KAN-40 on synthetic mock data (25 Nov, decision D13)

**Mock data, not a result.** Decision D13 (25 Nov, Jack Le) closes KAN-40 on synthetic mock data; the held-out
run on real labelled sessions is still not done. Step 1 of §5 is partly done: Jack signed the 0.10 margin and
`pass_rule_v1.json` is `"status": "agreed"` (KAN-64, PR #125); **Richelle to confirm**.

The run: the 12 mock test sessions (58 events) of `data/samples/SYNTHETIC_v2`
(split `data/split_SYNTHETIC_v2.json`, gold `data/labels_SYNTHETIC_v2.jsonl`, both generated, gold by
construction). Predictions are a real model's output on the mock event XML, not mock predictions: **Qwen2.5-0.5B
Instruct Q4_K_M, a stand-in for Model 1**, served with llama.cpp on CPU with the `serve/model1.sh` flags behind the
router (routing off), through `tagging.model1 generate`. Phi-4 Q4_K_M, the shipped Model 1 family, was tried first
and could not run on the dev Mac that day (the machine was swapping: the first call processed 0 of 1,497 prompt
tokens in over 5 minutes), so the handoff's stand-in fallback was used.

```sh
# from understanding/, with the mock event XML written outside the repo
python ../data/samples/SYNTHETIC_v2/make_corpus.py --xml-out ~/SYNTHETIC_v2_xml
export AUTODOCS_TAG_SPLIT=tagging/data/split_SYNTHETIC_v2.json AUTODOCS_EVENT_XML_DIR=~/SYNTHETIC_v2_xml
PYTHONPATH=../runtime:.. python -m tagging.model1 generate --split test \
    --out ../data/private/tagging/SYNTHETIC_v2/qwen2.5-0.5b-q4_k_m_STANDIN_preds_test.jsonl
PYTHONPATH=.. python -m tagging.compare --pred ../data/private/tagging/SYNTHETIC_v2/qwen2.5-0.5b-q4_k_m_STANDIN_preds_test.jsonl \
    --gold tagging/data/labels_SYNTHETIC_v2.jsonl --split test --out tagging/results/kan40_SYNTHETIC_v2.json
```

| On synthetic mock data, stand-in model | tool | result | mistake | mean macro-F1 |
|---|---|---|---|---|
| Qwen2.5-0.5B Q4_K_M (stand-in) | 0.012 | 0.477 | 0.104 | **0.198** |
| rule baseline | 0.607 | 0.514 | 0.416 | **0.513** |

Gap **-0.315**, 95% session-bootstrap interval **[-0.503, -0.228]**, margin 0.10 (agreed): **verdict fail on mock
data**. The 0.5B stand-in answers `apt` / `success` / `none` for 57 of 58 events (it copies the prompt's first
example), so this says the pipeline runs end to end, not how Model 1 tags. Full report:
[`results/kan40_SYNTHETIC_v2.json`](results/kan40_SYNTHETIC_v2.json) (`"synthetic": true`, `"counts_as_result": false`).

**Split guard check.** `check_examples` (the test-leak guard for few-shot examples) reads the active split. With
the mock split active it accepts the run and refuses a shot from a mock test session; with the default
`split_v1.json` it still refuses shots from the real test sessions `1727009556` and `renee_rec2`. Two things to
know: with the mock split active the guard does not know the real test ids (no leak today, since the shipped
shots use `recording_id: "example"`), and `tagging.compare` itself has no guard, so it would score the real test
split if asked. The real test split was not scored here.

## 6. For Group 4 (KAN-62)

`compare()` is the entry point. It takes plain lists of records and doesn't need a GPU:

```python
from tagging.compare import compare, load_rule
from tagging.score import load_jsonl, filter_split

gold = filter_split(load_jsonl("tagging/data/labels_v1.jsonl"), "test")
report = compare(gold, model_preds, baseline_preds, load_rule())
report["verdict"]   # "pass" | "fail" | "inconclusive" | "provisional"
```

The benchmark in `evals/bench/` (pyturtle/autodocs#23) already scores Model 1 tags, but its pass rules are
placeholders (KAN-64) that a no-model baseline passes. For tags, use the margin and verdict in
`data/pass_rule_v1.json` once it is agreed, so the benchmark and this check can't disagree.

Records are matched on `(recording_id, idx)` until the event schema from KAN-102 (pyturtle/autodocs#14,
in review) is agreed and gives each event an id. A gold event with no
prediction counts as wrong. `tagging.baseline.rule_predictions(recording_ids)` produces the baseline from
the event XML. The report's `per_event` rows hold only the three scored tags, so the report is safe to log.

## 7. Known limitations

- **Interval method.** System Card 3.5 promises a small-sample correction and a more cautious interval
  (Bowyer et al., 2025) on top of resampling whole sessions. `compare.py` only resamples sessions. Add the
  correction or amend the card, and decide which at sign-off, not after results.
- **No slices.** System Card 4.3 reports a pooled score only beside a score for each of the three users.
  The split file has no user-slice field yet, so `compare.py` reports pooled scores only.
- **Long events.** Model 1 has no rule for an event longer than its context (about 131k tokens). It fails
  that event, and the failure counts as wrong. Live tagging (KAN-39) will meet such events.
- **Small-number macro-F1.** On 10 events one miss moves a field by 0.1–0.3. Report accuracy next to it
  ("9 of 10 correct").
- **`goal` is unscored.** The 0–2 rubric from proposal §7 hasn't been written.
- **Open dev label.** `1727009412` idx 0 is only `ssh <ip>`, and the login happens in idx 1. The model's
  `unknown` fits the written rule better than the label's `success`. Changing a dev label is allowed;
  rescore dev afterwards.

## 8. Code map

| File | Responsibility |
|---|---|
| `schema/annotation_v1.schema.json` | The contract other groups read |
| `data/labels_v1.jsonl`, `data/split_v1.json` | 19 gold labels and their session split |
| `data/pass_rule_v1.json` | KAN-40 margin and verdict rules (proposed) |
| `events.py` | Reads Parser 1 XML and rebuilds commands; hides password input |
| `score.py` | Macro-F1, accuracy, Cohen's kappa, split filtering |
| `baseline.py` | Rule and majority taggers |
| `model1_prompt.py` | The frozen prompt and its 3 synthetic examples. Start here before changing Model 1 |
| `model1_schema.py` | The schema copy used for constrained decoding |
| `model1.py` | `prompts` and `generate`; router by default, `--backend vllm` reads vLLM settings from environment variables |
| `compare.py` | Paired comparison, session-resampled interval, verdict |
| `results/` | `baseline_v1.json`, `model1_v1.json` (Model 1 dev and test), `kan40_v1.json` (provisional comparison) |
