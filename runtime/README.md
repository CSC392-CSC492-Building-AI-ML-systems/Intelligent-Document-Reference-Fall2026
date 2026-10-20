# runtime/

Group 3 · Model Runtime: model serving, local/cloud router, voice interviewer. Heavy packages (torch, vLLM) stay in this folder's requirements.

**Jira:** KAN-8, KAN-9, KAN-10, KAN-104

**Start from:** [`host_pipeline.ipynb`](https://github.com/CSC392-CSC492-Building-AI-ML-systems/AutoDocs-Winter2026/blob/main/host_pipeline.ipynb) in https://github.com/CSC392-CSC492-Building-AI-ML-systems/AutoDocs-Winter2026

## Latency benchmark (KAN-49)

`bench/` times the current models per call, using the prompts, truncation and
decoding settings ported from `host_pipeline.ipynb`. Design: [docs/KAN-8-model-deployment.md](../docs/KAN-8-model-deployment.md).

| Model | What it is | Called | Backend |
|---|---|---|---|
| Model 0 | LoRA on `unsloth/phi-4-unsloth-bnb-4bit` (14B, 4-bit), [Jaiccc/model_0_streaming_timestamp](https://huggingface.co/Jaiccc/model_0_streaming_timestamp) | once per `<user_input>`/`<system_output>` chunk, ≤32 new tokens | `unsloth` (as deployed) or `hf` |
| Model 1 | `Qwen/Qwen2.5-7B-Instruct`, bf16 | once per event, ≤2000 new tokens | `vllm` |

Run from this folder. Model 0 and Model 1 need separate environments (vllm pins its own torch). Both need `HF_TOKEN` in the environment.

```sh
pip install -r requirements.txt   # harness + tests only
python -m pytest tests            # no GPU needed
python -m pytest tests -k echo    # single test

# Model 0 (pip install -r requirements-model0.txt); also writes its segmentation for Model 1
python -m bench.latency --model model0 --backend unsloth --input ../data/samples/fake_session.cast \
    --save-segmented m0_segmented.xml --out m0_report.json

# Model 0 on CPU for the KAN-50 comparison (full-precision base; slow)
python -m bench.latency --model model0 --backend hf --device cpu --base-model microsoft/phi-4 \
    --input ../data/samples/fake_session.cast --limit 20 --out m0_cpu_report.json

# Model 1 (pip install -r requirements-model1.txt), on Model 0's segmentation
python -m bench.latency --model model1 --backend vllm --input m0_segmented.xml --segmented --out m1_report.json

# Harness check without any model
python -m bench.latency --model model0 --backend echo --input ../data/samples/fake_session.cast
```

Without `--segmented`, Model 1 splits events at shell prompts instead of using Model 0's output.

Each report has per-call `latency_s` and token counts, a p50/p90/p95/p99 summary (the first `--warmup` calls, default 2, are left out), model load time, hardware and package versions, and `real_time_factor`: wall time ÷ session length. Above 1 means the model can't keep up with a live session. Reports may include model output from the recording, so keep reports from real recordings out of git.
