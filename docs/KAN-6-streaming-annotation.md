# Design: streaming annotation (1.1.4)

Jira: epic [KAN-6](https://alexsworkspace-43428909.atlassian.net/browse/KAN-6) · design + acceptance test [KAN-41](https://alexsworkspace-43428909.atlassian.net/browse/KAN-41) · annotate on close [KAN-42](https://alexsworkspace-43428909.atlassian.net/browse/KAN-42) · live goal tree [KAN-43](https://alexsworkspace-43428909.atlassian.net/browse/KAN-43)
Code: [`understanding/streaming/`](../understanding/streaming), [`understanding/modelio/`](../understanding/modelio) · Tests: [`understanding/streaming/tests/test_streaming.py`](../understanding/streaming/tests/test_streaming.py)
Status: **draft for team sign-off**. The code runs on recorded replies. Plugging in the real Model 1 and measuring quality against batch annotation is KAN-44.

## 1. Model calls

The annotator calls a model through one method, `model.complete(task, evidence_ids, prompt) -> str` (`understanding/modelio`). In production that object is `understanding.modelio.router.RouterModel`, which sends the call through the local/cloud model router (`runtime/model_router`, KAN-9) with the router's task name (`annotate` -> `tag_event`), so the router's cloud policy applies. In tests it is `contracts.fixtures.ReplayModel` (recorded replies) or `understanding.modelio.rules.RuleAnnotator` (no model).

Two wrappers are used on every call:

* **`Guarded(model)`** scans the JSON-decoded prompt with the scrubber and raises `UnscrubbedPrompt` instead of sending anything it would still change. The error names only the kinds found. This is defence in depth for the "prompts" part of the privacy test (KAN-36).
* **`Logged(model)`** logs task, evidence ids, character counts, success and latency, **never prompt or reply text**.

## 2. Streaming annotation

```python
sa = StreamingAnnotator(Guarded(model), header)
for ev in events_as_they_close:          # from live capture (or an imported session)
    for ann in sa.feed(ev): emit(ann)    # annotation events: Group 2's AnnotationStandard v1.0 body
sa.flush()                               # at each precmd / at the end
```

* **Past context only.** The prompt holds the last 8 events already seen, with their labels, plus the event being annotated. The annotator never sees events that haven't arrived. The input format is the same as the training records (`trainrec.compact`), so training and serving match.
* **When an event closes:** in live capture, a command and the file edits it caused all arrive at the same precmd. A command is held until the next event. If that is one of its own edits, the edit is annotated (the diff says more than `vim app.py`) and the command becomes context. `flush()` releases a held command.
* **Labels are Group 2's AnnotationStandard v1.0** (`understanding/tagging/schema/annotation_v1.schema.json`): `goal`, `tool`, `subtools`, `result`, `mistake` (a category: `none`, `typo`, `wrong_usage`, `permission`, `missing_dependency`, `version_mismatch`, `environment`, `other`), `mistake_note`, `secrets`, `summary`, `depth`. The prompt asks for exactly these keys, and training answers have exactly these keys (`trainrec.response_labels`).
* **Live goal tree from `depth`:** the old Model 1 transition. `-1` opens a subgoal under the current goal (this event is its first step), `0` continues the current goal, `N >= 1` means this event finishes N levels. Closing the top-level goal ends the task, and the next event starts a new one. The same rule builds the tree from a finished session (`contracts.annotation_v1.goal_tree`), so the live tree and the stored one always agree.
* **Failures don't stop the stream.** With no reply, nothing is emitted and `failures` is counted. Reply parsing never raises: every field is type-checked, and a missing or wrongly typed value (text, number, list, object, null) falls back to a safe default (`result: unknown`, `mistake: none`, `tool: none`, `depth: 0`).
* **Unscrubbed sessions are refused.**

## 3. Acceptance test

| # | Check |
|---|---|
| S1 | **No future access:** a spy model parses every prompt: the target must be exactly the event being annotated, every context event must be strictly earlier, and no id (in any spelling: JSON field, plain text, a list), command, path, cwd, output or diff of a later event may appear, either JSON-escaped inside an event or as raw (multi-line) text anywhere after the instructions. Run over every fixture session. An empty or malformed prompt fails it. |
| S2 | Streaming the fixtures with recorded replies gives the same labels and the **same goal tree** as the batch-annotated fixture. |
| S3 | Edits are annotated instead of the editor command that made them. A plain command is annotated after `flush()`. |
| S4 | Goal tree from `depth`: `-1` opens a subgoal, `N` finishes N levels, closing the top level starts a new task, and closing past the root is safe. |
| S5 | A garbage reply gives `unknown`, a wrongly typed reply (`{"result": []}`) never raises, a replay miss is skipped and counted, and the stream continues. |
| S6 | `Guarded` refuses a prompt with a planted secret, with no value in the error. `Logged` stores no prompt or reply text. |
| S7 | Output annotations validate against schema v1 together with the session's events, and every one converts to an AnnotationStandard record (`contracts.annotation_v1.to_standard`) and back. A label on a file edit gets the `idx` of the command that made the edit, and its `event_id` names the edit, so the round trip restores the exact target. |
| S8 (KAN-44, needs Model 1) | Streaming tag F1 is within the agreed margin of batch annotation on the held-out set. **Not done:** blocked on the real Model 1. |

## 4. Not covered yet

* **Model 1 itself:** until it is served through the router, live annotation uses the rule stand-in (`capture.live start --annotate rules`).
* Re-annotating earlier events when later context changes their meaning. That is a batch pass, by design.
