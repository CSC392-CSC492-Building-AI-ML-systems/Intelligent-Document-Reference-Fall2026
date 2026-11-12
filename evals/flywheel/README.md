# evals/flywheel/

Group 4's data flywheel: reviewed tag corrections become training records, which become SFT and DPO datasets,
which train a small model, which gets scored on the dev split. Epic
[KAN-12](https://alexsworkspace-43428909.atlassian.net/browse/KAN-12).

**Design:** [`docs/KAN-12-flywheel.md`](../../docs/KAN-12-flywheel.md) — read section 2 (what the flywheel needs
from a correction record), section 5 (acceptance test F1–F8) and **section 6 (what 9 dev labels can and cannot
demonstrate)** before reading any number this folder produces.
**Decisions:** [`DECISIONS.md`](DECISIONS.md) — teacher models, GPU, data permissions. Three rows are `pending`.
**Freeze:** [`../FREEZE.md`](../FREEZE.md).

## State today (2026-11-05)

Only the design, the decision record and the acceptance-test skeleton exist. **There is no export, no dataset
builder, no training script and no result.** Eight of the nine tests here are skipped, each naming the ticket that
must provide its input.

## Who adds what

| Ticket | Adds | Status |
|---|---|---|
| [KAN-65](https://alexsworkspace-43428909.atlassian.net/browse/KAN-65) | this README, `DECISIONS.md`, `tests/test_flywheel_acceptance.py`, the design doc, `../FREEZE.md` skeleton | this branch |
| [KAN-66](https://alexsworkspace-43428909.atlassian.net/browse/KAN-66) | `records.py`, `export.py`, `dataset.py`, `train_sft.py`, `predict.py`, `configs/sft_small.yaml`; un-skips F1–F6 | not started |
| [KAN-67](https://alexsworkspace-43428909.atlassian.net/browse/KAN-67) | `train_dpo.py`, `rationales.py`, `distill.py`, `results_table.py`, the config matrix | not started |
| [KAN-68](https://alexsworkspace-43428909.atlassian.net/browse/KAN-68) | `select_candidate.py`, `CANDIDATE.md`; un-skips F8 | not started |
| [KAN-118](https://alexsworkspace-43428909.atlassian.net/browse/KAN-118) | `freeze.py`, fills `../FREEZE.md` | not started |

## Setup and tests

```bash
cd evals
python3.12 -m venv .venv
.venv/bin/pip install -r flywheel/requirements.txt
.venv/bin/python -m pytest flywheel/tests -q      # 1 passed, 8 skipped
```

The one test that runs is a drift guard: it checks that every F id in the design doc's acceptance table has a test
here, and vice versa. The eight F-tests are skipped on purpose; a skip whose reason names a ticket is how this repo
records "needs a resource we do not have" (`AGENT_EXECUTION_PLAN.md` section 7). None of them may be changed into a
passing test by stubbing a model or a dataset.

Training dependencies are deliberately absent from `requirements.txt`; they arrive with KAN-66 in
`evals/requirements-train.txt`, so running these tests never needs a GPU stack.

## Rules for this folder

- **`evals/results/flywheel/` holds numbers, hashes, model names and statuses only.** Never records, prompts or
  completions. That is what makes those files safe to commit.
- **Prediction files, prompt dumps and correction files stay under `data/private/`** (gitignored). A corrected
  `summary` is recording-derived text.
- **No weights in git.** Adapters go to Hugging Face (`HF_TOKEN`) or stay local.
- **Models are called only through the router**: `RouterClient().chat(messages, task="other")` from
  `runtime/model_router/client.py`. Do not add a second cloud client here.
- **A failed run still writes a results file** with `status: "failed"` and the reason. A missing file is worse than
  a recorded failure.
