# artifacts/

Group 5 · Artifact Generation: Dockerfiles and scripts, post-mortems, training data

**Jira:** KAN-14, KAN-15, KAN-16

**Start from:** https://huggingface.co/bria7801/model-3 and Parser 2 ([`models/model_3/scripts/parser_2.py`](https://github.com/CSC392-CSC492-Building-AI-ML-systems/educational-AI-agent/blob/main/models/model_3/scripts/parser_2.py)) in [educational-AI-agent](https://github.com/CSC392-CSC492-Building-AI-ML-systems/educational-AI-agent)

## What's here

| Path | What | Jira | Design |
|---|---|---|---|
| `postmortem/` | incident post-mortems from mistake-tagged chains; every claim cited | KAN-77, KAN-78 | [KAN-15](../docs/KAN-15-postmortems.md) |
| `generate/` | automation scripts + Dockerfiles from canonical procedures; Docker sandbox tests | KAN-47, KAN-75, KAN-76 | [KAN-14](../docs/KAN-14-automation.md) |
| `trainrec/` | SFT + preference records, task-grouped train/dev/test datasets | KAN-81, KAN-82, KAN-83 | [KAN-16](../docs/KAN-16-training-records.md) |
