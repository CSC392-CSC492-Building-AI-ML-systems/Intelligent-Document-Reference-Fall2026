# evals/

Group 4 · Evals & Learning Loop: benchmark, data flywheel, retrieval eval

**Jira:** KAN-11, KAN-12, KAN-13

**Start from:** [`data/llm_Evaluation/`](https://github.com/CSC392-CSC492-Building-AI-ML-systems/Autumn2025EducationalAIAgent/tree/main/data/llm_Evaluation) in [Autumn2025EducationalAIAgent](https://github.com/CSC392-CSC492-Building-AI-ML-systems/Autumn2025EducationalAIAgent), and https://huggingface.co/datasets/Jaiccc/model0_boundary_predict_streaming

## What's here

* `bench/`: benchmark harness (KAN-62): Model 0 boundary F1, Model 1 tag F1 and mistake categories, goal-tree attachment, a description rubric; `python -m evals.bench run` exits 1 when a smoke threshold fails or nothing was predicted. The pass rules (`rules.json`, KAN-64) are applied by `python -m evals.bench compare` to the candidate file `run --candidate-out` writes; one package, imported as `evals.bench` from the repo root. Design: [docs/KAN-11-benchmark.md](../docs/KAN-11-benchmark.md).
* `flywheel/`: the data flywheel (KAN-12): training records to LoRA SFT/DPO runs scored on dev, results in `results/flywheel/`. The chosen model, or why none is chosen yet, is in [flywheel/CANDIDATE.md](flywheel/CANDIDATE.md) (KAN-68). Design: [docs/KAN-12-flywheel.md](../docs/KAN-12-flywheel.md).
* `golden/`: three sessions (a golden recording and two test sessions) run through every pipeline stage against committed expected outputs, plus Group 6's search on them (KAN-109). `test_golden_knowledge.py` (KAN-125) reads the same sessions through `knowledge/` the way the product does and compares `search_events`, `how_did_i_fix`, `get_file_history` and `ask` with no model against `expected/knowledge.json`. Model 1 and real recordings are not in it yet.
* `integration/`: post-mortem and training-data checks on imported, live and damaged sessions (KAN-80, KAN-84).
* `real_model/`: the real-model smoke test (KAN-128). `python -m evals.real_model` sends Model 1 tagging, the interviewer, `generate_runbook` and `ask` through the router at `$ROUTER_URL` to its served local model, checks each reply the way the product does, and records seconds per stage in a JSON report (`--out`). With no router or no model every stage is skipped and it exits 0. Design: [docs/KAN-128-model-smoke.md](../docs/KAN-128-model-smoke.md).
* `install/`: the clean-machine install test (KAN-142). `clean_install.sh` clones the repo into a fresh `python:3.12` container, runs the root README's "## Install" steps as written, and checks a sample recording goes through capture, search and a generated script. Weekly in `.github/workflows/clean-install.yml`.
