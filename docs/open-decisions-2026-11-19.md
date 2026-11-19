# Open decisions, 19 Nov 2026: what people must settle before the last 8 tickets can close

Written 19 Nov 2026 by an agent (Claude) for Danny. **Nothing on this page is decided, and nothing here changes
behaviour.** It collects, in one place, every decision the remaining open tickets wait on, with the options the repo
already records and a suggestion for each. A suggestion is the agent's reading of the evidence; it is not a team
agreement and must not be copied into `evals/rules.json`, `runtime/eval/latency_target.json` or
`evals/flywheel/DECISIONS.md` as if it were one. Those files only take a value with a named person and a date
([pass rules](KAN-11-pass-rules.md) section 4; `DECISIONS.md`: "an agent never fills the `chosen` column").

Open tickets on 19 Nov (Jira): KAN-40, KAN-48, KAN-52, KAN-65, KAN-68, KAN-101, KAN-105, KAN-118.
Decisions that need the mentors are in the [KAN-101 access request](KAN-101-access-request.md); this page is the rest:
what the team can settle on its own, in one meeting.

## 1. The meeting, in order

Each row can be settled without any new data. "Before results?" says whether a value chosen now is still chosen
before the result it governs has been seen, which is the test this project applies to every threshold (D1 to D3).

| # | Decision | Who decides | Options on record | Suggestion | Before results? | Where it is written when decided | Unblocks |
|---|---|---|---|---|---|---|---|
| 1 | `tags.mean_macro_f1.margin`: how far Model 1 must beat the rule tagger | Jack + Richelle (KAN-64 sign-off) | 0.10, proposed 5 Nov in `understanding/tagging/data/pass_rule_v1.json`; anything smaller is inside the noise of 9 dev labels ([flywheel design](KAN-12-flywheel.md) section 6.2) | **0.10** | Yes for the held-out claim: no run on the larger test set exists. The 2-session provisional result (+0.352) has been seen; 0.10 was recorded the same day (5 Nov) and its stated reason is the system card's 10 to 20 point detection limit, not that result | `evals/rules.json` `parameters`, with `agreed_on` and `agreed_by`; then `pass_rule_v1.json` `"status": "agreed"` | KAN-40 step 1, KAN-68 gate, KAN-52 quality check |
| 2 | `tags.field_macro_f1.margin`: the per-field guard | Jack + Richelle | any value; `rules.json` says 0 is legitimate if agreed ("no field below the floor") | **0** — the guard's job is to stop one field collapsing behind a good mean; one label flip moves a single field by 0.1 to 0.5, so a positive per-field margin would be decided by noise | Yes: no candidate has a dev result that counts | same file | KAN-68 gate |
| 3 | `same_task.precision.min` | Jack (already decided: D3, 16 Nov) | 0.90, on at least 20 *same* pairs | **Record it.** D3 is final but the slot in `rules.json` is still unset, so the file and the decisions page disagree. The 20-pair minimum is not a field in that slot; keep it in the rule's text | Yes (written 5 Nov, KAN-45) | `evals/rules.json`, `agreed_on` 2026-11-16, `agreed_by` Jack Le | consistency only; KAN-48 still needs the recordings |
| 4 | `mistake`: score the 8-value cause enum, or none / not-none? | Richelle + Jack | enum (what `understanding/tagging/score.py` does today, and what every committed number used); binary (the reference scorer) | **Enum.** Every recorded score, the floor and the 0.10 proposal were computed on it; switching now changes the meaning of numbers already reported | n/a | `rules.json` `decisions_required` → `resolved` | rules freeze |
| 5 | Dev set is 9 events: widen before freezing, or freeze with the limit stated? | Group 2 + Group 4 | widen (needs KAN-101 and labelling); freeze now with the limitation and an interval beside each number | **Freeze with the limit stated.** Widening waits on the mentors and the freeze date is 24 Nov; `evals/FREEZE.md` section 5 already carries the caveat that must travel with the number | n/a | same | rules freeze |
| 6 | Which scorer is "the benchmark"? | Jack + Richelle + Phuc | the split already proposed in `rules.json` (`tagging/score.py` for tags, `evals/bench` for the rest) | **Confirm the proposal as written** | n/a | same (`status` is "proposed, needs confirmation") | rules freeze |
| 7 | `model0.*` margins and the WindowDiff unit | Jack | set margins; or take the two `model0` rules out of gating for `rules-v1` | **No number suggested.** No Model 0 floor and no boundary F1 has ever been measured here, so there is nothing to reason from. If no floor run exists by the freeze, the honest options are: leave the file unfrozen, or publish `rules-v1` with the Model 0 rules reported and not gated, saying so | — | `rules.json` | rules freeze |
| 8 | `streaming.mean_macro_f1.max_drop` (KAN-44) | Jack, with Richelle | none recorded anywhere | **No number suggested**, for the same reason: no streaming run against a real Model 1 exists. Same two options as row 7 | — | `rules.json` | rules freeze |
| 9 | Latency target: the number, and the machine it applies to | Jack (owner), with Danny as epic owner and the mentors (`latency_target.json` `how_to_set_this`) | none recorded; see section 2 | **Name the machine first**, then set the number from what live use needs, not from what was measured | Yes for Phi-4 on a lab machine: that has never been timed. No for the Qwen stand-in on the dev Mac | `runtime/eval/latency_target.json` | KAN-52 |
| 10 | Second labeller for the pilot | any teammate | Richelle offered to be labeller A; nobody has taken B | **Someone takes B this week.** About 30 minutes; it is the only open ticket that needs nothing from outside the team | n/a | KAN-105 comment | KAN-105 |
| 11 | Is "built and tested on fixtures; real run not done" the final wording for KAN-40, KAN-48, KAN-52, KAN-68? | the team | close with that wording as a known limitation; or keep open past the cutoff | **The team's call, and it should be made explicitly.** Richelle's note on KAN-40 and D3 on KAN-48 both say not to close on a provisional or partial result, so closing needs the owners' agreement, not a tidy-up | n/a | [decisions page](decisions-2026-11-16.md), a new row | the four tickets, and their epics |

