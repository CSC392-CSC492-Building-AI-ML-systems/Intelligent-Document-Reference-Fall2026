# evals/flywheel/

Group 4's data flywheel: reviewed tag corrections become training records, which become SFT and DPO datasets,
which train a small model, which gets scored on the dev split. Epic
[KAN-12](https://alexsworkspace-43428909.atlassian.net/browse/KAN-12).

**Design:** [`docs/KAN-12-flywheel.md`](../../docs/KAN-12-flywheel.md) — read section 2 (what the flywheel needs
from a correction record), section 5 (acceptance test F1–F8) and **section 6 (what 9 dev labels can and cannot
demonstrate)** before reading any number this folder produces.
**Decisions:** [`DECISIONS.md`](DECISIONS.md) — teacher models, GPU, data permissions. Three rows are `pending`.
**Candidate:** [`CANDIDATE.md`](CANDIDATE.md) (`python -m evals.flywheel.select_candidate`).
**Freeze:** [`../FREEZE.md`](../FREEZE.md).

## State today (2026-11-17)

The pipeline runs end to end: **export → dataset → LoRA SFT → dev score → results file**. It has been run once, as
a **CPU smoke run** on the synthetic sample sessions with a 135M model and 8 steps
([`../results/flywheel/sft_smoke_cpu.json`](../results/flywheel/sft_smoke_cpu.json), `counts_as_result: false`).
That proves the plumbing, nothing else. **The real run has not happened**: it needs the GPU (`DECISIONS.md` D-GPU),
a chosen base model, and real labelled sessions (KAN-101; the 19 `labels_v1.jsonl` labels need their event XML
turned into sessions first).

Export and dataset packaging are `artifacts.trainrec` (KAN-82/83), which took the place of the `records.py`,
`export.py` and `dataset.py` the design named; this folder adds the training run on top.

## Who adds what

| Ticket | Adds | Status |
|---|---|---|
| [KAN-65](https://alexsworkspace-43428909.atlassian.net/browse/KAN-65) | this README, `DECISIONS.md`, `tests/test_flywheel_acceptance.py`, the design doc, `../FREEZE.md` skeleton | this branch |
| [KAN-66](https://alexsworkspace-43428909.atlassian.net/browse/KAN-66) | `train_sft.py`, `predict.py`, `config.py`, `results.py`, `configs/`, `requirements-train.txt`; F1–F7 run (export/dataset are `artifacts.trainrec`) | built; CPU smoke run done, GPU run not done |
| [KAN-67](https://alexsworkspace-43428909.atlassian.net/browse/KAN-67) | `train_dpo.py`, `rationales.py`, `distill.py`, `results_table.py`, the config matrix, R4 in `artifacts.trainrec` | built; DPO and distillation CPU smoke runs done; GPU rows blocked on D-GPU, teacher rows on D-TEACHER |
| [KAN-68](https://alexsworkspace-43428909.atlassian.net/browse/KAN-68) | selection rule (design doc section 14), `select_candidate.py`, [`CANDIDATE.md`](CANDIDATE.md), `../results/flywheel/candidate.json`; F8 runs | built; **no candidate chosen**: only smoke runs and blocked rows exist, and `rules.json` is not frozen |
| [KAN-118](https://alexsworkspace-43428909.atlassian.net/browse/KAN-118) | `freeze.py` (`python -m evals.flywheel.freeze`), which writes the manifest and section 2 of `../FREEZE.md`, and `--verify` | tool built and tested; **nothing is frozen**: no candidate, and `rules.json` is not frozen |

## Setup and tests

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt     # from the repo root
.venv/bin/python -m pytest evals/flywheel -q     # no torch needed: F1-F7, config, masking, scoring, guards
```

F8 checks `candidate.json` (KAN-68); its final-audit half waits on KAN-118. F3's last clause (design §2.1 R4) passes since KAN-67: a preference pair needs a
correction to one of `TRAINED_FIELDS` (`artifacts.trainrec.core`). Two tests (SFT, DPO) do a real 1-step run; it is skipped unless the training stack is installed and `AUTODOCS_FLYWHEEL_MODEL` names a
local model folder, so CI never downloads a model.

## Running a training run

Training needs `requirements-train.txt` (torch, transformers, peft); nothing else in the repo does.

```bash
.venv/bin/pip install -r evals/flywheel/requirements-train.txt
# 1. sessions -> chat SFT dataset (consent, licence and scrubbing gates; split by task, test never trained on)
.venv/bin/python -m artifacts.trainrec dataset SESSIONS_DIR -o data/private/flywheel/datasets/NAME
# 2. LoRA SFT on train, score on dev, write evals/results/flywheel/<run_id>.json
.venv/bin/python -m evals.flywheel.train_sft --config evals/flywheel/configs/sft_small.yaml \
    --dataset data/private/flywheel/datasets/NAME
# optional: re-score an adapter, or score the base model alone (no --adapter)
.venv/bin/python -m evals.flywheel.predict --config CONFIG --dataset DATASET --adapter data/private/flywheel/runs/RUN/adapter
```

`configs/sft_smoke_cpu.yaml` (SmolLM2-135M-Instruct, CPU, 8 steps) and `configs/sft_small.yaml` (GPU) have the same
keys; moving to the GPU is a config change. Before the GPU run: pick the base model and pin its `revision` in the
config, record the choice and its licence in `DECISIONS.md`, and set `push_to_hub` if adapters go to Hugging Face.

What the run does: loss on the assistant answer only, through the base model's chat template (the same text
`predict` sends); greedy decoding; replies through the serving parser
(`understanding.streaming.annotator.parse_labels`); scoring with the canonical tag scorer
(`understanding.tagging.score`) on `tool`, `result`, `mistake`, plus the share of replies that held JSON. It never
opens `sft.test.jsonl`, and `--eval-split test` is refused. Adapter and predictions go to
`data/private/flywheel/runs/<run_id>/`; a run directory inside the repo but outside `data/private/` is refused.

### The 17 Nov 2026 CPU smoke run (not a result)

| | |
|---|---|
| Command | the two commands above with `SESSIONS_DIR=data/samples/schema_v1_sessions` and `configs/sft_smoke_cpu.yaml` |
| Data | 6 synthetic sample sessions → 17 train / 12 dev SFT rows, 0 test |
| Model | `HuggingFaceTB/SmolLM2-135M-Instruct` @ `12fd25f`, LoRA r=8 on q/k/v/o (0.92M of 135M params trainable) |
| Run | 8 steps, batch 1, CPU (Apple M-series), float32 |
| Dev score | see `../results/flywheel/sft_smoke_cpu.json`; the base model alone, same prompts: mean macro-F1 0.15, 42% of replies parsed |
| Wall time | 145 s for training, saving and scoring 12 dev rows |
| Reproducible | a second run from the same commit gave the same loss curve, the same adapter sha256 and the same score |

The dev rows are two runs of one synthetic nginx task and the training rows are four other synthetic tasks. Any
number here is about whether the loop works, not whether fine-tuning helps (design doc §6).

## KAN-67: the experiment matrix

One config per matrix row in `configs/`, one results file per config in `../results/flywheel/` (a test checks the
config hash matches), and the table in `docs/KAN-12-flywheel.md` §13 is generated from those files:

```bash
.venv/bin/python -m evals.flywheel.results_table --write      # --check in CI-style use: exit 1 on drift
```

| Step | Command |
|---|---|
| DPO (`dpo_v0`) | `python -m evals.flywheel.train_dpo --config evals/flywheel/configs/dpo_v0.yaml --dataset DS` |
| teacher rationales (`rat_v0`) | `python -m evals.flywheel.rationales --dataset DS --mode explain --out data/private/flywheel/teacher/X.jsonl`, then `python -m evals.flywheel.distill --mode rationale ...`, then `train_sft` with `rat_v0.yaml` |
| distillation (`distil_v0`) | `rationales --mode label`, then `distill --mode labels`, then `train_sft` with `distil_v0.yaml` |
| a row that waits on a decision | `python -m evals.flywheel.results blocked --config C --status blocked-no-gpu\|blocked-no-teacher --reason "..."` |

`rationales.py` only calls `RouterClient().chat(..., task="other")`, refuses to start while `DECISIONS.md` D-TEACHER
is not `decided`, accepts replies only from the targets that row names, sends train rows only (dev is scored, test is
the final audit), and stops with no fallback if the router is down. DPO pairs come from corrections, and until real
corrections exist from the gold-vs-rules bootstrap (`dpo.pairs`); the results file counts which.

### The 17 Nov 2026 CPU smoke runs (not results)

Same six synthetic sample sessions (17 train / 12 dev rows), SmolLM2-135M-Instruct @ `12fd25f`, CPU, float32, 8 steps.

| Run | What it checks | Wall time | Peak RSS | Dev mean macro-F1 |
|---|---|---|---|---|
| `sft_smoke_cpu` re-run (adapter only, results file not replaced) | the KAN-66 run reproduces | 87 s | 3.0 GB | 0.507, same adapter sha256 as the committed file |
| `dpo_smoke_cpu` | 17 gold-vs-rules pairs → LoRA DPO on the merged SFT adapter; loss 0.693 → 0.330, reward accuracy 0.875 on the last 8 pairs | 154 s | 3.3 GB | 0.481 |
| `distil_smoke_cpu` | `distill.py --stand-in rules` folder → `train_sft`; the rule baseline stands in for a teacher | 84 s | 3.1 GB | 0.507 |

These say the loops run and write valid results files. With 12 synthetic dev rows from one task they say nothing
about whether DPO or distillation helps (design doc §6).

## Rules for this folder

- **`evals/results/flywheel/` holds numbers, hashes, model names and statuses only.** Never records, prompts or
  completions. That is what makes those files safe to commit.
- **Prediction files, prompt dumps and correction files stay under `data/private/`** (gitignored). A corrected
  `summary` is recording-derived text.
- **No weights in git.** Adapters go to Hugging Face (`HF_TOKEN`) or stay local.
- **Models are called only through the router**: `RouterClient().chat(messages, task="other")` from
  `runtime/model_router/client.py`. Do not add a second cloud client here. The one exception is the local model
  `train_sft.py` fine-tunes and scores in-process, marked `# router-exempt`; it makes no network model call.
- **A failed run still writes a results file** with `status: "failed"` and the reason. A missing file is worse than
  a recorded failure.
