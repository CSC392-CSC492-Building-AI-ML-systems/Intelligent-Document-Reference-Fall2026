"""Model 0 from end to end on scripted sessions whose event starts were written before recording (KAN-153).

    python -m model0.sessions ../data/samples/SYNTHETIC_sessions_v1/held_out --out report.json   # from runtime/

``data/samples/SYNTHETIC_sessions_v1`` holds whole working sessions typed into real shells by a script
(``runtime/eval/step_set/session_scenarios.py``). Its truth has two parts:

* **steps**: every line the shell hooks ran, every line typed at a shell on another host, and every Ctrl-D that left
  such a shell (the hooks do not reach those, so the script is the truth there);
* **marks**: where the script says a task (``T``) or a step group (``s``) starts, written with the rules in
  ``model0/GROUP_LABEL_RULES.md`` before anything was recorded.

The report counts the steps Model 0 finds (``groups.from_chunks``), then scores every segmenter of ``model0.whole``
against the step-group starts (``T`` or ``s``) and against the task starts (``T``), and the grouper with each of its
weights files (``group``: the earlier teams' marks; ``step`` and ``task``: Claude's two levels over the mentors'
recordings, from the same rules). Counts and ratios only; the recordings are synthetic.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from model0 import groups, steps, whole

GOLDS = {"step_groups": ("T", "s"), "tasks": ("T",)}


def truth_steps(rows: list[dict]) -> list[int]:
    """The chunk each step starts at: a line the hooks ran, a line typed at a shell on another host, a Ctrl-D leaving it."""
    return sorted(r["chunk"] for r in rows if (r["where"] == "shell" and r.get("ran"))
                  or (r["where"] == "nested shell" and r.get("ended_with") in ("enter", "ctrl-d")))


def _add(total: list[int], counts: tuple[int, int, int]) -> list[int]:
    return [a + b for a, b in zip(total, counts)]


def score(folder: Path) -> dict:
    casts = sorted(folder.glob("*.cast"))
    weights = {label: groups.load(groups.weights_for(label)) for label in groups.LABELS}
    found_total = {k: [0, 0, 0] for k in whole.TOLERANCES}
    by_shell: dict[str, list[int]] = {}
    grouper = {gold: {label: {k: [0, 0, 0] for k in whole.TOLERANCES} for label in weights} for gold in GOLDS}
    recordings: dict[str, list[whole.Recording]] = {gold: [] for gold in GOLDS}
    digest = hashlib.sha256()
    n_steps = 0
    for cast in casts:
        s = steps.load(cast)
        digest.update(hashlib.sha256(cast.read_bytes()).digest())
        rows = s.truth["lines"]
        want = frozenset(truth_steps(rows))
        n_steps += len(want)
        found = groups.from_chunks(s.chunks)
        at = [i for i, _ in found]
        for k in whole.TOLERANCES:
            found_total[k] = _add(found_total[k], whole.count(at, want, k))
        shell = s.truth["shell"]
        by_shell[shell] = _add(by_shell.get(shell, [0, 0, 0]), whole.count(at, want, 0))
        scores = {label: model.scores([c for _, c in found], ended=True) for label, model in weights.items()}
        for gold, keep in GOLDS.items():
            marked = frozenset(r["chunk"] for r in rows if r.get("mark") in keep)
            recordings[gold].append(whole.Recording(s.chunks, marked, 0))
            for label in weights:
                marks = [i for i, z in zip(at, scores[label]) if z >= 0]
                for k in whole.TOLERANCES:
                    grouper[gold][label][k] = _add(grouper[gold][label][k], whole.count(marks, marked, k))
    name = lambda k: "exact" if k == 0 else f"within_{k}"  # noqa: E731
    out = {
        "recordings": len(casts), "inputs_sha256": digest.hexdigest(), "steps": n_steps,
        "steps_found": {name(k): dict(zip(("right", "wrong", "missed"), found_total[k])) for k in whole.TOLERANCES},
        "steps_found_by_shell": {sh: dict(zip(("right", "wrong", "missed"), v)) for sh, v in sorted(by_shell.items())},
    }
    for gold in GOLDS:
        report = whole.score(recordings[gold], thresholds=(0.9,))
        out[f"against_{gold}"] = {
            "marks": report["labelled_boundaries"],
            "segmenters": report["segmenters"],
            "grouper_weights": {label: {name(k): whole._ratios(*grouper[gold][label][k]) for k in whole.TOLERANCES}
                                for label in weights},
        }
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m model0.sessions", description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path, help="a part of SYNTHETIC_sessions_v1 (its .cast and .truth.json files)")
    parser.add_argument("--out", type=Path, default=None, help="write the report here as JSON")
    args = parser.parse_args(argv)
    if not any(args.folder.glob("*.cast")):
        print(f"no .cast files in {args.folder}", file=sys.stderr)
        return 2
    report = {"ticket": "KAN-153", "what": "Model 0 end to end on scripted sessions; counts only", "set": "SYNTHETIC_sessions_v1",
              "part": args.folder.name, "synthetic": True, "counts_as_result": False, **score(args.folder)}
    f = report["steps_found"]["exact"]
    print(f"{report['recordings']} recordings, {report['steps']} steps: {f['right']} found where they start, "
          f"{f['wrong']} wrong, {f['missed']} missed")
    for gold in GOLDS:
        part = report[f"against_{gold}"]
        print(f"against {gold.replace('_', ' ')} ({part['marks']} marks), F1 within 1 chunk:")
        for seg, s in part["segmenters"].items():
            print(f"  {seg:22s} {s['within_1']['f1']:.3f}  (precision {s['within_1']['precision']:.2f}, recall {s['within_1']['recall']:.2f})")
        for label, s in part["grouper_weights"].items():
            print(f"  grouper, {label:5s} weights  {s['within_1']['f1']:.3f}  (precision {s['within_1']['precision']:.2f}, "
                  f"recall {s['within_1']['recall']:.2f})")
    if args.out:
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