Rows 1 to 6 are enough to let Jack freeze `evals/rules.json` for the tag rules if rows 7 and 8 are settled either way.
The floor slots (`floor.*.source`, `floor.measured_on`) are not decisions: they are a recorded run on real data, which
waits on KAN-101.

## 2. The latency target (row 9), in more detail

What exists: the definition (`p95_per_event_ms`: one Model 1 annotation of one event, end to end through the
router), the harness, and one measurement that cannot be the basis for a target —
`runtime/eval/results/quant_jack-dev-mac-m5pro_20261118.json`: a 0.5B stand-in on a laptop CPU that was swapping,
p50 11 to 13 s, p95 about 95 s, the p95 being one 8k-token prompt.

Why no number is suggested here: a target picked by looking at those figures would be a target fitted to a result,
on the wrong model and the wrong machine. What can be settled now, in this order:

1. **The machine.** Candidates on record: `dh2026pc15` (RTX 4080, 16 GB; the only lab machine with a recorded run),
   the mentors' CPU box, a rented GPU. This is question H1 in the access request.
2. **What the number must protect.** The epic says live annotation (KAN-6). Two ways to state that as a number:
   (a) *keeps up with a session*: p95 per event at or under the typical gap between events in real recordings, which
   can be read from the recordings once KAN-101 allows it; (b) *a fixed budget* the mentors name for their use.
   Either is written before Phi-4 is timed on the chosen machine, so either is an honest target.
3. **Then the run.** `python eval/quant_eval.py ...` from `runtime/` ([handover](../runtime/HANDOVER.md) section 11)
   with the target set, on that machine, with a Phi-4 F16 file it can hold.

## 3. What does not need a decision

Built since the 16 Nov decisions page, so these are no longer waiting on anyone to write code:

| Ticket | Tool that now exists | What a person still does |
|---|---|---|
| KAN-118 | `python -m evals.flywheel.freeze` — readiness report, `--write`, `--verify` ([`evals/FREEZE.md`](../evals/FREEZE.md)) | run `--write` on 24 Nov on a clean tree; with no candidate, `--write --record-no-candidate` records that outcome; create the tag; own the final audit |
| KAN-52 | `runtime/eval/quant_eval.py`, one command per machine | set the target (row 9), run it on the named machine |
| KAN-68 | `python -m evals.flywheel.select_candidate` | GPU runs first (KAN-65) |
| KAN-105 | `python -m tagging.data.pilot_packet` / `pilot_agreement` | two people label (row 10) |
| KAN-40 | `python -m tagging.compare` | rows 1, 4, 5; then labels |
