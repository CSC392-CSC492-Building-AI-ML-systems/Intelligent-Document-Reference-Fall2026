# KAN-10 · AI voice interviewer ("why did you do that?")

**Status:** design proposed 2026-11-05 by [KAN-57](https://alexsworkspace-43428909.atlassian.net/browse/KAN-57).
Acceptance tests A1–A8 are written down below but **not yet agreed**: sign-off is owed by Danny (`runtime/`
owner), Nathan (KAN-101, mock sessions) and Richelle (tags). No code implements them yet — that is KAN-58.
Real consented clips do not exist and cannot exist in this repository (§5, §8).

**Jira:** epic KAN-10 · KAN-57 design + fixtures (this doc) · KAN-58 questions and typed answers ·
KAN-59 Whisper · KAN-60 integration and handover · consumers: KAN-80 (post-mortems quote answers), KAN-105.
**Code:** [`runtime/interview/`](../runtime/interview) · **Fixtures:**
[`data/samples/interview/`](../data/samples/interview) · **Reference:** `phintruong/CSC398`
`docs/design/interviewer.md`, `interview/core.py`, `postmortem/core.py` (branch `kan-102-event-schema`).

## 1. Goal

A recording shows *what* somebody typed. A learner needs *why*: what they expected when it broke, and how they
worked out the fix. Only the person who did the work knows that, so we ask them — briefly, about a few moments,
live or straight after the session — and attach each answer to the event it is about so that every downstream
artifact can quote it with a citation.

Not a chatbot, not an evaluation: at most five short questions, templates by default, never a question about a
moment that already has an answer.

## 2. Which moments we ask about

A **chain** is one incident: a failed step, the steps that follow it under the same goal or the same retried
command, and the step that finally succeeds. Chains are found the same way the post-mortems find them
(reference `postmortem.find_chains`), so a session has one set of chains and two tools that agree about it.

| Kind | `role` | Which step | Question template |
|---|---|---|---|
| `mistake` | `mistake` | the root of the chain (the first failed command, or the mistaken edit) | "When you ran `X`, what did you expect to happen, and why do you think it failed?" / "When you made the edit to `f`, what were you trying to change, and what did you miss?" |
| `discovery` | `diagnostic` | the first later step that succeeded and only looked around (`ls`, `grep`, `journalctl`, `git status`, …) | "After `X` failed, you ran `Y`. What were you looking for?" |
| `discovery` | `fix` | the first later step that succeeded and changed state (any `file_edit`, or a command not on the read-only list) | "How did you figure out that `Z` was the fix?" |

Rules, all of them checkable:

- **At most `--max` questions, default 5.** Order: chains by the timestamp of their root failure, and within a
  chain `mistake` → `diagnostic` → `fix`. ("Most important first" is read as "earliest unresolved failure
  first"; a real importance ranking is an open question, §8.)
- **Never re-asked.** A target that already has an `explanation` is skipped, so running the interviewer twice
  asks only what is still missing.
- **No failures, no questions.** A session with no `mistake` tag and no non-zero exit code yields zero
  questions; asking about every step would be noise.
- **Never a secret.** A step whose tags intersect `SECRET_TAGS` (`secret`, `password`, `passwordPrompt`,
  `passwordAgain` — Group 6's set in `knowledge/search/records.py`) is not a target and its text never appears
  in a question. In the mock data this is `evt_pg_03`.
- **Unresolved chains are still asked about.** The `docs_build` session ends with the build still failing; the
  mistake and diagnostic questions are the most valuable ones there, so a missing fix step is not a reason to
  skip the chain.

Worked example, `data/samples/mock_events/sessions/nginx.json` (this is acceptance test A1):

| # | Target | Kind / role | Why |
|---|---|---|---|
| q1 | `evt_nginx_04` | mistake | root of chain 1 (`sudo nginx -t`, exit 1, certificate path typo) |
| q2 | `evt_nginx_05` | discovery / diagnostic | `ls /etc/ssl/certs …` piped into `grep` — read-only |
| q3 | `evt_nginx_06` | discovery / fix | `file_edit` of the vhost — state-changing |
| q4 | `evt_nginx_08` | mistake | root of chain 2 (`systemctl restart`, exit 1, log dir owner) |
| q5 | `evt_nginx_09` | discovery / diagnostic | `journalctl` — read-only |
| — | `evt_nginx_10` | discovery / fix | sixth candidate; dropped by `--max 5`, included at `--max 6` |

## 3. Inputs and outputs

### Input: one step model, two adapters

The interviewer never reads a session file format directly. It consumes `Step` objects
(`id`, `evidence_id`, `kind`, `label`, `goal`, `failed`, `read_only`, `t`) built by an adapter:

| Adapter | Source | State |
|---|---|---|
| `from_mock_events` | Group 6's mock format (`data/samples/mock_events/README.md`): `tags`, `notes`, `goal_path`, `exit_code` | the one that exists; `failed` = `mistake` tag or `exit_code` not in `(0, None, 130)`, matching `knowledge/sessions/mock.py` `Event.is_mistake` rather than inventing a third notion of "failed" |
| `from_schema_v1` | KAN-102 `contracts/events.py` `command` / `file_edit` / `annotation` events | a `NotImplementedError` stub in KAN-58 until KAN-102 is ported into autodocs (decision D1) |

So the question logic is written once and the schema decision stays outside it. Two adapter details that bit
during this design and that KAN-58 must handle: the mock sessions use `sudo -u postgres psql …`, whose
"command head" is not simply the first word, and a `file_edit` has no exit code, so `failed` for an edit comes
from its tags only.

### Output: an `explanation` record, never an edit

An answer is a record **attached to** an event; nothing is ever edited in place. The field set is exactly
schema v1's `explanation` event (reference `contracts/events.py`, adopted as decision D1):

```json
{"type": "explanation", "id": "e1", "target": "evt_nginx_04",
 "question": "When you ran `sudo nginx -t`, what did you expect to happen, and why do you think it failed?",
 "answer": "I expected it to just say the syntax was fine …",
 "source": "typed", "author": "author_a", "t_created": "2026-11-05T00:00:00+00:00", "confidence": 0.78}
```

`source` is `typed` or `voice`; `confidence` is present for `voice` only; `author` is a handle
(`^[A-Za-z0-9_.-]{1,40}$`), never a full name. **KAN-102 must carry this event type unchanged** — it already
does in the reference — and `runtime/interview/fixtures.py::to_explanation` produces it today, checked against
the reference validator the moment `contracts/events.py` lands in autodocs.

**Where it is stored.** autodocs has no session-file writer yet, so answers go to an append-only sidecar
`<session_id>.explanations.jsonl` under `~/.autodocs/interview/` (mode `0700`, overridable with `--data-dir`
/ `AUTODOCS_INTERVIEW_DIR`). Each line is byte-identical to a schema-v1 `explanation` event, so when the
capture pipeline writes real session files, "merge the answers in" is a concatenation. Nothing is ever written
into `data/samples/mock_events/` (Nathan's, read-only) or anywhere else in the repository.

### Model use

The only chat-model call in the whole epic is **optional question rephrasing**, off by default
(`--rephrase`). It goes through `RouterClient().chat(..., task="other", local_only=True)` as
`runtime/README.md` requires, and its output is kept only if it is still one question, ≤30 words, with no `#`;
otherwise the template is used. Whisper is not a chat call and is marked `# router-exempt: speech-to-text,
not a chat call`. Embeddings and the Model 0 classifier are not used here at all.

## 4. The voice path (KAN-59)

```
clip.wav (local, consented) ─► transcribe()  [faster-whisper, CPU, no network]
                            ─► Transcript{text, language, confidence, segments}
                            ─► Scrubber.scrub(text)
                            ─► explanation{source: "voice", confidence}  ─► sidecar
                                                                          └─► post-mortem quote (KAN-80)
```

Requirements this design places on KAN-59: **local, CPU, no network at run time** (the model is downloaded
once and then loaded with `local_files_only=True`); the engine and weights must be open-source-licensed, with
the choice between `faster-whisper` and `whisper.cpp` left to that ticket; a scalar `confidence` in the record
and the per-segment numbers only in a local transcript file; audio is read from a path the user gives and is
never copied into the repository tree. Microphone capture is out of scope — the operator records with
`sox`/`arecord` and the interviewer picks the file up.

## 5. Privacy, consent, and what a real consented clip must carry

**Scrubbing.** Every answer is scrubbed before it is stored, through the `Scrubber` protocol in
`runtime/model_router/scrub.py` (`scrub(text) -> str`, Danny/KAN-9). That is the only text-level scrubber the
repository has: KAN-34's detector (`capture/scrubbing/scrubber.py`, Phuc) is better — it finds internal
hostnames and learned identities — but its entry points are `scrub_events` / `scrub_cast` over asciinema event
lists, with no plain-text function. **Decision:** use the router's protocol now and swap in KAN-34's
implementation behind the same protocol as soon as it exposes a text API. Two consequences, measured against
the fixtures on 2026-11-05 and recorded in `data/samples/interview/README.md`:

- removed today: IPs, emails, URL credentials, bearer tokens, `KEY=value` secret assignments, `PASSWORD 'x'`;
- **not** removed today: a bare internal hostname (`edge-01.internal`) and a bare username (`deployer`). The
  fixtures plant both as `expect.known_gap` so the gap is visible and the test flips when it closes.

The placeholder formats also differ (`[REDACTED:ip]` here, `<HOST_1>` in KAN-34 and the reference), so the
reference's "placeholder numbering continues after the recording's own placeholders" cannot be honoured until
a `<KIND_n>` scrubber with a mapping is available. Until then an answer's placeholders do not line up with the
recording's — a known, documented limitation, not a silent one.

**Audio and transcripts.** No audio in git, ever, in any format, scrubbed or not. Real clips live only on the
capture machine under `~/.autodocs/interview/audio/` (proposal, to confirm with the mentors); real transcripts
go under `data/private/interview/` (gitignored). The root `.gitignore` already blocks the audio extensions;
the rule is the point, not the mechanism, and `runtime/interview/fixtures.py` additionally fails if any audio
file appears under `data/`.

**Consent record.** One JSON file per clip, outside git, at `~/.autodocs/interview/consent/<clip_id>.json`.
A clip with no consent record is not usable — KAN-59's `--consent-dir` refuses or marks the answer unverified.
This is the format, which is also what `data/samples/interview/consent/*.json` pins (filled in for clips that
do not exist):

| Field | Required | What a *real* consented clip must carry |
|---|---|---|
| `record_version` | yes | `1` |
| `clip_id` | yes | Stable id, also the audio filename stem. Not derived from a person's name |
| `session_id` | yes | The session the clip is about |
| `speaker_handle` | yes | A handle, never a real name; the same handle goes in `explanation.author` |
| `recorded_at` | yes | ISO 8601, when the audio was recorded |
| `recorded_by` | yes | Handle of the person who did the recording and took the consent |
| `consent.term` | yes | A word from the agreed consent vocabulary — **which does not exist yet** (§8). Fail-closed: only `synthetic` may be written down today |
| `consent.vocabulary`, `consent.vocabulary_version` | yes | Which document and version defines that word. `null` only for synthetic records |
| `consent.scope` | yes | What the speaker agreed to: teaching material, public release, model training, quoting verbatim — each separately |
| `consent.evidence` | yes | Where the consent itself is recorded (signed form, recorded statement). Never the consent text in this file |
| `license` | yes | The licence the clip and its transcript are usable under |
| `storage_path` | yes | Absolute path on the capture machine. Never inside the repository |
| `audio_present` | yes | Always `false` in anything committed |
| `sha256` | yes | Of the audio file, so a transcript can be tied to the clip it came from |
| `duration_s`, `language` | yes | For costing transcription and choosing the model |
| `redaction_version` | yes | Which scrubber version processed the transcript, so a re-scrub can be detected |

**Fixtures.** `data/samples/interview/` holds synthetic text and metadata only: four transcript fixtures (one
per mock session, 19 invented answers) and two consent records for clips that do not exist. Nobody said any
of those sentences. Format, field table and the planted-secret list are in that folder's README.

## 6. Acceptance tests

Proposed for sign-off; **none is agreed yet** (§8). Each row names the ticket that implements it.

| # | Check | Implemented in | State |
|---|---|---|---|
| A1 | On `nginx.json` with `--max 5`, the questions target exactly `evt_nginx_04`, `evt_nginx_05`, `evt_nginx_06`, `evt_nginx_08`, `evt_nginx_09`, in that order, with the kinds in §2; the chain roots are the two `mistake` entries in `answer_key.json["how_did_i_fix"]` | KAN-58 | not started |
| A2 | A session with no `mistake` tag and no non-zero exit code yields zero questions | KAN-58 | not started |
| A3 | Never more than `--max` (default 5) questions; the order is the one in §2 | KAN-58 | not started |
| A4 | A target that already has an `explanation` is not asked again; a second run asks only what is left | KAN-58 | not started |
| A5 | A stored answer containing a planted IP, email or quoted password is scrubbed: the raw value is absent from the stored record and from stdout and logs | KAN-58 | **fixture half done** (KAN-57 plants the values and checks the scrubber removes them; the two known gaps in §5 are excluded and documented) |
| A6 | `evt_pg_03` (secret-tagged) is never a target, and `example-password` never appears in a question, a record or any output | KAN-58 | **fixture half done** (KAN-57 asserts no fixture targets it and the secret text is nowhere in `data/samples/interview/`) |
| A7 | A WAV generated at test time transcribes to an `explanation` with `source: "voice"` and a `confidence`; no audio file is written inside the repository | KAN-59 | not started; skipped with a KAN-59 reason today |
| A8 | A real session round-trips: questions → spoken answer → stored explanation → quoted in the post-mortem with a citation | KAN-60 | blocked on KAN-101 (real clips) and KAN-80 (post-mortems in autodocs) |

Everything A1–A6 needs exists today (mock sessions + fixtures + the router's scrubber). A7 needs Whisper, A8
needs real consented audio; both must **skip with a reason naming their ticket** until then, never fail.

## 7. Plan by sprint

| Ticket | Deliverable | State |
|---|---|---|
| KAN-57 | This design, the synthetic transcript and consent fixtures, `interview/fixtures.py` + its tests, the acceptance list | done except sign-off and real clips (§8) |
| KAN-58 | `steps`, `chains`, `questions`, `store`, CLI; A1–A6 | next (wave 1) |
| KAN-59 | `transcribe.py`, optional-dependency file, `--audio` / `run --audio-dir`; A7 | wave 3 |
| KAN-60 | Offline integration tests over all four sessions, the real-session run, handover section; A8 | wave 3, partly blocked |

## 8. Open questions and blockers

1. **The consent and licence vocabulary does not exist** (owner: KAN-116 / KAN-28, Nathan). Nothing may be
   written into a `consent.term` until it does, so the validator accepts `synthetic` only and refuses every
   other word with that reason. Blocker filed 2026-11-05.
2. **No consented clips, and none can exist here** (owner: KAN-101, Nathan). The Jira clause "consented audio
   clips … exist to build against" cannot be met inside the repository: audio of a real person is not
   committable. It is met as *format + fixtures + a recorded request*; the clips themselves are a KAN-101
   deliverable that KAN-59/KAN-60 consume. Still needed from the mentors: which labelling-session audio may be
   used, under which consent wording, and where the files may live. Blocker filed 2026-11-05.
3. **A1–A8 are not signed off.** This phase is local-only — no Jira, no chat, no PR — so the agreement that
   KAN-57's "an acceptance test is agreed" asks for could not be obtained. Blocker filed 2026-11-05.
4. **KAN-34's scrubber has no plain-text entry point** (§5), so A5 covers IPs, emails and quoted secrets but
   not bare internal hostnames or usernames. Blocker filed 2026-11-05.
5. **"Most important first" is defined as "earliest failure first."** If the team wants real importance
   ranking (chain length? an unresolved chain first? a `mistake` with a `successFailure` tag first?), say so
   and A1/A3 change with it.
6. **One answer per target** is assumed (a second answer for the same event is a new record, and the latest
   wins). If the team wants a conversation — follow-up questions on the same event — the record needs a
   `parent` field and KAN-102 has to carry it.
7. **Whisper engine and licence** are deliberately left to KAN-59; this design requires only "local, CPU, no
   network, open-source licence".

## 9. Differences from the reference implementation, on purpose

The question kinds, the templates, the `explanation` field set and the chain definition are taken from the
reference so that KAN-58 is a port and not a redesign. Three things differ because autodocs differs:

- **Input.** The reference reads schema-v1 JSONL directly; here a step adapter sits in front, because the only
  session data in autodocs is Group 6's mock format and KAN-102 is not ported yet.
- **Storage.** The reference appends the `explanation` to the session file; here it goes to a sidecar outside
  the repository, because autodocs has no session-file writer and the mock sessions are read-only.
- **Scrubbing.** The reference has one scrubber with `<KIND_n>` placeholders and a continuing map; autodocs has
  two partial ones, and this design names which to use and what that costs (§5).
