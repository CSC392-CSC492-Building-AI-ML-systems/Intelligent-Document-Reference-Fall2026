"""Teacher rationales and teacher labels through the model router (KAN-67, matrix rows ``rat_v0`` and ``distil_v0``).

    python -m evals.flywheel.rationales --dataset data/private/flywheel/datasets/NAME --mode explain \\
        --out data/private/flywheel/teacher/NAME.explain.jsonl
    python -m evals.flywheel.rationales --dataset ... --mode label --out data/private/flywheel/teacher/NAME.label.jsonl

``explain``: the teacher sees the event and its gold labels and writes why they fit (for ``rat_v0``).
``label``: the teacher sees the event only and writes a rationale and its own labels (for ``distil_v0``).
``python -m evals.flywheel.distill`` turns either file into a training folder.

Rules (docs/KAN-12-flywheel.md section 8, evals/flywheel/README.md):

* Every call is ``RouterClient().chat(messages, task="other")``. This module has no model client of its own and no
  fallback: if the router cannot be reached the tool stops with exit 1.
* It refuses to run (exit 2) unless ``DECISIONS.md`` row D-TEACHER is ``decided``, and it only accepts replies from
  the targets that row names (``local`` and/or ``cloud``). Cloud not approved -> every call is ``local_only``; a reply
  that still says ``cloud`` stops the run (exit 3).
* Only ``train`` rows are sent. Dev rows are scored, so a rationale for them would leak into training; test rows are
  for the final audit.
* The output holds teacher text about recorded events, so it is written under ``data/private/`` only. A run that stops
  part-way keeps what it wrote; the next run with the same ``--out`` skips rows already done.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable

from .predict import REPO, check_private

DECISIONS = Path(__file__).resolve().parent / "DECISIONS.md"
TASK = "other"  # runtime/README.md: the Evals row of the task table
MAX_WORDS = 80
MODES = ("explain", "label")
EXPLAIN = ("\n\nThe correct labels for the event to annotate are:\n{gold}\n\nIn at most 80 words, explain why these "
           "labels fit the event. Reply with the explanation only, without JSON.")
LABEL = ("\n\nFirst, on one line starting with \"Rationale:\", explain in at most 80 words which labels fit the event "
         "and why. Then output the JSON object.")


class TeacherNotApproved(RuntimeError):
    """D-TEACHER is not decided, or names no target this tool can use."""


class TeacherPolicyError(RuntimeError):
    """A reply came from a target D-TEACHER did not approve."""


def approved_targets(decisions: Path = DECISIONS) -> frozenset[str]:
    """The targets (``local``, ``cloud``) the D-TEACHER row approves. Raises unless the row is decided.

    The row's Chosen column is written by a person (DECISIONS.md rules); this only reads it.
    """
    for line in decisions.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells and cells[0] == "D-TEACHER":
            break
    else:
        raise TeacherNotApproved(f"no D-TEACHER row in {decisions.name}")
    status, chosen = cells[2].replace("*", "").strip().lower(), cells[3].lower() if len(cells) > 3 else ""
    if not status.startswith("decided"):
        raise TeacherNotApproved(f"D-TEACHER is {status or 'empty'!r} in {decisions.name}; no teacher is approved, "
                                 "so rat_v0 and distil_v0 stay blocked-no-teacher")
    targets = frozenset(t for t in ("local", "cloud") if re.search(rf"\b{t}\b", chosen))
    if not targets:
        raise TeacherNotApproved("D-TEACHER is decided but its Chosen column names neither local nor cloud")
    return targets


def clean_rationale(text: str) -> str:
    """One paragraph, at most 80 words, no braces (the serving parser takes the first ``{`` as the answer)."""
    text = re.sub(r"(?i)^\s*rationale\s*:\s*", "", text or "")
    words = re.sub(r"[{}]", "", text).split()
    return " ".join(words[:MAX_WORDS])


def messages_for(row: dict, mode: str) -> list[dict]:
    """The dataset row's own system + user messages (train/serve parity) with the teacher instruction appended."""
    system, user = row["messages"][0], row["messages"][1]
    extra = EXPLAIN.format(gold=row["messages"][-1]["content"]) if mode == "explain" else LABEL
    return [dict(system), {"role": "user", "content": user["content"] + extra}]


def read_reply(text: str, mode: str) -> dict:
    """Rationale and (label mode) labels from one reply. A reply without JSON keeps its rationale, drops labels."""
    if mode == "explain":
        return {"rationale": clean_rationale(text) or None, "labels": None, "parsed": False}
    from understanding.streaming.annotator import parse_labels

    start, end = text.find("{"), text.rfind("}")
    ok = False
    if start != -1 and end > start:
        try:
            ok = isinstance(json.loads(text[start : end + 1]), dict)
        except ValueError:
            ok = False
    head = text[:start] if start != -1 else text
    return {"rationale": clean_rationale(head) or None, "labels": parse_labels(text) if ok else None, "parsed": ok}


def _done(out: Path) -> set[str]:
    if not out.is_file():
        return set()
    return {json.loads(line)["id"] for line in out.read_text(encoding="utf-8").splitlines() if line.strip()}


def generate(rows: Iterable[dict], client: Any, mode: str, targets: frozenset[str], out: Path,
             temperature: float = 0.2) -> dict:
    """Ask the teacher about each row through ``client.chat``; append one line per row to ``out``. Returns counts."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    out = check_private(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    done = _done(out)
    counts = {"n_requested": 0, "n_skipped_done": 0, "n_with_rationale": 0, "n_with_labels": 0, "n_no_json": 0}
    with out.open("a", encoding="utf-8") as fh:
        for row in rows:
            rid = row["meta"]["id"]
            if rid in done:
                counts["n_skipped_done"] += 1
                continue
            counts["n_requested"] += 1
            reply = client.chat(messages_for(row, mode), task=TASK, local_only="cloud" not in targets,
                                temperature=temperature)
            if reply.target not in targets:
                raise TeacherPolicyError(f"the router answered from {reply.target or 'an unnamed target'!r}; "
                                         f"D-TEACHER approves {sorted(targets)}")
            got = read_reply(reply.text, mode)
            counts["n_with_rationale"] += got["rationale"] is not None
            counts["n_with_labels"] += got["labels"] is not None
            counts["n_no_json"] += mode == "label" and not got["parsed"]
            fh.write(json.dumps({"id": rid, "mode": mode, **got,
                                 "teacher": {"model": reply.model, "target": reply.target, "rule": reply.rule}},
                                ensure_ascii=False) + "\n")
            fh.flush()
    return counts


def router_client(**kwargs: Any):
    """The router's own client (runtime/model_router/client.py, ROUTER_URL); never a provider SDK."""
    try:
        from model_router.client import RouterClient
    except ImportError:
        sys.path.insert(0, str(REPO / "runtime"))
        from model_router.client import RouterClient
    return RouterClient(**kwargs)


def main(argv: list[str] | None = None, client: Any = None) -> int:
    p = argparse.ArgumentParser(prog="python -m evals.flywheel.rationales", description=__doc__.split("\n\n")[0])
    p.add_argument("--dataset", type=Path, required=True, help="a folder written by `python -m artifacts.trainrec dataset`")
    p.add_argument("--mode", choices=MODES, required=True)
    p.add_argument("--out", type=Path, required=True, help="JSONL under data/private/ (teacher text about events)")
    p.add_argument("--split", default="train", help="always train: dev is scored and test is the final audit")
    p.add_argument("--limit", type=int, help="first N rows only")
    p.add_argument("--decisions", type=Path, default=DECISIONS, help=argparse.SUPPRESS)
    a = p.parse_args(argv)
    if a.split != "train":
        print(f"refused: rationales are for train rows only ({a.split} is scored, so a rationale would leak)",
              file=sys.stderr)
        return 2
    try:
        targets = approved_targets(a.decisions)
    except TeacherNotApproved as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    try:
        check_private(a.out)
    except ValueError as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    rows = [json.loads(x) for x in (a.dataset / "sft.train.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    rows = rows[: a.limit] if a.limit else rows
    import httpx

    try:
        counts = generate(rows, client or router_client(), a.mode, targets, a.out)
    except TeacherPolicyError as e:
        print(f"stopped: {e}", file=sys.stderr)
        return 3
    except (httpx.HTTPError, OSError) as e:
        print(f"stopped: the router did not answer ({type(e).__name__}); there is no fallback to a direct model call",
              file=sys.stderr)
        return 1
    print(json.dumps({"mode": a.mode, "targets": sorted(targets), **counts}, indent=2), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
