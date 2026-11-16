# AutoDocs presentation — slide-by-slide outline

**Ticket:** KAN-117 (Presentation: slides, live demo and backup recording ready) · **Owner:** Jack Le
**Ready-by:** 2026-11-20 · **Presented:** between 2026-11-23 and 2026-12-08, exact date not yet announced
**This file written:** 2026-11-05 · **Last numbers review:** never (no result ticket has landed yet)

> **What this document is, in this wave.** Structure only: the slide order, what each slide must say, who says it,
> how long it gets, and — for every slide that needs a number — an explicit placeholder that names the ticket which
> will supply that number. **No result, score, margin or latency figure is written anywhere in this file.** The one
> measured fact used below is the local test baseline in §1, and it is labelled with how it was obtained.
> The content of slides 6–11 cannot be finished until the tickets in the register (§7) produce committed results.

---

## 0. Open items that must be answered before the slides can be built

These are not rhetorical. Each one changes the deck, and none of them can be resolved by the person writing it.

| # | Question | Who answers | Effect if unanswered by Nov 13 |
|---|---|---|---|
| O1 | Presentation length and rubric (course syllabus) | Jack, from the syllabus | Timing column in §3 is a planning budget only; build the deck to the 12-minute core and keep slides marked `[CUT]` out of the base run |
| O2 | Presentation date within Nov 23 – Dec 8 | Course staff | Numbers may improve after the Nov 20 freeze; keep the "last updated" line on every numbers slide and plan one re-export |
| O3 | Who presents which slide | Team, at the Nov 13 circulation | Speaker column stays `TBD`; Jack presents by default, which is not the intent |
| O4 | ~~**Decision D2 — dashboard stack**~~ **resolved 16 Nov:** the dependency-free Python server in `web/` ([decisions](../decisions-2026-11-16.md), D4). Original note: | Team | Slide 11 and demo path A (KAN-112 → KAN-113 → KAN-79) do not exist; the deck runs demo path B (CLIs) and slide 11 becomes a design slide, not a product slide |
| O5 | ~~KAN-116 ethics document~~ **on `main`:** `docs/KAN-116-ethics-system-card.md` (#100) | Nathan / Richelle | Slide 14 can cite the System Card; still needs a one-slide summary written for the talk |
| O6 | Which PRs are merged into `main` by Nov 18 | Team | The demo runs from branch worktrees or from the local integration branch, and the deck must say so on slide 12 |
| O7 | Slide tool and where the deck lives (Google Slides / Keynote / reveal.js) | Jack + team | Link below stays unset |

**Deck link:** `TBD — set when O7 is decided; record the URL here, do not commit the binary`
**Backup recording link:** `TBD — set after the Nov 18 recording session; video lives outside git (see demo-script.md §B)`

---

## 1. The only measured number this deck may use today

> **Repository test suites pass at the local integration base.**
> `knowledge` 47 passed + 5 xfailed · `understanding` 33 passed + 8 skipped · `runtime` 328 passed ·
> `capture` 14 passed · **422 passed in total.**
> Source: first real execution of the suites on the **local integration base, 2026-11-05**
> (branch `integration/local`, base `b9c6100`, `python3.12`, per-folder venvs).

Rules for using it on a slide:

- Prefer a green **CI run on `main`** (KAN-107 workflow exists; branch protection still admin — Decision D6). The
  "422 passed" local-integration figure below is **obsolete** — re-measure or quote CI, do not put 422 on a slide.
- Do not present it as a quality result. It is a *health* result: the six folders coexist and their tests pass
  together. It says nothing about model quality, retrieval quality or latency.
- Re-run it on the morning of the presentation and update the line, or delete the slide. A stale green number is
  worse than no number.

---

## 2. Placeholder convention (the point of this document)

Every number the deck needs is written as a placeholder, never as a figure:

```
{{NUM: KAN-61 · model0-boundary-f1 · UNSET}}
```

`KAN-61` is the ticket that must supply it, the middle field is the metric key in the register (§7), `UNSET` is the
state. Find them all with:

```
grep -rn '{{NUM:' docs/presentation/
```

**Hard rules.**

1. A placeholder may only be replaced from a **committed results file produced by the named ticket** on this
   repository's code. Not from a PR body, not from a Jira comment, not from the reference repository, not from memory.
2. When a placeholder is filled, the filler writes the source next to it: ticket, results-file path, commit SHA, date.
3. If Nov 20 arrives and a placeholder is still `UNSET`, it goes on the slide as a stated gap using the verdict
   vocabulary in §4 — it is **not** deleted and **not** replaced with a guess, a round number or "~".
4. Earlier unverified figures do exist in PR bodies and Jira comments for several of these metrics. They are
   deliberately **not reproduced in this document**, so that nobody lifts an unverified digit onto a slide. If the
   team decides a prior claim must appear, it appears with the words "claimed in PR #N, not re-measured" on the slide
   itself, not only in the notes.

---

## 3. Slide-by-slide outline

Timing is a planning budget against an unknown limit (O1): a **12-minute core** plus 3 minutes of material marked
`[CUT]` that is dropped first, giving a 15-minute version. Demo is 5 minutes of the 12 and is the first thing to
shrink, not to cut — see `demo-script.md`.

| # | Slide | Minutes | Speaker | Must say | Numbers needed | Source |
|---|---|---|---|---|---|---|
| 1 | Title | 0.3 | TBD | AutoDocs, CSC398 Group 9, six students, mentors Julia Longtin and Arthur Wolf (Copyleft AI) | none | — |
| 2 | The problem | 1.0 | TBD | 2.5 years of terminal recordings nobody can learn from; the mentors' own sentence: "we have no idea how well the stuff performs" | none | Meeting 1 notes |
| 3 | Before | 0.8 | TBD | Model 0 → Model 1 → unintegrated Model 2; Colab + ngrok; a UI with no terminal view | none | Meeting 2 notes; previous-semester README |
| 4 | After: the architecture | 1.0 | TBD | Six groups, one repository, one folder each, one shared event contract | none | Root `README.md` folder table |
| 5 | Capture and privacy | 1.0 | TBD | Hooks and importer, scrub **before** store, planted-secret test set with an answer key and a scorer that fails the build | {{NUM: KAN-28 · planted-secret-leak-count · UNSET}} | `capture/scrubbing/` at the integration base; KAN-28 integration checks |
| 6 | Understanding (tags) | 1.2 | TBD | The annotation standard, the labelled gold set, the rule floor, the Model 1 annotator, dev/test split discipline (tune on dev, test touched once) | {{NUM: KAN-61 · model1-tag-macro-f1-baseline · UNSET}} · {{NUM: KAN-40 · tag-macro-f1-test-vs-rule-floor · UNSET}} · {{NUM: KAN-40 · tag-f1-margin-agreed-at-M1 · UNSET}} · {{NUM: KAN-44 · streaming-vs-batch-delta · UNSET}} · {{NUM: KAN-44 · streaming-margin-agreed · UNSET}} | KAN-61, KAN-40, KAN-44 results files under `evals/` |
| 7 | Runtime and the router | 1.0 | TBD | The policy graph; nothing leaves the machine by default; the router is the only path to a model call | {{NUM: KAN-49 · model0-per-event-latency-p50-p95 · UNSET}} · {{NUM: KAN-49 · model1-per-event-latency-p50-p95 · UNSET}} · {{NUM: KAN-49 · latency-target-agreed-at-M1 · UNSET}} · {{NUM: KAN-52 · quantized-speedup-and-quality-delta · UNSET}} | `docs/KAN-9-llm-router.md` for the graph; KAN-49 and KAN-52 for every figure |
| 8 | Evals: how we know | 1.2 | TBD | The benchmark exists so claims stop being eyeballed; pass rules were frozen **before** results were seen; candidates compared on dev only | {{NUM: KAN-64 · frozen-pass-rules · UNSET}} · {{NUM: KAN-64 · candidate-comparison-table · UNSET}} · {{NUM: KAN-68 · chosen-candidate-and-dev-scores · UNSET}} · {{NUM: KAN-71 · retrieval-recall-at-k · UNSET}} · {{NUM: KAN-71 · retrieval-mrr-at-k · UNSET}} | KAN-64 `evals/rules.json` + comparison; KAN-68 `CANDIDATE.md`; KAN-71 `evals/results/retrieval/` |
| 9 | **What we can and cannot claim** | 1.0 | TBD | One row per quality criterion with an explicit verdict from the vocabulary in §4. This is the slide that keeps the deck honest; see §4 | reuses the placeholders from 6, 7, 8 | §4 |
| 10 | Knowledge and search | 0.8 | TBD | `search_events`, "how did I fix this", the document index, exposed over MCP | {{NUM: KAN-71 · retrieval-recall-at-k · UNSET}} (same figure as slide 8, shown once) | KAN-71 |
| 11 | Artifacts and the dashboard | 1.0 | TBD | Session → post-mortem / script / Dockerfile, built in a sandbox; the three screens (Sessions home → Session review → Artifact generator). **If D2 is still open (O4): this is a design slide and must say the stack is undecided and the screens are not built** | {{NUM: KAN-76 · sandbox-build-pass-rate · UNSET}} | KAN-112 / KAN-113 / KAN-79 for the screens; KAN-74 / KAN-76 / KAN-80 for the generators |
| 12 | Live demo | 5.0 | TBD | Run `demo-script.md`. State at the top which path is running (A or B) and whether it runs from `main`, from branch worktrees or from the local integration branch (O6) | the demo shows behaviour, not scores; no figure is read off the screen | `demo-script.md` |
| 13 | Key design decisions | 1.0 | TBD | One event schema as the only contract (Decision D1 = adopt reference schema v1, taken 2026-11-05); scrub before store; model calls only through the router; deterministic generators that cite evidence ids; train/serve parity | none | `STATUS.md` D1; `docs/KAN-9-llm-router.md`; root README safety rules |
| 14 | Ethical safeguards | 1.2 | TBD | Consent and licence metadata; nothing leaves the machine by default; correction provenance is append-only; generated code is sandboxed, dry-run and patch-only; our own AI-use citation policy. **Must say whether KAN-116 exists yet (O5)** | {{NUM: KAN-116 · consent-and-licence-vocabulary · UNSET}} | KAN-116 (Nathan, overdue); root README safety rules; router policy |
| 15 | Status, limits, what ships | 1.0 | TBD | The honest state: what runs, what is measured, what is blocked and on whom, what ships on Dec 3. Use the local test baseline from §1 here, labelled | the §1 baseline (the only figure) · {{NUM: KAN-118 · freeze-manifest-state · UNSET}} | §1; KAN-118; KAN-120 release |
| 16 | Questions | 0.3 | TBD | Backup slides live behind this one (see §5) | — | — |
| — | `[CUT]` Before/after detail, reference-implementation comparison, full policy graph walk-through, per-field tag scores | +3.0 | — | dropped first if O1 says 12 minutes | — | — |

Total core budget: **12.0 minutes** at 16 slides, of which the demo is 5.

---

## 4. Slide 9 in full — the "measured and documented" slide

By Nov 20 the honest answer for most quality criteria will be **"measured and documented"**, not **"target met"** —
for two independent reasons that are both outside this ticket:

1. Several targets were "set at M1" in Jira but **are written nowhere**: the tag-F1 margin (KAN-40), the streaming
   margin (KAN-44), the latency target (KAN-49), the same-task precision target (KAN-48), the benchmark pass rules
   (KAN-64). A target that does not exist cannot be met. KAN-64's own finding is that absolute thresholds on fixtures
   are meaningless and the rules must be relative to the rule floor on real data.
2. Real recordings, labelled boundaries and model weights arrive through KAN-101, which has no artefact yet. Without
   them the Model 0/1 baselines (KAN-61) are not reproduced, so there is nothing for the later numbers to be relative
   to.

So the slide is a table with one row per criterion and one verdict from this fixed vocabulary:

| Verdict | Means | How it must be worded on the slide |
|---|---|---|
| `TARGET MET` | A target was written down before results were seen, and the measurement beats it | "beats the agreed X by Y (rule frozen at commit Z, measured on <split>)" |
| `MEASURED, NO TARGET` | We have a reproducible number; no target was ever recorded | "measured at X; the M1 target for this was never written down, so we report the number and the delta against the rule floor" |
| `MEASURED, BELOW TARGET` | Number exists and misses the target | "X against a target of Y; here is why and what we would do next" |
| `NOT MEASURED` | Blocked | "not measured — blocked on <ticket> (<what is missing>)" |

Draft rows, all verdicts `UNSET` until the tickets land:

| Criterion | Ticket | Figure | Verdict |
|---|---|---|---|
| Model 0 boundary quality reproduced | KAN-61 | {{NUM: KAN-61 · model0-boundary-f1 · UNSET}} · {{NUM: KAN-61 · model0-windowdiff · UNSET}} | {{VERDICT: KAN-61 · UNSET}} |
| Model 1 tag quality reproduced | KAN-61 | {{NUM: KAN-61 · model1-tag-macro-f1-baseline · UNSET}} | {{VERDICT: KAN-61 · UNSET}} |
| Pass rules frozen before results | KAN-64 | {{NUM: KAN-64 · frozen-pass-rules · UNSET}} | {{VERDICT: KAN-64 · UNSET}} |
| Candidate chosen on dev | KAN-68 | {{NUM: KAN-68 · chosen-candidate-and-dev-scores · UNSET}} | {{VERDICT: KAN-68 · UNSET}} |
| Tag F1 beats the rule floor on held-out | KAN-40 | {{NUM: KAN-40 · tag-macro-f1-test-vs-rule-floor · UNSET}} | {{VERDICT: KAN-40 · UNSET}} |
| Streaming within margin of batch | KAN-44 | {{NUM: KAN-44 · streaming-vs-batch-delta · UNSET}} | {{VERDICT: KAN-44 · UNSET}} |
| Retrieval recall@k and MRR | KAN-71 | {{NUM: KAN-71 · retrieval-recall-at-k · UNSET}} · {{NUM: KAN-71 · retrieval-mrr-at-k · UNSET}} | {{VERDICT: KAN-71 · UNSET}} |
| Per-event latency on named hardware | KAN-49 | {{NUM: KAN-49 · model0-per-event-latency-p50-p95 · UNSET}} · {{NUM: KAN-49 · model1-per-event-latency-p50-p95 · UNSET}} | {{VERDICT: KAN-49 · UNSET}} |
| Quantized: faster and still passes quality | KAN-52 | {{NUM: KAN-52 · quantized-speedup-and-quality-delta · UNSET}} | {{VERDICT: KAN-52 · UNSET}} |
| Generated artefacts build in a sandbox | KAN-76 | {{NUM: KAN-76 · sandbox-build-pass-rate · UNSET}} | {{VERDICT: KAN-76 · UNSET}} |
| Repository suites pass together | — | 422 passed (local integration base, 2026-11-05) | `MEASURED, NO TARGET` |

**How to tell this story credibly, in the speaker notes:** the deliverable of a one-term project is the measuring
apparatus and the discipline around it — a frozen rules file, a dev/test split that was respected, a scorer in the
repository, a results file per run. Say which numbers exist, say which targets never existed, name the ticket and the
person each gap waits on, and do not dress a gap as a result. A reviewer who sees one honest `NOT MEASURED` row
believes the `TARGET MET` rows. A deck with no gaps on a project this young is the less believable deck.

---

## 4a. Slide 11 in full — Session review and Generate (added 2026-11-14)

Two slides' worth; use 11a alone if time is short. The screens are on open PR #71 (Ask on #64), so until they merge
the slide says "on a PR branch, not merged". Screenshots come from the Nov 18 recording on `mock-docker-build`
(`demo-script.md` §A2), never from anything else.

**11a · Review before you generate**
- Session review: the session as a goal tree; the failed step marked *mistake*, the steps that fixed it marked
  *fix*, the recorded terminal output beside its tags.
- A person corrects a tag or presses "Tags are right"; the correction is **appended** to the session file with a
  handle and a time, and the model's original tag is kept (KAN-39's correction events).
