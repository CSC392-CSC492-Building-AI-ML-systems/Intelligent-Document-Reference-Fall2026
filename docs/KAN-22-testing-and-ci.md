# KAN-22 — Testing and CI

Epic [KAN-22](https://alexsworkspace-43428909.atlassian.net/browse/KAN-22). This doc is the canonical
description of what runs on a pull request, why it is built this way, and the one step a repo admin has
to take. [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) is the implementation; its header is
only a pointer back here, so there is one copy of every decision.

Tickets: [KAN-107](https://alexsworkspace-43428909.atlassian.net/browse/KAN-107) (this workflow — quick
checks on every PR), [KAN-130](https://alexsworkspace-43428909.atlassian.net/browse/KAN-130) (one workflow
for every folder, one local command), KAN-63 (benchmark gate), KAN-72 (retrieval eval gate), KAN-110 (weekly full run),
KAN-28 / KAN-32 (contract and integration tests that will run here once they exist).

## Goal

Jira, verbatim: *"every pull request runs unit tests and a Gitleaks secret scan automatically, and
failing checks block merging."* The second half needs a repo admin — see
[Admin runbook](#admin-runbook-making-checks-block-merging).

The repo's own rules are the other half of the goal: branches are named after the ticket, PRs go into
`main`, nobody pushes straight to `main`, and no secrets or real data go in git. A secret scan on every
PR turns safety rule 2 from a review habit into a mechanical check.

## Approach: one workflow file, one job per group folder

Each group folder keeps its own README and requirements file. Since KAN-130 the whole suite also runs
as one command from the repo root, and CI runs that same command one folder per job:

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest              # everything; `-m pytest capture` runs one folder
```

`requirements-dev.txt` pulls in every folder's `requirements.txt`. One venv for everything is what lets
the cross-group tests (`evals/integration` imports `capture`, `knowledge`'s packages and `artifacts`)
run at all. One job per folder means a red check still names the folder that broke.
`evals/integration/test_repo_layout.py` fails when a folder with tests (`test_*.py` or `*_test.py`) is
missing from the matrix or the matrix has `exclude:`/`include:`, when a folder's `requirements.txt` is
missing from `requirements-dev.txt`, or when two test files would get the same module name (two
`test_x.py` outside a package, or two `tests/test_x.py` in packages both called `tests`): pytest then
stops collecting from the root.

`pipeline-tests.yml` (PR #35) is folded into this file: its folders are matrix entries here, its
Python 3.11 run is `all tests (Python 3.11)`, and its `benchmark` and `full-benchmark` jobs moved over
unchanged.

Triggers: `pull_request` into any branch (stacked PRs are tested too), `push` to `main`, `workflow_dispatch`,
and a Monday 06:00 UTC `schedule` for the benchmark reports.

| Job (and required-check name) | What it does | Owner |
|---|---|---|
| `tests (<folder>)` for knowledge, understanding, runtime, capture, contracts, artifacts, evals, web | Python 3.12 · pip cache · zsh and GNU patch · `pip install -r requirements-dev.txt` · `python -m pytest <folder>` from the repo root | KAN-107, KAN-130 |
| `all tests (Python 3.11)` | `python -m pytest` over the whole repo on the oldest supported Python, then every published `python -m <module> --help` | KAN-130 |
| `gitleaks` | `fetch-depth: 0`, `gitleaks/gitleaks-action@v2`, config [`.gitleaks.toml`](../.gitleaks.toml) | KAN-107 |
| `router bypass check` | `cd runtime && python -m model_router.check_calls .. --exclude .` — **blocking** since KAN-134: a hit fails the PR, see [below](#the-bypass-check-blocks-kan-134) | Danny (job content), KAN-107 (wiring) |
| `benchmark`, `full-benchmark` | the KAN-63 gate on the synthetic sessions; reports uploaded on weekly and manual runs; the full run waits for the mentors' runner | KAN-63 |
| `retrieval eval gate` | Python 3.12 · `pip install -r evals/retrieval/requirements.txt -r knowledge/requirements.txt` (own pip cache key) · `python -m evals.retrieval.score --floor --targets` for the unified endpoint (`HashEmbedder`) and the keyword index (the `--targets` line, the KAN-88 document target, is printed, never gated), then proves an `empty` searcher fails · reports to the job summary and a 30-day artifact. Floors and margin: [`docs/KAN-13-retrieval-eval.md`](KAN-13-retrieval-eval.md#the-ci-gate-kan-72) | KAN-72 |
| `weekly full run` | added by KAN-110 (adds a `schedule:` trigger) | KAN-110 |

Runbook for the mentors machine and `FULL_BENCH_ENABLED`: [`docs/KAN-110-weekly-bench-runbook.md`](KAN-110-weekly-bench-runbook.md).

The reference repo's `.github/workflows/eval.yml` (phintruong/CSC398, `kan-102-event-schema`) is **not**
ported as a second workflow: its `tests` job assumes a flat repo with one pytest root and `zsh`/`patch`
system packages, which autodocs does not have. Its good ideas — `workflow_dispatch`, a weekly cron,
artifact upload — come in through KAN-63/KAN-110 as jobs here. Agreed with Phuc in the KAN-63 Jira
thread: one workflow file, not two.

## Inputs and outputs

- **Inputs:** the checked-out branch. Each folder's `requirements.txt` (only that file — the optional
  extras `knowledge/requirements-docling.txt` and `runtime/requirements-laya.txt` both pull torch and no
  test needs them), plus `.gitleaks.toml` at the repo root.
- **Outputs:** one check per job. No artifacts, no PR comments, nothing uploaded. That is deliberate:
  a Gitleaks finding quotes the secret it found, so `GITLEAKS_ENABLE_COMMENTS` and
  `GITLEAKS_ENABLE_UPLOAD_ARTIFACT` are both `false` and a finding stays in the job log.
- **No secrets.** The workflow uses only the automatic `GITHUB_TOKEN`. `GITLEAKS_LICENSE` is required
  only for organisation-owned repos; `pyturtle/autodocs` is user-owned. If the job ever asks for one,
  the admin adds a repository secret — it is never committed.

## Acceptance test

Verified by hand on 2026-11-05 with CPython **3.12.13**, running each job's real install and pytest
step (GitHub Actions cannot run locally). Counts are against the local integration base, which is
`origin/main` plus the seven open PR-branch tips:

| Job | Result |
|---|---|
| `tests (knowledge)` | 47 passed, 5 xfailed |
| `tests (understanding)` | 33 passed, 8 skipped |
| `tests (runtime)` | 328 passed |
| `tests (capture)` | 14 passed (with pytest alone — confirms no requirements file is needed) |

422 passed in total. On today's `main`, where only `knowledge` has tests, that job reports
12 passed / 22 xfailed and the other three report a green "skipped: no tests on this branch".

Still unverified: the `gitleaks` job and its allowlist. No `gitleaks` binary was available in the
environment where this landed, so the config is reasoned, not proven. The live proof is one of:

```sh
# on a worktree that has data/samples/planted_secrets/ (i.e. PR #1 merged or the integration base)
gitleaks detect --source . --config .gitleaks.toml --redact     # expect: 0 findings
# then prove the scan is live, and delete the file afterwards
printf 'ghp_%s\n' "0000000000000000000000000000000000000" > /tmp/scratch-leak.txt
```

or simply the first run on GitHub. Tracked in `docs/jira-handoffs/BLOCKERS.md`
("KAN-107 · Gitleaks job and allowlist unverified locally").

## Adding your folder to CI

1. Put tests in `<folder>/tests/` (or anywhere under the folder) as `test_*.py` files that pass from the
   repo root: `python -m pytest <folder>`. Give each test file a name no other test folder uses.
2. If they need more than pytest, add `<folder>/requirements.txt` and a `-r` line for it in
   `requirements-dev.txt`. Keep heavyweight optional extras in a separate `requirements-<name>.txt`; CI
   installs `requirements.txt` files only.
3. Add a new top-level folder to the `matrix.folder` list in `ci.yml`.
4. Tell the admin to add the new `tests (<folder>)` check to the required list — a new job is not
   required automatically.

Tests needing hardware, a GPU, Docker, network or real recordings must **skip, not fail**, and the skip
reason must name the ticket that would provide the resource.

## Related ticket status (16 Nov 2026)

| Ticket | Scope | Status on `main` | Notes |
|---|---|---|---|
| [KAN-107](https://alexsworkspace-43428909.atlassian.net/browse/KAN-107) | PR CI workflow | **Done** (workflow) | Branch protection still admin-only — see below |
| [KAN-108](https://alexsworkspace-43428909.atlassian.net/browse/KAN-108) | Contract tests | **Done** | `contracts/tests/test_contracts.py`, `test_cross_group.py` |
| [KAN-109](https://alexsworkspace-43428909.atlassian.net/browse/KAN-109) | Golden integration | **Done** | `evals/golden/test_golden_knowledge.py` etc. |
| [KAN-110](https://alexsworkspace-43428909.atlassian.net/browse/KAN-110) | Weekly full benchmark | **In progress** | Job + runbook exist; mentors run not executed — [`KAN-110-weekly-bench-runbook.md`](KAN-110-weekly-bench-runbook.md) |

Epic KAN-22 stays **open** until the mentors weekly `full-benchmark` job has run at least once with artifacts retained.

## KAN-107 status (16 Nov 2026)

| Part | State |
|---|---|
| Workflow on every PR (pytest matrix, Gitleaks, bypass check, …) | **Done on `main`** — see [Approach](#approach-one-workflow-file-one-job-per-group-folder) |
| Bypass job fails the PR (KAN-134) | **Done** — no `continue-on-error`; Decision D6 |
| GitHub branch protection “required checks” | **Admin only** — still open below; team rule until then: nobody merges on a red check (D6) |

Jira can treat the *workflow* half of KAN-107 as Done and leave only the admin runbook as a known leftover, or keep the ticket In Progress until protection is on — owner call (Jack / Nathan).

## When GitHub Actions cannot run: the same checks on your machine

**Update, 2 Dec 2026:** Actions runs again: every pull request and push to `main` since 1 Dec has run and passed. The section below describes the 16–30 Nov outage; `ci_local.sh` is still the way to run the checks before pushing and on a merge result.

Since 16 Nov 2026 every Actions job on this repository fails in about 2 seconds without starting, with the
annotation "The job was not started because recent account payments have failed or your spending limit needs to
be increased". The repository is private and owned by a user account, so Actions minutes are billed to that
account; only its owner can fix it (Settings, Billing and plans). No workflow change fixes it.

Until it is fixed, `evals/install/ci_local.sh` runs each CI job's commands locally:

```sh
bash evals/install/ci_local.sh            # from the repo root, in a venv with requirements-dev.txt
bash evals/install/ci_local.sh --fast     # the gates only, without the full test suite
```

| Step | CI job it stands in for |
|---|---|
| all tests | `tests (<folder>)` and `all tests (Python 3.11)`: the whole suite from the repo root |
| every published command answers `--help` | the last step of `all tests (Python 3.11)` |
| router bypass check | `router bypass check` |
| benchmark | `benchmark` (rule baseline passes, empty predictions fail, replay upper bound) |
| retrieval eval gate | `retrieval eval gate` (unified hash, keyword, and a searcher that returns nothing must fail) |
| real-model smoke | `real-model smoke (KAN-128)` |
| gitleaks | `gitleaks`, over the commits the branch adds to `origin/main` (what the CI job scans), when the `gitleaks` binary is installed; otherwise reported as SKIPPED |

What it does not do: it runs one Python version (yours), not 3.11 and 3.12; it does not run `clean-install`
(that job installs from a fresh clone in a container); and a pass is one person's machine, not a shared record.
On Windows run it inside WSL on a checkout with LF line endings, because some tests compare file hashes. Tests
that build Docker images need a working `docker`; where it is missing or cannot pull, they fail and say so.

`evals/install/tests/test_ci_local.py` compares the script with `ci.yml`, so a command changed in one and not
the other fails the suite. **When merging on a local run, say so in the pull request**: which commit was tested,
on which system, and what was skipped.

### The rule while Actions is blocked

1. **Whoever opens a pull request runs the script and pastes its closing block** into the pull request, FAILED
   and SKIPPED lines included. The pull request template (`.github/pull_request_template.md`) has the section.
   `--fast` is enough only when nothing but `.md` files changed.
2. **Coding agents do the same.** [`AGENTS.md`](../AGENTS.md) at the repo root says so (`CLAUDE.md` points Claude
   Code at it; Cursor and others read `AGENTS.md` directly).
3. **Whoever merges runs it again on the merge result.** A pasted block is a claim, not a record: it can be from
   an older commit, another machine, or an agent's summary of a run. For several pull requests, merge them into
   one scratch branch, run once, and merge each pinned to the commit that was tested
   (`gh pr merge --merge --match-head-commit <sha>`).
4. **Nothing merges with a FAILED line nobody has explained.**

This is a stand-in, not a replacement. It ends when Actions runs again; the template and `AGENTS.md` section
should then say "CI must be green" instead.

### Why Actions stopped, and what brings it back

GitHub gives a personal account on the Free plan US$12 of Actions compute a month, which is 2,000 minutes on a
standard Linux runner at US$0.006 a minute; with no payment method on file, jobs are blocked once it is used
([GitHub's billing page](https://docs.github.com/en/billing/concepts/product-billing/github-actions), read
21 Nov 2026). One run of `ci.yml` is 13 jobs and about 17 minutes of runner time (run 43939598299, 16 Nov), and
1 to 16 Nov had 175 CI runs, 131 runs of the old `pipeline-tests` workflow and 46 `clean-install` runs. That is
several times the allowance. The allowance resets at the start of the account's billing cycle.

| Way back | Cost | Catch |
|---|---|---|
| Add a payment method and a small budget on the owner account | about US$6 per 1,000 minutes | owner's money; the account owner must do it |
| Wait for the reset, and make a run cheaper first | none | blocked again within days at November's rate unless the workflow is trimmed |
| Make a run cheaper | none | the whole suite runs twice today (once per folder on 3.12, once whole on 3.11); dropping one halves the minutes, and skipping the test jobs when only `.md` files change saves more. Job names are the required-check names, so this needs the CI owners' agreement |
| A self-hosted runner | none (GitHub does not bill self-hosted runners) | needs an always-on Linux or macOS machine that runs every collaborator's branch; the jobs use `sudo apt-get` |
| Make the repository public | none (standard runners are free for public repositories) | a team, mentor and course decision, not a CI one |

### Docker tests from WSL

With Docker Desktop on Windows, `docker build` inside WSL can fail with `error getting credentials`, which fails
seven tests that build images. Point Docker at a config folder with no credential helper that still finds buildx:

```sh
mkdir -p ~/dockercfg && echo '{}' > ~/dockercfg/config.json
ln -sfn /usr/local/lib/docker/cli-plugins ~/dockercfg/cli-plugins   # or ~/.docker/cli-plugins, wherever docker-buildx is
DOCKER_CONFIG=~/dockercfg bash evals/install/ci_local.sh
```

Checked 21 Nov 2026 on `main` at `af281e5`: 36 of those 37 tests then pass.
`test_generated_script_runs_in_a_sandboxed_container` still fails there with "Permission denied": it mounts a
host folder and writes to it as the container's `runner` user. The likely cause is a user id mismatch: it
passed on GitHub's runner, where the host user's id is not 1000, and fails where the host user is 1000. Not
confirmed inside the container.

## Admin runbook: making checks block merging

This is the half of KAN-107's "done when" that no agent and no push-only collaborator can do. Verified
2026-11-05: `main` has no classic protection (`gh api .../branches/main/protection` → 404) and no
rulesets (`gh api .../rulesets` → `[]`), so "nobody pushes straight to `main`" is a convention only.
Repo admin today is `pyturtle` (Nathan); the other collaborators have push only.

After the workflow's first run on a PR, the admin does either of these.

**GitHub UI** — Settings → Branches → Add branch protection rule for `main`:

- [x] Require a pull request before merging
- [x] Require status checks to pass before merging, adding these six names **exactly**:
  - `tests (knowledge)`
  - `tests (understanding)`
  - `tests (runtime)`
  - `tests (capture)`
  - `gitleaks`
  - `router bypass check`
- [x] Require branches to be up to date before merging

**Or the API equivalent:**

```sh
gh api -X PUT repos/pyturtle/autodocs/branches/main/protection \
  -F required_status_checks.strict=true \
  -F 'required_status_checks.contexts[]=tests (knowledge)' \
  -F 'required_status_checks.contexts[]=tests (understanding)' \
  -F 'required_status_checks.contexts[]=tests (runtime)' \
  -F 'required_status_checks.contexts[]=tests (capture)' \
  -F 'required_status_checks.contexts[]=gitleaks' \
  -F 'required_status_checks.contexts[]=router bypass check' \
  -F required_pull_request_reviews.required_approving_review_count=1 \
  -F enforce_admins=false -F restrictions=
```

Then confirm with
`gh api repos/pyturtle/autodocs/branches/main/protection --jq .required_status_checks.contexts`.

Once `retrieval eval gate` (KAN-72) has run green on `main`, add it to the list too; until it is
required, a pull request that breaks retrieval shows a red check but can still merge.

Two things that will bite whoever does this:

- **A job's `name` is its required-check name.** Renaming a job silently un-requires it. The names above
  are a stable interface; change them only together with the protection rule.
- **The bypass job was renamed by KAN-134** from `router bypass check (advisory)` to
  `router bypass check`. Require the new name; the old one no longer reports. See the next section.

## The bypass check blocks (KAN-134)

**Update 2026-11-16 (KAN-134):** the job no longer has `continue-on-error` and is named
`router bypass check`, so a model call that goes around the router turns the PR red. It becomes a
required check — one that stops the merge button — once an admin turns on branch protection with it in
the list ([runbook](#admin-runbook-making-checks-block-merging), KAN-107/KAN-134). To clear a hit, send
the call through `model_router.client.RouterClient`, or, for a deliberate exception, mark the line
`# router-exempt: <reason>`. The history that follows is kept for context.

**Update 2026-11-12:** the check now **exits 0 on `main`**. Group 2 marked the five `vllm` lines in
`model1.py` `# router-exempt: --backend vllm ...`, and the remaining six hits were all `localhost:8080`
in demo nginx fixtures, the golden `script.sh` and the planted-secret set, none of them model calls. The
port rule now flags 8080 only with a model-API path after it (`/v1`, `/completion`, `/generate`, ...)
or as a whole stored value, the way a base URL is kept for later (`LLAMA = "http://localhost:8080"`,
`${LLAMA_URL:-http://localhost:8080}`); a demo `curl http://localhost:8080 | head` is neither.
11434 (Ollama) and 11435/11436 (the Jev classifier: old and current default) are still flagged on sight. The precondition below is therefore met; the job stays
advisory until the owners agree to promote it. The history that follows is kept for context.

`router-bypass-check` runs Danny's `model_router.check_calls` over the whole repo to flag model calls
that go around the router (asked for in PRs #11/#13). Run against the integration base on 2026-11-05 it
**exits 1 with five hits, all in `understanding/tagging/model1.py`**, which imports `vllm` in five
places (lines 274, 281, 289, 291, 311) because Group 2's Model 1 does not go through the router yet:

```
../understanding/tagging/model1.py:274: in-process LLM: from vllm import SamplingParams
... 5 model call(s) bypass the router.
```

That is a real finding, not a false positive, and it is not KAN-107's to fix. So the job carries
`continue-on-error: true` and stays out of the required-check list. **If someone promotes it to required
before that import is resolved, every pull request is blocked.**

It becomes strict — drop `continue-on-error`, add it to the required checks — only once Group 2 either
routes Model 1 through `model_router.client.RouterClient` or marks those lines
`# router-exempt: <reason>`, and the owners (Richelle for `tagging/`, Danny for the checker) agree.

## Design decisions, and why

1. **Python 3.12 per folder, plus one whole run on 3.11.** The READMEs say "3.11 or newer". The folder
   jobs use 3.12; `all tests (Python 3.11)` keeps the 3.11 coverage `pipeline-tests.yml` had, in one job
   instead of doubling every folder job.
2. **No `paths-ignore`.** GitHub reports a required check that never ran as *pending*, which would block
   docs-only PRs forever. Running four small jobs on a README change is the cheaper mistake.
3. **A folder with no tests reports green, it does not skip.** A *skipped* required check blocks merging
   just like a red one, so each job always runs and a `detect` step decides whether there is anything to
   do. Not every branch has every folder: a Group 6 branch has no `capture/`, and `main` itself has only
   `knowledge` tests today. This is the subtle bit of the design — it is what keeps a single-folder PR
   mergeable once the four checks are required.
4. **pip cache via `actions/cache@v4`, not `setup-python`'s `cache: pip`.** `capture/` ships no
   requirements file, and setup-python's built-in cache fails the step when its dependency glob matches
   nothing — `tests (capture)` would go red for a reason that has nothing to do with capture. Every
   job installs the same `requirements-dev.txt`, so one cache key,
   `hashFiles('requirements-dev.txt', '**/requirements.txt')`, serves all of them.
   `knowledge/requirements.txt` pulls `fastembed` (and transitively onnxruntime), the slowest install in
   the repo, which is what makes the cache worth a step.
5. **Optional extras are never installed.** `knowledge/requirements-docling.txt` and
   `runtime/requirements-laya.txt` both pull torch. No suite needs them, and `knowledge`'s tests use
   `HashEmbedder`, so nothing downloads an embedding model either — CI needs no network beyond pip.
6. **Gitleaks runs over full history** (`fetch-depth: 0`) so a secret added and removed inside the same
   PR is still caught. Deleting a file does not remove it from history (safety rule 5).
7. **No findings leave the job log**: `GITLEAKS_ENABLE_COMMENTS: false`,
   `GITLEAKS_ENABLE_UPLOAD_ARTIFACT: false`. Posting a quoted secret into a PR comment or a downloadable
   artifact is the wrong default for a repo whose whole safety story is "no secrets in git".
8. **The allowlist is one path.** `.gitleaks.toml` extends the default rule set
   (`[extend] useDefault = true`) and allowlists only `data/samples/planted_secrets/` — Phuc's
   deliberately planted *fake* secrets from PR #1 (KAN-33/KAN-34), the acceptance fixture for the capture
   scrubber. They exist precisely because they look like 22 real credentials, so gitleaks fires on all of
   them, and PR #1 asked KAN-107 for this entry. The path regex is `(^|/)data/samples/planted_secrets/`
   so it matches whether or not the scan root prefixes the path.
   `data/samples/mock_events/` is deliberately **not** allowlisted: its only candidate is the literal
   `example-password`, which gitleaks' own `example` stopword should drop. If a real run disagrees, add a
   narrow `regexes` entry for that literal — not the folder. Allowlist policy, in order: a finding is a
   real secret until proven otherwise (rotate first, then clean history); only files under
   `data/samples/` may ever be allowlisted; allowlist a path, never an extension and never a rule; say in
   a comment who owns the files and which ticket put them there.
9. **Actions pinned by major tag** (`@v4`, `@v5`, `@v2`). SHA pinning is safer but a six-person student
   team will not keep SHAs current; revisit if the repo goes public.
10. **`permissions: contents: read`** at the top level, and `concurrency` with `cancel-in-progress` so a
    force-push supersedes the previous run instead of queueing a second one.

## Two things the KAN-107 handoff got wrong

Both were found while verifying the jobs by hand. Worth knowing before anyone copies the handoff's
snippets into a new job.

1. **`if: hashFiles(...)` does not work at job level.** The handoff proposed gating the bypass job with
   `if: hashFiles('runtime/model_router/check_calls.py') != ''`. `hashFiles` reads the workspace, which
   does not exist until `actions/checkout` has run, so a job-level `hashFiles` always evaluates to the
   empty string — the job would simply never have run, silently. Both guarded jobs therefore use a
   post-checkout `detect` step whose output gates the later steps (`if: steps.detect.outputs.present ==
   'true'`). Use the same pattern for the KAN-63/KAN-72 gate jobs if they need to detect their inputs.
2. **The bypass check needs the runtime requirements installed.** `check_calls.py` is stdlib-only, which
   makes `pip install` look unnecessary, but `python -m model_router.check_calls` imports the package
   `__init__`, which imports `model_router.config`, which imports pydantic. Without
   `pip install -r runtime/requirements.txt` the command dies with
   `ModuleNotFoundError: No module named 'pydantic'` before it scans anything — an exit 1 that looks
   exactly like a real violation.

## Extending the workflow

Append a new job at the bottom of `ci.yml`, inside its own fence:

```yaml
  # --- begin KAN-NNN ---
  my-job:
    name: my gate
    runs-on: ubuntu-latest
    ...
  # --- end KAN-NNN ---
```

Rules: one commit per batch, message starting with the Jira key; do not reformat or reorder the jobs
above yours; conflicts in this file are resolved by KAN-107's reviewer. KAN-110 additionally adds a
`schedule:` trigger and should keep gate jobs aware of
`github.event_name == 'schedule'`. Appending after the extension-point comment has been checked to leave
the file valid YAML with the earlier jobs untouched.

New allowlist entries in `.gitleaks.toml` are append-only, one commit per batch, Jira key in the message.

## Plan by sprint

- **Sprint 2 (KAN-107, done except the admin step):** the workflow, the four folder jobs, the Gitleaks
  job and config, the advisory bypass job, this doc, one line in the root README.
- **Sprint 2/3, admin:** branch protection with the six required checks ([runbook](#admin-runbook-making-checks-block-merging)).
  Until then "failing checks block merging" is not satisfied and KAN-107 is not done.
- **Sprint 3:** KAN-63 benchmark gate and KAN-72 retrieval gate as fenced jobs (both landed); KAN-110 adds
  the weekly schedule and, if a self-hosted runner is used, the hardware notes.
- **Later:** KAN-28/KAN-32 contract and integration tests join the folder jobs; the bypass check goes
  strict once the owners agree (the `vllm` precondition was met on 2026-11-12, see above). Done in
  KAN-134: the job blocks; requiring it waits on the admin step above.
