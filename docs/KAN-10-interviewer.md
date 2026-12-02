# The "why?" interviewer (2.1.28)

Jira: epic [KAN-10](https://alexsworkspace-43428909.atlassian.net/browse/KAN-10) · design and fixtures KAN-57 · questions and typed answers [KAN-58](https://alexsworkspace-43428909.atlassian.net/browse/KAN-58) · Whisper [KAN-59](https://alexsworkspace-43428909.atlassian.net/browse/KAN-59) · integration [KAN-60](https://alexsworkspace-43428909.atlassian.net/browse/KAN-60) · one implementation [KAN-141](https://alexsworkspace-43428909.atlassian.net/browse/KAN-141)
Code: [`understanding/interview/`](../understanding/interview) · Fixtures: [`data/samples/interview/`](../data/samples/interview)
Tests: [`test_interview_acceptance.py`](../understanding/interview/tests/test_interview_acceptance.py) (A1–A8), [`test_interview_integration.py`](../understanding/interview/tests/test_interview_integration.py) (I1–I5), [`test_transcribe.py`](../understanding/interview/tests/test_transcribe.py), [`test_interview.py`](../understanding/interview/tests/test_interview.py), [`test_interview_fixtures.py`](../understanding/interview/tests/test_interview_fixtures.py) · Handover: [`runtime/HANDOVER.md` §10](../runtime/HANDOVER.md#10-voice-interviewer-kan-10)

This is the one design doc for the interviewer. Until KAN-141 there were two: this one (written with the code, PR #32) and `KAN-10-voice-interviewer.md` (written with the fixtures, PR #40, before schema v1 and the capture scrubber were on `main`). That file is now a pointer here. Where they disagreed, this doc describes what the code does, and the differences are listed at the end.

## Why

A recording shows *what* someone typed. A learner gets most from *why*: what they expected when it broke, and how they worked out the fix. Only the person who did the work can say that, so we ask them, briefly, about a few moments. It isn't a chatbot or an evaluation: at most five short questions, templates by default, and never a question about a moment that already has an answer.

## Which moments

For each incident chain (the same chains as the post-mortems, `artifacts.postmortem.find_chains`):

| Kind | Step | Question template |
|---|---|---|
| mistake | the root cause (a failed command or a mistaken edit) | "When you ran `X`, what did you expect to happen, and why do you think it failed?" / "When you made the edit to `f`, what were you trying to change, and what did you miss?" |
| discovery | the first diagnostic after the failure (a read-only step: `ls`, `grep`, `journalctl`, `git status`, …) | "After `X` failed, you ran `Y`. What were you looking for?" |
| discovery | the first state-changing fix (any edit, or a command not on the read-only list) | "How did you figure out that `Z` was the fix?" |

Rules, all checked by the acceptance tests below:

* **At most `--max` questions, default 5.** Chains in order of their root failure, and inside a chain mistake, then diagnostic, then fix. "Most important first" means "earliest failure first" for now.
* **Never asked twice.** A target that already has an `explanation` is skipped, so a second run asks only what's left.
* **No failures, no questions.** Asking about every step would be noise.
* **Never a secret.** A step whose annotation lists `secrets` (a password prompt or a credential in the output) is never a target, and a question about the step after it says "the step before it" instead of quoting the command.
* **Unresolved chains are still asked about.** A chain with no fix still gets its mistake and diagnostic questions.

An optional model can rephrase a question through the runtime interface. The rephrasing is kept only if it is still a single question of 30 words or fewer with no `#`; otherwise the template is used.

Worked example, `data/samples/mock_events/sessions/nginx.json` (acceptance test A1):

| # | Target | Kind | Why |
|---|---|---|---|
| q1 | `evt_nginx_04` | mistake | root of chain 1 (`sudo nginx -t`, exit 1, certificate path typo) |
| q2 | `evt_nginx_05` | discovery | `ls /etc/ssl/certs …` piped into `grep`, read-only |
| q3 | `evt_nginx_06` | discovery | edit of the vhost, state-changing |
| q4 | `evt_nginx_08` | mistake | root of chain 2 (`systemctl restart`, exit 1, log dir owner) |
| q5 | `evt_nginx_09` | discovery | `journalctl`, read-only |
| — | `evt_nginx_10` | discovery | sixth candidate, dropped by `--max 5` |

## Input

The interviewer reads schema-v1 sessions (`contracts/events.py`). Group 6's mock sessions, which the fixtures and A1–A6 are written against, are converted by `understanding.interview.mock.from_mock` (the reverse of `contracts/group6.py`): each event gets an annotation whose goal is the last entry of `goal_path`, a `mistake` tag or non-zero exit code makes it a failure, and a `secret` tag becomes `secrets: ["credential_in_output"]`. Event ids are kept, so the answer key still names the same events.

## Answers

```bash
python -m understanding.interview questions session.events.jsonl [--max 5] [--json]
python -m understanding.interview answer session.events.jsonl --target f5 --question "..." --text "..." --author phuc
```

An answer is an `explanation` event (schema v1), appended to the session file: `target`, `question`, `answer`, `source` (`typed`, or `voice` with the transcription `confidence`, see below), `author` (a handle matching `^[A-Za-z0-9_.-]{1,40}$`, never a full name) and `t_created`. Nothing is edited in place.

* **Scrubbed before it's stored**, with the capture scrubber (`capture.scrubbing.Scrubber`). The numbering continues after every placeholder already in the session, the recording's and earlier answers' (`PlaceholderMap.after`), so a new host becomes `<HOST_3>`, not a second meaning of `<HOST_1>`, and two answers with different passwords get different placeholders.
* **Post-mortems quote it** under "In the author's words", cited (`[session#e1]`). It passes the same citation guard as everything else.

## Voice (KAN-59)

```
clip.wav (local, consented) -> transcribe() [faster-whisper, CPU, int8, no network]
                            -> text + confidence -> scrub -> answer(..., source="voice", confidence=...)
```

```bash
python -m understanding.interview answer S --target f5 --question "..." --audio clip.wav --author phuc \
    [--model small] [--language en] [--consent-dir DIR] [--keep-transcript DIR] [--min-confidence 0.4]
python -m understanding.interview run S --audio-dir DIR --author phuc [--wait 120]   # one clip per question
python -m understanding.interview transcribe clip.wav [--download]                   # scrubbed text, for a check
```

* **Engine:** `faster-whisper` (MIT) with OpenAI's Whisper weights (MIT), on CPU with int8. It is optional:
  `understanding/requirements-whisper.txt`, in its own venv; no test needs it. Whisper is speech-to-text, not a
  chat call, so it does not go through the router (the import carries `# router-exempt`).
* **No network at run time.** The model loads with `local_files_only=True`. The first run on a machine passes
  `--download` (the `transcribe` command is the easy place); weights go to `$AUTODOCS_WHISPER_MODEL_DIR` or the
  Hugging Face cache. A missing package or model is exit 2 with what to install or download.
* **Confidence** = `mean(exp(avg_logprob))` over the segments that hold speech, clipped to [0, 1]. A segment
  with `no_speech_prob > 0.8` is dropped; if nothing is left (silence, noise, an empty or corrupt file) nothing
  is written and the exit code is 3, so the question is asked again. Below `--min-confidence` (0.4) the answer
  is stored but the output says to check it or record it again.
* **Scrubbed like a typed answer:** the transcript goes through `answer()`, so the capture scrubber runs before
  anything is stored. The `transcribe` command prints scrubbed text only; nothing logs the raw transcript.
* **Never about a secret step.** A spoken answer to a secret-tagged target is refused before the model runs.
* **Consent:** with `--consent-dir`, the clip is used only if `<dir>/<clip_id>.json` exists (clip id = the audio
  file's stem) and its `clip_id`, `session_id` and `speaker_handle` match the clip, the session and `--author`,
  and its `sha256`, when set, matches the file. Without `--consent-dir` nothing is checked: use it for real clips.
* **What is kept:** the `explanation` event, and with `--keep-transcript DIR` a `<clip_id>.transcript.json`
  (mode 0600, folder 0700) holding the stored scrubbed answer and the per-segment timings and scores, never
  the segment text. A `DIR` inside the repository is refused unless it is under the gitignored `data/private/`.
  The audio is read where it is and never copied.
* **`run`** asks the open questions in order and, for each, transcribes `<audio-dir>/<target>.<ext>` (any audio
  format PyAV reads: wav, m4a, aiff, ...), waiting up to `--wait` seconds for it to appear. Clips are named
  after the target, not `q1`, because question numbers shift once some are answered. A missing or unreadable
  clip is skipped and asked again next time.
* **Recording is out of scope:** the operator records with any tool, e.g. `sox -d -r 16000 -c 1 evt_nginx_04.wav`
  or `arecord -f S16_LE -r 16000 evt_nginx_04.wav`.
* **Speed:** `base` took about 6 s wall time for a 5 s clip on an Apple-silicon laptop CPU (including the model
  load); `small` is about real time. Fine for "right after a session", not for a live back-and-forth.
* **Known limits:** spoken values are not written the way the scrubber's rules expect ("ten dot zero dot four"
  is not an IP to a regex), and a password said in prose is not caught (check I2-gap below). Technical words
  are often misheard (`nginx` came back as "in ginks"). Keep a human review step before a transcript is used
  for training. The same `transcribe()` could serve the mentors' labelling-session audio (KAN-101/KAN-105);
  that is not this ticket, but please reuse it rather than writing a second transcriber.

Exit codes: 0 ok · 2 input or usage error (bad target or author, consent mismatch, missing file, Whisper or its
model not installed) · 3 nothing transcribed · 4 the session file could not be written.

## Privacy and consent

* **No audio in git, ever**, in any format, scrubbed or not. Real clips stay on the capture machine (`~/.autodocs/interview/audio/`, to confirm with the mentors); real transcripts go under `data/private/interview/` (gitignored). The fixture checks fail if an audio file appears anywhere under `data/`.
* **Consent record**: one JSON file per clip, outside git, at `~/.autodocs/interview/consent/<clip_id>.json`. A clip with no consent record isn't used. `data/samples/interview/consent/*.json` pins the format, filled in for clips that don't exist:

| Field | What a real consented clip must carry |
|---|---|
| `record_version` | `1` |
| `clip_id` | stable id, also the audio filename stem; not derived from a name |
| `session_id` | the session the clip is about |
| `speaker_handle`, `recorded_by` | handles, never real names; the speaker's handle is also `explanation.author` |
| `recorded_at` | ISO 8601 |
| `consent.term`, `consent.vocabulary`, `consent.vocabulary_version` | a word from the agreed consent vocabulary, which doesn't exist yet. Fail-closed: only `synthetic` may be written today |
| `consent.scope` | what the speaker agreed to: teaching material, public release, model training, quoting verbatim, each separately |
| `consent.evidence` | where the consent itself is recorded (signed form, recorded statement), never its text |
| `license` | the licence the clip and transcript are usable under |
| `storage_path` | absolute path on the capture machine, never inside the repository |
| `audio_present` | always `false` in anything committed |
| `sha256` | of the audio file, to tie a transcript to its clip |
| `duration_s`, `language` | for costing transcription and choosing the model |
| `redaction_version` | which scrubber version processed the transcript, so a re-scrub can be detected |

The synthetic transcripts (four files, one per mock session) and the planted values in them are described in [`data/samples/interview/README.md`](../data/samples/interview/README.md).

## Acceptance tests

All in `understanding/interview/tests/test_interview_acceptance.py`, run by CI with the other pipeline tests (`pipeline-tests.yml`, folder `understanding/interview`).

| # | Check | State |
|---|---|---|
| A1 | On `nginx.json` with `--max 5`, the questions target exactly `evt_nginx_04, 05, 06, 08, 09` in that order, the two mistakes are the answer key's chain roots, and each question is the one the synthetic answer was written to | passes |
| A2 | A session with no mistake tag and no non-zero exit code gets zero questions | passes |
| A3 | Never more than `--max`; a smaller `--max` is a prefix of a larger one; earliest failure first | passes |
| A4 | An answered target is not asked again; a second run asks only what's left | passes |
| A5 | Each planted value (an IP, an internal host, a quoted SQL password) is absent from the stored session file, stdout, stderr and logs after `answer` | IP and host pass. The SQL password (`PASSWORD 'swordfish-fake'` in prose) is a strict expected failure: KAN-145 (PR #67) merged, but its SQL rule counts `PASSWORD '...'` only inside a `CREATE`/`ALTER USER`/`ROLE` or `GRANT` statement, so the same words in prose are kept (checked in KAN-172); the bare username `deployer` is a documented gap |
| A6 | `evt_pg_03` (secret-tagged) is never a target and `example-password` never appears in a question or CLI output, including when that step is made the root of a chain | passes |
| A7 | A voice answer is stored with `source: "voice"` and its `confidence` | passes, including a generated WAV through `answer --audio` (Whisper faked; the real model is in `test_transcribe.py`, skipped without one) |
| A8 | Questions, answer, stored explanation, quoted with a citation in the post-mortem | typed round trip passes; spoken on the mock sessions passes (I4 below); on a real session skips until KAN-101 (consented clips) |

### Integration checks (KAN-60)

`understanding/interview/tests/test_interview_integration.py` drives the command line end to end with a fake
Whisper backend and generated WAVs; `test_transcribe.py` holds the KAN-59 unit tests.

| # | Check | State |
|---|---|---|
| I1 | On each of the four mock sessions, `run --audio-dir` with one clip per question answers every question; the session stays valid and `questions` is then empty. A second run asks only what is left; no clips is exit 3 with nothing written | passes |
| I2 | A planted token and an IP in a spoken answer never reach the session file, stdout, stderr or the kept transcript; `evt_pg_03` is never asked, its clip is never transcribed, and `answer --audio` on it is refused | passes |
| I2-gap | A password said in prose (`The password was example-password`) is not removed by the capture scrubber | strict xfail: it flips when the scrubber learns it |
| I3 | A session file cut mid-line still takes the answer on its own line; a file that is not a session, a missing clip and a corrupt clip are clean errors (exit 2, or skipped and asked again in `run`); a read-only session file is exit 4 | passes |
| I4 | The nginx post-mortem quotes the spoken answer under "In the author's words" with `[s_2026-09-14_nginx#e1]` and passes `check_wording` | passes |
| I5 | Real Whisper end to end through `run` on a self-recorded clip | skips unless `faster-whisper`, `AUTODOCS_WHISPER_MODEL_DIR` and `AUTODOCS_WHISPER_TEST_CLIP` are set; passed on 17 Nov with `base` |

I3 found a real bug: `answer()` appended to a file whose last line had been cut by a crash, so the new event was
glued onto the damaged line and silently skipped by every reader. It now starts on a new line.

## Open questions

1. **The consent and licence vocabulary doesn't exist** (KAN-116 / KAN-28). The validator accepts `synthetic` only.
2. **No consented clips exist, and none can be committed** (KAN-101). Still needed from the mentors: which labelling-session audio may be used, under which consent wording, and where the files may live.
3. **A1–A8 haven't been signed off** by the runtime owner, Nathan (mock sessions) and Richelle (tags).
4. **"Most important first" is "earliest failure first".** If the team wants real ranking (longest chain, unresolved first), A1 and A3 change with it.
5. **One answer per target.** A follow-up conversation on the same event would need a `parent` field in schema v1.

## What changed from the KAN-57 design

The fixture design (PR #40) was written before schema v1, the capture scrubber's text API and a session-file writer were on `main`. KAN-141 kept `understanding/interview` and changed the design to match it:

* **Input:** schema v1 directly, with `mock.from_mock` for Group 6's mock sessions, instead of a separate step model with two adapters.
* **Storage:** answers are appended to the session file, like every other annotation, instead of a sidecar under `~/.autodocs/interview/`.
* **Scrubbing:** the capture scrubber with continuing `<KIND_n>` numbering, instead of the router's `RegexScrubber`. It also removes the bare internal hostname (`edge-01.internal`) the router's scrubber missed, so that value moved from `known_gap` to `must_not_survive`.
* **Fixture checks** moved from `runtime/interview/` (which `runtime/`'s pytest never collected, and which failed on `main`: it counted the golden `.cast` recordings as audio) to `understanding/interview/fixtures.py`, using `contracts.validate_event` instead of a local copy.