- Generate refuses a session nobody has reviewed, and one that was not scrubbed.
- Mistake and fix come from the post-mortem generator's own logic, so the screen and the post-mortem agree.

**11b · A reviewed session becomes an artefact**
- Post-mortem, Bash script or Dockerfile, previewed, then downloaded; every line cites the event it came from.
- No model call: deterministic generators (`artifacts.postmortem`, `artifacts.generate`) over the recorded steps.
- The A4 correction shows up in the post-mortem and in Ask results: the review step changes what comes out.
- Nothing generated runs in the dashboard; scrubbed values become variables the user must set.

**Say on the slide or out loud, not only in the notes:**
- **Synthetic data only.** Six hand-made mock sessions (`origin: mock`, `consent: synthetic`), tags from a stand-in
  "mock-model-1", not Model 1. There are no permitted real recordings yet (KAN-101), so KAN-79's "real tagged
  events" clause is pending.
- **Unverified:** whether generated scripts and Dockerfiles build or run
  ({{NUM: KAN-76 · sandbox-build-pass-rate · UNSET}}); post-mortem quality against a person's write-up (not
  measured); any user testing of the screens (none done).
- Rehearsed on 2026-11-14 by HTTP requests on the PR branches, not yet clicked through in a browser and not yet on
  `main`. Replace this line after Rehearsal 1.

