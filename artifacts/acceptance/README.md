# artifacts/acceptance/ — what "the artifact generator works" means

KAN-73 · the executable half of [`docs/KAN-14-dockerfile.md`](../../docs/KAN-14-dockerfile.md).

This suite is the **acceptance test for Group 5's artifact generation**, written before the
generator exists so that the criteria are agreed and runnable rather than aspirational. It is
deliberately generator-agnostic: the same checks run against the reviewed fixtures today and
against [KAN-74](https://alexsworkspace-43428909.atlassian.net/browse/KAN-74)'s renderer the day
it lands, without being rewritten.

## Run it

```bash
cd artifacts
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest acceptance -q          # add -rs to read every skip reason
```

The first two report-header lines say which mode and whether Docker was found:

```
KAN-73 acceptance: mode=module (artifacts.generate.core.to_dockerfile)
KAN-73 acceptance: docker=yes
```

| Mode | When | What a pass means |
|---|---|---|
| `fixture` | no renderer is importable, or `AUTODOCS_ACCEPTANCE_MODE=fixture` | the criteria are executable and satisfiable: a real Dockerfile really builds, really runs under the sandbox flags, and the reviewed procedures really satisfy the input contract. It says nothing about autodocs code, because there is none yet. |
| `module` | `artifacts.generate.core` (KAN-75, on `main`) or `artifacts/dockerize` (KAN-74) is importable | the same checks run against the real renderer's output. This is the default on `main`, whatever directory pytest starts from. |

`AUTODOCS_ACCEPTANCE_MODE=fixture|module|auto` forces a mode (default `auto`).
`AUTODOCS_MODEL2_ADAPTER=/path/to/adapter` turns on the Model 2 checks in `test_model2.py`.
Nothing in this suite downloads model weights.

## What is checked

The ids are the ones in the design doc and in Jira; `spec.CHECKS` is the machine-readable copy
and `test_every_check_is_covered` fails if an id loses its test.

| id | Criterion | Runs today? |
|---|---|---|
| D1 | A Dockerfile rendered from a procedure builds with BuildKit | yes, with Docker |
| D2 | The image runs under the locked-down flags and the recorded effects are visible | yes, with Docker |
| D3 | `file_edit` → `patch --forward` heredoc; `$` and backticks stay literal | yes (static + in-container) |
| D3b | Every diff handed to the renderer carries `--- a/<path>` / `+++ b/<path>` headers | yes |
| D4 | Mistake-tagged events and read-only diagnostics never become `RUN` lines, and the step filter equals Group 6's `generate_runbook` rule minus diagnostics | yes |
| D5 | Interactive programs and host-only commands become comments | yes |
| D6 | Scrubbed placeholders become `ARG`; the build refuses to guess a value | yes (both halves) |
| D7 | Bad input exits 1 with a message, no traceback | skips — needs KAN-74's CLI |
| D8 | Every emitted step cites its evidence ids | yes |
| D9 | Model-written output is rejected unless D1–D8 still hold | skips — needs KAN-65's GPU and the adapter |
| D10 | The sandbox flag list is asserted, not assumed | yes |
| D11 | Secret-tagged events never reach the output | yes |

Skips always name the ticket or resource that would provide the missing piece. A skip is never a
pass: `pytest -rs` prints every one.

## Files

| File | What it is |
|---|---|
| `spec.py` | the criteria, the sandbox flag list, the input-contract rules and the Model 2 assessment facts, as data. No generator imports. |
| `generators.py` | mode resolution: reviewed fixtures, or the shipped renderer's `to_dockerfile` (`artifacts.generate.core`, else `artifacts/dockerize`) |
| `conftest.py` | `docker`, `build_context`, `procedures`, `rendered` fixtures; `skip_if_offline` |
| `test_acceptance.py` | one test per D-id |
| `test_model2.py` | the checks option A (reviving `bria7801/model-3`) would have to pass |
| `fixtures/*.procedure.json` | reviewed procedures. `sandbox` is synthetic and self-contained; `python_env`, `postgres` and `nginx` were derived by hand from `data/samples/mock_events/sessions/` (read-only) and are the input-contract examples KAN-74's adapter must reproduce. |
| `fixtures/sandbox.Dockerfile` | the reviewed target output for the `sandbox` procedure: rendered once with the reference `generate/core.py` (`phintruong/CSC398@kan-102-event-schema`), heredoc terminator renamed to `AUTODOCS_PATCH_EOF`, then read line by line. It is an acceptance target, not generator output. |
| `fixtures/context/` | the build context the `sandbox` procedure edits (`app.cfg`, with a `$` and backticks in it on purpose) |

## Relationship to the other Group 5 tickets

* [KAN-74](https://alexsworkspace-43428909.atlassian.net/browse/KAN-74) was planned to build `artifacts/dockerize/`.
  That folder was never written; `artifacts.generate.core` (KAN-75) is the renderer on `main`, and the suite
  already runs in `module` mode against it. `generators.py` still falls back to `artifacts/dockerize` if it ever
  appears. `fixtures/*.procedure.json` remain the reviewed input-contract examples.
* [KAN-76](https://alexsworkspace-43428909.atlassian.net/browse/KAN-76) owns the full sandbox matrix and the
  bad-input matrix (D7) against the real CLI. It was planned as `artifacts/tests/`; the sandbox tests landed as
  `artifacts/generate/tests/test_sandbox.py`, and no bad-input matrix exists yet, so D7 still skips. It should import
  `spec.SANDBOX_FLAGS`, `spec.HEREDOC` and `spec.CHECKS` rather than restating them, so there is
  one copy of the boundary.
* This folder does not create `artifacts/common/adapters.py` or `artifacts/api.py`. Those belong
  to KAN-74/80/84 and KAN-113; see the design doc's "Inputs and outputs" section for what they
  have to provide.
