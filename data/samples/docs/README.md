# data/samples/docs/

A small **invented** document corpus for the retrieval eval (KAN-70, epic
KAN-13). Every service, host, path, certificate, incident and person in these
files is made up. Nothing here is copied from a real system, a real repository
or a real incident, and nothing here is a credential: `secrets-handling.md`
describes redaction policy without containing an example value.

The files deliberately mirror the four mock terminal sessions in
`../mock_events/` (nginx with TLS, the Postgres application database, the Python
search service, the Docusaurus docs site) so that cross-source queries — a
question whose best answers are one session event and one document chunk — have
somewhere to land.

| File | Kind | Why it is here |
|---|---|---|
| `nginx-tls-howto.md` | runbook | the happy path the nginx session follows |
| `nginx-troubleshooting.md` | symptom list | the two nginx failures, phrased as documentation |
| `tls-certificate-rotation.md` | runbook | a near neighbour of the TLS howto, so retrieval has to discriminate |
| `logging-and-permissions.md` | convention | the log-directory ownership fault |
| `pg_hba.conf.md` | reference | filename-only cue: the name carries the query terms, the body explains them |
| `postgres-setup.md` | runbook | the Postgres session's happy path |
| `python-venv-guide.md` | guide | the `python3-venv` fault |
| `torch-cpu-wheels.md` | guide | the `+cpu` wheel fault |
| `search-service-readme.md` | README | repo-style prose, overlaps the venv and wheel guides |
| `docusaurus-build.md` | guide | the Node engine and broken-link faults |
| `node-version-policy.md` | policy | a second, more abstract home for the Node answer |
| `onboarding-checklist.md` | checklist | short sections that mention many services weakly |
| `runbook-index.md` | index | file names only, almost no prose: tests filename retrieval |
| `incident-2026-09-14-nginx-outage.md` | postmortem | the nginx session retold in incident language |
| `incident-2026-09-28-appdb-login.md` | postmortem | the Postgres session retold in incident language |
| `service-inventory.csv` | table | a non-Markdown file type (`file_type=csv`) |
| `glossary.txt` | plain text | a non-Markdown file type with no headings (one chunk) |
| `secrets-handling.md` | policy | states the rule the eval asserts: no secret-tagged id is ever expected |

Sections are kept well under `knowledge/idr/chunk.py`'s `MAX_CHARS = 1200` so
that one Markdown heading produces exactly one chunk and chunk indices in
`evals/retrieval/queries.jsonl` stay readable and stable. `evals/retrieval/`
holds a test that re-derives the chunk count with the real chunker whenever
`knowledge/idr/` is available.

Licence: invented for this project, same licence as the repository.