---

## 5. Backup slides (behind slide 16)

Built for the questions this deck invites, each one a stated gap rather than a claim:

- B1 Why targets are missing: the five "set at M1" numbers and where they should have been recorded.
- B2 KAN-101 dependency chain: real data → KAN-61 → KAN-64 → KAN-68 → KAN-118 → paper.
- B3 Decision D1 (schema v1 adopted, 2026-11-05) and what was ported versus written here.
- B4 Decision D2 (dashboard stack): resolved 16 Nov, the dependency-free Python server in `web/` ([decisions](../decisions-2026-11-16.md), D4).
- B5 Demo path B command list, as static text, for when the demo is cut for time.
- B6 The local test baseline from §1 with the exact commands.
- B7 Capacity: the §6 estimate against the Nov 19 cutoff.

---

## 6. Risks

| # | Risk | Reality today | Mitigation in this deck |
|---|---|---|---|
| R1 | **Capacity.** README §E estimates **≈355–576 engineering hours** remaining (midpoint ≈465 h) against a **Nov 19 feature cutoff** — 14 days from Nov 5. Even the low end exceeds one person's remaining time, and the plan only closes if several agents run in parallel and D1/D2 are settled within days | D1 settled 2026-11-05; D2 open | Assume most of slides 6–11 lands as `MEASURED, NO TARGET` or `NOT MEASURED`; slide 9 is built for that outcome, not bolted on. Re-scoping KAN-40/44/48/52/67 to "measured and documented" is the documented fallback in README §E and the deck should say so rather than imply targets |
| R2 | **D2 undecided** → KAN-112/113/79 unstarted, so the planned demo path A does not exist | resolved 16 Nov: D2 is the Python server in `web/` ([decisions](../decisions-2026-11-16.md), D4) | Demo path B (CLIs) is the default; path A is only switched in if the screens exist by the Nov 17 rehearsal. Slide 11 degrades to a design slide |
| R3 | **No real data** (KAN-101) → no reproduced baselines | no artefact | Every affected row on slide 9 reads `NOT MEASURED — blocked on KAN-101`; mock/planted/synthetic data only on screen |
| R4 | **Ethics document** (KAN-116) overdue and not in the repository | not in repo | Slide 14 is sourced from the README safety rules and the router policy, and states that the ethics document is pending |
| R5 | **No CI** (KAN-107 open, `main` unprotected) | no `.github/` anywhere | Never call the §1 baseline a CI result |
| R6 | **Features live on PR branches**, not on `main` | 12 open PRs | Slide 12 states which base the demo runs from; the recording states it on screen |
| R7 | **Presentation date unknown** (O2); numbers may improve after the Nov 20 freeze | — | "Last updated" on every numbers slide; one planned re-export before the talk |
| R8 | **GPU-dependent runs cannot be live** | — | Results shown only, never run on stage; no GPU in the demo script |
| R9 | **Live demo fails on stage** | — | `demo-script.md` §B: per-step clips plus a full-run recording, and a rehearsed swap |
| R10 | **Model/embedding downloads on the day** | — | Pre-downloaded at rehearsal; the demo must not touch the network (`rehearsal-checklist.md`) |

