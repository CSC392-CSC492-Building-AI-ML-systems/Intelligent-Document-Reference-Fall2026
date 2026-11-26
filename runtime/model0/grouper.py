"""A baseline for the grouping question: does this command start a new activity? (KAN-153)

    python -m model0.grouper parsed_inputs/ timestamp-output/ --out report.json   # from runtime/

``model0.marks`` turns the earlier teams' labels into steps (one per command) and group starts (a step
a person marked as the beginning of an event). That leaves one yes-or-no question per command, about
20 per recording, where Model 0 used to ask one per chunk, about 4,000 per recording. This command
measures how well a small model answers it, so anything bigger has a number to beat.

The model is a ridge logistic regression over what a command looks like: its first word (the 60 most
common in the training recordings), the pause before it, whether it repeats the previous command's
first word, how much the previous command printed, and how far into the recording it is. It is fitted
and scored five times, each time on recordings it never saw, with the standard library only. No
weights are saved: this is a measurement, not a model to ship.

Reported next to it:

* ``every_step``: call every command a group start. This is ``rule.first_key`` asked per step.
* ``told_the_share``: the same model, also told what share of each recording's commands were labelled.
  Nothing real could know that; it shows how much of the error is the labellers' differing habits.
* ``by_share_labelled``: the held-out score split by how much of a recording its labeller marked.
  The audit found recordings from 4% to 100%.

The report holds counts and ratios only: no recording text, no command words, no file names.

What this does not show: that a bigger model would do better or worse, what two people labelling the
same recording would agree on (there is one labeller per recording), or anything about recordings from
another site: all 39 come from the same few machines and tasks.
"""

from __future__ import annotations

import argparse
import html
import json
import math
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from model0.light import _solve, rendered
from model0.marks import Marks, load
from model0.whole import Recording, count, fingerprint

VERSION = "model0-grouper-baseline-v1"
FOLDS = 5
L2 = 1.0
WORDS = 60  # first words kept, the most common in the training recordings
MIN_WORD = 3  # ... each seen at least this often there
FACTS = ("bias", "pause_log", "pause_over_5s", "same_first_word_as_previous", "previous_output_lines_log", "first_step",
         "command_length_log", "previous_was_cd", "position_log")
SHARES = (("at most 40% labelled", -1.0, 0.4), ("40% to 90% labelled", 0.4, 0.9), ("90% or more labelled", 0.9, 1.0))  # (low, high]

_ESC = re.compile(r"\[[0-9;?]*[A-Za-z]|\][0-9];[^\n]*?(?=\w+@|$)")
_ENTER = re.compile(r"[\r\n]")


@dataclass(frozen=True)
class StepText:
    """What one command looked like on screen. Holds recording text: never written to a report."""

    command: str  # what the terminal echoed between the first key and Enter
    pause: float  # seconds between the chunk before the first key and the first key
    output_lines: int  # lines printed after Enter, up to the next step

    @property
    def first_word(self) -> str:
        words = self.command.split()
        if not words:
            return "?"
        word = " ".join(words[:2]) if words[0] == "sudo" else words[0]
        return re.sub(r"\d+", "0", word)[:24]


def _clean(text: str) -> str:
    return " ".join(_ESC.sub("", html.unescape(text)).split())


def step_texts(rec: Recording, marks: Marks) -> list[StepText]:
    texts = [rendered([c])[0].text for c in rec.chunks]
    typed = [c.kind == "user_input" for c in rec.chunks]
    out = []
    for k, step in enumerate(marks.steps):
        start = step.chunk
        end = marks.steps[k + 1].prompt if k + 1 < len(marks.steps) else len(rec.chunks)
        enter = next((j for j in range(start, end) if typed[j] and _ENTER.search(texts[j])), end)
        command = _clean("".join(texts[j] for j in range(start, enter) if not typed[j]))[:200]
        printed = "".join(texts[j] for j in range(enter + 1, end) if not typed[j])
        pause = float(rec.chunks[start].timestamp) - float(rec.chunks[start - 1].timestamp) if start else 0.0
        out.append(StepText(command, max(pause, 0.0), sum(1 for line in printed.splitlines() if line.strip())))
    return out


def vocabulary(words: list[str]) -> dict[str, int]:
    """The most common first words, each with its column (after the facts)."""
    counts: dict[str, int] = {}
    for w in words:
        counts[w] = counts.get(w, 0) + 1
    kept = [w for w in sorted(counts, key=lambda w: (-counts[w], w)) if counts[w] >= MIN_WORD][:WORDS]
    return {w: len(FACTS) + j for j, w in enumerate(kept)}


