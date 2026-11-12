# evals/

Group 4 · Evals & Learning Loop: benchmark, data flywheel, retrieval eval

**Jira:** KAN-11, KAN-12, KAN-13

**Start from:** [`data/llm_Evaluation/`](https://github.com/CSC392-CSC492-Building-AI-ML-systems/Autumn2025EducationalAIAgent/tree/main/data/llm_Evaluation) in [Autumn2025EducationalAIAgent](https://github.com/CSC392-CSC492-Building-AI-ML-systems/Autumn2025EducationalAIAgent), and https://huggingface.co/datasets/Jaiccc/model0_boundary_predict_streaming

## What's here

* `bench/`: benchmark harness (KAN-62): Model 0 boundary F1, Model 1 tag F1 and mistake categories, goal-tree attachment, a description rubric; `python -m evals.bench run` exits 1 when a pass rule fails or nothing was predicted. Pass-rule loading and candidate comparison (KAN-64) live in the same package. Design: [docs/KAN-11-benchmark.md](../docs/KAN-11-benchmark.md).
* `golden/`: three sessions (a golden recording and two test sessions) run through every pipeline stage against committed expected outputs, plus Group 6's search on them (KAN-109). `test_golden_knowledge.py` (KAN-125) reads the same sessions through `knowledge/` the way the product does and compares `search_events`, `how_did_i_fix`, `get_file_history` and `ask` with no model against `expected/knowledge.json`. Model 1 and real recordings are not in it yet.
* `integration/`: post-mortem and training-data checks on imported, live and damaged sessions (KAN-80, KAN-84).
