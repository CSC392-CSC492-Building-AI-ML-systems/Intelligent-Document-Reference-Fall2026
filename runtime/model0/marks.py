"""The earlier teams' boundary labels, rewritten as three kinds of mark (KAN-153).

    python -m model0.marks parsed_inputs/ timestamp-output/ --marks-out DIR --out report.json   # from runtime/

A label file is a flat list of timestamps, each "an event starts here". The audit of 25 Nov found the
484 labels mean three different things, and that the same thing is marked in two places (18 recordings
put it on the prompt, 17 on the first key typed). This command sorts every label into one of three
kinds, each with one place it can go, without anyone relabelling:

* **step**: one per command, anchored on the first key typed after a prompt. Steps are not labels;
  they are found the way ``whole.py``'s ``rule.first_key`` finds them.
* **group**: a step that starts a new activity. A label anywhere from the step's prompt to its first key
  makes that step a group start, so both of the old anchors land on the same chunk.
* **phase**: a label inside a step: a stage line in a long output, or a key typed into a running program.

A label that is before the first step, or on a prompt nothing was typed after, fits none of the three
and is listed as ``unplaced`` with the reason. Nothing is dropped silently: the report's counts add up
to the number of labels.

``--marks-out`` writes one ``<id>.marks.json`` per recording. Those hold chunk numbers and timestamps,
no recording text, but they name the recordings, so keep them under ``data/private/``. The report
(``--out``) holds counts only.

What this does not do: decide that these three kinds are the project's labelling convention (that is
the mentors' and the eval owner's call), or check the steps themselves. In these recordings a step is
whatever the first-key rule finds, and nothing here says the rule is right; ``model0.steps`` measures
that on recordings whose commands are known from shell hooks.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from model0.whole import Recording, fingerprint, pairs, parse

NEAR = 2  # a phase label this many chunks or fewer after a first key is counted apart, never moved
ANCHORS = ("first_key", "prompt", "between", "several")


@dataclass(frozen=True)
class Step:
    chunk: int  # the first key typed after a prompt
    prompt: int  # the first output since the previous key that shows a prompt
    labels: tuple[int, ...]  # labelled chunks from ``prompt`` to ``chunk``; any makes this a group start

    @property
    def group(self) -> bool:
        return bool(self.labels)


@dataclass(frozen=True)
class Phase:
    chunk: int
    step: int  # index of the step it is inside
    typed: bool  # a key typed into a running program; otherwise a line of output
    near: bool  # within NEAR chunks after the step's first key: possibly a command label put a key late


@dataclass(frozen=True)
class Marks:
    steps: list[Step]
    phases: list[Phase]
    unplaced: list[tuple[int, str]]  # (chunk, reason)

    def anchor(self, step: Step, prompts: list[bool]) -> str:
        """Where the old label for a group start was: one of ``ANCHORS``."""
        if len(step.labels) > 1:
            return "several"
        g = step.labels[0]
        return "first_key" if g == step.chunk else "prompt" if prompts[g] else "between"


def find_steps(rec: Recording, prompts: list[bool] | None = None) -> list[tuple[int, int]]:
    """(first key, first prompt before it) for each command: ``rule.first_key`` with the prompt kept."""
    prompts = rec.prompts if prompts is None else prompts
    out, prompt = [], None
    for i, c in enumerate(rec.chunks):
        if c.kind == "system_output":
            if prompt is None and prompts[i]:
                prompt = i
        else:
            if prompt is not None:
                out.append((i, prompt))
            prompt = None
    return out


def convert(rec: Recording, prompts: list[bool] | None = None) -> Marks:
    prompts = rec.prompts if prompts is None else prompts
    found = find_steps(rec, prompts)
    gold = sorted(rec.gold)
    steps = [Step(key, prompt, tuple(g for g in gold if prompt <= g <= key)) for key, prompt in found]
    placed = {g for s in steps for g in s.labels}
    phases, unplaced = [], []
    for g in gold:
        if g in placed:
            continue
        inside = max((k for k, s in enumerate(steps) if s.chunk < g), default=None)
        if inside is None:
            unplaced.append((g, "before the first step"))
        elif prompts[g]:
            unplaced.append((g, "on a prompt nothing was typed after"))
        else:
            phases.append(Phase(g, inside, rec.chunks[g].kind == "user_input", g - steps[inside].chunk <= NEAR))
    return Marks(steps, phases, unplaced)


def as_json(rec: Recording, marks: Marks, prompts: list[bool]) -> dict:
    """One recording's marks: chunk numbers and timestamps, no text."""
    t = lambda i: rec.chunks[i].timestamp  # noqa: E731
    return {
        "format": "model0-marks-v1", "chunks": len(rec.chunks),
        "steps": [{"step": k, "chunk": s.chunk, "timestamp": t(s.chunk), "group": s.group,
                   **({"label_was_on": marks.anchor(s, prompts), "label_timestamps": [t(g) for g in s.labels]} if s.group else {})}
                  for k, s in enumerate(marks.steps)],
        "phases": [{"chunk": p.chunk, "timestamp": t(p.chunk), "step": p.step, "on": "typed" if p.typed else "printed",
                    "near_first_key": p.near} for p in marks.phases],
        "unplaced": [{"chunk": g, "timestamp": t(g), "why": why} for g, why in marks.unplaced],
    }


