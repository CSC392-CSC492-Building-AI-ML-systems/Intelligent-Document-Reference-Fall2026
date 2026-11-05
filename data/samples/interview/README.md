# data/samples/interview/

Synthetic fixtures for the voice interviewer (epic KAN-10, this folder is KAN-57). Design:
[`docs/KAN-10-voice-interviewer.md`](../../../docs/KAN-10-voice-interviewer.md).

**Everything here is invented.** Nobody said any of these sentences. There is no audio in this folder and
there never will be: see [What may never be committed](#what-may-never-be-committed).

| Path | What it is |
|---|---|
| `transcripts/<session_id>.json` | What a person *might* have answered about one of Nathan's mock sessions (KAN-89) |
| `consent/<clip_id>.json` | The consent-record shape, filled in for clips that do not exist |

`data/samples/mock_events/` is read-only here. These fixtures reference its event ids; they never change it,
and the interviewer never writes into it (answers go to a sidecar outside the repo — design doc §4).

## transcripts/

One file per mock session, named after the session's real `session_id` (not its filename):

| Fixture | Mock session | Answers | Covers |
|---|---|---|---|
| `s_2026-09-14_nginx.json` | `sessions/nginx.json` | 6 | both chains: cert-path typo and log-directory owner, with a diagnostic and a fix each |
| `s_2026-09-21_python-env.json` | `sessions/python_env.json` | 4 | both chains: missing `python3-venv`, torch `+cpu` index. Neither chain has a read-only diagnostic step |
| `s_2026-09-28_postgres.json` | `sessions/postgres.json` | 4 | both chains: database not created, peer authentication. **No entry for `evt_pg_03`** (secret-tagged) |
| `s_2026-10-05_docs-build.json` | `sessions/docs_build.json` | 5 | the Node-version chain, plus the broken link that is never fixed (`a5`, unresolved chain) |

Each file:

```json
{
  "fixture_version": 1,
  "synthetic": true,
  "session_id": "s_2026-09-14_nginx",
  "session_file": "data/samples/mock_events/sessions/nginx.json",
  "provenance": {"source": "synthetic", "consent": "synthetic", "license": "CC0-1.0",
                 "written_by": "jack", "written_on": "2026-11-05"},
  "note": "...",
  "answers": [ ... ]
}
```

Each entry in `answers`:

| Field | Required | Meaning |
|---|---|---|
| `id` | yes | Unique inside the file (`a1`, `a2`, …) |
| `target` | yes | Event id in `session_file`. Must exist; must not be secret-tagged |
| `kind` | yes | `mistake` or `discovery` — the question kind (design doc §2) |
| `role` | yes | `mistake`, `diagnostic` or `fix` — which slot of the chain this is |
| `question` | yes | The template question, as the KAN-58 picker would render it |
| `answer_text` | yes | The invented answer, **unscrubbed**, as a transcript would arrive |
| `speaker` | yes | A handle matching `^[A-Za-z0-9_.-]{1,40}$`. Never a real name |
| `language` | yes | BCP-47-ish tag; `en` throughout |
| `duration_s` | yes | Plausible spoken length, so KAN-59 has something to assert against |
| `source` | yes | `typed` or `voice`. Every entry here is `typed`: a `voice` entry would need a clip (KAN-101) |
| `clip` | yes | `null` here. For a real clip: `{"clip_id": …, "consent_ref": …}` resolving in `consent/` |
| `expect.must_not_survive` | yes | Planted values that the designated scrubber **does** remove today. A5 asserts their absence |
| `expect.known_gap` | yes | Planted values the designated scrubber **does not** remove. Documented gap, not a passing assertion |

### The planted values

`answer_text` is stored only after scrubbing (design doc §5). The designated scrubber today is the
`Scrubber` protocol in `runtime/model_router/scrub.py` (Danny, KAN-9), whose `RegexScrubber` placeholder was
run against these fixtures on 2026-11-05:

| Planted in | Value | Removed by `RegexScrubber`? |
|---|---|---|
| `nginx` `a3` | `203.0.113.47` (RFC 5737 documentation IP) | yes → `[REDACTED:ip]` |
| `postgres` `a3` | `PASSWORD 'swordfish-fake'` | yes → `PASSWORD [REDACTED:secret]` |
| `nginx` `a6` | `edge-01.internal` (bare internal host) | **no** — `expect.known_gap` |
| `nginx` `a6` | `deployer` (bare username) | **no** — `expect.known_gap` |

The two gaps are why the design doc asks for KAN-34's detector (`capture/scrubbing/scrubber.py`, which does
detect internal hosts and learned identities) to grow a plain-text entry point. Until it has one, A5 is
satisfied for the first two rows only. Do not "fix" this by deleting the gap values: they are the evidence.

## consent/

The consent-record shape, one file per `clip_id`, filled in for clips that do not exist. A **real** consent
record lives outside git (`~/.autodocs/interview/consent/<clip_id>.json`); these copies exist so KAN-59 can
test `--consent-dir` without one.

`consent.term` may only be `"synthetic"` and `consent.vocabulary` must be `null` until the consent and
licence vocabulary is agreed (KAN-116 / KAN-28; blocker filed 2026-11-05). The fixture validator **fails
closed** on any other term rather than letting an invented vocabulary word into the repo. Field-by-field
requirements for a real clip are in the design doc, §5.

## What may never be committed

- **Audio, in any format.** The root `.gitignore` already blocks `*.wav *.mp3 *.flac *.ogg *.m4a`, but the rule
  is the point, not the mechanism: no recording of a real person enters this repository, scrubbed or not.
- **Transcripts of real speech**, including scrubbed ones. Those go to `data/private/interview/` (gitignored).
- **Real names, emails, hostnames or addresses**, including in the `provenance` and `speaker` fields.
- **Consent records for real clips.** They identify a person and a recording; `~/.autodocs/interview/consent/`.

## Checking the fixtures

```sh
cd runtime
python -m pytest interview/tests -q          # structural checks on every file here
python -m interview.fixtures                 # same checks, printed (exit 1 on any error)
```

The checks are: JSON parses; `session_id` matches the mock session's own `session_id`; every `target` exists in
that session; no `target` is secret-tagged; `kind` ∈ {`mistake`, `discovery`}; `role` ∈ {`mistake`,
`diagnostic`, `fix`}; `answer_text` non-empty; `speaker` matches the handle regex; `source` ∈ {`typed`,
`voice`}; a `voice` entry carries a `clip`; `consent.term` is `synthetic`; no audio file anywhere under this
folder. Entries are matched by `target`, never by position, so the KAN-58 picker's ordering is free to change.
