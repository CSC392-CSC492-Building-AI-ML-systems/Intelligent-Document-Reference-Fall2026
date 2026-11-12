# Rehearsal and pre-flight checklist

**Ticket:** KAN-117 · **Written:** 2026-11-05 · Reused by **KAN-119** (handover rehearsal by a teammate who did not
build the system) — write it once here, do not fork it.

> Timings in this file are budgets, not measurements. Nothing here has been executed: fill in the "measured" column at
> Rehearsal 1. The target KAN-119 cares about is that someone who did not build the system brings every service up in
> **under 15 minutes** using only this file.

---

## 1. Environment, once per machine

| # | Step | Command / note | Measured |
|---|---|---|---|
| 1.1 | Use **python3.12** (3.12.13). The system `python3` is 3.14.8 and is not what these folders were built against | `python3.12 --version` | — |
| 1.2 | One venv **per folder**, from inside the folder | `cd <folder> && python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt` | `TBD` |
| 1.3 | `capture/` has no `requirements.txt` — stdlib plus `pytest` | `cd capture && python3.12 -m venv .venv && .venv/bin/pip install pytest` | `TBD` |
| 1.4 | Tests run from **inside** the folder, never from the repository root | — | — |
| 1.5 | Record which base the demo runs from | `git rev-parse --short HEAD`, and whether it is `main`, a branch worktree or `integration/local` | `TBD` |

**Health check — the one number this deck may quote.** At the local integration base on 2026-11-05 the suites were
run for real and passed: `knowledge` 47 passed + 5 xfailed · `understanding` 33 passed + 8 skipped ·
`runtime` 328 passed · `capture` 14 passed — **422 passed**. Re-run all four before each rehearsal and before the
talk; if a count differs, something broke and the slide must be updated or dropped. This is a **local** result:
there is no CI (KAN-107 is open), so never call it a CI run.

```
cd knowledge      && .venv/bin/python -m pytest tests -q
cd understanding  && .venv/bin/python -m pytest tagging -q
cd runtime        && .venv/bin/python -m pytest tests -q
cd capture        && .venv/bin/python -m pytest tests -q
```

---

## 2. Pre-warm — the day before, with the network on

Nothing in the live demo may touch the network. Everything that downloads must be downloaded now.

| # | Item | Owner to confirm | Done |
|---|---|---|---|
| 2.1 | Local model for the router demo (`model_router.demo_web`) downloaded and cached; confirm the exact model id and any required env var | Danny (`runtime/HANDOVER.md`, `runtime/.env.example`) | ☐ |
| 2.2 | Embedding model for the document index (`idr.server`) downloaded and cached | Nathan (`knowledge/README.md`) | ☐ |
| 2.3 | Document index built once over the fake notes folder, so the demo is not waiting on a cold index | Nathan | ☐ |
| 2.4 | No hosted-model key anywhere in the environment; the demo must not be able to call out even by accident. Check with `env | grep -i -E 'api_key|token'` and clear the shell | Jack | ☐ |
| 2.5 | Docker images, **only if** a sandbox build step is in the demo (it is not in path B) | KAN-76 owner | ☐ |
| 2.6 | Confirm the demo works with Wi-Fi **off**; if a step fails, it had a hidden network dependency and must be fixed or dropped | Jack | ☐ |

---

## 3. Demo data — prepared, fake, and checked

| # | Item | Source | Done |
|---|---|---|---|
| 3.1 | Mock sessions available | `data/samples/mock_events/` (KAN-89, on `main`) — read-only, do not edit | ☐ |
| 3.2 | Planted-secret casts and answer key available | `data/samples/planted_secrets/` (PR #1/#3) — all values are fake by construction | ☐ |
| 3.3 | **Fake notes folder** for the document-index step, hand-written for the demo, 5–10 short Markdown files on plausible ops topics, invented content only | created for the demo, stored **outside** git (it is demo input, not a repository fixture) | ☐ |
| 3.4 | Demo query strings chosen **by checking what the data contains**, not by guessing | Rehearsal 1 | ☐ |
| 3.5 | **No real recording, no customer data, no real secret** in any folder on the demo path | root README safety rule 1 | ☐ |

---

## 4. Pre-flight, on the day (target: 15 minutes)

| # | Step | Measured |
|---|---|---|
| 4.1 | Clean state: fresh `~/.autodocs`, no leftover output in `/tmp/autodocs-demo-*` | `TBD` |
| 4.2 | Start the router demo page and confirm it answers on its port (`8766` per PR #10 — **verify at Rehearsal 1**; if the port is taken, change it in the script, not on stage) | `TBD` |
| 4.3 | Pre-build or pre-warm the document index (3.3) | `TBD` |
| 4.4 | Open one terminal **per folder**, already `cd`-ed in with its venv active, in demo order, and nothing else | `TBD` |
| 4.5 | Terminal font size set for the back of the room; dark-on-light or light-on-dark checked against the projector | record the point size: `TBD` |
| 4.6 | Close every other window. Notifications off (Do Not Disturb). No email, no chat, no Jira, no password manager on screen | ☐ |
| 4.7 | Browser: one window, one tab, demo page only; no bookmark bar, no history dropdown, no other profile | ☐ |
| 4.8 | Shell prompt shows no hostname or path that reveals anything private; `history` is not going to be opened | ☐ |
| 4.9 | Backup clips and the full-run recording already **downloaded locally** and open in a player (never streamed on stage) | ☐ |
| 4.10 | The static fallback slides (`outline.md` §5) are in the deck, not in a separate file | ☐ |
| 4.11 | Re-run the four suites (§1) and note the counts on the status slide | `TBD` |

---

## 5. Rehearsal 1 — Nov 17

- [ ] Run the whole deck, timed per slide, with the demo in place.
- [ ] Fill every `Expected` cell in `demo-script.md` with real pasted output, plus the date and the base SHA.
- [ ] Record real timings here and fix the budget in `outline.md` §3 to match reality.
- [ ] **Choose demo path A or B** (`demo-script.md` §0). Path A only if all of A1–A5 run; otherwise B.
- [ ] List every step that needed a retry, and either fix it or move it to a clip.
- [ ] Note every placeholder from `outline.md` §7 that is still `UNSET`, and who owns it with two days to go.

## 6. Recording session — Nov 18

Follow `demo-script.md` §B. Done when §B.4's checks all pass and both links are in `outline.md` §0.

## 7. Rehearsal 2 — Nov 19

- [ ] Full run with the final deck and the final numbers (Nov 19 is the feature cutoff: whatever is measured now is
      what goes on the slides).
- [ ] **Break one step on purpose** and practise the swap to its clip; target under 15 seconds (`demo-script.md` §B.5).
- [ ] Every speaker runs their own slides at least once.
- [ ] Final honesty pass: every number on every slide has a ticket and a results-file path in the notes, every
      remaining gap is stated with the ticket it waits on, and nothing on a slide is a figure nobody can trace.

## 8. KAN-119 reuse

Hand this file to a teammate who did not build the demo and have them do §1–§4 alone, timing themselves. Every
question they have to ask is a defect in this file; fix it here rather than answering it in chat.
