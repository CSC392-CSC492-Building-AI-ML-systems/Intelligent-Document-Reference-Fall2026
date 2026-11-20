# web/

Shared: browser dashboard

**Jira:** KAN-23

**Start from:** [`autodocs-app/`](https://github.com/CSC392-CSC492-Building-AI-ML-systems/AutoDocs-Winter2026/tree/main/autodocs-app) in [AutoDocs-Winter2026](https://github.com/CSC392-CSC492-Building-AI-ML-systems/AutoDocs-Winter2026)

## What's here

`dashboard/`: a local stdlib dashboard (`python -m web.dashboard --sessions DIR`, http://127.0.0.1:8398): Sessions home with status chips (KAN-111) and Privacy settings (KAN-115): scrubbing rules, always-scrubbed terms, and **what may go to a cloud model**, shown and changed through the model router's own API (`GET`/`PUT /routing` on `$ROUTER_URL`, loopback only), with the router's answer read back. The router stays the only place that policy lives.

**Session review** (KAN-112, `/session/<file>`): the session as a goal/subgoal tree built from the annotations' `depth` (`contracts.annotation_v1.goal_tree`), mistakes and the steps that fixed them highlighted (the same chain logic as `artifacts.postmortem`, so the screen and the post-mortems agree), the selected step's recorded terminal output or diff, its tags, and a form to correct them or accept them. Corrections are appended as `correction` events through `understanding.review` (author handle + time, free text scrubbed, the model's tags kept).

**Session graphs** (KAN-152, `/session/<file>/graphs`, linked from Session review): the session's events as graphs. A timeline of every step, one row per top-level goal, with mistakes (`!`), the steps that fixed them (`✓`), file edits (dashed) and a line for each incident; the goal/subgoal tree as a map of boxes; and bars for steps per tool and mistakes per category. Hover a mark for what it is, click it to open that step in Session review. The links above the timeline highlight mistakes, fixes or file edits and switch between clock time and step order; clicking a tool's bar highlights that tool. The same steps are available as a table under the timeline. Everything is SVG drawn by the server (`graphs.py`): no JavaScript, no chart library. Mistakes, fixes and incidents come from Session review's helpers, so the two screens and the post-mortems agree. Tooltips hold the command or the edited path, never terminal output or a diff.

**Generate** (KAN-113, KAN-79, `/generate`): pick a session and a Bash script, Dockerfile or post-mortem; preview; download (`Content-Disposition: attachment`). Uses `artifacts.generate` and `artifacts.postmortem` only, no model. Refuses sessions that weren't scrubbed or that nobody has reviewed yet (at least one correction or accept). Nothing generated is executed.

**Pipeline** (KAN-23, `/pipeline`): the stages as one screen, so a demo needs no typed commands.

- Every session is a row: Recorded, Scrubbed, Tagged, Reviewed, Documents. A stage that is done shows what it did (values replaced, steps tagged, mistakes found); the next stage is a button or a link; later stages say what they wait for.
- **Add a recording**: pick a `.cast` from the bundled synthetic samples or a `--recordings DIR` folder, or upload one. It is scrubbed in memory with the importer behind `python -m capture.live import`, tagged by the rule tagger, checked against the schema and written to the session folder. The raw recording is never written by the dashboard. The same recording twice is not written again. Nothing is imported into a session folder inside the repository (the sample sessions): start the dashboard without `--sessions` to use the session store.
- **Tag steps**: a session with no tags gets them from the rule tagger (`understanding.modelio.rules`), or from the local model when the model router answers (`understanding.modelio.router.model1`: local only, temperature 0, the reply held to the annotation schema). The same choice is on the Add a recording form. Annotations are appended; nothing already in the file changes. If the model can't be reached or tags no step, nothing is written.
- **Checks**: runs `python -m evals.demo` in its own process and shows each step as it finishes, with the commands it ran. The page reloads itself (a meta refresh, no script) only while a run is going.
- **Services**: whether the model router, the request classifier, the local model server, the Model 0 service and the hints service answer. Only loopback addresses are contacted.

```
python -m web.dashboard                                   # the session store, ~/.autodocs/sessions
python -m web.dashboard --recordings ~/casts              # also offer the recordings in that folder
```

**Records** (KAN-23, `/explore`): the search index as a table. Every command, file edit and document section that Ask can return is one record. Filter by kind, session, mistakes only, or text the record contains; 50 per page. A record opens to every stored field and its full indexed text, with a link to the step in Session review. It reads the same index as Ask, so a step marked as showing a secret is never listed, and a document's path is shown inside its `--docs` folder, never as a path on the machine.

**Ask (KAN-114):** the Ask screen searches the recorded sessions, and any folder given with `--docs`, through Group 6's search in `knowledge/`. Each result shows the command, whether it failed, what the tagger said about it and what the terminal printed, and links to that exact step: the link (`/session/<file>?step=<id>#detail`) opens Session review with that step selected and its terminal output and tags in the detail pane. A session recorded while the dashboard is running is found without a restart. A step marked as showing a secret is never a result.

```
python -m web.dashboard --sessions data/samples/schema_v1_sessions --docs data/samples/docs
```

- It needs `pydantic` (`pip install -r knowledge/requirements.txt`). Without it the Ask screen says what to install and the other screens still work.
- Search is by keyword unless you pass `--embedder bge-small`, which adds search by meaning and downloads a model of about 130 MB once.
- `--answers` sends the question and the results to the model router at `$ROUTER_URL` for a written answer with numbered sources. With no router, or a model that does not answer, the screen says so and shows the results. This path has only been tested with a stand-in model.
- Documents have no page of their own in the dashboard, so a document result is not a link.

Security: it answers only requests addressed to its own loopback host and port (a DNS-rebound name is refused), forms carry a per-instance token, cross-site posts are refused, every value from a session file is HTML-escaped, and a CSP blocks scripts.
