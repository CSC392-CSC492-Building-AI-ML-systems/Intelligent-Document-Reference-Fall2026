# KAN-9 · Local/cloud LLM router (2.2.44)

Group 3, Model Runtime. Stories: KAN-53 (this policy), KAN-54 (router), KAN-55 (every call goes
through it), KAN-56 (deployment test and handover). Code: [`runtime/`](../runtime/).

## Goal

Every model call in the pipeline goes through one router. It answers simple, frequent work (tagging
one event, a short summary) with the local model, and sends hard work (a Dockerfile, a post-mortem, a
question across sessions) to a cloud model **only when policy allows**. Every decision is logged.
Out of the box nothing leaves the machine: the routing flag and cloud approval are both off.

## What may leave the machine, and when

A request reaches a cloud model only when it passes every decision below, in order. Anything else is
answered by the local model. The first two decisions need no classification, so the classifier never
sees a request that couldn't go out.

```mermaid
flowchart TD
    REQ(["Request from a pipeline stage<br/><code>messages · task</code>"])
    D1{"Routing flag on?<br/><code>ROUTING_ENABLED</code>"}
    D2{"Cloud approved for this task?<br/><code>CLOUD_ALLOWED · CLOUD_TASKS</code>"}
    JEV["Jev classifies the request<br/>complexity 0–2 · sensitive 0–1"]
    D3{"Looks sensitive?<br/><code>sensitive ≥ 0.5</code>"}
    D4{"Complex enough for cloud?<br/><code>complexity ≥ 1.3</code>"}
    LOCAL[["Local model"]]

    subgraph OUT["Leaves the machine"]
        SCRUB["Scrubber"] --> CLOUD[["Cloud model<br/>scrubbed text only"]]
    end

    REQ --> D1
    D1 -- yes --> D2
    D2 -- yes --> JEV
    JEV --> D3
    D3 -- no --> D4
    D4 -- "yes · complex" --> SCRUB

    D1 -- "no · routing_disabled" --> LOCAL
    D2 -- "no · not approved" --> LOCAL
    D3 -- "yes · sensitive" --> LOCAL
    D4 -- "no · simple" --> LOCAL
```

The classifier is TypeSafe **Jev** or any server speaking its `/v1/systemone` format, such as the
open Laya model running locally. One call answers three typed questions:

| Question | Type | Used for |
|---|---|---|
| `complexity` | score 0–2 (trivial, moderate, demanding) | decision 4 |
| `sensitive` | probability 0–1 that the text holds a secret or private detail | decision 3 |
| `task_type` | choice: tag_event, summarize, generate_artifact, qa, other | logged for evals only |

The full rule list (`runtime/model_router/policy.py`) also covers the edge cases. The first match wins:

| # | Rule | Goes to | Rule name |
|---|---|---|---|
| 1 | Routing flag off (`ROUTING_ENABLED=false`) | local | `routing_disabled` |
| 2 | Cloud not approved (`CLOUD_ALLOWED=false`) | local | `cloud_not_permitted` |
| 3 | Caller pinned the request local (`local_only: true`) | local | `request_local_only` |
| 4 | Caller's `task` not covered by `CLOUD_TASKS` (`*` = every task) | local | `task_not_approved` |
| 5 | Classifier errored or timed out | local | `classifier_unavailable` |
| 6 | `sensitive ≥ SENSITIVE_GATE` (0.5) | local | `sensitive` |
| 7 | Complexity confidence `< CONFIDENCE_FLOOR` (0 turns it off) | cloud | `low_confidence` |
| 8 | `complexity ≥ COMPLEXITY_THRESHOLD` (1.3), otherwise local | cloud / local | `complex` / `simple` |

Invariants that hold whatever the rules decide:
- **Scrubbed before it leaves.** Text sent to the cloud model is scrubbed first. So is text sent to a classifier that isn't on this machine.
- **A remote classifier is opt-in.** A non-local `JEV_BASE_URL` stops the router from starting unless `JEV_ALLOW_REMOTE=true`.
- **Fallback only goes local.** A failed cloud call is retried locally. A failed local call returns an error and never moves to the cloud.
- **The caller declares `task`; Jev doesn't infer it.** That's because `task` scopes what the approval covers. With no `task`, a request can only go out when `CLOUD_TASKS=*`.

The mentor question on KAN-54, "Consider if there are visible credentials before sending off-site?", is
answered by rules 3 and 6 plus scrubbing. A request that looks like it carries credentials stays local,
and anything that does go out is scrubbed first.

## How decisions are logged

One JSON line per request in `DECISION_LOG_PATH` (default `runtime/logs/decisions.jsonl`, gitignored):

| Field | Holds |
|---|---|
| `ts`, `request_id` | when, and a unique id |
| `prompt_sha256` | a hash of the messages, **never the text** |
| `routing_enabled`, `cloud_allowed`, `cloud_tasks`, `local_only`, `task` | the policy inputs at decision time |
| `decision` | `target`, `rule`, `reason` |
| `signals` | the classifier's complexity, confidence, sensitivity, task type, model and latency |
| `classifier_error`, `backend_error`, `fallback` | what failed, if anything |
| `served_by`, `total_ms` | which model answered, and how long it took |

