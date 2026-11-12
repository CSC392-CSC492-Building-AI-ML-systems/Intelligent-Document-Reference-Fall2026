# web/

Shared: browser dashboard

**Jira:** KAN-23

**Start from:** [`autodocs-app/`](https://github.com/CSC392-CSC492-Building-AI-ML-systems/AutoDocs-Winter2026/tree/main/autodocs-app) in [AutoDocs-Winter2026](https://github.com/CSC392-CSC492-Building-AI-ML-systems/AutoDocs-Winter2026)

## What's here

`dashboard/`: a local stdlib dashboard (`python -m web.dashboard --sessions DIR`, http://127.0.0.1:8398): Sessions home with status chips (KAN-111) and Privacy settings (KAN-115): scrubbing rules, always-scrubbed terms, and **what may go to a cloud model**, shown and changed through the model router's own API (`GET`/`PUT /routing` on `$ROUTER_URL`, loopback only), with the router's answer read back. The router stays the only place that policy lives.

**Ask (KAN-114):** the Ask screen searches the recorded sessions, and any folder given with `--docs`, through Group 6's search in `knowledge/`. Each result shows the command, whether it failed, what the tagger said about it and what the terminal printed, and links to that exact step on its session page, which is highlighted when you arrive. A session recorded while the dashboard is running is found without a restart. A step marked as showing a secret is never a result.

```
python -m web.dashboard --sessions data/samples/schema_v1_sessions --docs data/samples/docs
```

- It needs `pydantic` (`pip install -r knowledge/requirements.txt`). Without it the Ask screen says what to install and the other screens still work.
- Search is by keyword unless you pass `--embedder bge-small`, which adds search by meaning and downloads a model of about 130 MB once.
- `--answers` sends the question and the results to the model router at `$ROUTER_URL` for a written answer with numbered sources. With no router, or a model that does not answer, the screen says so and shows the results. This path has only been tested with a stand-in model.
- Documents have no page of their own in the dashboard, so a document result is not a link. A session in a sub-folder (capture's `<run>/session.events.jsonl` layout) is found but not linked until the session store is settled (KAN-124).

Security: it answers only requests addressed to its own loopback host and port (a DNS-rebound name is refused), forms carry a per-instance token, cross-site posts are refused, every value from a session file is HTML-escaped, and a CSP blocks scripts.
