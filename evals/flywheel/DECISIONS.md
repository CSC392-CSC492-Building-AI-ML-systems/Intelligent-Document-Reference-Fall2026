# Flywheel decisions (KAN-12)

Dated record of the decisions this epic needs from people. One row per decision, newest edit last.
Design: [`docs/KAN-12-flywheel.md`](../../docs/KAN-12-flywheel.md).

**Rules for this file.** A row is only `decided` when it names **who** decided, **when**, and **where the evidence
is** (a Jira comment URL, a chat permalink, an email). An agent never fills the `chosen` column — it fills options,
evidence and the question. "No answer yet" is written as `pending`, never as a default. Where a number is needed and
nobody has set it, it stays `UNSET` with the ticket that will set it.

| id | Decision | Status | Chosen | Decided by | Date | Evidence |
|---|---|---|---|---|---|---|
| D-API | Where is Jack's old correction API, and does it map onto our correction record? | **decided** | (iii) not recoverable | Jack Le | 2026-11-25 | search table in `docs/KAN-12-flywheel.md` §7.1; KAN-65 closing comment, https://alexsworkspace-43428909.atlassian.net/browse/KAN-65 |
| D-TEACHER | Which teacher model(s) may we use, local or cloud? | **pending** | — | mentors + KAN-116 owner (Nathan) | — | — |
| D-GPU | Which GPU, whose budget, which dates? | **pending** | — | mentors / budget owner (unknown) | — | — |
| D-DATA | Which recordings may feed training? | **decided** | all the recordings the mentors gave us, after scrubbing (R1 to R5 in the KAN-101 access request); never committed | the mentors, relayed by Nathan Nguyen (KAN-101) | 2026-11-25, restated 2026-12-03 | KAN-153 comment, https://alexsworkspace-43428909.atlassian.net/browse/KAN-153; `docs/KAN-101-access-request.md` §2 |
| D-TRAINREC | Is `trainrec-v1` ratified as the KAN-103 training-record format in `pyturtle/autodocs`? | **pending** | — | contracts owners (Groups 1+2) | — | — |
| D-MARGIN | Margin a fine-tune must beat the rule floor by, for KAN-68 selection | **set** (= `evals/rules.json` `tags.mean_macro_f1.margin` 0.10 + `tags.field_macro_f1.margin` 0) | 0.10 mean, 0 per field | Jack Le (KAN-64 sign-off, PR #125; Richelle to confirm) | 2026-11-25 | `evals/rules.json`, `docs/KAN-11-pass-rules.md` §9 |

---

## D-API · the old correction API

Status **decided, 2026-11-25, by Jack Le: (iii) not recoverable.** Evidence: the search table in
`docs/KAN-12-flywheel.md` §7.1 (nothing found anywhere) and the KAN-65 closing comment. The flywheel's correction
source is the KAN-39 review CLI and the KAN-112 screen; no importer is written. The rest of this section is the
record of the search.

Previously: status **pending**. Searched on 2026-11-05 across `pyturtle/autodocs` (all branches), the reference repo, the four
previous-semester course repos, Jack's public GitHub and the local machine; **not found**. The full search table is
in `docs/KAN-12-flywheel.md` §7.1.

**What to send back (any one is enough):** a repo URL + commit, an OpenAPI/Postman file, or a screenshot of the
endpoint list plus one stored record with its field names.

**Then:** `docs/KAN-12-flywheel.md` §7 gets a field-by-field mapping table and this row closes as (i) one-to-one,
(ii) importer needed (`evals/flywheel/import_legacy.py`, a new ticket), or (iii) not recoverable.

**Assumed outcome until answered: (iii).** The flywheel's correction source is the KAN-39 review CLI and the KAN-112
screen. **No other ticket in this epic is blocked by this row.**

---

## D-TEACHER · teacher models

> 2026-11-25: mock runs on 2026-11-25 used a CPU stand-in (Qwen2.5-0.5B), no GPU; this row is still owned by the
> mentors. (KAN-68 mock runs on `data/samples/SYNTHETIC_v2`, decision D13; nothing here was chosen.)

Status **pending**. Needed for KAN-67 only (teacher rationales and distillation). **KAN-66's first SFT run does not
need a teacher** — it fine-tunes on human-corrected labels. Nothing in this epic should wait on this row before
KAN-66 is done.

### What a teacher is used for here
1. **Rationales** — a short explanation next to a label, as extra SFT signal (`output.rationale`, KAN-67).
2. **Distillation labels** — a teacher labels dev events, and a smaller student is trained on them (KAN-67).

### Checklist to answer (each line is decidable; please answer all seven)

| # | Question | Why it matters | Answer |
|---|---|---|---|
| T1 | Local or cloud? | A cloud teacher sends scrubbed event text off-machine and needs KAN-116's permission; a local teacher needs VRAM we may not have. | |
| T2 | If cloud: does KAN-116 permit scrubbed terminal text leaving the machine for task `other`? | Without a yes, `evals/flywheel/rationales.py` must refuse to run. | |
| T3 | If cloud: is `other` added to `CLOUD_TASKS` in `runtime/.env`, and by whom? | The router refuses the call otherwise (`policy.py`: "Cloud approval does not cover task …"). | |
| T4 | Does the provider's terms of service allow **training on model outputs**? | Several forbid it. The mentors' stated mission is licence-clean data (meeting 2 §3). A teacher whose outputs we may not train on is useless here. | |
| T5 | If local: which model, and does it fit the mentors' ≤16B limit (KAN-8 epic text)? | Determines VRAM and therefore D-GPU. | |
| T6 | Who approved, and where is it written? | This row cannot close on a verbal nod. | |
| T7 | May the teacher's identity and version be published in `evals/results/flywheel/*.json` and the final paper? | Reproducibility; also a licence question for some providers. | |

### Candidates to put in front of the mentors

Licences below are marked **unverified**: no agent fetched a model card or a terms-of-service page for this file.
Whoever closes this row must paste the licence text or URL into the Evidence column.

| Candidate | Local/cloud | Size | Licence | Fits ≤16B? | Notes |
|---|---|---|---|---|---|
| Qwen2.5-7B-Instruct | local | 7B | **unverified** — read the model card | yes | Smallest candidate that is plausibly a useful teacher for an 8B-class student. |
| Qwen2.5-14B-Instruct | local | 14B | **unverified** | yes, at the limit | Needs ~28GB VRAM at bf16, or quantisation. Depends on D-GPU. |
| Phi-4 | local | ~14B | **unverified** | yes | Previous semester used Phi-4 for Model 0 (`AutoDocs-Winter2026`), so there is in-team experience. |
| a cloud frontier model via the router, `task="other"` | cloud | — | **unverified**, and T4 is the blocking question | n/a | Only path is `RouterClient().chat(..., task="other")`. Requires T2, T3, T4 all yes. |

**Default if no answer arrives:** KAN-67's rationale and distillation rows are recorded as
`status: "blocked-no-teacher"` in `evals/results/flywheel/`, and the experiment matrix runs SFT and DPO only. That is
a smaller matrix, honestly labelled — not a substitute teacher.

---

## D-GPU · GPU time

> 2026-11-25: mock runs on 2026-11-25 used a CPU stand-in (Qwen2.5-0.5B), no GPU; this row is still owned by the
> mentors. (The KAN-68 SFT/DPO smoke runs on the mock corpus ran on the dev Mac's CPU with the 135M smoke model.)

Status **pending**. No provider, no account, no budget owner and no dates exist as of 2026-11-05. The original
Sprint-1 booking (due 2026-10-15) did not happen.

### Checklist to answer (please answer all six)

| # | Question | Answer |
|---|---|---|
| G1 | Which provider? (see options below) | |
| G2 | Who holds the account, and who pays? | |
| G3 | What is the budget ceiling, in dollars or in GPU-hours? | |
| G4 | Which dates are booked for the KAN-66 run, and which for the KAN-67 matrix? | |
| G5 | Who is the named owner responsible for not overspending it? | |
| G6 | Is a Hugging Face account available to push adapters to (`HF_TOKEN`), or do weights stay local? | |

### Options, with the evidence behind each

| # | Option | Evidence it works for this project | What it costs us | Risk |
|---|---|---|---|---|
| 1 | **Google Colab Pro (A100)** | `educational-AI-agent` README: "an 8B parameter distillation of Deepseek R1, fine-tuned using LoRA, which was trained on an A100 GPU provided by Google Colab." A previous team on this exact course did this. | a subscription, per month | Session timeouts; not scriptable from CI; a run must be re-startable. |
| 2 | **RunPod** | `Autumn2025EducationalAIAgent:runpod/model1/{Dockerfile,handler.py}` — a previous team already containerised Model 1 for RunPod serverless. | per-hour, pay as you go | Needs a card on file; needs G2/G3 answered first. |
| 3 | **A university or mentor-provided machine with an NVIDIA GPU** | none yet — nobody has named such a machine. | nothing, if it exists | May not exist. Ask explicitly rather than assume. |
| 4 | **No GPU: CPU LoRA on a ≤0.5B model** | 17 Nov 2026 CPU smoke run: 135M model, 8 steps, synthetic sessions, ~2.5 min on a laptop CPU ([`../results/flywheel/sft_smoke_cpu.json`](../results/flywheel/sft_smoke_cpu.json)). Proves the plumbing only. | hours of CPU | **This is the honest fallback and it is defensible**, because F7 only asks that the pipeline run end to end and write a scored result (`docs/KAN-12-flywheel.md` §5). It cannot support any quality claim — but neither can 9 dev labels (§6). |
| — | **Not an option: the mentors' Xeon Phi cards.** | meeting 1: llama.cpp port, inference only. | — | Recorded so nobody proposes it again. |

### Sizing, so the ask is proportionate

The dev split has **9 gold labels** and the whole label set is **19** (`docs/KAN-12-flywheel.md` §6). A LoRA run over
a few dozen training records on a ≤8B model is **minutes to low hours** of GPU time, not days. **Ask for hours.**
Spending a large budget here buys nothing that labelling 100 more events would not buy more of; if the two compete,
labels win.

---

## D-DATA · which recordings may feed training

Status **decided** on [KAN-101](https://alexsworkspace-43428909.atlassian.net/browse/KAN-101) (Nathan). The mentors
gave us permission to use all the recordings they gave us, for evaluation and training. Nathan relayed it on
2026-11-25 ([KAN-153 comment](https://alexsworkspace-43428909.atlassian.net/browse/KAN-153)) and restated it on
2026-12-03. The rows it covers are R1 to R5 in [`docs/KAN-101-access-request.md`](../../docs/KAN-101-access-request.md)
§2. The recordings hold typed passwords and host names, so they stay under the git-ignored `data/private/` and are
never committed.

The export gate below is unchanged. A session from these recordings passes it only once it is imported with a consent
and licence value the gate accepts; which value to give them has not been chosen.

**Interim rule before 2026-12-03 (recorded 2026-11-05):** the flywheel could export from **only**

1. `understanding/tagging/data/labels_v1.jsonl` on `origin/KAN-38-dev-tuning` — 19 labels, permission recorded in
   PR #7's body as *"provisional until KAN-101 confirms"*; and
2. **synthetic** sessions (`provenance.consent == "synthetic"`).

Everything else is skipped by the export's consent/licence gate (F4) with the reason printed and no content. The gate
is the enforcement, not this paragraph: `consent ∈ {recorded-by-owner, consented, synthetic}` and licence not in
`{"", none, all-rights-reserved, proprietary, unknown}`.

---

## D-TRAINREC · the training-record format

Status **pending**. Decision **D1** adopts the reference's event schema v1, and `trainrec-v1`
(`phintruong/CSC398@kan-102-event-schema:trainrec/core.py`) is the candidate record format the flywheel is written
against. **KAN-103 is "In Review" on the strength of the reference repo only; `contracts/README.md` in
`pyturtle/autodocs` still lists it as pending.** Nothing in this epic claims it is agreed. If it lands differently,
`evals/flywheel/records.py` and acceptance clause F1 change; F2–F8 do not.

---

## D-MARGIN · selection margin

`UNSET`. **This row is the same number as `evals/rules.json` `tags.mean_macro_f1.margin` (mean) and
`tags.field_macro_f1.margin` (per field), not a second one** (2026-11-18, KAN-68). The selection rule
(`docs/KAN-12-flywheel.md` section 14, `selection-v1`) was written before any counting run was scored and reads the
margins from `rules.json`, which KAN-64 signs off and freezes; record the agreed value there, with `agreed_on` and
`agreed_by`, and mark this row decided with a pointer to it. Input for
whoever sets it: a single dev label flip moves `mistake` macro-F1 by between **0.097 and 0.50**
(`docs/KAN-12-flywheel.md` §6.2). A margin smaller than ~0.10 is not measurable on the current dev split, so a rule
with a 0.02 margin would be selecting on noise.
