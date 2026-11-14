# web/

Shared: browser dashboard

**Jira:** KAN-23

**Start from:** [`autodocs-app/`](https://github.com/CSC392-CSC492-Building-AI-ML-systems/AutoDocs-Winter2026/tree/main/autodocs-app) in [AutoDocs-Winter2026](https://github.com/CSC392-CSC492-Building-AI-ML-systems/AutoDocs-Winter2026)

## What's here

`dashboard/`: a local stdlib dashboard (`python -m web.dashboard --sessions DIR`, http://127.0.0.1:8398): Sessions home with status chips (KAN-111) and Privacy settings (KAN-115): scrubbing rules, always-scrubbed terms, and **what may go to a cloud model**, shown and changed through the model router's own API (`GET`/`PUT /routing` on `$ROUTER_URL`, loopback only), with the router's answer read back. The router stays the only place that policy lives.

**Session review** (KAN-112, `/session/<file>`): the session as a goal/subgoal tree built from the annotations' `depth` (`contracts.annotation_v1.goal_tree`), mistakes and the steps that fixed them highlighted (the same chain logic as `artifacts.postmortem`, so the screen and the post-mortems agree), the selected step's recorded terminal output or diff, its tags, and a form to correct them or accept them. Corrections are appended as `correction` events through `understanding.review` (author handle + time, free text scrubbed, the model's tags kept).

**Generate** (KAN-113, KAN-79, `/generate`): pick a session and a Bash script, Dockerfile or post-mortem; preview; download (`Content-Disposition: attachment`). Uses `artifacts.generate` and `artifacts.postmortem` only, no model. Refuses sessions that weren't scrubbed or that nobody has reviewed yet (at least one correction or accept). Nothing generated is executed.

Security: it answers only requests addressed to its own loopback host and port (a DNS-rebound name is refused), forms carry a per-instance token, cross-site posts are refused, every value from a session file is HTML-escaped, and a CSP blocks scripts.