def summary(converted: list[tuple[Recording, Marks, list[bool]]]) -> dict:
    """Counts over every recording. ``labels`` = group labels + phase labels + unplaced labels."""
    anchors = dict.fromkeys(ANCHORS, 0)
    reasons: dict[str, int] = {}
    phases = {"typed": 0, "printed": 0, "of_which_near_a_first_key": 0}
    per_recording, group_labels = [], 0
    for rec, marks, prompts in converted:
        groups = [s for s in marks.steps if s.group]
        for s in groups:
            anchors[marks.anchor(s, prompts)] += 1
            group_labels += len(s.labels)
        for p in marks.phases:
            phases["typed" if p.typed else "printed"] += 1
            phases["of_which_near_a_first_key"] += p.near
        for _, why in marks.unplaced:
            reasons[why] = reasons.get(why, 0) + 1
        per_recording.append({"chunks": len(rec.chunks), "labels": len(rec.gold), "steps": len(marks.steps),
                              "group_starts": len(groups), "phases": len(marks.phases), "unplaced": len(marks.unplaced)})
    steps = sum(r["steps"] for r in per_recording)
    groups = sum(r["group_starts"] for r in per_recording)
    return {
        "recordings": len(converted), "chunks": sum(r["chunks"] for r in per_recording),
        "labels": sum(r["labels"] for r in per_recording),
        "steps": steps, "group_starts": groups, "steps_that_start_a_group": round(groups / max(steps, 1), 4),
        "labels_that_became_group_starts": group_labels, "group_start_label_was_on": anchors,
        "labels_that_became_phases": sum(r["phases"] for r in per_recording), "phases": phases,
        "labels_unplaced": sum(r["unplaced"] for r in per_recording), "unplaced_because": dict(sorted(reasons.items())),
        "per_recording": sorted(per_recording, key=lambda r: r["chunks"]),
    }


def load(xml_dir: Path, time_dir: Path) -> tuple[list[tuple[Path, Path]], list[tuple[Recording, Marks, list[bool]]]]:
    files = pairs(xml_dir, time_dir)
    out = []
    for xml, labels in files:
        rec = parse(xml.read_text(encoding="utf-8", errors="replace"), labels.read_text(encoding="utf-8"))
        prompts = rec.prompts
        out.append((rec, convert(rec, prompts), prompts))
    return files, out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m model0.marks", description=__doc__.splitlines()[0])
    parser.add_argument("xml_dir", type=Path, help="Parser 0 XML files, one per recording")
    parser.add_argument("time_dir", type=Path, help="the matching <id>.time.txt label files")
    parser.add_argument("--marks-out", type=Path, default=None,
                        help="write <id>.marks.json per recording here (names the recordings: keep it under data/private/)")
    parser.add_argument("--source", default="", help="where the recordings came from, for the report (a URL and commit)")
    parser.add_argument("--out", type=Path, default=None, help="write the counts-only report here as JSON")
    args = parser.parse_args(argv)
    files, converted = load(args.xml_dir, args.time_dir)
    if not files:
        print(f"no <id>.xml with a matching <id>.time.txt under {args.xml_dir} and {args.time_dir}", file=sys.stderr)
        return 2
    report = {"ticket": "KAN-153", "what": "the flat boundary labels sorted into step, group and phase marks; counts only",
              "source": args.source, "inputs_sha256": fingerprint(files), **summary(converted)}
    print(f"{report['recordings']} recordings, {report['labels']} labels, {report['steps']} steps.")
    print(f"  group starts: {report['group_starts']} steps, from {report['labels_that_became_group_starts']} labels "
          f"{report['group_start_label_was_on']}")
    print(f"  phases: {report['labels_that_became_phases']} labels {report['phases']}")
    print(f"  unplaced: {report['labels_unplaced']} labels {report['unplaced_because']}")
    if args.marks_out:
        args.marks_out.mkdir(parents=True, exist_ok=True)
        for (xml, _), (rec, marks, prompts) in zip(files, converted):
            name = xml.name[: -len("_parsed.xml")] if xml.name.endswith("_parsed.xml") else xml.stem
            (args.marks_out / f"{name}.marks.json").write_text(json.dumps(as_json(rec, marks, prompts), indent=1) + "\n",
                                                               encoding="utf-8", newline="\n")
    if args.out:
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
