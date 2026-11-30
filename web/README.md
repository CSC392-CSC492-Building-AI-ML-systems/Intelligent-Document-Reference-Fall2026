# web/

Shared: browser dashboard

**Jira:** KAN-23 (KAN-154 for the Sessions page as it is now)

**Start from:** [`autodocs-app/`](https://github.com/CSC392-CSC492-Building-AI-ML-systems/AutoDocs-Winter2026/tree/main/autodocs-app) in [AutoDocs-Winter2026](https://github.com/CSC392-CSC492-Building-AI-ML-systems/AutoDocs-Winter2026)

## What's here

`dashboard/`: a local stdlib dashboard (`python -m web.dashboard --sessions DIR`, http://127.0.0.1:8398). One top bar and one stylesheet (`pages.py`) for every screen. The bar follows the flow: a recording comes in on Sessions or Capture, lands on its own session page, and Search reads all of them.

| Screen | Address | What you do there |
|---|---|---|
| Sessions | `/` | Add a recording; see every session, how far it has come and what to do next |
| Capture | `/capture` | Record a terminal live: start, watch the count, stop and save |
| A session: Steps, Graphs, Documents | `/session/<file>`, `/session/<file>/graphs`, `/generate?session=<file>` | Read what was done to the recording, review its tags, see its graphs, generate documents |
| Search: Ask, Browse records, a document | `/ask`, `/explore`, `/document?id=<record>` | Ask across sessions and documents; page through what search holds; read a whole document |
| Privacy | `/privacy` | Scrubbing terms and what may go to a cloud model |
| System | `/system` | Run the demo checks; see which services answer |

**The look** (KAN-154): dark graphite by default, a light paper version when the system is set to light. Every colour, size and space is a token at the top of `pages.CSS`, and nothing below that block names a colour. Two colours carry a meaning and never swap: amber is a person (a review, a correction, the next thing to do, the one main button on a page), blue is a tool (the scrubber, a tagger, a model). Green and red are for a result that passed or failed. The faces are the system's own, because the CSP loads no font.

**Sessions** (KAN-111, KAN-23, KAN-154, `/`): the home page. `/pipeline` (the old Pipeline screen) redirects here.

- **Add a recording**, at the top: upload a `.cast` (choose it or drop it on the box), or pick one from the bundled synthetic samples or a `--recordings DIR` folder. It is scrubbed in memory with the importer behind `python -m capture.live import`, tagged, checked against the schema and written to the session folder. The raw recording is never written by the dashboard. It runs in the background (KAN-160): a recording stored within two seconds opens its session's page straight away; a longer one lands on a page that shows the stage it is at (reading, scrubbing with how much of the full-screen output is checked, finding the commands, tagging, checking, saving) and reloads itself until the session opens. One recording is added at a time. The same recording twice is not written again; the page of the session it already made opens and says so.
- **The list**: one row per session with its commands, its mistakes, its stage (Scrubbed, Tagged, Reviewed) and the next thing to do: tag it, review its tags, or open its documents. At phone width each row becomes a block with the column names beside the values.
- Adding and capturing both ask for source, consent and license (closed by default, with defaults filled in), stored in the session header. Nothing is recorded or imported into a session folder inside the repository (the sample sessions): start the dashboard without `--sessions` to use the session store.
- **Tag steps**: a session with no tags gets them from the rule tagger (`understanding.modelio.rules`), or from the local model when the model router answers (`understanding.modelio.router.model1`: local only, temperature 0, the reply held to the annotation schema). If the model can't be reached or tags no step, nothing is written.

**Capture** (KAN-154, `/capture`): Start recording runs `python -m capture.live start` on the session folder and opens a terminal window with the capture hooks loaded. While it records, the page shows how many commands the scrubbed stream holds and reloads itself every five seconds (a meta refresh, no script). Stop and save runs `python -m capture.live stop`, closes that terminal and opens the new session's page. Closing the terminal yourself saves the session too. The window opens on Windows (Git Bash), macOS (Terminal) and a Linux desktop. Only Windows has been tried by hand (26 Nov). Where no window can be opened (a container), the page gives the lines to paste into a terminal you already have open, and does not reload while they are shown. A capture started from a typed command is shown too and can be stopped here. One recording at a time.

**The session trail** (KAN-154, `pages.session_trail`): the top of every screen of one session. Five stations in order, each with its own figure: Recorded (commands, date, length), Scrubbed (values replaced, by which scrubber), Tagged (steps, mistakes, by which tagger), Reviewed (steps a person has reviewed, corrections), Documents (which can be generated). The first station still to do is marked and carries the action for it.

```
python -m web.dashboard                                   # the session store, ~/.autodocs/sessions
python -m web.dashboard --recordings ~/casts              # also offer the recordings in that folder
```

**Privacy** (KAN-115, `/privacy`): scrubbing rules, always-scrubbed terms, and **what may go to a cloud model**, shown and changed through the model router's own API (`GET`/`PUT /routing` on `$ROUTER_URL`, loopback only), with the router's answer read back. The router stays the only place that policy lives.

**Steps** (KAN-112, `/session/<file>`, the screen that used to be called Session review): under the trail, the session as a goal/subgoal tree built from the annotations' `depth` (`contracts.annotation_v1.goal_tree`), mistakes and the steps that fixed them highlighted (the same chain logic as `artifacts.postmortem`, so the screen and the post-mortems agree), the selected step's recorded terminal output or diff, its tags, and the person's part: a handle and Tags are right, with the fields to change a tag under Change a tag. Corrections are appended as `correction` events through `understanding.review` (author handle + time, free text scrubbed, the model's tags kept). A command from an imported recording shows "exit status not recorded": a `.cast` file does not hold exit statuses.

**Which steps share a goal** (KAN-153, `pipeline.group_goals`): when the dashboard tags a session, the grouper (`runtime/model0/groups.py`) decides which steps belong together, at two levels, and the tagger names them. A command that starts a new task opens a new top-level goal. Inside a task, a step group of two or more steps becomes a sub-goal; the task's first step group and any group of one step sit directly under the task, because one `depth` cannot both open a sub-goal and close it. A goal or sub-goal is named by the tag of its first step. So the tree on Steps, the rows on Graphs and the post-mortem's "while working on" line follow the grouper. Each tag keeps the tagger's own `depth` under `meta.tagger_depth`, with `meta.depth_from` and `meta.group_detail`, and a person can still change a step's `depth` on Steps. `pipeline.GROUP_DETAIL` (0.0) shifts both levels: lower makes fewer and larger goals. With the rule tagger the bundled 6-command sample becomes 1 goal with 1 sub-goal, and a scripted 15-command git session 2 goals with 2 sub-goals; the tagger's own steps gave 1 goal each. Not covered: tags written by `capture.live start --annotate` and by the other folders' commands keep the tagger's `depth`. If `runtime/model0` is missing, the tagger's tree is used as before.

**What was typed into a command while it ran** (KAN-153, `pipeline.typed_into`): a command event holds what was printed, not the keys typed into the program it started. When a recording is added, the dashboard reads the scrubbed recording once with `runtime/model0/lines.py` and `screens.py` and writes a one-line note on the step's tag: answers to the program's questions and passwords, counted (a password's text is never kept), and what was done in an editor, a pager or a process list, for example "saved app.py, searched for 'total', left without saving the last changes (23 keys)". Steps shows it under the command as "While it ran: ...". The note is stored as `meta.inside`, with `meta.inside_from` naming the reader's version, and a session tagged again keeps it, because the recording is not kept. Not covered: a recording without its typed keys (the bundled sample), a session tagged only after import, live capture, and any command the importer did not find. Since the importer takes its commands from Model 0's typed lines (KAN-153), it finds 158 of the 166 commands in `data/samples/SYNTHETIC_screens_v1` (40 before), and on the mentors' 28 recordings 93 of the 101 notes land on a step (55 of 87 before; the other 8 are on steps the rule tagger left untagged). If the reader is missing or fails, the session is imported without notes.

**Tag again** (KAN-154, on Steps): a tagged session can be tagged again by the other tagger, for example the local model after the rules. The new tags are appended to the file. Readers take the latest tag of each step (`pages.current_annotations`, as `artifacts.postmortem` already did; `knowledge/sessions/adapter.py` now walks goal paths over those tags only). A step whose tags a person corrected or accepted keeps them, and no new tag is written for it. The earlier tags stay in the file and show under "Earlier tags" on the step.

**Graphs** (KAN-152, `/session/<file>/graphs`, a tab beside Steps): the session's events as graphs. A timeline of every step, one row per top-level goal, with mistakes (`!`), the steps that fixed them (`✓`), file edits (dashed) and a line for each incident; the goal/subgoal tree as a map of boxes; and bars for steps per tool and mistakes per category. Hover a mark for what it is, click it to open that step. The links above the timeline highlight mistakes, fixes or file edits and switch between clock time and step order; clicking a tool's bar highlights that tool. The same steps are available as a table under the timeline. Everything is SVG drawn by the server (`graphs.py`): no JavaScript, no chart library. Mistakes, fixes and incidents come from the Steps screen's helpers, so the two screens and the post-mortems agree. Tooltips hold the command or the edited path, never terminal output or a diff.

**Documents** (KAN-113, KAN-79, `/generate`, a tab of the session): pick a Bash script, Dockerfile or post-mortem; preview; download (`Content-Disposition: attachment`). Uses `artifacts.generate` and `artifacts.postmortem` only, no model. Refuses sessions that weren't scrubbed or that nobody has reviewed yet (at least one correction or accept). Nothing generated is executed.

**System** (KAN-23, `/system`):

- **Checks**: runs `python -m evals.demo` in its own process and shows each step as it finishes, with the commands it ran. The page reloads itself (a meta refresh, no script) only while a run is going.
- **Services**: whether the model router, the request classifier, the local model server, the Model 0 service and the hints service answer. Only loopback addresses are contacted.

**Records** (KAN-23, `/explore`, the Browse records tab of Search): the search index as a table. Every command, file edit and document section that Ask can return is one record. Filter by kind, session, mistakes only, or text the record contains; 50 per page. A record opens to every stored field and its full indexed text, with a link to the step in its session or, for a document section, to its document. It reads the same index as Ask, so a step marked as showing a secret is never listed, and a document's path is shown inside its `--docs` folder, never as a path on the machine.

**Search** (KAN-114, `/ask`): the Ask tab searches the recorded sessions, and any folder given with `--docs`, through Group 6's search in `knowledge/`. Each result shows the command, whether it failed, what the tagger said about it and what the terminal printed, and links to that exact step: the link (`/session/<file>?step=<id>#detail`) opens the session with that step selected and its terminal output and tags in the detail pane. A session recorded while the dashboard is running is found without a restart. A step marked as showing a secret is never a result.

```
python -m web.dashboard --sessions data/samples/schema_v1_sessions --docs data/samples/docs
```

- It needs `pydantic` (`pip install -r knowledge/requirements.txt`). Without it Search says what to install and the other screens still work.
- Search is by keyword unless you pass `--embedder bge-small`, which adds search by meaning and downloads a model of about 130 MB once.
- `--answers` sends the question and the results to the model router at `$ROUTER_URL` for a written answer with numbered sources. With no router, or a model that does not answer, the screen says so and shows the results. This path has only been tested with a stand-in model.
- A document result in Search opens the document page (KAN-154, `/document?id=<record>`): every indexed section of that file in order, with the section the result came from marked. The text comes from the index, so the page shows what search read and opens no file. Markdown is shown as headings, paragraphs, lists and code; links in it stay text.

Security: it answers only requests addressed to its own loopback host and port (a DNS-rebound name is refused), forms carry a per-instance token, cross-site posts are refused, every value from a session file is HTML-escaped, and a CSP blocks scripts.
