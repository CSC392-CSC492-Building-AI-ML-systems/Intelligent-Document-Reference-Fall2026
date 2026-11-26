# KAN-68 selection demo on SYNTHETIC mock runs (not a result)

**Mock data, never a candidate.** The real outcome of KAN-68 is in `evals/results/flywheel/candidate.json`:
*no eligible candidate*. This folder shows what the same selection rule (`evals/flywheel/select_candidate.py`,
selection-v1, unchanged) does once runs are eligible. Decision D13 (2026-11-25, Jack Le).

## The two mock runs (`runs/`)

The CPU smoke configs `evals/flywheel/configs/sft_smoke_cpu.yaml` and `dpo_smoke_cpu.yaml`, unchanged (SmolLM2-135M,
8 steps), trained on the **15 train sessions** of `data/samples/SYNTHETIC_v2` only. `artifacts.trainrec dataset`
split those into 11 train / 2 dev / 2 test sessions (62 SFT records). Scored on the 10 dev events by
`understanding.tagging.score`. Both files say `run_type: cpu-smoke` and `counts_as_result: false`, and they live
here, not in `evals/results/flywheel/`, so the real selection never reads them.

| run | mean macro-F1 | tool | result | mistake | wall |
|---|---|---|---|---|---|
| `sft_smoke_cpu_SYNTHETIC_v2.json` | 0.327 | 0.481 | 0.333 | 0.167 | 54 s |
| `dpo_smoke_cpu_SYNTHETIC_v2.json` (from the mock SFT adapter, 62 gold-vs-rules pairs, 0 human) | 0.345 | 0.563 | 0.267 | 0.206 | 117 s |

All numbers are **on synthetic mock data**, from a 135M model after 8 steps.

```sh
python -m artifacts.trainrec dataset <the 15 SYNTHETIC_v2 train session files> -o data/private/flywheel/datasets/SYNTHETIC_v2_train
python -m evals.flywheel.train_sft --config evals/flywheel/configs/sft_smoke_cpu.yaml \
    --dataset data/private/flywheel/datasets/SYNTHETIC_v2_train \
    --run-dir data/private/flywheel/runs/sft_smoke_cpu_SYNTHETIC_v2 \
    --results evals/results/flywheel_SYNTHETIC_demo/runs/sft_smoke_cpu_SYNTHETIC_v2.json
# dpo_smoke_cpu.yaml reads its init adapter from data/private/flywheel/runs/sft_smoke_cpu/adapter:
# point that (gitignored) path at the mock SFT run first, then
python -m evals.flywheel.train_dpo --config evals/flywheel/configs/dpo_smoke_cpu.yaml \
    --dataset data/private/flywheel/datasets/SYNTHETIC_v2_train \
    --run-dir data/private/flywheel/runs/dpo_smoke_cpu_SYNTHETIC_v2 \
    --results evals/results/flywheel_SYNTHETIC_demo/runs/dpo_smoke_cpu_SYNTHETIC_v2.json
```

## The demo (`candidate_SYNTHETIC.json`)

```sh
python data/samples/SYNTHETIC_v2/make_corpus.py --xml-out ~/SYNTHETIC_v2_xml
python -m evals.flywheel.synthetic.select_demo_SYNTHETIC --xml ~/SYNTHETIC_v2_xml
```

It copies the two runs and their configs into a temporary folder. **In the copy only**, it clears what keeps them
ineligible: run type, `counts_as_result`, the `synthetic` redaction tag, the hub repo, and one human DPO
correction. It also freezes a copy of `evals/rules.json` with the signed margins (0.10 mean, 0 per field) and a
floor file. Then it calls `select_candidate.select` three times:

| scenario | floor | outcome |
|---|---|---|
| `honest-floor` | the rule tagger on the same 10 mock dev events: mean 0.796 (tool 1.00, result 1.00, mistake 0.387) | **no eligible candidate**: both runs fail every tag rule |
| `demo-floor` | **0.15 on every metric, invented for the demo**, below both runs | **chosen: `dpo_smoke_cpu`**. Both pass; the higher mean (0.345 vs 0.327) is picked, so exactly one candidate |
| `tie` | the same demo floor, plus a duplicate of `dpo_smoke_cpu` under a second id | **tie**: no pick. The rule hands it to the team (S3, record in DECISIONS.md) |

`evals/flywheel/tests/test_select_demo_synthetic.py` re-runs it and checks that `candidate.json`, `rules.json` and
the configs are byte-identical afterwards.
