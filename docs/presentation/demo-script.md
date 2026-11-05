# AutoDocs demo script and backup-recording plan

**Ticket:** KAN-117 · **Owner:** Jack Le · **Written:** 2026-11-05 · **Demo slot:** slide 12, 5 minutes

> **Status of this file.** The structure is final; the *expected output* column is deliberately empty.
> Nothing in this script was executed in this session. What was checked is weaker and is stated as such: the
> module files the commands invoke **exist** at the local integration base (`integration/local`, `b9c6100`,
> file listing on 2026-11-05). Their output, their timing and their failure modes are unknown until Rehearsal 1.
> **Do not fill an "expected" cell from a PR body or from memory. Fill it by running the command and pasting what
> it printed, with the date and the base SHA.**

---

## §0. The two paths, and which one runs

| Path | What it shows | State on 2026-11-05 | Decision point |
|---|---|---|---|
| **A — dashboard path** (the demo the ticket was written for) | Session review → Artifact generator → post-mortem, in a browser: **KAN-112 → KAN-113 → KAN-79** | **Does not exist.** All three tickets are unstarted because they are blocked on **Decision D2** (dashboard stack: a dependency-free Python server in `web/` versus reviving last semester's Next.js app). `web/` contains only a README at the integration base | Switch to path A only if the three screens run end to end at **Rehearsal 1 (Nov 17)**. Not "nearly works" — runs |
| **B — CLI path** (the default) | capture → scrub → route → ask the past, on the command line | Entry points exist at the integration base; behaviour unverified | Default. Assume B when building the deck |

Path A is a chain: KAN-79 needs KAN-113's screen, which needs KAN-112's server and "reviewed" state, which needs the
D2 decision and the correction backend (KAN-39). A single missing link in that chain removes the whole browser demo,
which is why path B is written first and path A is written as an upgrade.

**Say the base out loud at the start of the demo** (and show it on screen in the recording):
`git -C <worktree> rev-parse --short HEAD` plus one sentence — "this runs from the local integration branch, which is
`main` plus the seven open PR branches; the PRs are not merged yet". Never imply this is `main`.

---

## §A. Path B — the demo that can run (default)

Each step: the command, what the audience should take away, the expected output (to be filled at Rehearsal 1), the
fallback, and the data used. All data is mock, planted or synthetic. **No real recording appears on screen, ever.**

Run every step from inside its folder with that folder's `python3.12` venv (see `rehearsal-checklist.md`).

### B1 · "Here is a captured session" — 30 s

- **Command:** `python -m sessions.mock` (from `knowledge/`)
- **Point:** sessions are events, not a wall of text; this is the shared contract the six groups agreed on (D1).
- **Expected:** `TBD — paste the exact output from Rehearsal 1 (date, base SHA)`
- **Fallback:** show the mock JSON under `data/samples/mock_events/` in the editor.
- **Data:** `data/samples/mock_events/` (Nathan, KAN-89, on `main`).
- **Verified:** `knowledge/sessions/mock.py` exists at the integration base (file listing 2026-11-05). Output unverified.

### B2 · "Privacy first" — 70 s · the strongest step, do not cut it

- **Commands:**
  1. `python -m scrubbing.scrubber ../data/samples/planted_secrets/01_sudo_and_db.cast --out /tmp/autodocs-demo-scrubbed` (from `capture/`)
  2. `python -m scrubbing.score_planted /tmp/autodocs-demo-scrubbed`
- **Point:** secrets are replaced **before** anything is stored, and we test it adversarially — a planted-secret set
  with an answer key and a scorer that exits non-zero if anything leaks. Show one scrubbed line, then the scorer.
- **Expected:** `TBD — Rehearsal 1. Capture both the placeholder line and the scorer's exit code.`
- **Number on screen:** {{NUM: KAN-28 · planted-secret-leak-count · UNSET}} — read it off the scorer output live; do
  not pre-write it on a slide.
- **Fallback:** a pre-generated scrubbed file plus a saved scorer transcript, both produced at the Nov 18 recording.
- **Data:** `data/samples/planted_secrets/01_sudo_and_db.cast` … `05_decoys.cast` + `answer_key.json` (Phuc, PR #1/#3).
  The planted values are fake by construction.
- **Verified:** `capture/scrubbing/scrubber.py`, `score_planted.py` and all five `.cast` files plus the answer key
  exist at the integration base (file listing 2026-11-05). Output and exit code unverified.
- **Safety:** before the recording, grep the finished recording and any pasted output for every value in
  `answer_key.json` and expect zero hits (see §B4).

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
  pre-warmed local model, so it is the step most likely to fall back.
- **Owner to confirm:** Danny (router, `runtime/HANDOVER.md`) — which model must be pre-downloaded, and whether
  `demo_web` needs any environment variable. Do not improvise this on stage.

### B4 · "Ask the past" — 80 s

- **Commands:**
  1. `python -m sessions.tools fix "<an error string that appears in the mock sessions>"` (from `knowledge/`)
  2. `python -m idr.server <prepared fake notes folder> --once --ask "<a question answered by those notes>"`
- **Point:** the value is not the model, it is that a past fix is findable; answers cite the event or document they
  came from.
- **Expected:** `TBD — Rehearsal 1. Also record how long step 2 takes on a cold index.`
- **Query strings:** `TBD — pick them at Rehearsal 1 from what the mock data and the fake notes folder actually
  contain. Do not script a query before checking that it returns something.`
- **Number:** retrieval quality is **not** claimed here. If asked, point at slide 8/9:
  {{NUM: KAN-71 · retrieval-recall-at-k · UNSET}} · {{NUM: KAN-71 · retrieval-mrr-at-k · UNSET}}.
- **Fallback:** pasted output from the Nov 18 recording.
- **Data:** mock sessions (KAN-89) and a hand-written fake notes folder created for the demo (see the checklist).
- **Verified:** `knowledge/sessions/tools.py` and `knowledge/idr/server.py` exist at the integration base (file
  listing 2026-11-05). Output unverified; the embedding model may need pre-downloading — confirm with Nathan.

### B5 · "And this is how we score it" — 40 s

- **Command:** `python -m tagging.baseline` (from `understanding/`)
- **Point:** there is a scorer and a rule floor in the repository, so quality claims are reproducible rather than
  eyeballed. **Do not read the figure out as an achievement** — it is the floor that KAN-40 must beat, and the
  margin it must beat it by was never written down (slide 9).
- **Expected:** `TBD — Rehearsal 1.`
- **Numbers:** {{NUM: KAN-61 · model1-tag-macro-f1-baseline · UNSET}} ·
  {{NUM: KAN-40 · tag-macro-f1-test-vs-rule-floor · UNSET}}
- **Fallback:** slide 8/9 static.
- **Verified:** `understanding/tagging/baseline.py` and `score.py` exist at the integration base (file listing
  2026-11-05). Output unverified. No GPU step in this demo: Model 1 and Model 0 runs are **shown as results only**.

### B6 · Close — 20 s

Return to slide 9 and name one gap and the ticket it waits on. Ending on an honest gap is the planned ending, not an
accident.

**Path B timing budget:** 30 + 70 + 80 + 80 + 40 + 20 = **5:20**. Over budget by 20 s, so B1 merges into B2 if
Rehearsal 1 runs long. Do not cut B2.

---

## §A2. Path A — the dashboard path, if KAN-112/113/79 exist by Nov 17

Replaces B4–B5, keeps B1–B3. Preconditions, all of which must hold: D2 decided; KAN-112's review screen loads a
session; KAN-113's generator previews and exports; KAN-79 offers post-mortem as a type; a correction persists.

| # | Step | Point | Expected | Fallback |
|---|---|---|---|---|
| A1 | Open Sessions home, open the nginx mock session (KAN-112) | a session is reviewable, not just a log | `TBD — Rehearsal 1` | the KAN-112 clip from §B |
| A2 | Click a step; show its original terminal output and tags, mistakes highlighted (KAN-112) | human-in-the-loop on the model's output | `TBD` | clip |
| A3 | Correct one tag; show the saved, append-only correction (KAN-112 / KAN-39) | corrections are provenance, and they feed the flywheel | `TBD` | clip |
| A4 | Open the Artifact generator; pick **post-mortem**; preview (KAN-113 / KAN-79) | a reviewed session becomes a document that cites evidence ids | `TBD` | clip |
| A5 | Export the post-mortem; open the file | the artefact leaves the tool in a usable form | `TBD` | the exported file, pre-generated |

Path A rules: mock/fixture sessions only — KAN-79's "real tagged events" clause depends on KAN-101 and must be stated
as pending, on screen, in one sentence. If any of A1–A5 is not solid at Rehearsal 1, **the whole of path A is
replaced by path B plus its clips**; a half-working browser demo is worse than a working CLI demo.

---

## §B. Backup-recording plan

The backup recording is a KAN-117 deliverable in its own right, not an insurance policy that is nice to have. The
live demo is assumed to fail.

### B.1 What gets recorded (Nov 18, after Rehearsal 1 fixes the script)

1. **One full run**, start to finish, in the chosen path, with no edits and no cuts — this is the artefact that
   replaces the live demo if the machine, the network or a port fails on the day.
2. **One clip per step** (B1, B2, B3, B4, B5, and A1–A5 if path A is live), each standing alone with 2–3 s of lead-in.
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
