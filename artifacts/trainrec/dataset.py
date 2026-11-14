"""Package training records for the data flywheel (KAN-83 -> 2.1.27).

    python -m artifacts.trainrec dataset SESSIONS_DIR -o out_dir [--tasks tasks.json] [--dev 0.1 --test 0.1 --salt v1]

Writes, per split (train/dev/test):
  sft.<split>.jsonl   {"messages": [system, user, assistant], "meta": {...}}      (chat SFT)
  dpo.<split>.jsonl   {"prompt": [system, user], "chosen": [assistant], "rejected": [assistant], "meta": {...}}
and manifest.json (counts, which sessions went where, redaction versions, policy skips),
and splits.lock.json (every session's split, reused by the next build).

Splits are by **task**, so repeated runs of one task never straddle train and
test:

* the task of a session is its **curated** id: ``--tasks tasks.json``
  (``{"session id": "task id"}``) or a ``task`` field in the session header.
  Only curated ids guarantee no leakage;
* sessions with no curated id are grouped by the same-task heuristic
  (understanding.procedures, on successful non-diagnostic steps only, so
  added ``ls``/``pwd`` don't split a task). Those groups are written to the
  manifest as ``proposed_groups`` for review: the heuristic can miss.

Splits never move: a session already in splits.lock.json keeps its split, a
new run of a known task joins that task's split, and a new session that would
join two tasks already in different splits is held out (``conflicts`` in the
manifest) until a person assigns its task. Records are deduplicated by id. The
user prompt is the same text the streaming annotator sends at serving time
(streaming.build_prompt) and the answer has every field the serving parser
reads (trainrec.response_labels), so training and serving match.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Iterable

from contracts import read_session, validate_session

from .core import allowed, export_preferences, export_sft

SYSTEM = "You annotate terminal events to help a learner understand a recorded work session."


def split_of(session_id: str, dev: float, test: float, salt: str) -> str:
    h = int(hashlib.sha256(f"{salt}:{session_id}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    return "test" if h < test else "dev" if h < test + dev else "train"


LOCK = "splits.lock.json"


def _task_run(h, evs):
    """A session as a run of its successful, state-changing steps (what the task *is*)."""
    from understanding.procedures import make_run
    from understanding.procedures.core import Run, _good

    run = make_run(h, evs)
    keep = [k for k, s in enumerate(run.steps) if _good(s)]
    return Run(run.session, [run.steps[k] for k in keep], [run.vectors[k] for k in keep])


def task_groups(sessions, threshold: float | None = None) -> dict[str, str]:
    """session id -> group key (smallest session id in its same-task cluster). A proposal, not a guarantee."""
    from understanding.procedures import same_task_score
    from understanding.procedures.__main__ import SAME_TASK_THRESHOLD

    thr = SAME_TASK_THRESHOLD if threshold is None else threshold
    runs = [_task_run(h, evs) for h, evs in sessions]
    parent = {r.session: r.session for r in runs}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, a in enumerate(runs):
        for b in runs[i + 1 :]:
            if same_task_score(a, b) >= thr:
                ra, rb = find(a.session), find(b.session)
                parent[max(ra, rb)] = min(ra, rb)
    return {r.session: find(r.session) for r in runs}


def _user_prompt(record: dict) -> str:
    from understanding.streaming.annotator import INSTRUCTIONS

    inp = record["input"]
    lines = [INSTRUCTIONS, "", "Earlier events:"]
    lines += [json.dumps(c, ensure_ascii=False) for c in inp["context"]]
    lines += ["", "Event to annotate:", json.dumps(inp["target"], ensure_ascii=False)]
    return "\n".join(lines)


def _answer(labels: dict) -> str:
    return json.dumps(labels, ensure_ascii=False)


def _meta(record: dict) -> dict:
    p = record["provenance"]
    return {"id": record["id"], "session": p["session"], "evidence": p["evidence"], "redaction": p["redaction"],
            "license": p["license"], "label_source": p["label_source"]}


def to_sft_chat(record: dict) -> dict:
    return {"messages": [{"role": "system", "content": SYSTEM},
                         {"role": "user", "content": _user_prompt(record)},
                         {"role": "assistant", "content": _answer(record["output"])}],
            "meta": _meta(record)}


def to_dpo(record: dict) -> dict:
    return {"prompt": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": _user_prompt(record)}],
            "chosen": [{"role": "assistant", "content": _answer(record["chosen"])}],
            "rejected": [{"role": "assistant", "content": _answer(record["rejected"])}],
            "meta": _meta(record)}


def assign_splits(session_ids: list[str], curated: dict[str, str], proposed: dict[str, str], lock: dict[str, str],
                  dev: float, test: float, salt: str) -> tuple[dict[str, str], dict[str, str], list[dict]]:
    """(split per session, task key per session, conflicts). Locked sessions never move.

    Every session gets exactly one task key before any split is chosen, so
    groups never overlap: a curated session's key is its task; an uncurated
    one joins the curated task its proposed group contains, or the proposed
    group itself when it contains none. An uncurated session whose group
    holds two different curated tasks, or whose task is locked into two
    splits, is held out (a conflict) instead of guessed."""
    conflicts: list[dict] = []
    key: dict[str, str] = {}
    for sid in session_ids:
        if sid in curated:
            key[sid] = "task:" + curated[sid]
            continue
        tasks = sorted({curated[s] for s in session_ids if s in curated and proposed.get(s) == proposed.get(sid)})
        if len(tasks) > 1 and sid not in lock:
            conflicts.append({"session": sid, "task": "auto:" + str(proposed.get(sid)),
                              "reason": "its proposed group holds curated tasks " + ", ".join(tasks)})
            continue
        key[sid] = ("task:" + tasks[0]) if len(tasks) == 1 else ("auto:" + str(proposed.get(sid)))
    members: dict[str, list[str]] = {}
    for sid in sorted(key):
        members.setdefault(key[sid], []).append(sid)
    split: dict[str, str] = {}
    for k in sorted(members):
        group = members[k]
        known = sorted({lock[s] for s in group if s in lock})
        for s in group:
            if s in lock:
                split[s] = lock[s]
        if len(known) > 1:
            conflicts += [{"session": s, "task": k, "splits": known} for s in group if s not in lock]
            continue
        target = known[0] if known else split_of(k.split(":", 1)[1], dev, test, salt)
        for s in group:
            split.setdefault(s, target)
    return split, key, conflicts


def build(session_files: Iterable[Path], out_dir: Path, dev: float = 0.1, test: float = 0.1, salt: str = "v1",
          tasks: dict[str, str] | None = None) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    rows: dict[tuple[str, str], list[str]] = {}
    seen: set[str] = set()
    lock_path = out_dir / LOCK
    lock = json.loads(lock_path.read_text(encoding="utf-8")) if lock_path.exists() else {}
    if lock and lock.get("salt") != salt:
        raise ValueError(f"{lock_path} was built with salt {lock.get('salt')!r}; use the same salt or a new directory")
    manifest = {"salt": salt, "dev": dev, "test": test, "splits": {}, "skipped": [], "redaction_versions": [],
                "duplicates_dropped": 0}
    sessions = []
    for path in sorted(session_files):
        try:
            h, evs = read_session(path)
        except (OSError, ValueError) as e:
            manifest["skipped"].append({"session": Path(path).name, "reason": str(e)})
            continue
        ok, why = allowed(h)
        errs = validate_session(h, evs) if ok else []
        if errs:  # export would refuse it: leave it out of every split
            ok, why = False, f"not valid events-v1: {errs[:3]}"
        if not ok:
            manifest["skipped"].append({"session": h.get("id", Path(path).name), "reason": why})
            continue
        sessions.append((h, evs))
    group = task_groups(sessions)
    curated = {h["id"]: str(h["task"]) for h, _ in sessions if isinstance(h.get("task"), str) and h["task"]}
    curated.update({k: v for k, v in (tasks or {}).items() if k in group})
    splits, keys, conflicts = assign_splits([h["id"] for h, _ in sessions], curated, group,
                                            dict(lock.get("sessions", {})), dev, test, salt)
    manifest["tasks"] = {sid: k for sid, k in sorted(keys.items())}
    manifest["proposed_groups"] = sorted({tuple(sorted(s for s, g in group.items() if g == key)) for key in group.values()
                                          if sum(1 for g in group.values() if g == key) > 1 and
                                          not all(s in curated for s, g in group.items() if g == key)})
    manifest["conflicts"] = conflicts
    for h, evs in sessions:
        if h["id"] not in splits:
            continue  # held out: its task is in two splits already (see conflicts)
        split = splits[h["id"]]
        manifest["splits"].setdefault(split, {"sessions": [], "sft": 0, "dpo": 0})["sessions"].append(h["id"])
        v = h["redaction"]["version"]
        if v not in manifest["redaction_versions"]:
            manifest["redaction_versions"].append(v)
        for kind, records, conv in (("sft", export_sft(h, evs), to_sft_chat), ("dpo", export_preferences(h, evs), to_dpo)):
            for r in records:
                if r["id"] in seen:
                    manifest["duplicates_dropped"] += 1
                    continue
                seen.add(r["id"])
                rows.setdefault((kind, split), []).append(json.dumps(conv(r), ensure_ascii=False))
                manifest["splits"][split][kind] += 1
    for split in ("train", "dev", "test"):
        for kind in ("sft", "dpo"):
            lines = rows.get((kind, split), [])
            (out_dir / f"{kind}.{split}.jsonl").write_text("".join(l + "\n" for l in lines), encoding="utf-8", newline="\n")
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    locked = {**lock.get("sessions", {}), **splits}
    lock_path.write_text(json.dumps({"salt": salt, "sessions": dict(sorted(locked.items()))}, indent=2) + "\n",
                         encoding="utf-8")
    return manifest