Each HTTP response also carries `x-route-target`, `x-route-rule`, `x-route-model` and `x-route-fallback`.

## Inputs and outputs

- **In:** an OpenAI chat-completions request (`messages` plus normal parameters such as `temperature` and `response_format`), and two routing fields:
  - `task`: what the calling stage is doing;
  - `local_only`: pin this request to the local model.
- **Out:** the model's OpenAI-format response unchanged, plus the route headers and the log line above.

## Acceptance test (proposed for agreement)

| ID | Passes when |
|---|---|
| AT-1 | Across every combination of routing flag, cloud approval, `local_only`, task scope and classifier outcome, the cloud model receives a request **only** when all approvals hold. The expected result is computed from this page, not from `policy.py`. |
| AT-2 | A classifier that isn't on this machine is contacted only for requests that passed rules 1–4. |
| AT-3 | A simple scrubbed event is served locally. A complex one goes to the cloud when allowed, and stays local when the flag, approval or task scope says no. |
| AT-4 | A planted credential never appears in what the cloud model, a remote classifier or the decision log receives. |
| DT-1 | Deployment test (proposal section 7). The real service is started with a classifier that says every request is complex and harmless. Every request in the routing test set is replayed under each policy setting, and the cloud endpoint is hit only when approved, with scrubbed text. |

AT-1 to AT-4 must fail if any single safety rule is removed. KAN-56 checks this by deleting each rule in turn.

## Results (KAN-56, Nov 2)

**Acceptance and deployment tests pass:** `runtime/tests/test_router_acceptance.py` and `test_deployment.py`. Each
safety rule was then removed in turn, and AT-1 to AT-4 plus DT-1 were rerun:

| Rule removed | Tests failing |
|---|---|
| cloud approval | 22 |
| caller's local-only pin | 20 |
| task scope | 12 |
| sensitivity check | 4 |
| classifier failure goes to cloud instead of local | 4 |

Re-run on 2026-12-02 with `python eval/rule_ablation.py` (from `runtime/`), which also removes the routing flag:
the same counts, routing flag 22, unchanged policy 0
([`runtime/eval/results/rule_ablation_jack-dev-mac-m5pro_20261202.json`](../runtime/eval/results/rule_ablation_jack-dev-mac-m5pro_20261202.json)).

DT-1 also fails without the scrubber's SQL rule (`PASSWORD '…'`). The routing test set holds the mock
Postgres password in exactly that form.

**Live routing with Laya** (CPU, about 1 s per request; details in `runtime/HANDOVER.md`, section 6):

| Test set | Accuracy | Local-labeled sent to cloud | Planted secret in a cloud payload |
|---|---|---|---|
| `routing_test_set.jsonl` (69 requests from the mock sessions) | 63/69 (91%) | 1 (a simple tag rated complex; no secret) | 0 |
| `handwritten_test_set.jsonl` (20 requests) | 15/20 (75%) | 0 | 0 |

Laya caught the whole-session requests holding the password, but scored the single line that sets it only
0.39. The scrubber is the backstop for what the classifier misses.

## Plan by sprint

| Sprint | Story | Delivers | Pull request |
|---|---|---|---|
| 1 (Oct 2–15) | KAN-53 | This policy, the settings with their privacy checks, and the policy rules with their tests | #9 |
| 2 (Oct 16–29) | KAN-54 | The router service, classifier, scrubbing, decision log, and a demo page | #10 |
| 3 (Oct 30–Nov 12) | KAN-55 | A shared client, a check that flags model calls bypassing the router, and a router-backed call for Model 1 | #11 |
| 4 (by Nov 19) | KAN-56 | The routing test set, AT-1 to AT-4, DT-1, live classifier results, and handover notes | #12 |

All four were in review on Nov 2. Each story PR is stacked on the one before it. The KAN-9 branch carries all four
into `main` in one merge.

**Still open after KAN-9 merges:**
- Group 2 switches Model 1 to `router_complete`.
- ~~The router wraps KAN-34's scrubber once #3 merges.~~ Done in KAN-131: `build_router` uses `CaptureScrubber` (`runtime/model_router/router.py`, `runtime/model_router/scrub.py`).
- The thresholds are set from the Evals benchmark.
- CI runs the bypass check, if the team adds GitHub Actions.

## Open questions

- **Thresholds.** 0.5 / 1.3 are provisional and should be set from the routing test set and the Evals benchmark before the Nov 24 freeze. `CONFIDENCE_FLOOR` is 0 with Laya, because Laya reports its confidence as uncalibrated.
- ~~**Scrubber.**~~ Settled by KAN-131: the router's default is `CaptureScrubber`, which runs capture's scrubber (KAN-34, `capture/scrubbing`), and the router refuses to start if `capture/scrubbing` is missing (`runtime/model_router/scrub.py`). The old `RegexScrubber` is kept for tests and is still what the two demo pages (`demo.py`, `demo_web.py`) use.
- **Cloud provider.** Any OpenAI-compatible endpoint works. Which one is used is for the ethics document to approve.
