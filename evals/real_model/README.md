# KAN-128 · real-model smoke

```bash
PYTHONPATH=.:runtime:knowledge python -m evals.real_model
PYTHONPATH=.:runtime:knowledge python -m evals.real_model --require-model --out runs/kan128-smoke.json
```

Runs Model 1 tagging, the interviewer, `generate_runbook` and `ask` through the
router. Without a healthy `ROUTER_URL` (default `http://localhost:8000`) the
script exits 0 with `SKIP`. CI calls it on every run; weekly jobs upload the
JSON report when present.
