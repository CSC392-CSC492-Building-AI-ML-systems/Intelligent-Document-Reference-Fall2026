# M4 handover package index (KAN-120)

One-page map of what a receiving team needs at milestone M4. **Synthetic / fixture numbers only**
unless a path below says `real`. Refreshed on 2 Dec 2026 for the M4 release (software due 3 Dec).

## Handover documents

| Area | Document |
|---|---|
| Capture & privacy | [`docs/handover-capture-and-privacy.md`](../handover-capture-and-privacy.md) |
| Downstream pipeline | [`docs/handover-analysis.md`](../handover-analysis.md) |
| Model runtime | [`runtime/HANDOVER.md`](../../runtime/HANDOVER.md) |
| Tagging / Model 1 | [`understanding/tagging/HANDOVER.md`](../../understanding/tagging/HANDOVER.md) |
| Install / rehearse from README | [`docs/KAN-119-handover-rehearsal.md`](../KAN-119-handover-rehearsal.md) |
| CI & weekly bench | [`docs/KAN-22-testing-and-ci.md`](../KAN-22-testing-and-ci.md), [`docs/KAN-110-weekly-bench-runbook.md`](../KAN-110-weekly-bench-runbook.md) |
| Benchmark & pass rules | [`docs/KAN-11-benchmark.md`](../KAN-11-benchmark.md), [`docs/KAN-11-pass-rules.md`](../KAN-11-pass-rules.md) |
| Retrieval eval | [`docs/KAN-13-retrieval-eval.md`](../KAN-13-retrieval-eval.md) |
| Ethics | [`docs/KAN-116-ethics-system-card.md`](../KAN-116-ethics-system-card.md) |
| Final paper draft | [`docs/paper/final-paper.md`](../paper/final-paper.md) (due 7 Dec; open `[TODO]`s are for the team and mentors) |
| Connecting Claude to the repo (MCP) | [`docs/ask-autodocs-mcp.md`](../ask-autodocs-mcp.md) |
| Known test failures on macOS | [`docs/KNOWN_MACOS_TEST_FAILURES.md`](../KNOWN_MACOS_TEST_FAILURES.md) |
| Skip / xfail markers and why each holds | [`docs/KAN-172-skip-xfail-audit.md`](../KAN-172-skip-xfail-audit.md) |

## Setup (repo root)

```bash
python -m venv .venv && . .venv/bin/activate    # Windows: .\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python evals/install/rehearsal_check.py
python -m pytest -q                           # optional full suite
```

Docker stack (optional): [`deploy/README.md`](../../deploy/README.md), `docker-compose.yml`.

## Contracts & sample paths

| What | Where |
|---|---|
| Event schema | [`contracts/`](../../contracts/), [`contracts/README.md`](../../contracts/README.md) |
| Golden nginx cast | `data/samples/golden/nginx-fix.cast` |
| Schema-v1 mock sessions | `data/samples/schema_v1_sessions/*.events.jsonl` |
| Planted secrets (synthetic) | `data/samples/planted_secrets/` |
| Retrieval corpus & queries | `evals/retrieval/` |

## Committed result files (metrics only)

| File | Ticket |
|---|---|
| `evals/results/baseline_m1_rule_floor.json` | KAN-61 (fixture rule floor) |
| `evals/results/retrieval/2026-11-16-*.json` | KAN-71 |
| `understanding/tagging/results/kan40_v1.json` | KAN-40 (provisional, 2 test sessions) |
| `understanding/tagging/results/kan40_SYNTHETIC_v2.json` | KAN-40 on the 12 synthetic mock test sessions (`synthetic`, `counts_as_result: false`) |
| `understanding/procedures/results/same_task_v1-2026-11-25.json` | KAN-48 same-task merging (17 labelled older recordings; target not met) |
| `runtime/eval/results/model0_groups_*_v8_20261202.json`, `model0_sessions_SYNTHETIC_held_out*_v8_20261202.json` | KAN-153 Model 0 grouper v8 (mentors' recordings and four scripted parts; see `runtime/README.md` §6f and the paper §5.10) |
| `runtime/eval/results/rule_ablation_jack-dev-mac-m5pro_20261202.json` | KAN-56 router safety-rule ablation, re-run 2 Dec |
| `runtime/eval/results/*.json` | Router / latency floors |
| Compare procedure (no scores) | [`evals/results/dev_compare_proposal.md`](../../evals/results/dev_compare_proposal.md) |

## Gaps (do not pretend Done)

| Gap | Ticket |
|---|---|
| Tag results on real recordings beyond the 4 labelled sessions. Permission is no longer the gap: the mentors allowed use of all the recordings they gave us (3 Dec 2026); the runs are not done | KAN-101 |
| Labelled 100–200-event benchmark set | KAN-62, KAN-101 |
| Model 0 WindowDiff on labelled data (N/A so far; the KAN-153 grouper reports boundary F1, paper §5.10) | KAN-61, KAN-101 |
| Real dev floor `baseline_m1.json` on labelled data | KAN-61, KAN-101 |
| KAN-40/48/52/65/68/105 were closed on clearly-labelled synthetic mock data (decision D13), not real data | D13 |
| `evals/rules.json` is still `rules-v1-draft`: three values signed 25 Nov, the Model 0 and streaming margins and the floor unset, `freeze.frozen` false. The candidate freeze (tag `candidate-freeze-2026-11-24`) was recorded with no candidate | KAN-64, KAN-118 |
| Latency: the 30 s p95 target (`runtime/eval/latency_target.json`) was measured with a stand-in model on a dev Mac; no Phi-4 timing on lab hardware | KAN-50, KAN-52, KAN-101 |
| Mentors weekly `full-benchmark` run | KAN-110 |

## Landed in the last week (26 Nov – 2 Dec)

| What | PR |
|---|---|
| Model 0: a fourth blind scripted part (`held_out_4`) and grouper v8 (KAN-153) | #173 |
| Dashboard: Ask about a whole session or one event, from the review and graphs screens; event graph marks link to their step (KAN-171) | #177 |
| Import of recordings made inside tmux 3.5+ (KAN-159; `screen` was #148) | #176 |
| Ask-autodocs MCP server for Claude (KAN-161) | #143 |
| Dashboard light/dark switch and phone-width polish (KAN-162) | #144 |
| Scripts from imported sessions: no steps that wait for a person, base image from the package manager (KAN-158) | #149 |
| Stale docs fixed, skip/xfail audit, paper refresh | #174, #175, #178, #179, #180 |