def row(steps: list[StepText], k: int, vocab: dict[str, int], share: float | None = None) -> list[tuple[int, float]]:
    """One command as (column, value) pairs; columns not listed are 0."""
    step, previous = steps[k], steps[k - 1] if k else None
    values = [1.0, math.log1p(step.pause), float(step.pause > 5),
              float(previous is not None and previous.first_word == step.first_word),
              math.log1p(previous.output_lines) if previous else 0.0, float(previous is None),
              math.log1p(len(step.command)), float(previous is not None and previous.command.split()[:1] == ["cd"]),
              math.log1p(k)]
    out = [(j, v) for j, v in enumerate(values) if v]
    if step.first_word in vocab:
        out.append((vocab[step.first_word], 1.0))
    if share is not None:
        out.append((len(FACTS) + len(vocab), share))
    return out


def fit(rows: list[list[tuple[int, float]]], labels: list[bool], width: int, l2: float = L2, steps: int = 60) -> list[float]:
    """Ridge logistic regression by Newton's method on sparse rows; column 0 is the bias and is not penalised."""
    w = [0.0] * width
    for _ in range(steps):
        grad = [l2 * w[j] if j else 0.0 for j in range(width)]
        hess = [[(l2 if i == j and i else 0.0) for j in range(width)] for i in range(width)]
        for r, label in zip(rows, labels):
            p = probability(w, r)
            s = max(p * (1.0 - p), 1e-9)
            for i, vi in r:
                grad[i] += (p - label) * vi
                line = hess[i]
                for j, vj in r:
                    line[j] += s * vi * vj
        step = _solve(hess, grad)
        w = [a - b for a, b in zip(w, step)]
        if max(abs(v) for v in step) < 1e-8:
            break
    return w


def probability(w: list[float], r: list[tuple[int, float]]) -> float:
    return 1.0 / (1.0 + math.exp(-max(min(sum(w[j] * v for j, v in r), 40.0), -40.0)))


def folds_of(sizes: list[int], folds: int = FOLDS) -> list[int]:
    """Which fold each recording is held out in: largest first, into the emptiest fold (as ``light.evaluate``)."""
    load_, out = [0] * folds, [0] * len(sizes)
    for r in sorted(range(len(sizes)), key=lambda r: (-sizes[r], r)):
        out[r] = load_.index(min(load_))
        load_[out[r]] += sizes[r]
    return out


def held_out(recordings: list[list[StepText]], labels: list[list[bool]], told_share: bool = False,
             folds: int = FOLDS) -> list[list[bool]]:
    """A yes or no for every step, each from a model fitted on the other folds' recordings only."""
    fold = folds_of([len(r) for r in recordings], folds)
    share = [sum(lab) / max(len(lab), 1) for lab in labels]
    predicted: list[list[bool]] = [[] for _ in recordings]
    for f in range(folds):
        train = [r for r in range(len(recordings)) if fold[r] != f]
        vocab = vocabulary([s.first_word for r in train for s in recordings[r]])
        width = len(FACTS) + len(vocab) + told_share
        rows_of = lambda r: [row(recordings[r], k, vocab, share[r] if told_share else None)  # noqa: E731
                             for k in range(len(recordings[r]))]
        if not any(recordings[r] for r in train):
            continue
        w = fit([x for r in train for x in rows_of(r)], [y for r in train for y in labels[r]], width)
        for r in range(len(recordings)):
            if fold[r] == f:
                predicted[r] = [probability(w, x) >= 0.5 for x in rows_of(r)]
    return predicted


def counts(predicted: list[bool], gold: list[bool]) -> dict:
    tp = sum(p and g for p, g in zip(predicted, gold))
    fp = sum(p and not g for p, g in zip(predicted, gold))
    fn = sum(g and not p for p, g in zip(predicted, gold))
    precision, recall = tp / max(tp + fp, 1), tp / max(tp + fn, 1)
    return {"steps": len(gold), "group_starts": sum(gold), "said_yes": tp + fp, "right": tp,
            "accuracy": round(sum(p == g for p, g in zip(predicted, gold)) / max(len(gold), 1), 4),
            "precision": round(precision, 4), "recall": round(recall, 4),
            "f1": round(2 * precision * recall / max(precision + recall, 1e-9), 4)}


def _flat(nested: list[list[bool]]) -> list[bool]:
    return [v for part in nested for v in part]


