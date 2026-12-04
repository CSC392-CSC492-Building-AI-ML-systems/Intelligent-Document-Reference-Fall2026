# Access request to the mentors: recordings, audio, models, machines (KAN-101, draft)

Ticket: [KAN-101](https://alexsworkspace-43428909.atlassian.net/browse/KAN-101), owner Nathan Nguyen.
Drafted 19 Nov 2026 by an agent (Claude) for Danny, from what the repo already says. **This page only records answers.**
An empty answer cell means no answer yet: an answer is only written here by the person who got it from the mentors, with
the date and where it is recorded (email, chat link, meeting notes). "No answer yet" stays empty; it is never a default.

Nathan: this is a starting point for the inventory KAN-101 asks for, so nobody has to collect the questions again.
Change or drop anything that does not match what you have already asked.

**Status on 3 Dec 2026: the recordings are answered.** The mentors gave us permission to use all the recordings
they gave us. That covers R1 to R5 below, and the 39 labelled recordings and 5 layered sessions in their repository
that Model 0 uses. Nathan Nguyen relayed it on 25 Nov 2026
([KAN-153 comment](https://alexsworkspace-43428909.atlassian.net/browse/KAN-153)) and restated it on 3 Dec 2026.
Permission to use them is not permission to commit them. They hold typed passwords and host names, so they stay
under the git-ignored `data/private/`, and only counts, scores and weights are committed.

Still open: the models (section 3), the machines (section 4), interview audio (R7, none exists), and the mentors'
longer archive (R6), which they have not given us. Where the recordings may be stored and what may be published
from them (the last three columns of the table below) were not asked separately.

## 1. Why this one ticket matters

Nothing else on the board blocks as much. Until the mentors answer, these stay open or stay "built and tested on
fixtures; real run not done" ([decisions 16 Nov](decisions-2026-11-16.md), D11):

| Waits on this | What it needs from the answer |
|---|---|
| KAN-48 same-task precision | more real recordings: 4 *same* pairs exist, the rule needs 20 (D3) |
| KAN-40 tag F1 on the held-out set | at least 12 labelled test sessions; there are 2 |
| KAN-52 quantized speed and quality | the machine the latency target applies to, and the dev event XML on it |
| KAN-65 / KAN-68 / KAN-118 flywheel, candidate, freeze | which recordings may feed training; GPU; teacher models |
| `evals/rules.json` floor slots | `floor.measured_on` must be a real labelled set, not fixtures |

## 2. Recordings and labels

What the repo and the system card record ([system card](KAN-116-ethics-system-card.md) section 4.1). Until 3 Dec
the consent column there was "Unknown" on every row.

| # | Item | What we know | Where it lives now |
|---|---|---|---|
| R1 | 28 earlier recordings (26 `.rec`, 2 `.cast`) | original source unknown; contain customer-style hosts, SSH logins, password prompts | earlier AutoDocs repo; not in this repo |
| R2 | The 4 recordings behind the 19 gold tag labels: `1727009412`, `rene.annotated1` (dev), `1727009556`, `renee_rec2` (test) | permission given 3 Dec 2026 (see the table below); PR #7 had recorded it as "provisional until KAN-101 confirms" | labels in `understanding/tagging/data/labels_v1.jsonl`; event XML only under `data/private/` (git-ignored) |
| R3 | The 19 sessions in the same-task set | labelled by task and project; 7 more excluded | `understanding/procedures/data/same_task_v1.json` (ids and task names only) |
| R4 | Parsed XML, boundary labels and Model 1 outputs from earlier terms | 39 parsed XML, 41 boundary label files | earlier AutoDocs repo |
| R5 | Model 0 training set `Jaiccc/model0_boundary_predict_streaming` | card licence MIT; whether the underlying recordings may stay public is unknown | Hugging Face |
| R6 | The mentors' longer recording archive | referred to in meetings; never listed | with the mentors |
| R7 | Interview audio (labelling-session clips) | none exist in the repo; every sample transcript is typed | — |

Questions, per item. One row per item keeps the answer checkable later.

| Item | May we evaluate on it? | May we train on it (after scrubbing)? | May it sit on personal laptops, or university machines only? | May scores from it be published? | May scrubbed excerpts be published? | Answered by / date / where recorded |
|---|---|---|---|---|---|---|
| R1 | Yes | Yes | | | | Nathan Nguyen, relaying the mentors, 25 Nov 2026, [KAN-153 comment](https://alexsworkspace-43428909.atlassian.net/browse/KAN-153) ("permission to use all the recordings in the mentors' repository"); restated 3 Dec 2026 as "allowed to use all the recordings they gave us". They hold typed passwords, so they stay out of git and only counts are committed. The other columns were not asked separately |
| R2 | Yes | Yes | | | | As R1: one of the recordings the mentors gave us. Nathan Nguyen, 3 Dec 2026 |
| R3 | Yes | Yes | | | | As R1. Nathan Nguyen, 3 Dec 2026 |
| R4 | Yes | Yes | | | | As R1. Nathan Nguyen, 3 Dec 2026 |
| R5 | Yes | Yes | | | | As R1. Nathan Nguyen, 3 Dec 2026 |
| R6 | | | | | | Not given to us, so not covered yet |
| R7 | | | | | | No audio exists |

Three more, not per item:

| # | Question | Answer | Answered by / date / where recorded |
|---|---|---|---|
| Q1 | Can the mentors give us more recordings of **repeated tasks** (the same job done more than once)? KAN-48 needs 16 more *same* pairs. | | |
| Q2 | Can they give recordings for the two user groups the 28 files do not cover: a senior session kept for a junior to study, and a past setup someone would search for later ([system card](KAN-116-ethics-system-card.md) section 4.3)? | | |
| Q3 | For interview audio: which consent wording applies, and may clips be stored at all ([interviewer design](KAN-10-interviewer.md), open item 2)? | | |

Rule since 3 Dec 2026 ([flywheel decisions](../evals/flywheel/DECISIONS.md), D-DATA): the recordings in R1 to R5 may
be used for evaluation and training. Their text stays under the git-ignored `data/private/`. Before 3 Dec the interim
rule was: only the 19 labels and synthetic sessions are used, and real event text stays under `data/private/` on
university machines.

## 3. Models

Models the repo names today. The licence column is what the system card (section 4.4) or the flywheel decisions file
says; rows marked *unverified* have not been checked against a model card by anyone.

| # | Model | Used for | Licence as recorded | Question for the mentors | Answer / by / date |
|---|---|---|---|---|---|
| M1 | `openai/gpt-oss-20b` | Model 1 tags (the recorded 0.742 test run) | Apache-2.0 | It is about 21B, over the 16B guidance. Keep it, or move Model 1 to a model within the limit? | |
| M2 | Phi-4 (`unsloth/phi-4-GGUF`, Q4_K_M) | served Model 1 default, and Model 0's base | *unverified* here | Is Phi-4 approved as the served model this term? | |
| M3 | Phi-4 LoRA `Jaiccc/model0streamingtimestamp` | Model 0 | MIT | Reuse confirmed for this term? | |
| M4 | Qwen2.5 (0.5B stand-in; 1.5B as the fine-tune base; 7B/14B as teacher candidates) | timing stand-in, flywheel | *unverified* | Which sizes are approved, and may we train on a teacher's outputs (D-TEACHER T4)? | |
| M5 | `bge-small-en-v1.5` | search embeddings | MIT | Approved? | |
| M6 | Whisper | voice interviewer | *unverified* here | Approved, and which size? | |
| M7 | Any cloud model through the router | optional remote inference, teacher | unknown until a provider is chosen | Is any cloud provider allowed to receive scrubbed terminal text (D-TEACHER T1 to T4)? | |

The full teacher checklist (seven questions) and the GPU checklist (six questions) are already written in
[`evals/flywheel/DECISIONS.md`](../evals/flywheel/DECISIONS.md); send those as they are.

## 4. Machines

| # | Question | Why | Answer / by / date |
|---|---|---|---|
| H1 | Which machine is "the agreed lab hardware" for latency? The only lab machine the repo records a run on is `dh2026pc15` (RTX 4080, 16 GB), used for the 5 Nov Model 1 runs. | `runtime/eval/latency_target.json` cannot be set without a machine; KAN-52 cannot close without it | |
| H2 | May the dev event XML be copied to that machine? | KAN-52's quality check reads it | |
| H3 | Is a GPU available for a few **hours** of LoRA training (D-GPU)? | KAN-65, KAN-68. The ask is hours, not weeks ([flywheel design](KAN-12-flywheel.md), section 8) | |
| H4 | Is there a Hugging Face account to push an adapter to, or do weights stay local (D-GPU G6)? | a candidate without a weights location is not eligible (selection rule S1) | |

## 5. A message that can be sent as it is

> Hi — we are at our feature cutoff and four of our remaining tickets wait on one thing: written confirmation of
> what we may use. Could you answer the attached table (recordings R1 to R7, models M1 to M7, machines H1 to H4)?
> A yes/no per cell is enough. The three that unblock the most are: (1) may we evaluate on, and train on, the 28
> earlier recordings after scrubbing; (2) can you share more recordings of repeated tasks; (3) which machine should
> our latency numbers be measured on. Until we hear back we use only the 19 labelled events and synthetic sessions,
> and keep all real session text off personal machines.

## 6. When an answer arrives

1. Write it in the table above with who answered, the date, and where it is recorded.
2. Update the rows it settles: `evals/flywheel/DECISIONS.md` (D-DATA, D-TEACHER, D-GPU), `data/samples/README.md`
   (where real data lives), the system card section 4.1 consent column, `runtime/eval/latency_target.json` (`hardware`).
3. Tell the owners of the tickets in section 1.