---

## 7. Numbers register

One row per number the deck needs. `Supplies` is the ticket that must produce it; `Artefact` is where the filler
must read it from. Nothing here may be filled from a PR body or a Jira comment.

| Key | Supplies | Artefact to read it from | Used on slide | State |
|---|---|---|---|---|
| `model0-boundary-f1`, `model0-windowdiff` | KAN-61 | committed results JSON under `evals/results/` | 6, 9 | UNSET |
| `model1-tag-macro-f1-baseline` | KAN-61 | same | 6, 9 | UNSET |
| `frozen-pass-rules` | KAN-64 | `evals/rules.json` with its `frozen_at` SHA | 8, 9 | UNSET |
| `candidate-comparison-table` | KAN-64 (+ KAN-68) | comparison output on the **dev** split | 8 | UNSET |
| `chosen-candidate-and-dev-scores` | KAN-68 | `evals/flywheel/CANDIDATE.md` | 8, 9 | UNSET |
| `tag-macro-f1-test-vs-rule-floor`, `tag-f1-margin-agreed-at-M1` | KAN-40 | results file for the one test-split run; the margin needs a team decision first (README §F.6) | 6, 9 | UNSET |
| `streaming-vs-batch-delta`, `streaming-margin-agreed` | KAN-44 | harness results; margin needs a team decision | 6, 9 | UNSET |
| `retrieval-recall-at-k`, `retrieval-mrr-at-k` | KAN-71 | `evals/results/retrieval/` | 8, 10, 9 | UNSET |
| `model0-per-event-latency-p50-p95`, `model1-per-event-latency-p50-p95`, `latency-target-agreed-at-M1` | KAN-49 | latency report on the **named** hardware; target needs a team decision | 7, 9 | UNSET |
| `quantized-speedup-and-quality-delta` | KAN-52 | speed + dev-split quality comparison | 7, 9 | UNSET |
| `sandbox-build-pass-rate` | KAN-76 | sandbox build check output | 11, 9 | UNSET |
| `planted-secret-leak-count` | KAN-28 (scorer from PR #1/#3) | `score_planted` output against `answer_key.json` | 5 | UNSET |
| `consent-and-licence-vocabulary` | KAN-116 | the ethics document | 14 | UNSET |
| `freeze-manifest-state` | KAN-118 | the freeze manifest | 15 | UNSET |
| local test baseline | — | §1 of this file; re-run before the talk | 15, B6 | **MEASURED 2026-11-05** |

---

## 8. Schedule

| Date | What | Depends on |
|---|---|---|
| Nov 6–12 | Answer O1–O3, O7; chase O4 (D2) and O5 (KAN-116) | team |
| Nov 13 | Circulate this outline with speakers assigned | O3 |
| Nov 13–16 | Build the deck against the placeholders; every slide either carries a figure with its source or a stated gap | §7 |
| Nov 17 | **Rehearsal 1**, full run, timed; choose demo path A or B | `rehearsal-checklist.md` |
| Nov 18 | **Record the backup**: full run plus per-step clips; upload; link in §0 | `demo-script.md` §B |
| Nov 19 | **Rehearsal 2** with one step deliberately failed, to practise the swap. Feature cutoff: numbers that exist now are the numbers | — |
| Nov 20 | Freeze; fill or mark every remaining placeholder; mark ready (a human updates Jira) | §7 |
| Before the talk | Re-run the §1 baseline, re-export if any number changed, update "last updated" | O2 |

## 9. Definition of Done — state at 2026-11-05

- [ ] Slides complete and shared — **not done** (structure only; content blocked on §7 and O1/O7)
- [x] Slide-by-slide outline with speakers, timing and a placeholder per number — **done** (this file)
- [x] Demo script keyed to the planned demo path with fallbacks — **done** (`demo-script.md`)
- [x] Backup-recording plan — **done** (`demo-script.md` §B, mechanics in `rehearsal-checklist.md`)
- [x] Rehearsal checklist — **done** (`rehearsal-checklist.md`)
- [ ] Design-decisions and ethical-safeguards slides sourced from the repository and KAN-116 — **partial**: D1 and the
      README safety rules are sourced; KAN-116 does not exist (O5)
- [ ] Backup recording stored and linked — **not done** (recording session planned Nov 18)
- [ ] Two rehearsals done — **not done** (Nov 17 and Nov 19)
- [ ] A one-line pointer to this folder in `docs/README.md` — **not done**: outside this batch's allowed write paths
      (`docs/presentation/` only); hand it to whoever owns `docs/README.md`
