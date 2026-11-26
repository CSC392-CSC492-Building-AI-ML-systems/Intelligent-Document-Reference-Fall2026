# web/

Shared: browser dashboard

**Jira:** KAN-23 (KAN-154 for the Sessions page as it is now)

**Start from:** [`autodocs-app/`](https://github.com/CSC392-CSC492-Building-AI-ML-systems/AutoDocs-Winter2026/tree/main/autodocs-app) in [AutoDocs-Winter2026](https://github.com/CSC392-CSC492-Building-AI-ML-systems/AutoDocs-Winter2026)

## What's here

`dashboard/`: a local stdlib dashboard (`python -m web.dashboard --sessions DIR`, http://127.0.0.1:8398). One navigation bar and one stylesheet (`pages.py`) for every screen:

| Screen | Address | What you do there |
|---|---|---|
| Sessions | `/` | See every session by stage, record a terminal, add a recording, tag |
| Session review, Graphs, Generate | `/session/<file>`, `/session/<file>/graphs`, `/generate?session=<file>` | The three screens of one session, as tabs |
| Ask | `/ask` | Search sessions and documents |
| Records, a document | `/explore`, `/document?id=<record>` | Browse what search holds; read a whole document |
| Privacy | `/privacy` | Scrubbing terms and what may go to a cloud model |
| System | `/system` | Run the demo checks; see which services answer |

**Sessions** (KAN-111, KAN-23, KAN-154, `/`): the home page. The old Pipeline screen is this page now, and `/pipeline` redirects here.

- Every session is a row: Recorded, Scrubbed, Tagged, Reviewed, Generate. A stage that is done shows what it did (values replaced, steps tagged, mistakes found); the next stage is a button or a link; later stages say what they wait for. At phone width each row becomes a block with the stage names beside the values.
- **Record a terminal**: Start recording runs `python -m capture.live start` on the session folder and opens a terminal window with the capture hooks loaded. The row "Recording now" shows how many commands the scrubbed stream holds; Stop and save runs `python -m capture.live stop` and closes that terminal. Closing the terminal yourself saves the session too. The window opens on Windows (Git Bash), macOS (Terminal) and a Linux desktop. Only Windows has been tried by hand (26 Nov). Where no window can be opened (a container), the row gives the four lines to paste into a terminal you already have open. A capture started from a typed command is listed too and can be stopped here. One recording at a time.
- **Add a recording**: upload a `.cast`, or pick one from the bundled synthetic samples or a `--recordings DIR` folder. It is scrubbed in memory with the importer behind `python -m capture.live import`, tagged, checked against the schema and written to the session folder. The raw recording is never written by the dashboard. The same recording twice is not written again.
- Both ways ask for source, consent and license, stored in the session header. Nothing is recorded or imported into a session folder inside the repository (the sample sessions): start the dashboard without `--sessions` to use the session store.
- **Tag steps**: a session with no tags gets them from the rule tagger (`understanding.modelio.rules`), or from the local model when the model router answers (`understanding.modelio.router.model1`: local only, temperature 0, the reply held to the annotation schema). If the model can't be reached or tags no step, nothing is written.

```
python -m web.dashboard                                   # the session store, ~/.autodocs/sessions
python -m web.dashboard --recordings ~/casts              # also offer the recordings in that folder
```

**Privacy** (KAN-115, `/privacy`): scrubbing rules, always-scrubbed terms, and **what may go to a cloud model**, shown and changed through the model router's own API (`GET`/`PUT /routing` on `$ROUTER_URL`, loopback only), with the router's answer read back. The router stays the only place that policy lives.

**Session review** (KAN-112, `/session/<file>`): the session as a goal/subgoal tree built from the annotations' `depth` (`contracts.annotation_v1.goal_tree`), mistakes and the steps that fixed them highlighted (the same chain logic as `artifacts.postmortem`, so the screen and the post-mortems agree), the selected step's recorded terminal output or diff, its tags, and a form to correct them or accept them. Corrections are appended as `correction` events through `understanding.review` (author handle + time, free text scrubbed, the model's tags kept). A command from an imported recording shows "exit status not recorded": a `.cast` file does not hold exit statuses.

**Tag again** (KAN-154, on Session review): a tagged session can be tagged again by the other tagger, for example the local model after the rules. The new tags are appended to the file. Readers take the latest tag of each step (`pages.current_annotations`, as `artifacts.postmortem` already did; `knowledge/sessions/adapter.py` now walks goal paths over those tags only). A step whose tags a person corrected or accepted keeps them, and no new tag is written for it. The earlier tags stay in the file and show under "Earlier tags" on the step.

**Session graphs** (KAN-152, `/session/<file>/graphs`, a tab beside Session review): the session's events as graphs. A timeline of every step, one row per top-level goal, with mistakes (`!`), the steps that fixed them (`✓`), file edits (dashed) and a line for each incident; the goal/subgoal tree as a map of boxes; and bars for steps per tool and mistakes per category. Hover a mark for what it is, click it to open that step in Session review. The links above the timeline highlight mistakes, fixes or file edits and switch between clock time and step order; clicking a tool's bar highlights that tool. The same steps are available as a table under the timeline. Everything is SVG drawn by the server (`graphs.py`): no JavaScript, no chart library. Mistakes, fixes and incidents come from Session review's helpers, so the two screens and the post-mortems agree. Tooltips hold the command or the edited path, never terminal output or a diff.

**Generate** (KAN-113, KAN-79, `/generate`): pick a session and a Bash script, Dockerfile or post-mortem; preview; download (`Content-Disposition: attachment`). Uses `artifacts.generate` and `artifacts.postmortem` only, no model. Refuses sessions that weren't scrubbed or that nobody has reviewed yet (at least one correction or accept). Nothing generated is executed.

**System** (KAN-23, `/system`): what used to be the lower half of the Pipeline screen.

- **Checks**: runs `python -m evals.demo` in its own process and shows each step as it finishes, with the commands it ran. The page reloads itself (a meta refresh, no script) only while a run is going.
- **Services**: whether the model router, the request classifier, the local model server, the Model 0 service and the hints service answer. Only loopback addresses are contacted.

**Records** (KAN-23, `/explore`): the search index as a table. Every command, file edit and document section that Ask can return is one record. Filter by kind, session, mistakes only, or text the record contains; 50 per page. A record opens to every stored field and its full indexed text, with a link to the step in Session review or, for a document section, to its document. It reads the same index as Ask, so a step marked as showing a secret is never listed, and a document's path is shown inside its `--docs` folder, never as a path on the machine.

**Ask (KAN-114):** the Ask screen searches the recorded sessions, and any folder given with `--docs`, through Group 6's search in `knowledge/`. Each result shows the command, whether it failed, what the tagger said about it and what the terminal printed, and links to that exact step: the link (`/session/<file>?step=<id>#detail`) opens Session review with that step selected and its terminal output and tags in the detail pane. A session recorded while the dashboard is running is found without a restart. A step marked as showing a secret is never a result.

```
python -m web.dashboard --sessions data/samples/schema_v1_sessions --docs data/samples/docs
```

- It needs `pydantic` (`pip install -r knowledge/requirements.txt`). Without it the Ask screen says what to install and the other screens still work.
- Search is by keyword unless you pass `--embedder bge-small`, which adds search by meaning and downloads a model of about 130 MB once.
- `--answers` sends the question and the results to the model router at `$ROUTER_URL` for a written answer with numbered sources. With no router, or a model that does not answer, the screen says so and shows the results. This path has only been tested with a stand-in model.
- A document result on Ask or Records opens the document page (KAN-154, `/document?id=<record>`): every indexed section of that file in order, with the section the result came from marked. The text comes from the index, so the page shows what search read and opens no file. Markdown is shown as headings, paragraphs, lists and code; links in it stay text.

Security: it answers only requests addressed to its own loopback host and port (a DNS-rebound name is refused), forms carry a per-instance token, cross-site posts are refused, every value from a session file is HTML-escaped, and a CSP blocks scripts.
