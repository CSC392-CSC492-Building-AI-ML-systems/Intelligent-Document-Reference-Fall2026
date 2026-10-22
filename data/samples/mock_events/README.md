# data/samples/mock_events/

Fake terminal sessions for building and testing before live capture and tagging are ready (KAN-89). Every command, path and value is invented. The one "password" is `example-password`.

| Session | Goal | Events | Mistake → fix |
|---|---|---|---|
| `nginx.json` | Deploy nginx with TLS | 11 | certificate path typo; log directory owner |
| `python_env.json` | Set up the search service | 7 | missing `python3-venv`; torch `+cpu` index |
| `postgres.json` | Install Postgres for the app | 10 | database not created; peer authentication (includes one `secret`-tagged event) |
| `docs_build.json` | Build the docs site | 7 | Node version; a broken link that is never fixed |

## Event format

This is Group 6's own mock format, using AnnotationStandard v2 tag names. It is not the shared event schema (KAN-102, `contracts/`); an adapter will map real events onto it.

| Field | Kind | Meaning |
|---|---|---|
| `id` | all | Unique across all sessions |
| `ts` | all | UTC timestamp; increasing within a session |
| `kind` | all | `command` or `file_edit` |
| `goal_path` | all | Goal, then subgoal. Events with the same `goal_path` are in the same subgoal |
| `tags` | all | AnnotationStandard tags: `mistake`, `successResult`, `successFailure`, `discovery`, `secret`, ... |
| `notes` | all | Tag details, e.g. `mistakeReason`, `mistakeResult` |
| `command`, `cwd`, `exit_code`, `output_tail` | `command` | What ran, where, its exit code and the last lines of output |
| `path`, `diff` | `file_edit` | The edited file and a unified diff |

`session_id` and `title` are set once per file.

## Answer key

`answer_key.json` lists what each Group 6 tool must return on these sessions. The acceptance tests in `knowledge/tests/` read it, and `knowledge/tests/test_mock_events.py` checks that it agrees with the sessions.
