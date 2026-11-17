# KAN-128 · real-model smoke

```bash
python -m evals.real_model
python -m evals.real_model --require-model --out runs/kan128-smoke.json
```

Runs Model 1 tagging, the interviewer, `generate_runbook` and `ask` through the
router to its served local model, and checks that each caller used the model's
reply (a fallback counts as a failure). Every call is `local_only`. Without a
router, or with a router whose local model doesn't answer, every stage is skipped
and it exits 0 (`--require-model`: 1). Design: [docs/KAN-128-model-smoke.md](../../docs/KAN-128-model-smoke.md).
