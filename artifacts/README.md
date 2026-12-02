# artifacts/

Group 5 · Artifact Generation: Dockerfiles and scripts, post-mortems, training data

**Jira:** KAN-14, KAN-15, KAN-16

**Start from:** https://huggingface.co/bria7801/model-3 and Parser 2 ([`models/model_3/scripts/parser_2.py`](https://github.com/CSC392-CSC492-Building-AI-ML-systems/educational-AI-agent/blob/main/models/model_3/scripts/parser_2.py)) in [educational-AI-agent](https://github.com/CSC392-CSC492-Building-AI-ML-systems/educational-AI-agent)

## Setup

```bash
cd artifacts
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest acceptance -q        # add -rs to read every skip reason
```

## Sub-packages: planned and actual

The first plan (KAN-73, Nov 5) named a `dockerize/` package for KAN-74. It was never written: the renderer that
shipped is `generate/` (KAN-75), and `acceptance/` runs against it. The table below says what is on `main` now; the
packages themselves are listed under "What's here" at the end of this file.

| Path | What | Ticket | State on `main` |
|---|---|---|---|
| `acceptance/` | the acceptance test for every artifact type: what "the generator works" means | KAN-73 | **here**; runs in `module` mode against `generate/` (see [acceptance/README.md](acceptance/README.md)) |
| `generate/` | session → automation script / Dockerfile renderer and its CLI (`python -m artifacts.generate`) | KAN-47, KAN-75 | **here** (the planned `dockerize/` was not written; this replaces it) |
| `generate/tests/test_sandbox.py` | Docker sandbox build tests (planned as a separate `tests/` folder) | [KAN-76](https://alexsworkspace-43428909.atlassian.net/browse/KAN-76) | **here**; skipped without Docker |
| `postmortem/` | session → post-mortem | [KAN-80](https://alexsworkspace-43428909.atlassian.net/browse/KAN-80) | **here** |
| `trainrec/` | session → training record | [KAN-84](https://alexsworkspace-43428909.atlassian.net/browse/KAN-84) | **here** |
| `common/adapters.py` | shared event → procedure-step adapters | KAN-74 / KAN-80 / KAN-84 | not written |
| `api.py` | the `Artifact` contract the dashboard exports | [KAN-113](https://alexsworkspace-43428909.atlassian.net/browse/KAN-113) | not written |

Design doc: [`docs/KAN-14-dockerfile.md`](../docs/KAN-14-dockerfile.md).

## The Dockerizer, and the old "Model 2"

Assessed 2026-11-05 under [KAN-73](https://alexsworkspace-43428909.atlassian.net/browse/KAN-73); full write-up in the
design doc, §2.

The "Dockerizer" named above is the previous team's **Model 3**, not Model 2 — the names refer to the same thing.
`parser_2.py` is **not** the Dockerizer; it only injects Model 1's depths and summaries into Parser 1 XML.

| | |
|---|---|
| What exists | a **LoRA adapter only** (160 MiB), `apache-2.0`, on `unsloth/deepseek-r1-distill-llama-8b-unsloth-bnb-4bit`; r=16, alpha=16. No merged weights, no GGUF. |
| Training data | **in the previous team's repo**, `data/model_3/{inputs,outputs}`: six pairs of keystroke-level session XML → Dockerfile |
| Input it expects | `<recording>/<annotations>/<layer>/<annotation>` plus per-character `<user_input>`/`<system_output>` — a format nothing in autodocs produces |
| Runnable here? | **No.** A bitsandbytes 4-bit base needs CUDA, and there is no GGUF or merged checkpoint to fall back to. Reviving it needs the [KAN-65](https://alexsworkspace-43428909.atlassian.net/browse/KAN-65) GPU, and §2.4 of the design doc explains why it would need retraining rather than reloading. |
| Recommendation | deterministic templates are the mandatory floor; a model pass through `RouterClient().chat(..., task="generate_artifact")` is optional and is accepted only if the template-path checks still pass. |

Model weights are never committed here (root README safety rule 3). KAN-73 assessed the adapter from its public
metadata without downloading it, and `acceptance/test_model2.py` reads a local copy only when
`AUTODOCS_MODEL2_ADAPTER` points at one.
## What's here

| Path | What | Jira | Design |
|---|---|---|---|
| `postmortem/` | incident post-mortems from mistake-tagged chains; every claim cited | KAN-77, KAN-78 | [KAN-15](../docs/KAN-15-postmortems.md) |
| `generate/` | automation scripts + Dockerfiles from canonical procedures; Docker sandbox tests | KAN-47, KAN-75, KAN-76 | [KAN-14](../docs/KAN-14-automation.md) |
| `trainrec/` | SFT + preference records, task-grouped train/dev/test datasets | KAN-81, KAN-82, KAN-83 | [KAN-16](../docs/KAN-16-training-records.md) |
