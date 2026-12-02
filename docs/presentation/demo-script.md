# AutoDocs demo script and backup-recording plan

**Ticket:** KAN-117 · **Owner:** Jack Le · **Written:** 2026-11-05 · **Demo slot:** slide 12, 5 minutes
**Updated:** 2026-11-16 — Path B one-command driver is `python docs/presentation/autodocs_demo.py` (also `--auto`);
dashboard path A is on `main` (KAN-111–115, e2e KAN-143). Decision D4: dashboard = `python -m web.dashboard`.

> **Status of this file.** Structure + many Expected cells are filled from the KAN-132 smoke run (2026-11-12).
> Still empty until **Rehearsal 1**: live timings, backup-recording links, and any Expected cell marked UNSET.
> Prefer Path B for the talk unless Path A is rehearsed end-to-end the same day.
> **Do not invent numbers.** Re-run `python -m evals.demo` or `autodocs_demo.py --auto` and paste output with SHA.

---

## §0. The two paths, and which one runs

| Path | What it shows | State on 2026-11-05 | Decision point |
|---|---|---|---|
| **A — dashboard path** (the demo the ticket was written for) | Session review → Artifact generator → post-mortem, in a browser: **KAN-112 → KAN-113 → KAN-79** | **Was** blocked on Decision D2 on 2026-11-05. **2026-11-14:** the screens are on open PR #71 (Ask on #64) and were rehearsed on a trial merge, not on `main`; see §A2 | Switch to path A only if the three screens run end to end at **Rehearsal 1 (Nov 17)**. Not "nearly works" — runs |
| **B — CLI path** (the default) | capture → scrub → route → ask the past, on the command line | Entry points exist at the integration base; behaviour unverified | Default. Assume B when building the deck |

Path A is a chain: KAN-79 needs KAN-113's screen, which needs KAN-112's server and "reviewed" state, which needs the
D2 decision and the correction backend (KAN-39). A single missing link in that chain removes the whole browser demo,
which is why path B is written first and path A is written as an upgrade.

**Say the base out loud at the start of the demo** (and show it on screen in the recording):
`git rev-parse --short HEAD` plus one sentence. Since 2026-11-12 every PR this script depended on is merged, so
the demo runs from `main`. If it is run from any other branch, say which one.

---

## §A. Path B — the demo that can run (default)

Each step: the command, what the audience should take away, the expected output (to be filled at Rehearsal 1), the
fallback, and the data used. All data is mock, planted or synthetic. **No real recording appears on screen, ever.**

Run every step from inside its folder with that folder's `python3.12` venv (see `rehearsal-checklist.md`).

**Smoke test (KAN-132):** `python -m evals.demo` from the repo root runs every step below on the current checkout,
saves each step's output under `data/private/demo/` (gitignored) and exits 1 if a step fails. The commands and
"Expected" lines below were filled in from its run on `main` on 2026-11-12. Re-run it before each rehearsal.

### B1 · "Here is a captured session" — 30 s

- **Command:** `python -m sessions.mock` (from `knowledge/`)
- **Point:** sessions are events, not a wall of text; this is the shared contract the six groups agreed on (D1).
- **Expected:** four lines, one per mock session (smoke run 2026-11-12, `main`):
  `s_2026-09-14_nginx: 11 events, 2 mistakes` · `s_2026-09-21_python-env: 7 events, 2 mistakes` ·
  `s_2026-09-28_postgres: 10 events, 2 mistakes` · `s_2026-10-05_docs-build: 7 events, 3 mistakes`
- **Fallback:** show the mock JSON under `data/samples/mock_events/` in the editor.
- **Data:** `data/samples/mock_events/` (Nathan, KAN-89, on `main`).
- **Verified:** runs on `main` (smoke step B1).

### B2 · "Privacy first" — 70 s · the strongest step, do not cut it

- **Commands:**
  1. `python capture/scrubbing/planted_set.py data/private/demo/planted` (from the repo root; writes the 15 planted recordings, `hard_negatives` included, and `manifest.json`)
  2. `python -m capture.scrubbing data/private/demo/planted/ssh_and_mysql.cast -o data/private/demo/scrubbed/ssh_and_mysql.cast --source demo --consent synthetic --license CC0-1.0`
  3. `python -m evals.demo --only B2` scrubs all 15 and counts planted values left. There is no separate scorer command
     any more: the count comes from the smoke test, and the full acceptance test is `python -m pytest capture/scrubbing`.

  The commands this step first named (`scrubbing.scrubber`, `scrubbing.score_planted`, `data/samples/planted_secrets/`)
  were replaced on `main` by the ones above.
