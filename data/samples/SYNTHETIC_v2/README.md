# SYNTHETIC_v2: mock DevOps terminal sessions (synthetic, never a result)

**Everything in this folder is made up.** No command here was typed by a person and no output came from a real
machine. `make_corpus.py` writes it from a fixed seed, so a rerun gives the same bytes. Users are `alice`, `bob`,
`carol` and `deploy`; hosts are `*.example.com` and `10.0.0.x`. There are no real hosts, users, keys or passwords.

It exists so the KAN-40, KAN-48, KAN-52 and KAN-68 tools could be run end to end on 2026-11-25 while the real
data waits on KAN-101 (decision D13 in `docs/decisions-2026-11-16.md`). **A number computed on this corpus is a
mock number.** Every results file made from it carries `"synthetic": true` and `"counts_as_result": false`, and
every doc or Jira line that quotes one says "on synthetic mock data". The real data slots (`labels_v1.jsonl`,
`split_v1.json`, `same_task_v1.json`, the pilot forms, `candidate.json`, the `floor.*` slots of
`evals/rules.json`) never receive anything from here.

## What is in it

31 sessions of 9 tasks, 3 or 4 runs each by different made-up users:

| Task | Project (for *related* pairs) | Runs |
|---|---|---|
| `nginx-port-conflict` (apache2 holds port 80) | `web-frontend` | 4 |
| `systemd-restart-after-config-error` (nginx reload fails on a missing `;`) | `web-frontend` | 3 |
| `docker-build-missing-dependency` (`requests` not in requirements.txt) | `api-service` | 4 |
| `docker-compose-up` (needs a `.env`) | `api-service` | 3 |
| `python-venv-pip-install` | `py-tools` | 4 |
| `package-cleanup` (`apt autoremove` / `pip uninstall`) | - | 3 |
| `git-merge-conflict` | - | 4 |
| `ssh-key-setup` | - | 3 |
| `disk-full-cleanup` (`du`, `journalctl --vacuum-size`) | - | 3 |

Runs vary in command order (independent steps swap), typos, wrong flags, permission errors, missing tools,
extra looking around and retries. **Every task has a short run (4 commands) and a long run (32-34 commands)**,
because short-vs-long pairs are the known weak spot of `same_task_score` (it divides by the longer run), and the
mock has to show that rather than hide it. The two `web-frontend` tasks and the two `api-service` tasks share
tools (`systemctl`/`nginx`, `docker`) but not goals, so they make the *related* hard negatives.

Pairs: 39 *same*, 24 *related*, 402 *different*. Tag split (session level): 12 test, 4 dev, 15 train.
Gold tags (`goal`, `tool`, `result`, `mistake`) are known by construction for each of the 163 events; `mistake`
uses the 8-value cause enum of AnnotationStandard v1.0.

| Path | Format | Read by |
|---|---|---|
| `sessions/<id>.events.jsonl` | events-v1 session files, one gold annotation per event | `understanding.procedures.evaluate`, `artifacts.trainrec dataset` |
| `<DIR>/<id>_parsed.xml`, **not committed** | Parser 0 event XML (prompt and echo in `<system_output>`, keys in `<user_input>`), written by `--xml-out DIR`; the repo keeps event XML out of `data/` (`artifacts/acceptance/test_model2.py`), so set `AUTODOCS_EVENT_XML_DIR=DIR` | `understanding/tagging/events.py`, `tagging.model1`, `tagging.baseline` |
| `corpus_SYNTHETIC_v2.json` | manifest: task, project, user, length, split and gold tags per session | the derived files below |
| `../../../understanding/procedures/data/same_task_SYNTHETIC_v2.json` | same-task pair labels, same shape as `same_task_v1.json` | KAN-48 mock run |
| `../../../understanding/tagging/data/split_SYNTHETIC_v2.json` | tag split, same shape as `split_v1.json` plus `train` | KAN-40 / KAN-52 mock runs (`AUTODOCS_TAG_SPLIT`) |
| `../../../understanding/tagging/data/labels_SYNTHETIC_v2.jsonl` | gold tags, same shape as `labels_v1.jsonl` | `tagging.score`, `tagging.compare` |

## Regenerate and check

```sh
python data/samples/SYNTHETIC_v2/make_corpus.py           # rewrite every file above
python data/samples/SYNTHETIC_v2/make_corpus.py --check   # exit 1 if a committed file is stale
python data/samples/SYNTHETIC_v2/make_corpus.py --xml-out ~/autodocs-SYNTHETIC_v2-xml   # event XML, outside the repo
python data/samples/SYNTHETIC_v2/make_corpus.py --mark-result <results.json>   # label a tool's output as mock
```

`understanding/procedures/tests/test_synthetic_v2_corpus.py` checks that the generator is deterministic, that the
session files pass the events-v1 validator, that the event XML rebuilds exactly the generated commands, that the
splits and pairs are as large as the mock runs need, and that nothing looks like a secret, a real host or a real
user.

## Used by

| Ticket | Run on this corpus | Result file |
|---|---|---|
| KAN-48 | same-task precision at the unchanged 0.40 threshold | `understanding/procedures/results/same_task_SYNTHETIC_v2-2026-11-25.json` |
| KAN-40 | held-out tag F1, a real model's predictions on the mock events | `understanding/tagging/results/kan40_SYNTHETIC_v2.json` |
| KAN-52 | speed and dev quality of quantized models on mock prompts | `runtime/eval/results/quant_SYNTHETIC_*` |
| KAN-68 | SFT / DPO CPU smoke runs on the train sessions, and the selection demo | `evals/results/flywheel/*_SYNTHETIC_v2.json`, `evals/results/flywheel_SYNTHETIC_demo/` |
