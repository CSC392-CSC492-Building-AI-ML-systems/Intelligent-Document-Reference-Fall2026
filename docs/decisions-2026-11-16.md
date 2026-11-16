# Decisions, 16 Nov 2026 (KAN-24)

Decided by Jack on 16 Nov 2026; final. This page records them in the repo so the docs, the code comments
and Jira say the same thing. Nothing here changes behaviour.

Numbering is this page's own. The older decision numbers in other docs are different: the old "D1" is
schema v1 (adopted 5 Nov) and the old "D2" is the dashboard stack, which is D4 below.

## Decisions

| # | Decision | Why |
|---|---|---|
| D1 | **KAN-88, document retrieval target: adopted for this corpus and met.** The target is recall@5 ≥ 0.80 and MRR@5 ≥ 0.60 on the `document` queries. Measured on the unified search (`agent.knowledge.Knowledge.search`): hash embedder **0.80 / 0.65**, bge-small embedder **0.83 / 0.69**. Met with both. KAN-88 is closed. | The target was proposed in KAN-17 on 22 Oct (`knowledge/idr/eval.py`, commit `ffedd48`), before any result existed, so adopting it is not fitting a target to the numbers. Results: [`evals/results/retrieval/`](../evals/results/retrieval/README.md). |
| D2 | **KAN-96, mixed-source (`both`) queries: no numeric target.** The pass rule is: the unified endpoint's integration checks pass, the mixed numbers are recorded (hash: recall@5 **0.50**, MRR **0.60**; bge-small: **0.46 / 0.60**), and the CI floor gate stops them from getting worse. Since PR #96 the gate also holds the `source=both` slice to its own floors. | No target was agreed before the results, and inventing one afterwards would not be honest. The `both` floors were set after the results, from the committed result files, and only guard against regression; they are not a target. Floors now on `main` (`evals/retrieval/floors.json`, `by.source.both`, each committed number minus 0.03): `unified-hash-64` MRR 0.57, recall@5 0.47, recall@10 0.51; `keyword` 0.59 / 0.51 / 0.67. bge-small has no floor (CI cannot run it). |
| D3 | **KAN-48, same-task precision: the proposed rule is kept.** Precision ≥ 0.90, measured on at least 20 *same* pairs (written 5 Nov in KAN-45). Result: precision **1.00** at threshold 0.40, but only **4** *same* pairs in the 19 labelled sessions (all 171 pairs labelled), so the evidence part of the rule is not met. KAN-48 stays open, blocked by KAN-129 (real recordings). | The rule was written before the result. Lowering the 20-pair minimum now, after seeing 4, would be changing the rule to fit the result. Details: [`understanding/procedures/README.md`](../understanding/procedures/README.md). |
| D4 | **Dashboard stack (the old blocker "D2"): settled.** The dashboard is the dependency-free Python server in [`web/`](../web/README.md) (`python -m web.dashboard`). | It is already built (KAN-111 to KAN-115) and needs no extra dependencies. The docs that still listed it as open are updated in this change. |
| D5 | **Event schema v1 is the contract.** The `contracts/README.md` heading now says "agreed by Group 1 + Group 2" instead of "proposal, needs sign-off". | Both groups build against schema v1 already; the heading was out of date. |
| D6 | **Required CI checks (KAN-107, KAN-134).** Turning on branch protection is the repo admin's step and stays with them. The `router bypass check` job now fails the PR instead of being advisory (PR #97, merged: no `continue-on-error`, job renamed from `router bypass check (advisory)`). Until branch protection is on, the team rule is: **nobody merges on a red check.** | Only the admin can set required checks. The bypass check is proven to catch a real bypass: in [run 43917158319](https://github.com/pyturtle/autodocs/actions/runs/43917158319) the `router bypass check` job failed on a planted `requests.post` to `api.openai.com`. |
| D7 | **Laya / `JEV_MODEL` on port 11436: keep the code defaults** (the hosted-Jev values; root `.env.example` has `# JEV_MODEL=jev-latest`). A Laya demo must use the values in `runtime/.env.example` (`JEV_MODEL=english`, `JEV_COMPRESSION=false`, `JEV_MAX_CHARS=1500`). That happens only if `runtime/.env` was copied from `runtime/.env.example`: `runtime/scripts/start-demo.ps1` sets only the `LAYA_*` variables, and the router reads `runtime/.env`. No code change. | One set of code defaults, and the Laya values live in the template made for the demo. The runtime README now says to copy the file for the demo. This could not be tested: nobody can run Laya at the moment. See [KAN-133 settings and ports](KAN-133-settings-and-ports.md). |
| D8 | **KAN-123 integration table (PR #92):** verify the rows, merge, then Phuc checks it and closes KAN-123. The 6 Done tickets with gaps (KAN-28, KAN-32, KAN-85, KAN-93, KAN-97, KAN-116) are not reopened; their gaps are recorded as known limitations. | The table is checked by the person who owns KAN-123. The gaps in the 6 tickets are already known, so they are recorded as known limitations instead of reopening the tickets. |
| D9 | **Review follow-ups: fix only two.** (a) An empty session store falls back to the sample sessions (PR #98, merged 2ec5e64). (b) The golden test that always passed can now fail (PR #94, merged). **Known limitations, not fixed:** the late-append window at stop; no version marker in the store layout; Windows reserved names in `safe_name`; the bm25 tie-breaker; `bind_host_ok` inside a container; "reviewed" counts any correction; a session briefly missing from answers during stop; reload with coarse timestamps. | Only (a) and (b) are fixed now. The others are recorded here so they are known, not hidden. |
| D10 | **4 Docker sandbox tests failing on a Mac: cause found, it is the test harness, not the code.** With `HOME` set to an empty temp folder, `docker` can't find buildx and falls back to the legacy builder, which ignores the heredoc that writes the patch. | Details and the fix for whoever runs the tests: [KNOWN_MACOS_TEST_FAILURES.md](KNOWN_MACOS_TEST_FAILURES.md), section 6. |
| D11 | **Tickets that need a trained or served model, a GPU or real recordings are not started:** KAN-38, 40, 44, 50, 52, 59, 60, 61, 66, 67, 68, 110, 127, 128, 129, and KAN-51 (which waits on KAN-50). They wait on KAN-101 / KAN-65. If there is no model by 19 Nov, they are reported as "built and tested on fixtures; real run not done". | They can't be done honestly without the model, hardware or data, and the 19 Nov cutoff needs a fixed way to report them. |

## Assumptions checked before deciding

Re-tested on 16 Nov 2026 on `main` at `88a82a4`, with a temp `HOME` and `AUTODOCS_SESSIONS`,
`ROUTER_URL=127.0.0.1:9` and no proxy. The raw output is kept outside the repo. Rows marked
*updated* were filled in after the follow-up PRs.

| Decision | Assumption | Re-test | Result |
|---|---|---|---|
| D1 | target written before results | `git log -S"0.80" -- knowledge/idr/eval.py` → `ffedd48` 2026-10-22 (KAN-86); line 34 said "TBD with Jack" (now says "agreed 16 Nov") | **Holds** |
| D1 | numbers reproduce (hash) | `python -m evals.retrieval.score --searcher unified --embedder hash --targets --by source` → document R@5 0.80, MRR@5 0.65 "met"; both 0.50 / 0.60; all 0.66 / 0.58 | **Holds** |
| D1 | met with bge-small | *updated:* `--searcher unified --embedder bge-small` committed in PR #95 (`2026-11-16-unified-bge-small.json`) → document R@5 0.83, MRR@5 0.69 | **Holds** (met) |
| D1 | handover steps exist | `evals/results/retrieval/README.md` "## Re-running it"; `test_retrieval_handover.py` passes | **Holds** |
| D2 | CI floor protects mixed slice | at `88a82a4` `floors.json` had overall mrr/recall@5/recall@10 only, per searcher | **Failed, fixed by #96** (the `both` slice has its own floors) |
| D2 | integration checks + client docs | `pytest knowledge/tests/test_agent.py evals/retrieval/tests/test_retrieval_handover.py contracts evals/golden` → 276 passed | **Holds** |
| D3 | 20-pair rule predates result | `git log -S"at least 20" -- docs/KAN-7-procedures.md` → `ecffa1d` 2026-11-05 (KAN-45) | **Holds** |
| D3 | every pair labelled | 19 sessions → 171 pairs; task groups give 4 same pairs (drop-missing-debian-packages ×2, find-fai-server-vm ×3); labels are derived from task/project for every pair; 7 sessions excluded | **Holds** |
| D5 | main reads/writes schema v1 | `pytest contracts evals/golden` (in the 276 above) | **Holds** |
| D6 | bypass check passes on main | newest main CI at `88a82a4`: `router bypass check (advisory)` success; then `continue-on-error: true` in ci.yml (removed by #97). *Updated:* this PR's CI on main + #97: `router bypass check` success | **Holds** |
| D6 | real bypass fails it | *updated:* planted `requests.post` to `api.openai.com` on branch `KAN-134-bypass-proof`, [run 43917158319](https://github.com/pyturtle/autodocs/actions/runs/43917158319): the `router bypass check` job failed | **Holds** |
| D7 | Laya values without code change | `runtime/scripts/start-demo.ps1` sets only `LAYA_*`; `runtime/.env.example` has `JEV_MODEL=english` (and lists Laya vs hosted values above it); root `.env.example` has `# JEV_MODEL=jev-latest` | **Holds with condition** (`runtime/.env` must be copied from `runtime/.env.example`) |
| D7 | Laya accepts jev-latest | untestable here | **Untestable** |
| D9a | empty store shows zero sessions | store with only `live/` → `sessions.tools search nginx` → "No matching events."; no store → sample `s_2026-09-14_nginx` hits | **Holds** (the bug is real) |
| D9a | no test encodes it | `git grep -i "empty store\|no session files"` → nothing | **Holds** (re-run the suites after the fix) |
| D12 | `.rec` folder untracked (repo hygiene, no decision row above) | `git check-ignore -v data/private/procedures` → `.gitignore:35:data/private/`; status clean | **Holds** |
