# KAN-8 · Model deployment (quantized models, FastAPI, docker-compose)

Group 3 · Model Runtime. Stories: KAN-49 (design + baseline latency), KAN-50 (quantized classifier on CPU, Model 1 behind FastAPI), KAN-51 (docker-compose replaces Colab/ngrok).

Status: draft for group review. The items marked **TBD** need group or mentor input.

## Goal

Run the AutoDocs model pipeline on the agreed lab hardware with no Colab or ngrok. The quantized models must be faster than today and still pass the quality tests. Mentors asked us to stay below 16B parameters.

## Current system (baseline)

Everything runs in one Colab notebook (`host_pipeline.ipynb` in AutoDocs-Winter2026) on an A100. A Flask app is exposed through an ngrok tunnel, and the web app POSTs a recording to it.

```
.cast ──Parser 0──▶ XML ──Model 0 (per chunk)──▶ event boundaries ──Parser 1──▶ <event> XML ──Model 1 (per event)──▶ JSONL annotations
```

| | Model 0: boundary detection | Model 1: annotation |
|---|---|---|
| Weights | LoRA r=16 on `unsloth/phi-4-unsloth-bnb-4bit` (14B, bnb 4-bit): `Jaiccc/model_0_streaming_timestamp` | `Qwen/Qwen2.5-7B-Instruct`, bf16, not fine-tuned |
| Runtime | Unsloth `FastLanguageModel`, HF `generate`, CUDA | vLLM, `gpu_memory_utilization=0.6`, `max_model_len=8192` |
| Unit of work | one call per `<user_input>`/`<system_output>` chunk (so every keystroke and its echo), with a 15-chunk sliding window | one call per segmented event, with the running depth in the prompt |
| Output | ≤32 tokens, "new"/"old" | ≤2000 tokens: `<think>` reasoning, then `{"annotation", "depth"}` |
| Ordering | independent per chunk (prompt uses input only) | strictly sequential (depth depends on earlier answers) |

What this means for latency:

- Model 0's call count scales with **keystrokes**, not commands. In the 38 s sample session, 8 commands produce 291 chunks, so 291 Model 0 calls. Per-call latency × chunks/second decides whether live understanding keeps up.
- Model 0 calls don't depend on each other, so they can be batched. The notebook runs them one at a time.
- Model 1's cost is dominated by the reasoning tokens it generates (up to 2000), and its calls can't be parallelized within one session.
- Every Model 1 prompt repeats the same task text and few-shot examples, so vLLM prefix caching should cut prefill time. That's worth measuring in KAN-50.

## Approach

**KAN-49 (sprint 1).** Measure before changing anything.
- `runtime/bench/` ports the notebook's Parser 0, prompt construction, truncation and decoding settings exactly. It then times each model call on the same inputs.
- Model 0 runs with the deployed Unsloth 4-bit loader. Model 1 runs on vLLM with the deployed settings.
- Model 1 is benchmarked on Model 0's own segmentation (`--save-segmented`), so its inputs match the real pipeline.
- Recorded per run: per-call latency (p50/p90/p95/p99), prompt and output tokens, model load time, real-time factor (wall time ÷ session length), and hardware and package versions.

**KAN-50 (sprint 2).**
- Quantize the classifier for CPU. The options are a GGUF of the merged Phi-4 LoRA on llama.cpp, or a smaller distilled classifier if 14B on CPU is too slow. Pick by running the same benchmark (`--backend hf --device cpu` gives the unquantized CPU reference).
- Serve Model 1 behind FastAPI through the shared runtime interface (see dependency below), with vLLM or llama.cpp underneath.
- Re-run the quality tests to check that quantization didn't regress them.

**KAN-51 (sprint 3).** Write a docker-compose file with services for the model server(s), the web app and Postgres (the web app already has a compose file in AutoDocs-Winter2026/autodocs-app). It replaces Colab and ngrok, and uptime no longer depends on someone's notebook session.

## Inputs and outputs

- **Input:** an asciinema v2 `.cast` recording, or Parser 0 XML. Test input is `data/samples/fake_session.cast` (synthetic). Real recordings stay outside the repo.
- **Output:**
  - KAN-49: a JSON latency report per model and hardware.
  - KAN-50/51: HTTP endpoints that take a recording and return Model 1's JSONL annotations. The request and response shapes follow the runtime interface in `contracts/`.

## Acceptance test (proposed, needs group agreement)

1. **Baseline recorded.** The latency reports for Model 0 and Model 1 on the agreed hardware are committed as numbers in this doc, from synthetic or scrubbed sessions.
2. **Faster.** On the same hardware and inputs, the deployed Model 0 p95 per-call latency and Model 1 p95 per-event latency are below the M1 targets. Model 0's real-time factor is ≤ 1 for a typical session.
3. **Still correct.** The quantized models pass the Group 4 quality tests (boundary F1 for Model 0, annotation eval for Model 1) within a tolerance agreed with Group 4.
4. **Self-hosted.** `docker compose up` on the lab machine serves the full pipeline end to end, with no Colab or ngrok, and keeps working after the person who started it logs out.

## Baseline results

Fill in from `python -m bench.latency ... --out <report>.json` (see `runtime/README.md`).

| Model | Backend | Hardware | Calls | p50 (s) | p95 (s) | Out tok/s | Real-time factor |
|---|---|---|---|---|---|---|---|
| Model 0 | unsloth 4-bit | **TBD** | | | | | |
| Model 0 | hf, CPU | **TBD** | | | | | |
| Model 1 | vLLM bf16 | **TBD** | | | | | |

## Open questions

- **Agreed lab hardware:** which machine, GPU/VRAM, CPU/RAM? Model 0 4-bit (about 9 GB) and Model 1 bf16 (about 15 GB) fit together on an A100 but not on an 8 GB laptop GPU.
- **Latency targets:** the proposal sets the numbers at M1. What are they?
- **Representative sessions:** which scrubbed recordings count as "typical" for the acceptance test? This depends on KAN-101 (where real data lives).
- **Runtime interface:** the request and response shapes come from the shared contract, so KAN-50 waits on it. KAN-8 also lists a dependency on 1.1.6.
