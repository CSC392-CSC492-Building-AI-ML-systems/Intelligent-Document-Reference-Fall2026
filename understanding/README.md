# understanding/

Group 2 · Live Understanding: tagging, live annotation, merging repeated runs

**Jira:** KAN-5, KAN-6, KAN-7

**Start from:** https://huggingface.co/Jaiccc/model_0_streaming_timestamp and the Model 1 scripts ([`models/model_1/scripts/`](https://github.com/CSC392-CSC492-Building-AI-ML-systems/Autumn2025EducationalAIAgent/tree/main/models/model_1/scripts)) in https://github.com/CSC392-CSC492-Building-AI-ML-systems/Autumn2025EducationalAIAgent

## Setup

Run from this folder, with Python 3.11 or newer:

```sh
python -m venv .venv
.venv/bin/pip install -r requirements.txt      # Windows: .venv\Scripts\pip
python -m pytest tagging                       # with the venv active
```

## Tagging (KAN-37, KAN-38, KAN-40)

`tagging/` holds AnnotationStandard v1.0: the schema each event's tags must match, 19 hand-checked labels, the scorer, the rule baseline, the Model 1 runner, and the comparison against the baseline. Start with [`tagging/HANDOVER.md`](tagging/HANDOVER.md).

| Path | What it is | Jira |
|---|---|---|
| `tagging/schema/annotation_v1.schema.json` | Tag schema v1.0 (`goal`, `tool`, `result`, `mistake`, plus optional fields) | KAN-37 |
| `tagging/data/labels_v1.jsonl` | 19 gold labels from 4 recordings | KAN-37 |
| `tagging/data/split_v1.json` | Dev/test split, by recording | KAN-37 |
| `tagging/score.py` | Macro-F1 per scored field and Cohen's kappa | KAN-37 |
| `tagging/baseline.py` | Rule and majority baselines; the result is in `tagging/results/baseline_v1.json` | KAN-37 |
| `tagging/model1.py` | Asks Model 1 for tags with constrained decoding; needs vLLM and a GPU | KAN-38 |
| `tagging/data/pass_rule_v1.json` | Margin and verdict rules for beating the baseline (proposed, not signed off) | KAN-40 |
| `tagging/compare.py` | Scores two taggers on the same events, with an interval from resampling whole sessions | KAN-40 |

On the test split, Model 1 scores mean macro-F1 0.742 and the rule baseline 0.390 (majority baseline 0.173). That is +0.352, but the test split has only 2 sessions, so the verdict stays provisional until it has at least 12.

```sh
python -m tagging.baseline                     # rebuild tagging/results/baseline_v1.json
python -m tagging.score --gold tagging/data/labels_v1.jsonl --pred <predictions.jsonl> --split test
python -m tagging.compare --pred <predictions.jsonl> --split test
```

### Event XML stays out of git

The labels point at events in Parser 1 XML from real recordings, so the XML is not committed. Put the four `*_parsed.xml` files listed in `split_v1.json` in `data/private/model_1/inputs/` at the repo root (gitignored), or set `AUTODOCS_EVENT_XML_DIR` to their folder. Ask Group 2 for them. Without them, the tests that read events are skipped and the rest still run.

`python -m tagging.model1 prompts` writes the event XML into each prompt, so write its output under `data/private/` too.
