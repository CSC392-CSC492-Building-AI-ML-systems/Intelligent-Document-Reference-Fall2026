# AutoDocs (Fall 2026)

AutoDocs captures terminal sessions and turns them into docs, scripts and searchable knowledge. It is a CSC398 project built by six students, split into six groups that each own a folder below, plus a shared contract and dashboard. Tasks are tracked in Jira under project key KAN.

| Folder | What it's for | Jira |
|---|---|---|
| [contracts/](contracts/) | Groups 1 + 2 · the shared event format: terminal events, file edits, corrections, training records | KAN-21 |
| [capture/](capture/) | Group 1 · Capture & Privacy | KAN-2, KAN-3, KAN-4 |
| [understanding/](understanding/) | Group 2 · Live Understanding | KAN-5, KAN-6, KAN-7 |
| [runtime/](runtime/) | Group 3 · Model Runtime | KAN-8, KAN-9, KAN-10, KAN-104 |
| [evals/](evals/) | Group 4 · Evals & Learning Loop | KAN-11, KAN-12, KAN-13 |
| [artifacts/](artifacts/) | Group 5 · Artifact Generation | KAN-14, KAN-15, KAN-16 |
| [knowledge/](knowledge/) | Group 6 · Knowledge & Assistance | KAN-17, KAN-18, KAN-19, KAN-20 |
| [web/](web/) | Shared · browser dashboard | KAN-23 |
| [docs/](docs/) | One design doc per Jira item | - |
| [data/samples/](data/samples/) | Small fake or scrubbed test data only | - |

Each group sets up its own folder however it likes, with its own README and requirements file; the event format lives only in contracts/.

## Making a change

1. Create a branch named after the Jira ticket, e.g. `KAN-86-idr-index`.
2. Open a pull request into `main`.
3. CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs every folder's tests and a Gitleaks secret scan on the pull request; a red check must be fixed before merging.

Nobody pushes straight to `main`.

## Safety rules

1. **No real data in git.** Recordings come from real customer deployments; only fake or scrubbed samples go in `data/samples/`.
2. **No secrets in git.** Keys go in `.env`, which is gitignored; `.env.example` lists every setting with its default and no real values. The one port table is [docs/KAN-133-settings-and-ports.md](docs/KAN-133-settings-and-ports.md).
3. **No model weights or other large files.** They go on Hugging Face or the mentors' storage.
4. **If git ignores a file you want to commit, ask before changing `.gitignore`.**
5. **If a secret does get pushed, change it right away.** Deleting the file doesn't remove it from history.
