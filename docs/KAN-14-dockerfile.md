# Session → Dockerfile: recovering the old Model 2, and how artifacts get generated

Epic [KAN-14](https://alexsworkspace-43428909.atlassian.net/browse/KAN-14) · this doc is
[KAN-73](https://alexsworkspace-43428909.atlassian.net/browse/KAN-73) (assessment, design, acceptance test).
This doc planned the implementation as [KAN-74](https://alexsworkspace-43428909.atlassian.net/browse/KAN-74)
(`artifacts/dockerize/`) and [KAN-76](https://alexsworkspace-43428909.atlassian.net/browse/KAN-76) (`artifacts/tests/`).
Neither folder was created: the renderer that shipped is `artifacts/generate/` (KAN-75,
[KAN-14-automation.md](KAN-14-automation.md)), and the sandbox tests are `artifacts/generate/tests/test_sandbox.py`
(KAN-76). §5 and §6 below keep the original plan; read `artifacts/dockerize/` there as `artifacts/generate/`.
Executable half: [`artifacts/acceptance/`](../artifacts/acceptance/README.md) — `cd artifacts && python -m pytest acceptance -q`.

## The three answers, up front

Jira's "done when" for KAN-73 has three clauses. Each is answered below and in one line here.

1. **Located and assessed.** The "Dockerizer" is the previous team's **Model 3**, not Model 2: notebook
   `models/model_3/model_3.ipynb`, LoRA adapter `bria7801/model-3` on Hugging Face, **and its six training pairs,
   which are in the repo** at `data/model_3/{inputs,outputs}` (§2). It is a 160 MiB LoRA adapter on a
   bitsandbytes 4-bit 8B base, with no merged weights and no GGUF. **It cannot run on this team's hardware**
   and three separate defects mean it would have to be retrained, not merely loaded (§2.4).
2. **Integration design written.** Deterministic templates from canonical procedures are the **mandatory floor**;
   a model pass through Danny's router is an **optional** extra that is accepted only if the template-path checks
   still pass. Reviving the old adapter as the generator is **not recommended** (§3), and the salvage that is worth
   having from it is its six (session, Dockerfile) pairs as an evaluation set (§3.4).
3. **Acceptance test agreed.** Eleven criteria, D1–D11 (§5), implemented and **runnable today** in
   `artifacts/acceptance/`: 20 pass (including a real Docker build and a locked-down run), 5 skip, and every skip
   names the ticket or resource that would provide it. The two items still needing a human "yes" are listed in §7.

## 1. Goal

An annotated session becomes a reviewable, runnable artifact — first a Dockerfile, later Bash, Ansible and GitHub
Actions — in which **every generated line can be traced to a recorded event that actually succeeded**, and nothing
that the person got wrong, looked up, or typed as a secret is ever executed.

Traceability and refusal-to-guess are the product, not decoration. A generator that produces a plausible Dockerfile
with no citations is worth less to this project than one that produces a shorter Dockerfile where every `RUN` names
the event it came from.

## 2. The old Model 2 (assessment, gathered 2026-11-05)

### 2.1 Where it is

| Thing | Where | Facts |
|---|---|---|
| Training notebook | `CSC392-CSC492-Building-AI-ML-systems/educational-AI-agent@main:models/model_3/model_3.ipynb` | 21 cells, Unsloth + `SFTTrainer`, Colab/A100 |
| **Training data** | same repo, `data/model_3/inputs/` (6 `*.xml`) and `data/model_3/outputs/` (6 extensionless Dockerfiles) | the notebook read a Google Drive mirror (`MyDrive/model_3_data`); the repo copy is the same six pairs |
| Adapter | [`bria7801/model-3`](https://huggingface.co/bria7801/model-3) @ `417a7b0` | `apache-2.0`, public, not gated, last modified 2025-03-25 |
| Adapter contents | `adapter_config.json` (824 B), `adapter_model.safetensors` (167,832,240 B ≈ 160 MiB), tokenizer files | **no `config.json`, no merged weights, no GGUF** |
| Base model | `adapter_config.json: base_model_name_or_path` | `unsloth/deepseek-r1-distill-llama-8b-unsloth-bnb-4bit` — a **bitsandbytes 4-bit** checkpoint |
| LoRA shape | `peft_type: LORA`, `r: 16`, `lora_alpha: 16`, `lora_dropout: 0` | all seven projections (`q,k,v,o,gate,up,down`) |
| Not the Dockerizer | `models/model_3/scripts/parser_2.py` (82 lines) | it only injects Model 1 depths and summaries into Parser 1 XML and writes `*_combined.xml` |

Jira and the mentors call it "Model 2"; the previous team's README calls it "Model 3 (Dockerizer)". They are the same
model. Both names are kept in this doc so the Jira text still matches.

### 2.2 What it was trained on, and what it learned

* **Six pairs.** Input sizes 7,871 / 131,370 / 222,423 / 236,165 / 312,954 / **1,482,434** bytes.
* **Input shape:** `<recording version="2">` with `<annotations>/<layer>/<annotation>` and then **keystroke-level**
  `<user_input>`/`<system_output>` elements — one element per character typed.
* **Targets:** five of the six are near-identical GNU-autotools-on-Alpine builds —
  `apk add gcc musl-dev make …`, `wget <tarball>`, `tar -xJf`, `./configure`, `make -j`, `make install`, then a
  version check. The learned distribution is essentially "build a GNU source tarball on Alpine". None of AutoDocs'
  own domains (nginx + TLS, Postgres, a Python service, a docs site) is represented.
* **Training run:** `max_seq_length=10240`, LoRA r=16, batch 2, lr 2e-4, `num_train_epochs=5` **and**
  `max_steps=60` — `max_steps` wins, so training saw ≈120 example-passes over six examples.
* **A secret in a training target.** `data/model_3/outputs/1727009556.rec` ends with
  `RUN echo "demo:<REDACTED>" | chpasswd` — a credential lifted out of the recording and baked into the image. The
  model was *trained* to copy secrets from a session into an artifact. (The real string is in that public file; it is
  not repeated here, and it must not be copied into this repo.)

### 2.3 Can it run on team hardware?

**No.** Three independent reasons:

1. The recorded base is a **bitsandbytes 4-bit** checkpoint. `bitsandbytes` needs CUDA; there is no CPU or Apple-MPS
   path. The team's machines are Macs, so the adapter cannot be loaded at all locally — not slowly, not at all.
2. There are **no merged weights and no GGUF**, so there is no llama.cpp/Ollama escape hatch. Making one means
   pulling the ~16 GB fp16 `DeepSeek-R1-Distill-Llama-8B`, merging the LoRA and converting — a separate piece of work
   needing disk, bandwidth and a decision about where the merged weights live (not git: root README safety rule 3).
3. Size is *not* the problem: 8B is comfortably under the mentors' 16B cap. Access is.

Reviving it therefore needs the GPU booked through [KAN-65](https://alexsworkspace-43428909.atlassian.net/browse/KAN-65),
and serving it needs [KAN-50](https://alexsworkspace-43428909.atlassian.net/browse/KAN-50)/
[KAN-51](https://alexsworkspace-43428909.atlassian.net/browse/KAN-51) plus the router
(`RouterClient().chat(..., task="generate_artifact")`, PR #13) — never an in-process `transformers` load, which
`runtime/model_router/check_calls.py` flags.

### 2.4 Three defects that mean retraining, not reloading

1. **Most training examples were truncated past their own answer.** The Alpaca prompt puts the XML before
   `### Response:`. The prompt template alone is 4,548 characters, and five of the six inputs are 131 KB–1.48 MB.
   Even at an implausibly generous 10 characters per token, the smallest of those five is ≈13,100 tokens against
   `max_seq_length=10240`. `SFTTrainer` truncates, so for five of six examples **the target Dockerfile was cut off
   before the model ever saw it**. Only the 7,871-byte example trained end to end.
2. **The published inference cell cannot produce a Dockerfile.** In cell 18 `max_new_tokens` is commented out, so
   `generate()` falls back to 20 new tokens. The notebook as published never demonstrates a working generation.
3. **No input in the current pipeline matches the trained format.** The model expects keystroke-level
   `<recording>` XML; `parser_2.py` emits a different shape (`<event depth="…">`/`<annotation>`), and its file lists
   point at `models/Model 1/scripts/temp/…`, which does not exist in that repo (only `models/model_1/scripts/parser_1.py`
   does) — so Parser 2 cannot be run as published either. AutoDocs' schema v1
   (`contracts/events.py`, KAN-102) emits typed JSONL `command`/`file_edit` events with aggregated output, which is a
   better input and a completely different one.

**Verdict:** "revived" can honestly mean *assessed, documented and preserved* — which this doc does — or *retrained
on schema-v1 input*, which is a new model, not a recovery. It cannot honestly mean "load the old adapter and run it".

### 2.5 Licences (for the ethics document, KAN-116)

Adapter `apache-2.0`. Base `DeepSeek-R1-Distill-Llama-8B` is MIT from DeepSeek but is a derivative of Llama 3.1, so
the **Llama 3.1 Community Licence also applies** to any serving or redistribution. The six training pairs come from
the previous team's own recordings; one of them contains a credential (§2.2), so they are fixtures to read, not data
to copy into this repo.

## 3. Options and recommendation

| | Option | Pros | Cons |
|---|---|---|---|
| A | Revive `bria7801/model-3` as the generator | satisfies "revive Model 2" literally; keeps a model in the loop | cannot run on team hardware (§2.3); trained on six examples, five truncated past their target (§2.4); learned only "autotools on Alpine"; trained to copy secrets (§2.2); free-form output with no citations; unbuildable in CI |
| B | Deterministic templates from canonical procedures (port the reference `generate/`) | no model; every line cites evidence; runs in CI; refuses to guess scrubbed values; already proven to build and run (§5) | not "the old model"; needs canonical procedures (KAN-47/75, code only in the reference) |
| C | B plus an **optional** model pass through the router | keeps the mentors' wish alive; the model may only rephrase comments or choose a base image | two paths to test; needs a served model |

**Recommendation: B is the mandatory floor; C is an optional extension; A is not revived as a generator.**

Concretely:

* The template path must pass D1–D11 **on its own**. That is the gate on KAN-74.
* A model pass may only ever (i) rewrite a `# Step n: …` comment or (ii) propose a base image. Its output is accepted
  only if D1–D11 still hold afterwards and every `RUN` line still maps to a recorded step — the same guard shape the
  reference uses for its post-mortem wording model. This is D9.
* Any model call goes through `RouterClient().chat(..., task="generate_artifact")`.

### 3.4 What is worth salvaging from the old model

The six `(session XML, Dockerfile)` pairs in `data/model_3/` are a **free evaluation set that needs no model**: five
of them are "build a GNU source tarball on Alpine", a task the template path can be measured on. Recommend handing
them to [KAN-61](https://alexsworkspace-43428909.atlassian.net/browse/KAN-61)/
[KAN-63](https://alexsworkspace-43428909.atlassian.net/browse/KAN-63) as a benchmark case rather than importing them
as training data, and recording the credential in `1727009556.rec` as a planted-secret case for Phuc's scrubber
answer key. That is a better return on the old work than loading its weights.

## 4. Inputs and outputs

### 4.1 The procedure step (the shared interface)

The generator consumes a **canonical procedure**: an ordered list of steps, each

```
{n, action, support, evidence[], cwd?, why?,  command |  path + diff}
```

`command` xor (`path` + `diff`). `evidence` holds schema-v1 evidence ids, `"<session_id>#<event_id>"`.
This is the shape the reference `procedures.canonical_procedure` produces and `generate/core.py` consumes, so the
port is a port and not a rewrite. Four reviewed examples are in
[`artifacts/acceptance/fixtures/*.procedure.json`](../artifacts/acceptance/fixtures); the acceptance suite checks
their field shape, so they are the contract, not illustrations.

### 4.2 Which events become steps

Decision D1 is settled: artifacts read schema v1 (`contracts/events.py`). Until KAN-102 is ported, an adapter maps
Group 6's mock format (`goal_path`, `tags`, `exit_code`, `file_edit.diff`) onto the step shape. That adapter is
**`artifacts/common/adapters.py`, owned jointly by KAN-74/80/84** — this ticket deliberately does not create it.
What it must implement is the following rule, which the acceptance suite enforces today against the fixtures:

> **Executable steps = Nathan's `generate_runbook` sources, minus read-only diagnostics.**

Checked against `data/samples/mock_events/answer_key.json`: for the Postgres goal the two sets are **identical**;
for the nginx goal the Dockerizer drops exactly one more event, `evt_nginx_02` (`systemctl status nginx`). So the
Dockerizer is strictly stricter than the runbook, and only ever by diagnostics — which is right: a runbook may show
you a command you ran to look around, executable code must not run it.

Consequences worth stating, because they are not obvious:

* **A failed or `mistake`-tagged *command* is dropped. A superseded *file edit* is not.** `evt_nginx_06`'s hunk is
  written against the file as `evt_nginx_03` left it, so dropping the mistaken edit makes the fix unappliable. File
  edits for a path are kept as a whole chain in timestamp order, with the superseded one commented as such. This is
  why `generate_runbook` keeps `evt_nginx_03` too.
* **`secret`-tagged events are dropped entirely** (D11), and the generator refuses a session with no redaction
  marker (`redaction.version` in schema v1; `redaction_version` in PR #3's cast header — KAN-102 fixes the name).
* `support` is the fraction of merged runs a step appeared in. With one recording it is 1.0; multi-run merging is
  KAN-74's `--min-support`.

### 4.3 Output rules (the safety floor, inherited verbatim from the reference)

| Rule | How |
|---|---|
| Stop on the first error | `SHELL ["/bin/bash", "-euo", "pipefail", "-c"]`; `set -euo pipefail` in scripts |
| See before you run | `DRY_RUN=1` prints every step, including patches, and changes nothing |
| Never guess a scrubbed value | `<HOST_1>` → `ARG HOST_1` + `${HOST_1}`; with `-u` set, an unset value **stops the build** |
| Interactive programs are not automated | `vim`, `less`, `ssh`, … become `# interactive, not automated: …` |
| Containers are not machines | `systemctl`, `service`, `docker`, … become comments; `localhost` checks become comments |
| Edits are patches, not overwrites | `patch --forward` with the recorded diff; `$` and backticks stay literal; a drifted file fails loudly |
| Every line is cited | `# Step n: <why>  [session#event …]` |

### 4.4 Six defects in the port source, found by rendering the fixtures through it

The acceptance fixtures were rendered through the reference `generate/core.py` before being reviewed. That exercise
found six things KAN-74 must fix rather than port verbatim. All six are reproducible by rendering
`artifacts/acceptance/fixtures/{postgres,nginx,python_env}.procedure.json`.

| | Defect | Observed | Fix |
|---|---|---|---|
| G1 | `sudo -u <user>` is mangled | `sudo -u postgres psql -c "…"` → `RUN -u postgres psql -c "…"`, which is not a command | only a *bare* leading `sudo` may be stripped; `sudo -u X cmd` → `RUN su X -s /bin/bash -c '<cmd>'` |
| G2 | batch clients treated as interactive | `psql -U app -d appdb -c "SELECT 1;"` → a comment, losing a real verification step | `psql`/`mysql` with `-c`/`-e`/`-f` are not interactive (`spec.BATCH_FLAGS`) |
| G3 | `apt-get install` with no index | `RUN apt-get install -y python3.11-venv` fails on a clean image; the generator's own `patch` layer ends with `rm -rf /var/lib/apt/lists/*` | render an install step as `apt-get update && <cmd> && rm -rf /var/lib/apt/lists/*` in one layer |
| G4 | `COPY . .` emitted unconditionally | emitted for Postgres and nginx, whose every edited path is absolute | emit it only when some step has a **relative** `path` (or a command names a relative file); otherwise a comment saying why not |
| G5 | recorded diffs are hunk-only | every Group 6 `file_edit.diff` starts at `@@`, so `patch` cannot tell which file to open | the adapter synthesises `--- a/<path>` / `+++ b/<path>` (D3b; the suite also asserts the raw data really does lack them, so the requirement cannot rot) |
| G6 | superseded edits | dropping `evt_nginx_03` makes `evt_nginx_06` unappliable | keep file-edit chains whole (§4.2) |

G1–G3 are the reason the mock-session Dockerfiles are **not** shipped as goldens here: they would enshrine broken
output. Only `sandbox.Dockerfile`, which is correct and really builds, is a golden.

## 5. Acceptance test

Runnable now: `cd artifacts && python -m pytest acceptance -q` (see
[`artifacts/acceptance/README.md`](../artifacts/acceptance/README.md)). Ids are the ones in Jira; `spec.CHECKS` is the
machine-readable copy and a test fails if an id loses its coverage.

| id | Pass condition | Today |
|---|---|---|
| D1 | A Dockerfile rendered from a procedure builds with BuildKit, exit 0 | **passes** (real `docker build`) |
| D2 | The image runs under `--network none --read-only --cap-drop ALL --security-opt no-new-privileges --memory 256m --pids-limit 128 --tmpfs /tmp:rw,size=16m` and the recorded effects are visible (`port = 8080`, `hello from /srv/app`, the build arg) | **passes** |
| D3 | A `file_edit` becomes a `patch --forward` heredoc; `$` and backticks survive literally (`price = $6 \`not a command\``) | **passes** (static + in-container) |
| D3b | Every diff reaching the renderer has `--- a/<path>` / `+++ b/<path>` headers | **passes** |
| D4 | No mistake-tagged, failed, `secret`-tagged or read-only event becomes a step, and the step set equals `generate_runbook` minus diagnostics | **passes** |
| D5 | Interactive and host-only commands appear as comments, never as `RUN` | **passes** |
| D6 | `<HOST_1>` → `ARG HOST_1`; no literal guess anywhere; and the build **fails** when the value is not supplied | **passes** (both halves) |
| D7 | Bad input (malformed JSON, empty procedure, unscrubbed session, a diff containing the heredoc terminator) exits 1 with a message and no traceback | **skips** — needs KAN-74's CLI (on 2026-12-02 the skip reason names `artifacts/tests/test_bad_input.py`, which does not exist) |
| D8 | Every emitted step carries at least one well-formed `session#event` id | **passes** |
| D9 | Model-written output is rejected unless D1–D8 still hold | **skips** — needs KAN-65's GPU and the adapter |
| D10 | The sandbox flag list is asserted verbatim, so weakening it fails a test | **passes** |
| D11 | The planted secret and its event never reach a procedure or an artifact | **passes** |

Result on 2026-11-05 in `artifacts/acceptance/`: **20 passed, 5 skipped**, with Docker 29.2.1 present, in
`mode=fixture` (no renderer existed yet). Re-run on 2026-12-02 on `main` at `78a03da`
(`cd artifacts && python -m pytest acceptance`): `mode=module (artifacts.generate.core.to_dockerfile)`, `docker=yes`,
**20 passed, 5 skipped**. The 5 skips are D7, D9 and the three `test_model2.py` checks.

**Skip rules.** D1/D2/D3/D6-negative skip when the Docker daemon is absent, and skip (never fail) when a build fails
only because there is no network for the base image or `apt` (`conftest.skip_if_offline`). D7 skips until KAN-74's CLI
exists. D9 and the `test_model2.py` checks skip naming KAN-65 and the adapter; `AUTODOCS_MODEL2_ADAPTER` turns the
adapter-shape check on against a locally provided copy. **Nothing in the suite downloads model weights.**

**Not vacuous.** Injecting the two violations the design is most afraid of — a secret-tagged event as a step, and a
guessed value for a scrubbed placeholder — fails 5 of the 20 passing tests (D4 ×2, D6 ×2, D11).

**Mode.** The suite reports `mode=module` when a renderer is importable (`artifacts.generate.core` on `main`; the
planned `artifacts/dockerize` was never written), and `mode=fixture` otherwise. In fixture mode a pass means the
criteria are executable and satisfiable; it does not by itself mean autodocs has a working generator. KAN-76 should import `spec.SANDBOX_FLAGS`, `spec.HEREDOC` and `spec.CHECKS`
rather than restate them.

## 6. Plan by sprint

| Ticket | Work | Gate |
|---|---|---|
| **KAN-73** (this) | assessment, design, D1–D11 runnable in `artifacts/acceptance/` | 20 pass / 5 skip; §7 agreed |
| [KAN-74](https://alexsworkspace-43428909.atlassian.net/browse/KAN-74) | `artifacts/dockerize/` (`render.py`, `procedure.py`, `__main__.py`) + `artifacts/common/adapters.py`, fixing G1–G6 | `AUTODOCS_ACCEPTANCE_MODE=module pytest acceptance` passes D1–D8, D10, D11 |
| [KAN-76](https://alexsworkspace-43428909.atlassian.net/browse/KAN-76) | `artifacts/tests/` — full sandbox matrix and the D7 bad-input matrix; `artifacts/HANDOVER.md` | D7 stops skipping |
| [KAN-80](https://alexsworkspace-43428909.atlassian.net/browse/KAN-80) / [KAN-84](https://alexsworkspace-43428909.atlassian.net/browse/KAN-84) | post-mortems and training records on the same adapter and the same citation rule | D8/D11 extended to those artifact types |
| [KAN-113](https://alexsworkspace-43428909.atlassian.net/browse/KAN-113) | `artifacts/api.py` — the `Artifact` contract the dashboard exports | not pre-empted here |
| [KAN-107](https://alexsworkspace-43428909.atlassian.net/browse/KAN-107) | CI runs `cd artifacts && python -m pytest acceptance tests -q`, `timeout-minutes: 20` | Docker present on `ubuntu-latest`; the *run* still has no network |
| Optional, needs [KAN-65](https://alexsworkspace-43428909.atlassian.net/browse/KAN-65) | one real generation with the old adapter, output and timing attached to the ticket | D9 stops skipping, or "not runnable this term" is recorded |

## 7. Needs agreement (not decided by this ticket)

1. **Option C at all.** Is an optional model pass worth two code paths, given that the mentors' wish is "Model 2
   integrated" and §2.4 says the old adapter would have to be retrained? A defensible alternative is B only, with
   §3.4's benchmark as the honest honouring of the old work. **Group 5 + one mentor.**
2. **"Revived" means assessed, not serving.** Confirm this reading of KAN-14 before the Nov 19 cutoff, or book
   KAN-65 GPU time for the retraining question.
3. **The step-filter rule** (§4.2) is stricter than `generate_runbook` by exactly the read-only diagnostics.
   **Nathan** to confirm, since his `answer_key.json` is the other half of the check.
4. **`sudo -u X` → `su X -s /bin/bash -c`** (G1) changes semantics in a container that has no such user. Agree the
   fallback: comment the step out, or `USER`?
5. **Docker in CI** is assumed present on `ubuntu-latest` with network at build time only. **KAN-107.**
6. Nothing here is written to `contracts/`, `data/samples/`, `web/`, `artifacts/common/adapters.py` or
   `artifacts/api.py`.

## Appendix A — re-verifying the assessment (all read-only, no weights)

```bash
curl -s https://huggingface.co/api/models/bria7801/model-3/tree/main
curl -s https://huggingface.co/bria7801/model-3/raw/main/adapter_config.json
gh api repos/CSC392-CSC492-Building-AI-ML-systems/educational-AI-agent/contents/data/model_3/inputs \
  --jq '.[] | "\(.name) \(.size)"'
gh api repos/CSC392-CSC492-Building-AI-ML-systems/educational-AI-agent/contents/models/model_3/model_3.ipynb
```

## Appendix B — the trained prompt format

Alpaca-style, 4,548 characters, two `{}` slots (XML in, Dockerfile out), reply split on `### Response:`
(`model_3.ipynb` cell 6, inference cell 18). Its task line: *"You are given an annotated session recording in XML
format … Your task is to generate a runnable Dockerfile that replicates the documented process."* It requires
`<annotations>/<layer>/<annotation>` plus `<user_input>`/`<system_output>`, pins
`FROM registry.hub.docker.com/library/alpine:latest` for Alpine sessions, tells the model to ignore mis-typed
commands, and ends with a worked `help2man` example. The full text is Apache-2.0 and public in the notebook; it is
referenced rather than copied here so there is one source of truth.

## Appendix C — reference implementation

`phintruong/CSC398@kan-102-event-schema` (local clone `/Users/notjackl3/Programming/CSC398`):
`contracts/events.py` (schema v1), `procedures/core.py` (`canonical_procedure`, `normalize_command`, `_good`),
`generate/core.py` (templates), `generate/__main__.py` (CLI), `tests/test_sandbox.py` (the D1–D3 ancestor),
`docs/design/automation.md` (the safety rules in §4.3). KAN-74/76 port from these; §4.4 lists what not to port verbatim.
