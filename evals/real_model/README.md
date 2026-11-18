# KAN-128 · real-model smoke

```bash
python -m evals.real_model
python -m evals.real_model --require-model --out runs/kan128-smoke.json
python -m evals.real_model --stage model0 --model0 http://127.0.0.1:8081
```

Runs Model 1 tagging, the interviewer, `generate_runbook` and `ask` through the
router to its served local model, and checks that each caller used the model's
reply (a fallback counts as a failure). Every call is `local_only`. Without a
router, or with a router whose local model doesn't answer, every stage is skipped
and it exits 0 (`--require-model`: 1). The `model0` stage (KAN-150) calls the
Model 0 boundary service at `$MODEL0_URL` directly, since it isn't behind the
router, and skips when that service or its model isn't up. Design: [docs/KAN-128-model-smoke.md](../../docs/KAN-128-model-smoke.md).
