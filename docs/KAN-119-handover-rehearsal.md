# KAN-119 — Handover rehearsal (README-only rebuild)

**Goal:** Someone who did not build AutoDocs can install, run the README "try it" block, and run
the Path B demo in **under 15 minutes**. Rehearsal checklist: [`docs/presentation/rehearsal-checklist.md`](presentation/rehearsal-checklist.md).

**Verifier:** `python evals/install/rehearsal_check.py` (gaps list, exit 1 if broken paths).

---

## 1. Prerequisites

- Python **3.11+** (CI uses 3.12; on Windows use `py -3.12` if available). Python 3.15 does not work yet (§6).
- git clone of this repository.
- Shell at the **repository root** (folder that contains `README.md`, `capture/`, …).

Windows note: the root README shows bash activation (`. .venv/bin/activate`). On Windows use:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

---

## 2. Install (copy from root README)

One virtual environment for every group folder:

```bash
python3 -m venv .venv
. .venv/bin/activate   # Windows: .\.venv\Scripts\Activate.ps1
pip install -r capture/requirements.txt -r understanding/requirements.txt -r runtime/requirements.txt -r artifacts/requirements.txt -r knowledge/requirements.txt
```

For **all tests and CI parity**, also install dev dependencies once:

```bash
pip install -r requirements-dev.txt
```

(`capture/` has no requirements file on some branches — the line above is still valid if the file is absent; use `pip install -r requirements-dev.txt` alone when in doubt.)

---

## 3. Try it on the sample recording (README block)

Still at the repo root, with venv active:

```bash
python -m capture.live import data/samples/golden/nginx-fix.cast -o runs/nginx-fix.events.jsonl --source sample --consent synthetic --license CC0-1.0
```

Search (runs inside `knowledge/`):

```bash
cd knowledge
python -m sessions.tools --sessions ../runs search "nginx -t"
cd ..
```

Generate a script:

```bash
python -m artifacts.generate script runs/nginx-fix.events.jsonl -o runs/nginx-fix.sh
```

Create `runs/` first if import fails with "No such file": `mkdir runs` (PowerShell: `New-Item -ItemType Directory runs`).

---

## 4. Path B demo (KAN-117 / handover)

One command, synthetic data only, no GPU:

```bash
python docs/presentation/autodocs_demo.py --auto
```

Output goes to `data/private/cli-demo/` (gitignored).

---

## 5. Optional health checks

```bash
python -m pytest -q                    # full suite; slow on first run
python evals/install/rehearsal_check.py
```

Green **CI on `main`** is the number to quote on slides ([`docs/KAN-22-testing-and-ci.md`](KAN-22-testing-and-ci.md)).

---

## 6. Gaps found during this rehearsal (fix here, not in chat)

| Issue | Fix |
|---|---|
| README install line lists `capture/requirements.txt` but capture may be stdlib-only | Use `pip install -r requirements-dev.txt` for a single source of truth; `rehearsal_check` allows missing `capture/requirements.txt`. |
| `sessions.tools` must run with `cwd=knowledge/` | Documented above; README uses `(cd knowledge && …)`. |
| Windows activation path | §1 and §2 above |
| README said "Python 3.11 or newer", but with Python 3.15 (`python3` on the dev Mac, 2 Dec 2026) the install fails: `fastembed 0.9.1 depends on onnxruntime>=1.24.2; python_full_version >= "3.14"` and pip finds no `onnxruntime` for 3.15, then `ERROR: ResolutionImpossible` | README Install now says so and to use `python3.12` (what CI and `clean_install.sh` use) when `python3` is newer. 3.12 was tested; 3.11, 3.13 and 3.14 were not tried in this rehearsal. |

---

## 7. Timings (fill at rehearsal)

Measured 2 Dec 2026 on a fresh clone of `main` at `46f871c`, on the dev Mac (Apple M5 Pro, macOS 26.3.1),
following the root README word for word with plain `python -m venv` + `pip` (not uv). Wall-clock seconds from
`/usr/bin/time -p`. These are machine times only: they do not include reading the README or typing.
**The pip cache was warm** (about 740 MB of cached downloads; the §2 install took 125 packages from the cache
and downloaded 9), so a first install on a new machine will take longer than this.

| Step | Budget | Measured |
|---|---|---|
| `git clone` | — | 1.37 s |
| §2 Install, README line with `python3` (= Python 3.15.2 on this Mac) | 5 min | **Failed** after 3.57 s: `ResolutionImpossible` (see §6) |
| §2 Install, same README line with `python3.12` (Python 3.12.13, pip 26.0) | 5 min | 10.58 s |
| §2 `pip install -r requirements-dev.txt` afterwards | (in §2) | 0.32 s (everything already installed) |
| §3 Try-it block (3 README commands; `runs/` was created by the import, no `mkdir` needed) | 3 min | 0.87 s, all 3 exit 0 |
| §4 Path B demo (`python docs/presentation/autodocs_demo.py --auto`) | 5 min | 1.58 s, exit 0, ends "Done." |
| **Total** (working path: §2 with 3.12 + dev deps + §3 + §4) | **< 15 min** | 13.35 s (+ 3.57 s for the failed 3.15 attempt) |

`python evals/install/rehearsal_check.py` on the same clone: `OK: 6 entrypoints and README install steps look
consistent (README.md)`.