def _against_old_labels(converted: list, predicted: list[list[bool]], k: int = 2) -> dict:
    """The answers as cuts on the chunk scale, counted the way ``model0.whole`` counts (within ``k`` chunks of
    any of the old labels, phases included), so the two reports can be read side by side."""
    right = wrong = missed = 0
    for (rec, marks, _), said in zip(converted, predicted):
        r, w, m = count([s.chunk for s, yes in zip(marks.steps, said) if yes], rec.gold, k)
        right, wrong, missed = right + r, wrong + w, missed + m
    precision, recall = right / max(right + wrong, 1), right / max(right + missed, 1)
    return {"within_chunks": k, "boundaries": right + wrong, "right": right, "labels": right + missed,
            "precision": round(precision, 4), "recall": round(recall, 4),
            "f1": round(2 * precision * recall / max(precision + recall, 1e-9), 4)}


def evaluate(converted: list) -> dict:
    """``converted`` is ``marks.load``'s second value: (recording, marks, prompts) per recording."""
    texts = [step_texts(rec, marks) for rec, marks, _ in converted]
    labels = [[s.group for s in marks.steps] for _, marks, _ in converted]
    model = held_out(texts, labels)
    told = held_out(texts, labels, told_share=True)
    every = [[True] * len(lab) for lab in labels]
    share = [sum(lab) / len(lab) if lab else None for lab in labels]
    by_share = {}
    for name, low, high in SHARES:
        pick = [r for r, s in enumerate(share) if s is not None and low < s <= high]
        by_share[name] = {"recordings": len(pick), **counts(_flat([model[r] for r in pick]), _flat([labels[r] for r in pick]))}
    gold = _flat(labels)
    return {
        "recordings": len(converted), "recordings_with_no_step": sum(not lab for lab in labels),
        "folds": FOLDS, "fold_sizes_in_steps": _fold_sizes(labels),
        "majority_answer_accuracy": round(max(sum(gold), len(gold) - sum(gold)) / max(len(gold), 1), 4),
        "every_step": {**counts(_flat(every), gold), "against_old_labels": _against_old_labels(converted, every)},
        "held_out": {**counts(_flat(model), gold), "against_old_labels": _against_old_labels(converted, model)},
        "told_the_share": counts(_flat(told), gold),
        "by_share_labelled": by_share,
    }


def _fold_sizes(labels: list[list[bool]]) -> list[int]:
    fold = folds_of([len(lab) for lab in labels])
    return [sum(len(lab) for lab, f in zip(labels, fold) if f == k) for k in range(FOLDS)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m model0.grouper", description=__doc__.splitlines()[0])
    parser.add_argument("xml_dir", type=Path, help="Parser 0 XML files, one per recording")
    parser.add_argument("time_dir", type=Path, help="the matching <id>.time.txt label files")
    parser.add_argument("--source", default="", help="where the recordings came from, for the report (a URL and commit)")
    parser.add_argument("--out", type=Path, default=None, help="write the counts-only report here as JSON")
    args = parser.parse_args(argv)
    files, converted = load(args.xml_dir, args.time_dir)
    if not files:
        print(f"no <id>.xml with a matching <id>.time.txt under {args.xml_dir} and {args.time_dir}", file=sys.stderr)
        return 2
    report = {"ticket": "KAN-153", "what": "does this command start a new group? a small held-out baseline; counts only",
              "model": VERSION, "held_out_by": "recording", "weights_saved": False, "source": args.source,
              "inputs_sha256": fingerprint(files), **evaluate(converted)}
    line = lambda name, c: print(f"  {name:22s} said yes {c['said_yes']:4d} right {c['right']:4d} | accuracy {c['accuracy']:.3f} "  # noqa: E731
                                 f"precision {c['precision']:.3f} recall {c['recall']:.3f} F1 {c['f1']:.3f}")
    print(f"{report['recordings']} recordings, {report['held_out']['steps']} steps, {report['held_out']['group_starts']} group starts "
          f"(majority answer: accuracy {report['majority_answer_accuracy']:.3f}).")
    line("every step", report["every_step"])
    line("held-out model", report["held_out"])
    line("told the share", report["told_the_share"])
    for name, c in report["by_share_labelled"].items():
        line(f"{name} ({c['recordings']})", c)
    for name in ("every_step", "held_out"):
        a = report[name]["against_old_labels"]
        print(f"  {name:10s} against all {a['labels']} old labels, within {a['within_chunks']} chunks: {a['boundaries']} boundaries, "
              f"{a['right']} right, precision {a['precision']:.3f} recall {a['recall']:.3f} F1 {a['f1']:.3f}")
    if args.out:
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
