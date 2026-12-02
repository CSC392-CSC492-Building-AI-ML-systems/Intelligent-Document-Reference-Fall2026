"""Model 0 on whole recordings: every chunk of a labelled recording is judged, not a sample of windows.

    python -m model0.whole parsed_inputs/ timestamp-output/ --out r.json   # from runtime/

The scores in ``light.py`` (and the Winter 2026 notebook's) are on sampled windows where one in three is
a boundary. In a whole recording about one chunk in 300 is, so a model that looks fine on windows can
flood a recording with false boundaries. This command counts what really happens.

Input is the earlier teams' layout: one Parser 0 XML per recording (``<id>_parsed.xml`` or
``<id>.xml``) and one ``<id>.time.txt`` listing the timestamps a person marked as the start of an
event. The recordings are not in git; keep them under ``data/private/``.

Five segmenters are scored on the same chunks:

* ``rule.first_key``: a boundary at the first key typed after an output that shows a prompt;
* ``rule.prompt``: a boundary at every output that shows a prompt (the floor ``evals/rules.json``
  calls ``model0.lines_v1`` is this idea);
* ``light``: the shipped weights, at each ``--threshold``;
* ``model0.steps``: a boundary at the first key of every step the line reader finds: each command line
  (``lines.classify``) and each shell left with Ctrl-D (``lines.leaves``), with ``groups.from_chunks``;
* ``model0.steps+groups``: those steps the grouper (``groups_weights.json``) says start a new group.

Each is counted two ways. ``exact``: a mark is right only on the labelled chunk. ``within k``: marks at
most ``k`` chunks apart count as one boundary, and it is right when a labelled boundary lies within
``k`` chunks of it, each label used once. The labels put a boundary sometimes on the prompt and
sometimes on the first key after it, so ``exact`` punishes a segmenter for marking the neighbour.
Which ``k`` is the project's metric is not decided here (``evals/rules.json`` leaves that to a person);
the report gives 0, 1 and 2.

The report holds counts and ratios only: no recording text, no file names.

What this does not show: a held-out score for ``light``. Its weights were fitted to 1,374 windows
sampled from these same recordings, so its numbers here are, if anything, flattering. The same goes for
``model0.steps+groups``: the grouper was fitted on 29 of these 39 recordings (``model0.groups_data`` keeps
every fourth by size out), and the line reader's rules were written while reading all of them.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from model0.light import VERSION, LightModel, has_prompt, load, rendered
from model0.prompt import WINDOW, Chunk

_CHUNK = re.compile(r'<(user_input|system_output)\b[^>]*?timestamp="([\d.]+)"[^>]*?(?:/>|>(.*?)</\1>)', re.S)
KINDS = ("typed: first key after a prompt", "typed: other key", "printed: shows a prompt", "printed: other output")
TOLERANCES = (0, 1, 2)


@dataclass(frozen=True)
class Recording:
    chunks: list[Chunk]
    gold: frozenset[int]  # indexes of the chunks a person marked as the start of an event
    unmatched: int  # labelled timestamps that are not the timestamp of any chunk

    @property
    def prompts(self) -> list[bool]:
        """For each chunk: is it printed output that shows a shell prompt?"""
        return [c.kind == "system_output" and has_prompt(rendered([c])[0].text) for c in self.chunks]

    def first_keys(self, prompts: list[bool]) -> list[bool]:
        """For each chunk: is it the first key typed since an output that showed a prompt?"""
        out, waiting = [], False
        for c, prompt in zip(self.chunks, prompts):
            if c.kind == "system_output":
                waiting = waiting or prompt
                out.append(False)
            else:
                out.append(waiting)
                waiting = False
        return out


def parse(xml_text: str, time_text: str) -> Recording:
    chunks = [Chunk(m.group(1), m.group(2), m.group(3) or "", xml=True) for m in _CHUNK.finditer(xml_text)]
    labelled = {line.strip() for line in time_text.splitlines() if line.strip()}
    gold = frozenset(i for i, c in enumerate(chunks) if c.timestamp in labelled)
    return Recording(chunks, gold, len(labelled - {c.timestamp for c in chunks}))


def pairs(xml_dir: Path, time_dir: Path) -> list[tuple[Path, Path]]:
    """Each recording's XML with its label file; an XML with no label file is left out.

    ``a.b_parsed.xml`` is matched to ``a.b.time.txt`` first and to ``a.time.txt`` second, and an empty
    label file is passed over: the earlier teams' folder has an empty ``<short id>.time.txt`` beside the
    real ``<full id>.time.txt`` for one recording, and taking the empty one scores it as having no events."""
    out = []
    for xml in sorted(xml_dir.glob("*.xml")):
        full = xml.name[: -len("_parsed.xml")] if xml.name.endswith("_parsed.xml") else xml.stem
        for name in dict.fromkeys((full, full.split(".")[0])):
            labels = time_dir / f"{name}.time.txt"
            if labels.is_file() and labels.stat().st_size:
                out.append((xml, labels))
                break
    return out


def probabilities(model: LightModel, chunks: list[Chunk]) -> list[float]:
    return [model.score(chunks[max(0, i - WINDOW + 1): i + 1]) for i in range(len(chunks))]


def count(marks: list[int], gold: frozenset[int], k: int) -> tuple[int, int, int]:
    """(right, wrong, missed). Marks at most ``k`` apart are one boundary; it is right when an unused
    labelled boundary lies within ``k`` chunks of it. ``k`` = 0 is an exact match."""
    groups: list[list[int]] = []
    for i in sorted(marks):
        if groups and i - groups[-1][-1] <= k:
            groups[-1].append(i)
        else:
            groups.append([i])
    labels, used, right = sorted(gold), set(), 0
    for group in groups:
        hit = next((g for g in labels if g not in used and group[0] - k <= g <= group[-1] + k), None)
        if hit is not None:
            used.add(hit)
            right += 1
    return right, len(groups) - right, len(labels) - len(used)


def _ratios(right: int, wrong: int, missed: int) -> dict:
    precision, recall = right / max(right + wrong, 1), right / max(right + missed, 1)
    return {"boundaries": right + wrong, "right": right, "wrong": wrong, "missed": missed,
            "precision": round(precision, 4), "recall": round(recall, 4),
            "f1": round(2 * precision * recall / max(precision + recall, 1e-9), 4)}


def score(recordings: list[Recording], model: LightModel | None = None, thresholds: tuple[float, ...] = (0.5, 0.9),
          tolerances: tuple[int, ...] = TOLERANCES) -> dict:
    from model0 import groups  # imported here: the grouper and the line reader import this module

    model = model or load()
    grouper = groups.load()
    names = ["rule.first_key", "rule.prompt"] + [f"light@{t:g}" for t in thresholds] + ["model0.steps", "model0.steps+groups"]
    totals = {name: {k: [0, 0, 0] for k in tolerances} for name in names}
    marks_total = dict.fromkeys(names, 0)
    kinds = {kind: {"chunks": 0, "labelled": 0, "marked": 0, "right": 0} for kind in KINDS}
    per_recording = []
    for rec in recordings:
        prompts = rec.prompts
        first = rec.first_keys(prompts)
        probs = probabilities(model, rec.chunks)
        marks = {"rule.first_key": [i for i, v in enumerate(first) if v], "rule.prompt": [i for i, v in enumerate(prompts) if v]}
        for t in thresholds:
            marks[f"light@{t:g}"] = [i for i, p in enumerate(probs) if p >= t]
        found = groups.from_chunks(rec.chunks)
        starts = grouper.scores([c for _, c in found], ended=True)
        marks["model0.steps"] = [i for i, _ in found]
        marks["model0.steps+groups"] = [i for (i, _), z in zip(found, starts) if z >= 0]
        for name in names:
            marks_total[name] += len(marks[name])
            for k in tolerances:
                for j, v in enumerate(count(marks[name], rec.gold, k)):
                    totals[name][k][j] += v
        marked = set(marks[f"light@{thresholds[0]:g}"])
        for i, c in enumerate(rec.chunks):
            if c.kind == "user_input":
                kind = KINDS[0] if first[i] else KINDS[1]
            else:
                kind = KINDS[2] if prompts[i] else KINDS[3]
            row = kinds[kind]
            row["chunks"] += 1
            row["labelled"] += i in rec.gold
            row["marked"] += i in marked
            row["right"] += i in rec.gold and i in marked
        per_recording.append({"chunks": len(rec.chunks), "labelled": len(rec.gold), "commands": len(marks["rule.first_key"]),
                              "light_marks": len(marked)})
    chunks, labelled = sum(len(r.chunks) for r in recordings), sum(len(r.gold) for r in recordings)
    return {
        "recordings": len(recordings), "chunks": chunks, "labelled_boundaries": labelled,
        "labels_matching_no_chunk": sum(r.unmatched for r in recordings),
        "one_boundary_per_chunks": round(chunks / max(labelled, 1), 1),
        "segmenters": {name: {"marks": marks_total[name],
                              **{("exact" if k == 0 else f"within_{k}"): _ratios(*totals[name][k]) for k in tolerances}}
                       for name in names},
        "by_kind_of_chunk": {"segmenter": f"light@{thresholds[0]:g}", "counted": "exact", **kinds},
        "per_recording": sorted(per_recording, key=lambda r: r["chunks"]),
    }


def fingerprint(files: list[tuple[Path, Path]]) -> str:
    """One hash over every input file, so a later run can show it scored the same data."""
    digest = hashlib.sha256()
    for xml, labels in files:
        for path in (xml, labels):
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m model0.whole", description=__doc__.splitlines()[0])
    parser.add_argument("xml_dir", type=Path, help="Parser 0 XML files, one per recording")
    parser.add_argument("time_dir", type=Path, help="the matching <id>.time.txt label files")
    parser.add_argument("--threshold", type=float, nargs="+", default=[0.5, 0.9],
                        help="light: mark a chunk at or above this probability (the first one is also broken down by kind)")
    parser.add_argument("--source", default="", help="where the recordings came from, for the report (a URL and commit)")
    parser.add_argument("--out", type=Path, default=None, help="write the report here as JSON")
    args = parser.parse_args(argv)
    files = pairs(args.xml_dir, args.time_dir)
    if not files:
        print(f"no <id>.xml with a matching <id>.time.txt under {args.xml_dir} and {args.time_dir}", file=sys.stderr)
        return 2
    recordings = [parse(xml.read_text(encoding="utf-8", errors="replace"), labels.read_text(encoding="utf-8"))
                  for xml, labels in files]
    report = {"ticket": "KAN-153", "what": "Model 0 on whole labelled recordings; counts only, no recording text",
              "model": VERSION, "light_held_out": False, "source": args.source, "inputs_sha256": fingerprint(files),
              **score(recordings, thresholds=tuple(args.threshold))}
    print(f"{report['recordings']} recordings, {report['chunks']} chunks, {report['labelled_boundaries']} labelled boundaries "
          f"(one per {report['one_boundary_per_chunks']} chunks).")
    for name, s in report["segmenters"].items():
        e, w = s["exact"], s[f"within_{TOLERANCES[-1]}"]
        print(f"  {name:15s} {s['marks']:6d} marks | exact: precision {e['precision']:.3f} recall {e['recall']:.3f} F1 {e['f1']:.3f} | "
              f"within {TOLERANCES[-1]} chunks: {w['boundaries']:5d} boundaries, precision {w['precision']:.3f} "
              f"recall {w['recall']:.3f} F1 {w['f1']:.3f}")
    if args.out:
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
