# Design: live annotation with Model 1

Jira: [KAN-127](https://alexsworkspace-43428909.atlassian.net/browse/KAN-127) · follows KAN-42
Code: `understanding/modelio/router.py` (`model1`), `capture/live/__main__.py` (`--annotate model1`) · Tests: `evals/integration/test_live_model1.py`, `capture/live/tests/test_annotate_model1.py`

## Problem

`--annotate model1` first sent `annotate` through a plain `RouterModel()`: no Model 1 decoding settings (a served Model 1 answered free-form), not `local_only`, and the daemon's 2 s limit could not be changed. This adds those.

## How to run it

Serve Model 1 behind the router (`runtime/README.md`), then:

```bash
export ROUTER_URL=http://localhost:8000          # the default
eval "$(python -m capture.live start --annotate model1 --dir runs/s1 --source … --consent … --license …)"
```

`start` builds the model before it launches the daemon, so a missing router client (`httpx`, `runtime/requirements.txt`) is reported in the shell instead of failing in the background. The router package is imported from `runtime/` in this checkout when it isn't installed with `pip install -e runtime`.

## What a call looks like

`understanding.modelio.router.model1()` is a `RouterModel` that sends `annotate` as:

* task `tag_event` with `local_only: true`. Prompts hold real command output, and KAN-55 keeps `tag_event` out of `CLOUD_TASKS`; `local_only` also holds if someone adds it.
* KAN-38's decoding: temperature 0, seed 42, at most 700 new tokens.
* `response_format` with `annotation_reply_schema()`: the AnnotationStandard v1.0 fields the streaming annotator reads (goal, tool, subtools, result, mistake, mistake_note, secrets, summary, depth), taken from the frozen schema, with summary and depth required and `uniqueItems` removed (decoders reject it). vLLM and llama.cpp enforce it. `parse_labels` still checks every field, so a server that ignores it can't write a bad annotation.

The reply becomes an `annotation` event with `model: "model1"`, and the final header says `annotation.model: "model1"`. The prompt guard (`Guarded`) and the time limit (`Bounded`, KAN-139) apply as with `rules`.

## Limits

* **The prompt is the streaming prompt**, not KAN-38's Parser 1 XML prompt: the last 8 events with their labels plus the event, in the training-record format, so serving matches the training records. KAN-40's score (0.742 on test) was made with the XML prompt and doesn't carry over; KAN-44 measures streaming against batch.
* **Time.** Annotation runs inside the shell hook, so every call is cut off at `--annotate-timeout` (default 2 s, at most 4, since the hook waits 5 s for the daemon). A Model 1 that needs longer leaves its events in `annotation.unannotated`. Nothing annotates those after the session yet.
* **No real model in CI.** The test uses a fake router that answers like a served Model 1 (reasoning text, then the JSON). Calling a real served model is KAN-128.