- **Point:** secrets are replaced **before** anything is stored, and we test it adversarially — a planted-secret set
  with an answer key and a scorer that exits non-zero if anything leaks. Show one scrubbed line, then the scorer.
- **Expected:** a scrubbed line such as `[9.882, "o", "<PASSWORD_1>"]`, then
  `84 planted values in 15 recordings, 0 left after scrubbing` and exit code 0 (smoke run 2026-12-02, `main` at `78a03da`).
  **Say what this covers:** the planted set only. A review on Nov 11 got 13 of 41 other realistic inputs past the
  scrubber (for example `curl -u user:pass`), tracked in KAN-145.
- **Number on screen:** {{NUM: KAN-28 · planted-secret-leak-count · UNSET}} — read it off the scorer output live; do
  not pre-write it on a slide.
- **Fallback:** a pre-generated scrubbed file plus a saved scorer transcript, both produced at the Nov 18 recording.
- **Data:** 15 planted recordings generated at run time from a fixed seed by `capture/scrubbing/planted_set.py`
  (Phuc, PR #53), so nothing secret-shaped is committed. The planted values are fake by construction.
- **Verified:** runs on `main` (smoke step B2). Its test also checks that no planted secret is in any saved output.
- **Safety:** before the recording, grep the finished recording and any pasted output for every value in
  `data/private/demo/planted/manifest.json` and expect zero hits (see §B4).

### B3 · "What may leave this machine" — 80 s

- **Primary:** open `http://localhost:8766` (`python -m model_router.demo_web` from `runtime/`, pre-started —
  see the checklist), paste a line containing a password-shaped string, show the sensitivity verdict, the
  "stays local" decision and the censored text.
- **Point:** every model call goes through one router; the default is local; the decision is visible and logged.
- **Expected:** `TBD — Rehearsal 1. Screenshot the verdict panel.`
- **Fallback 1:** `python -m model_router.demo --samples` (terminal, no browser, no port).
- **Fallback 2:** the static policy graph in `docs/KAN-9-llm-router.md` plus the saved clip from §B.
- **Data:** the demo's own sample lines; type the password-shaped string by hand so the audience sees it is synthetic.
- **Verified:** `runtime/model_router/demo_web.py` and `demo.py` exist at the integration base (file listing
  2026-11-05). Port, model download requirement and output unverified — this is the step most likely to need a
  pre-warmed local model, so it is the step most likely to fall back. **Still unverified on 2026-11-12:** the smoke
  test skips this step unless `runtime/requirements.txt` is installed and the classifier answers at `JEV_BASE_URL`.
  Neither was true on the machine it ran on.
- **Owner to confirm:** Danny (router, `runtime/HANDOVER.md`) — which model must be pre-downloaded, and whether
  `demo_web` needs any environment variable. Do not improvise this on stage.

### B4 · "Ask the past" — 80 s

- **Commands:**
  1. `python -m sessions.tools fix "Peer authentication failed for user"` (from `knowledge/`)
  2. `python -m idr.server ../data/samples/docs --db ../data/private/demo/docs.db --once --ask "how do I rotate the TLS certificate?"` (from `knowledge/`)
- **Point:** the value is not the model, it is that a past fix is findable; answers cite the event or document they
  came from.
- **Expected:** step 1 prints the past failure, the two steps in between (`edit /etc/postgresql/15/main/pg_hba.conf`,
  `sudo systemctl reload postgresql`) and `WORKED  psql -U app -d appdb -c "SELECT 1;"` with its session and time.
  Step 2 prints five excerpts, each with a `file › section` citation (smoke run 2026-11-12, `main`). The smoke test
  runs step 2 with `--embedder hash` so it needs no download; without that flag the first run downloads the
  embedding model (about 130 MB), so pre-warm it. Cold-index time on the real model: not measured yet.
- **Query strings:** the two above return results on `main`. The notes folder is the 19 invented documents in
  `data/samples/docs/` (Jack, PR #43), so no folder needs preparing.
- **Number:** retrieval quality is **not** claimed here. If asked, point at slide 8/9:
  {{NUM: KAN-71 · retrieval-recall-at-k · UNSET}} · {{NUM: KAN-71 · retrieval-mrr-at-k · UNSET}}.
- **Fallback:** pasted output from the Nov 18 recording.
- **Data:** mock sessions (KAN-89) and `data/samples/docs/`.
- **Verified:** both commands run on `main` (smoke step B4).

### B5 · "And this is how we score it" — 40 s

- **Command:** `python -m evals.bench baseline --gold data/samples/schema_v1_sessions --out data/private/demo/pred-rules --model rules`,
  then `python -m evals.bench run --gold data/samples/schema_v1_sessions --pred data/private/demo/pred-rules -o data/private/demo/bench-rules.json`
  (from the repo root). The command this step first named, `python -m tagging.baseline`, reads the private recordings
  in `data/private/model_1/inputs/`, which are not in the repo, so it fails on a clean checkout.
- **Point:** there is a scorer and a rule floor in the repository, so quality claims are reproducible rather than
  eyeballed. **Do not read the figure out as an achievement** — it is the floor that KAN-40 must beat, and the
  margin it must beat it by was never written down (slide 9).
- **Expected:** a report ending in `"pass": true` with one line per pass rule, for example
  `tagging.result_macro_f1=0.9394 (>= 0.6) ok` (smoke run 2026-11-12, `main`). **These are the rule baseline on six
  synthetic sessions, which is what CI gates on. They are not Model 1 results and not real-recording results.**
- **Numbers:** {{NUM: KAN-61 · model1-tag-macro-f1-baseline · UNSET}} ·
  {{NUM: KAN-40 · tag-macro-f1-test-vs-rule-floor · UNSET}}
- **Fallback:** slide 8/9 static.
- **Verified:** the benchmark commands run on `main` (smoke step B5). No GPU step in this demo: Model 1 and Model 0
  runs are **shown as results only**.

### B6 · Close — 20 s

Return to slide 9 and name one gap and the ticket it waits on. Ending on an honest gap is the planned ending, not an
accident.

**Path B timing budget:** 30 + 70 + 80 + 80 + 40 + 20 = **5:20**. Over budget by 20 s, so B1 merges into B2 if
Rehearsal 1 runs long. Do not cut B2.

### Also runnable on `main` since this script was written

The smoke test runs these too (steps E1 to E8). They are not in the timing budget. All use synthetic sessions and
no model. `python -m evals.demo --list` prints them, and `data/private/demo/summary.json` has each exact command.

| Step | What it shows | Command it starts with |
|---|---|---|
| E1 | A recording becomes a scrubbed, tagged session | `python -m capture.live import data/samples/golden/nginx-fix.cast -o … --source demo --consent synthetic --license CC0-1.0` |
| E2 | The mistake becomes a post-mortem with every claim cited | `python -m artifacts.postmortem <session>` |
| E3 | Two runs of one task become one procedure, a script and a Dockerfile | `python -m artifacts.generate script <run 1> <run 2>` |
| E4 | How did I fix this, what changed in this file, a runbook | `python -m sessions.tools --sessions <folder> fix '<error>'` (from `knowledge/`) |
| E5 | The same failure in the terminal gets a one-line hint | `python -m copilot --sessions <folder> check "sudo nginx -t" --exit 1` (from `knowledge/`) |
| E6 | One question over documents and sessions, with sources | `python -m agent.server data/samples/docs --sessions <folder> --once --answer "<question>"` (from `knowledge/`) |
| E7 | Tag review and the "why?" interviewer | `python -m understanding.review list <session>` |
| E8 | The dashboard: Sessions, one session's incident, Privacy, and Ask with each result linked to its step | `python -m web.dashboard --sessions <folder> --docs data/samples/docs` |

Limits to say out loud if these are shown: E1's tags come from the rule annotator, not Model 1 (no command tags an
imported session yet, so the smoke test calls the library); E6 answers from search results because no model is
served; E3's script and Dockerfile are generated, not run.

---

## §A2. Path A — the dashboard path, if KAN-112/113/79 exist by Nov 17

Replaces B4–B5, keeps B1–B3. Preconditions, all of which must hold: KAN-112's review screen loads a session;
KAN-113's generator previews and exports; KAN-79 offers post-mortem as a type; a correction persists.

**State on 2026-11-14.** D2 is settled in practice: the stdlib dashboard in `web/dashboard/` is on `main` (Sessions
home, Privacy). The rest of this segment lives on **open PRs**:

| PR | Branch | Adds | Steps that need it |
|---|---|---|---|
| #63 | `KAN-132-demo-smoke` | `evals/demo/` smoke test, edits to path B of this file | none in §A2 (path B only) |
| #64 | `KAN-114-ask-screen` (stacked on #63) | Ask screen `/ask` | A7 |
| #71 | `jack/KAN-112-113-review-artifacts` | Session review `/session/<file>` and Generate `/generate` | A2–A6 |

**Merge order: #63 → #64 → #71.** #71 conflicts with #64 in `web/README.md`, `web/dashboard/pages.py` (nav bar)
and `web/dashboard/server.py` (docstring, imports, `make_handler`); every conflict is "keep both sides". After that
merge, two #64 tests in `web/dashboard/tests/test_ask.py` expect the old read-only view's `<tr id="c7">` and must be
changed to the review screen's `<li id="c7">`; the 54 other dashboard tests passed on the trial merge.

**Rehearsed 2026-11-14**, not on `main`: A1–A6 twice, on #71 alone (`9a2f090`) and on a local trial merge of #71 +
#64 (`1623ab0`, conflicts resolved as above); A7 on the trial merge only. The steps were driven with `curl` (GET
each page; the correction POSTed with the page's form token and a same-origin `Origin` header), **not clicked
through in a browser**; layout, focus and the download dialog are not checked yet. Every page answered in under 0.1 s. Re-run every step in a browser from the merged `main`
before Rehearsal 1 and say "from `main`" only after that.

**Before the talk** (from the repository root, after `pip install -r knowledge/requirements.txt` if A7 is in):

```
rm -rf /tmp/autodocs-demo-sessions && mkdir /tmp/autodocs-demo-sessions
cp data/samples/schema_v1_sessions/*.events.jsonl /tmp/autodocs-demo-sessions/
AUTODOCS_SETTINGS=/tmp/autodocs-demo-privacy.json python -m web.dashboard --sessions /tmp/autodocs-demo-sessions --port 8417
```

Copy fresh **before every run**: a correction is appended to the copied session file, after which the session counts
as reviewed and A2 no longer shows the refusal. Never point `--sessions` at `data/samples/` itself.
`AUTODOCS_SETTINGS` keeps the Privacy screen away from your real `~/.config/autodocs/privacy.json`.

**Session:** `mock-docker-build` — synthetic (`origin: mock`, `consent: synthetic`, tags from `mock-model-1`), one
mistake (`docker build` fails on a mistyped `requirement.txt`), two fix steps, never reviewed. Fallback session for
A5–A6 if the correction step fails: `mock-nginx-port`, which already carries one correction and so is reviewed
(#71's tests generate all three types from it; not rehearsed over HTTP).

### A1 · Sessions home — 15 s · on `main`

- **Open:** `http://127.0.0.1:8417/`
- **Point:** every session shows its privacy and review state before you open it.
- **Expected** (rehearsed 2026-11-14): "6 recorded session(s)"; each row shows `mock · synthetic · CC0-1.0` and the
  chips `scrubbed` `synthetic` `annotated`; `mock-docker-build` has `1 incident`; `mock-nginx-port` has `1 reviewed`.
- **Fallback:** the A1 clip. The home screen is on `main`, but this step was rehearsed only on the PR branches.

### A2 · Generate refuses an unreviewed session — 15 s · needs #71

- **Click:** Generate (top bar) → session `mock-docker-build (not reviewed)`, output type **Post-mortem** → Preview.
  Same page: `http://127.0.0.1:8417/generate?session=mock-docker-build.events.jsonl&kind=postmortem`
- **Point:** nothing is generated from tags no person has checked.
- **Expected:** "Can't generate: nobody has reviewed this session's tags yet: open it in Session review, check the
  tags and correct them or press “Tags are right” first." and a link "Open it in Session review". (The download URL
  answers 409 at this point.)
- **Fallback:** skip it and say the sentence; it is the cheapest step to drop when over time.

### A3 · Session review — 30 s · needs #71

- **Click:** "Open it in Session review", or `mock-docker-build` on Sessions home.
  `http://127.0.0.1:8417/session/mock-docker-build.events.jsonl`
- **Point:** a session is a goal tree with the mistake and its fix marked, not a log.
- **Expected:** header `6 steps · 5 tagged · 0 reviewed · 1 mistake(s) · 2 fix(es)`; goal "Build the API image";
  `docker build -t api:dev .` (c2) marked **mistake** and already selected, with its recorded output
  `ERROR: Could not open requirements file: … 'requirement.txt'`; `modified Dockerfile` (f7) and the second
  `docker build` (c9) marked **fix**; tags `mistake typo`, `Tagged by mock-model-1 · not reviewed`; an Incidents
  section with "Incident: Build the API image · resolved".
- **Fallback:** the A3 clip; or the read-only session page on `main` (same URL without #71: incidents and events,
  no tree, no form — not rehearsed).

### A4 · Correct a tag — 30 s · needs #71 (correction backend KAN-39 is on `main`)

- **Do:** in the Tags form under step c2, replace **summary** with
  `Dockerfile asks for requirement.txt; the file is requirements.txt.`, type `jack` as the handle, **Save correction**.
- **Point:** a correction is appended with who and when; the model's tag is kept; the next step uses it.
- **Expected:** "Saved."; summary shows the new text marked `corrected`; header now `1 reviewed`; a Correction
  history row `summary | Build fails: typo in the requirements file name. | Dockerfile asks … | jack | <time>`. The
  session file gained exactly one line, a `correction` event (`"field": "summary"`, `"old"`, `"new"`, `"author"`).
- **Alternative:** select c9 and press **Tags are right** (rehearsed: appends a `reviewed` correction, also unlocks
  Generate). A form with nothing changed is refused with "Not saved: nothing changed…".
- **Fallback:** in a terminal, then reload the page:
  `python -m understanding.review correct /tmp/autodocs-demo-sessions/mock-docker-build.events.jsonl a3 --author jack --set "summary=Dockerfile asks for requirement.txt; the file is requirements.txt."`
  (rehearsed on `main`: prints `appended 1 correction(s): x1 summary`).

### A5 · Post-mortem from the reviewed session — 20 s · needs #71

- **Click:** "Full post-mortem" (bottom of the review page), then **Download**.
  `http://127.0.0.1:8417/generate?session=mock-docker-build.events.jsonl&kind=postmortem`
- **Point:** the reviewed session becomes a document in which every line cites the event it came from; the
  correction from A4 is in it.
- **Expected:** heading `Post-mortem · mock-docker-build-postmortem.md`; "Incident: Build the API image",
  "Status: resolved · Duration: 42s", a timeline, root cause, fix (with the Dockerfile diff) and lessons, each
  citing `[mock-docker-build#c2]` etc. The A4 summary appears three times (timeline, root cause, "Watch for").
  Download is `mock-docker-build-postmortem.md`, `text/markdown`, sent as an attachment.
- **Fallback:** `python -m artifacts.postmortem /tmp/autodocs-demo-sessions/mock-docker-build.events.jsonl`
  (rehearsed on `main`: prints the same report, corrected summary included).

### A6 · Bash script from the same session — 15 s · needs #71

- **Click:** output type **Bash script** → Preview → Download. **Do not run it.**
  `http://127.0.0.1:8417/generate?session=mock-docker-build.events.jsonl&kind=script`
- **Point:** the fix becomes a reviewable script; scrubbed values become required variables.
- **Expected:** `Bash script · mock-docker-build.sh`, beginning `#!/usr/bin/env bash`, `set -euo pipefail`, a
  required `USER_1` ("scrubbed from the recording"), a `DRY_RUN=1` switch, and the Dockerfile fix as a patch step
  citing `[mock-docker-build#f7]`. **Dockerfile** works the same way (`mock-docker-build.Dockerfile`).
- **Say:** the script was generated, not run; whether generated artefacts build is KAN-76's sandbox number
  ({{NUM: KAN-76 · sandbox-build-pass-rate · UNSET}}).
- **Fallback:** `python -m artifacts.generate script /tmp/autodocs-demo-sessions/mock-docker-build.events.jsonl -o /tmp/autodocs-demo-script.sh`
  (rehearsed on `main`; same output, 2518 bytes).

### A7 · Ask — 20 s · only if #64 is merged

- **Open:** Ask (top bar), type `Could not open requirements file`, **Ask**.
- **Point:** a past fix is findable, and what search shows is the reviewed tag.
- **Expected:** result 1 `docker build -t api:dev .` `exit 1` with the A4 summary, then `ls`, then the Dockerfile
  edit, each linked to its step. Following a link highlights that step in the goal tree; the detail pane still
  shows the session's first mistake (here the same step, c2).
- **Fallback:** drop A7 and keep B4 from path B, which asks the same kind of question in the terminal.

**Timing:** A1–A6 = 15 + 15 + 30 + 30 + 20 + 15 = **125 s** against B4–B5's 120 s; with A7, 145 s. Over budget:
drop A2 first, then A6.

Path A rules: mock/fixture sessions only — KAN-79's "real tagged events" clause depends on KAN-101 and must be stated
as pending, on screen, in one sentence. If any of A1–A6 is not solid at Rehearsal 1, **the whole of path A is
replaced by path B plus its clips**; a half-working browser demo is worse than a working CLI demo.

---

## §B. Backup-recording plan

The backup recording is a KAN-117 deliverable in its own right, not an insurance policy that is nice to have. The
live demo is assumed to fail.

### B.1 What gets recorded (Nov 18, after Rehearsal 1 fixes the script)

1. **One full run**, start to finish, in the chosen path, with no edits and no cuts — this is the artefact that
   replaces the live demo if the machine, the network or a port fails on the day.
2. **One clip per step** (B1, B2, B3, B4, B5, and A1–A7 if path A is live), each standing alone with 2–3 s of lead-in.
   Per-step clips are what make a mid-demo swap possible: one step dies, play its clip, carry on live.
3. **Terminal parts also as `asciinema`** (`asciinema rec`), which keeps timing, is the mentors' own format, and is a
   readable fallback if video playback fails in the room.
4. **A 60-second "short cut"** of the full run, for the case where the session is running late and the demo slot is
   halved.

### B.2 How

- Screen capture with QuickTime or OBS at 1080p; terminal font large enough to read from the back of a room
  (set it at Rehearsal 1 and record the point size in `rehearsal-checklist.md`).
- Record on the rehearsal machine, in the same worktree, same ports, clean `~/.autodocs`, **network off** if the
  pre-warm steps permit it — a recording that silently depended on a download is not a backup.
- One take per step; no post-production beyond trimming and concatenation, so the audience sees real latency.
- Show the base SHA on screen in the first five seconds of the full run.

### B.3 Where it lives

Outside git: video is large and `*.cast` outside `data/samples/` is gitignored. Upload to the team's Drive and record
both links in `outline.md` §0 (full run, and the clips folder). Nothing in §B is committed to this repository.

### B.4 Acceptance checks before the recording is called done

- [ ] Plays end to end on the presentation machine **and** on a second machine, from the shared link, logged out.
- [ ] Audible; legible at 1080p; under the demo slot length (and the short cut under 60 s).
- [ ] Each per-step clip plays on its own, in the player that will be used on the day.
- [ ] **No real data and no secret on screen.** Grep every terminal recording and every pasted transcript for each
      value in `data/samples/planted_secrets/answer_key.json` and expect **zero** hits; the only secret-shaped text
      visible must be the scrubber's placeholders. Check the shell prompt, window titles, browser tabs, bookmarks and
      notification popups too — the usual leak is not in the terminal, it is in the chrome around it.
- [ ] States on screen which base it runs from and that the PRs are not merged.
- [ ] Any pending-real-data or unmeasured claim is captioned, not glossed.

### B.5 The swap, rehearsed

At **Rehearsal 2 (Nov 19)** one step is deliberately broken (kill the router port before B3, or point B4 at an empty
notes folder) and the presenter must notice, say one sentence — "that service is not up, here is the recorded run of
the same step" — play the clip, and continue. Target: under 15 seconds from failure to playing clip. The clips are
open in a player before the talk starts; nobody browses Drive on stage.

**Failure ladder for the live demo, in order:** step's own fallback command → that step's clip → the full-run
recording → the static slides (B5 in `outline.md` §5). The presenter announces the switch in one sentence and does
not debug on stage. Debugging on stage costs the rest of the slot and buys nothing.

---

## §C. What must happen before this script is trustworthy

1. **Rehearsal 1 (Nov 17):** run every step; fill every `Expected` cell with real pasted output plus date and base
   SHA; record real timings; choose path A or B.
2. Confirm with the owners: Danny (B3 pre-warm and env), Nathan (B4 embedding pre-download and the fake notes
   folder), Phuc (B2 planted set), Richelle (B5 wording, since the floor is her baseline).
3. Only then build the deck's demo slide, which should list the steps in the order above and nothing else.
