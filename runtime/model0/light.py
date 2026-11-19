"""Model 0 without the 14B model: a logistic regression over the shape of the same 15-chunk window.

    python -m model0.light train train.jsonl             # from runtime/; rewrites light_weights.json
    python -m model0.light eval train.jsonl --out r.json # held-out scores, whole recordings held out
    python -m model0 --backend light                     # serve it on 8081: no llama.cpp, no GPU

Model 0 answers one question per terminal chunk: does this timestamp start a new event? The
fine-tuned Phi-4 (``service.LlamaServerClassifier``) took about 44 s per answer on a CPU. The
question is mostly about structure, and the dataset's own definition says so: a new event is the
first keystroke after a shell prompt, or a phase change in the output. So this classifier never
reads what the text says. It looks at 30 facts about the window's shape: is the target typed or
printed, did a prompt just appear, how long was the pause, is the user mid-word, and so on
(``FEATURES``). One decision is a 30-term sum.

It is trained on the same public labels (``Jaiccc/model0_boundary_predict_streaming``, MIT), which
are not in git. ``light_weights.json`` holds 30 feature names and their numbers and nothing from a
recording. Features are computed on the window as the training rows were written (XML-escaped, long
outputs cut: ``prompt.build_input``), so training and serving see the same thing.

What this does not show: that it matches the fine-tuned Phi-4. That model has never been scored on
held-out rows, so there is nothing to compare with. And all 34 training recordings come from one
bash setup, so the prompt features lean on bash's bracketed-paste marker; another shell may score
lower. ``eval`` holds out whole recordings, which is the fairest check this dataset allows.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from model0.prompt import Chunk, build_input

VERSION = "model0-light-v1"
WEIGHTS = Path(__file__).with_name("light_weights.json")
DATASET = {"name": "Jaiccc/model0_boundary_predict_streaming", "license": "MIT",
           "commit": "e38e01a8883ae187f74fd5080533f961e15cd818"}
L2 = 1.0  # ridge strength; the bias is not penalised
FOLDS = 5

_CHUNK = re.compile(r'<(user_input|system_output) timestamp="([^"]*)"(?:/>|>(.*?)</\1>)', re.S)
_PROMPT_END = re.compile(r"[$#>%]\s?$")
_CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]")  # every C0 control but tab, newline and return
_PASTE_ON = "[?2004h"  # bash and zsh turn bracketed paste on when they print a prompt
_PASTE_OFF = "[?2004l"  # and off when a command starts running
_ARROWS = frozenset({"OA", "OB", "OC", "OD", "[A", "[B", "[C", "[D"})
_NEWLINES = frozenset({"\n", "\r", "\r\n"})


def rendered(window: list[Chunk]) -> list[Chunk]:
    """The window as a training row holds it: escaped, long outputs cut, at most 15 chunks, and no
    control characters (Parser 0's XML has none: an arrow key is ``OA`` there, not ``ESC O A``)."""
    return [Chunk(m.group(1), m.group(2), _CONTROL.sub("", m.group(3) or ""), xml=True)
            for m in _CHUNK.finditer(build_input(window))]


def has_prompt(text: str) -> bool:
    return _PASTE_ON in text or bool(_PROMPT_END.search(text.rstrip("\n")[-3:])) if text else False


def _facts(window: list[Chunk]) -> dict[str, float]:
    x, context = window[-1], window[:-1]
    before = context[-1] if context else None
    gap = max(float(x.timestamp) - float(before.timestamp), 0.0) if before else 0.0
    typed_since = printed_since = 0
    prompt_seen = False
    for c in reversed(context):  # back to the last output that showed a prompt
        if c.kind == "system_output" and has_prompt(c.text):
            prompt_seen = True
            break
        if c.kind == "user_input":
            typed_since += 1
        else:
            printed_since += 1
    recent = context[-6:]
    typed = x.kind == "user_input"
    f = {
        "bias": 1.0,
        "target_typed": float(typed),
        "target_length": math.log1p(len(x.text)),
        "target_one_char": float(len(x.text) == 1),
        "target_empty": float(x.text == ""),
        "target_newline": float(x.text in _NEWLINES),
        "target_arrow_key": float(x.text in _ARROWS),
        "target_shows_prompt": float(has_prompt(x.text)),
        "target_command_started": float(_PASTE_OFF in x.text),
        "target_lines": math.log1p(x.text.count("\n")),
        "before_typed": float(before is not None and before.kind == "user_input"),
        "before_shows_prompt": float(before is not None and before.kind == "system_output" and has_prompt(before.text)),
        "before_newline": float(before is not None and before.text in _NEWLINES),
        "before_one_char": float(before is not None and len(before.text) == 1),
        "before_empty": float(before is not None and before.text == ""),
        "echo_of_keystroke": float(before is not None and before.kind == "user_input" and not typed and before.text == x.text),
        "pause": math.log1p(gap),
        "pause_over_1s": float(gap > 1.0),
        "pause_over_5s": float(gap > 5.0),
        "prompt_in_window": float(prompt_seen),
        "nothing_typed_since_prompt": float(prompt_seen and typed_since == 0),
        "typed_since_prompt": math.log1p(typed_since),
        "printed_since_prompt": math.log1p(printed_since),
        "recent_typing": sum(c.kind == "user_input" for c in recent) / 6.0,
        "recent_short_chunks": sum(len(c.text) <= 2 for c in recent) / 6.0,
    }
    # the pairs the dataset's definition of a new event names
    f["first_key_after_prompt"] = f["target_typed"] * f["nothing_typed_since_prompt"]
    f["key_right_after_prompt"] = f["target_typed"] * f["before_shows_prompt"]
    f["output_shows_prompt"] = (1.0 - f["target_typed"]) * f["target_shows_prompt"]
    f["key_after_long_pause"] = f["target_typed"] * f["pause_over_5s"]
    f["output_after_enter"] = (1.0 - f["target_typed"]) * f["before_newline"] * f["before_typed"]
    return f


FEATURES: tuple[str, ...] = tuple(_facts([Chunk("user_input", "0", "")]))


def features(window: list[Chunk]) -> list[float]:
    """The 30 numbers for a window whose last chunk is the one to classify, in ``FEATURES`` order."""
    if not window:
        raise ValueError("the window needs at least the target chunk")
    facts = _facts(rendered(window))
    return [facts[name] for name in FEATURES]


@dataclass(frozen=True)
class LightModel:
    version: str
    mean: tuple[float, ...]
    scale: tuple[float, ...]
    weights: tuple[float, ...]
    threshold: float = 0.5

    def score(self, window: list[Chunk]) -> float:
        """The probability that the last chunk starts a new event."""
        return self.score_features(features(window))

    def score_features(self, values: list[float]) -> float:
        z = sum(w * (v - m) / s for w, v, m, s in zip(self.weights, values, self.mean, self.scale))
        return 1.0 / (1.0 + math.exp(-max(min(z, 40.0), -40.0)))


def load(path: Path = WEIGHTS) -> LightModel:
    data = json.loads(path.read_text(encoding="utf-8"))
    if tuple(data["features"]) != FEATURES:
        raise ValueError(f"{path.name} was trained with different features; retrain with `python -m model0.light train`")
    return LightModel(data["version"], tuple(data["mean"]), tuple(data["scale"]), tuple(data["weights"]),
                      float(data.get("threshold", 0.5)))


class LightClassifier:
    """The service's backend: no server behind it, so it is always ready."""

    backend = "light"

    def __init__(self, model: LightModel | None = None) -> None:
        self.model = model or load()

    def classify_window(self, window: list[Chunk]):
        from model0.service import Decision

        p = self.model.score(window)
        return Decision(window[-1].timestamp, p >= self.model.threshold, round(p, 6))

    def classify(self, prompt: str, timestamp: str):  # the Classifier protocol: the service calls classify_window
        raise NotImplementedError("the light backend classifies the window, not the rendered prompt")

    def ready(self) -> bool:
        return True


# -- training and evaluation (standard library only) ------------------------------------------------


def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    """Gaussian elimination with partial pivoting; ``a`` is small (30 x 30) and positive definite."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(m[r][col]))
        m[col], m[pivot] = m[pivot], m[col]
        for r in range(col + 1, n):
            factor = m[r][col] / m[col][col]
            if factor:
                for c in range(col, n + 1):
                    m[r][c] -= factor * m[col][c]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        x[r] = (m[r][n] - sum(m[r][c] * x[c] for c in range(r + 1, n))) / m[r][r]
    return x


def fit(rows: list[list[float]], labels: list[bool], l2: float = L2, steps: int = 25) -> LightModel:
    """Ridge logistic regression by Newton's method: deterministic, a few seconds, no numpy."""
    n, d = len(rows), len(FEATURES)
    mean = [0.0] + [sum(r[j] for r in rows) / n for j in range(1, d)]
    scale = [1.0] + [math.sqrt(sum((r[j] - mean[j]) ** 2 for r in rows) / n) or 1.0 for j in range(1, d)]
    z = [[(r[j] - mean[j]) / scale[j] for j in range(d)] for r in rows]
    y = [1.0 if label else 0.0 for label in labels]
    w = [0.0] * d
    for _ in range(steps):
        grad = [l2 * w[j] if j else 0.0 for j in range(d)]
        hess = [[(l2 if i == j and i else 0.0) for j in range(d)] for i in range(d)]
        for zi, yi in zip(z, y):
            p = 1.0 / (1.0 + math.exp(-max(min(sum(a * b for a, b in zip(w, zi)), 40.0), -40.0)))
            s = max(p * (1.0 - p), 1e-9)
            for i in range(d):
                if zi[i]:
                    grad[i] += (p - yi) * zi[i]
                    si = s * zi[i]
                    row = hess[i]
                    for j in range(d):
                        row[j] += si * zi[j]
        step = _solve(hess, grad)
        w = [a - b for a, b in zip(w, step)]
        if max(abs(v) for v in step) < 1e-8:
            break
    return LightModel(VERSION, tuple(mean), tuple(scale), tuple(w))


def recordings(timestamps: list[str]) -> list[int]:
    """Which recording each row came from: the file lists one recording after another, each in time
    order, so a timestamp lower than the one before starts the next recording."""
    out, current, previous = [], 0, -1.0
    for t in timestamps:
        value = float(t)
        if value < previous:
            current += 1
        previous = value
        out.append(current)
    return out


def _counts(predicted: list[bool], gold: list[bool]) -> dict:
    tp = sum(p and g for p, g in zip(predicted, gold))
    fp = sum(p and not g for p, g in zip(predicted, gold))
    fn = sum(g and not p for p, g in zip(predicted, gold))
    precision, recall = tp / max(tp + fp, 1), tp / max(tp + fn, 1)
    return {"n": len(gold), "accuracy": round(sum(p == g for p, g in zip(predicted, gold)) / max(len(gold), 1), 4),
            "new_event": {"tp": tp, "fp": fp, "fn": fn, "precision": round(precision, 4), "recall": round(recall, 4),
                          "f1": round(2 * precision * recall / max(precision + recall, 1e-9), 4)}}


def evaluate(windows: list[list[Chunk]], labels: list[bool], folds: int = FOLDS) -> dict:
    """Held-out scores: every recording is scored by a model that never saw any row of it."""
    x = [features(w) for w in windows]
    rec = recordings([w[-1].timestamp for w in windows])
    sizes: dict[int, int] = {}
    for r in rec:
        sizes[r] = sizes.get(r, 0) + 1
    load_, fold_of = [0] * folds, {}
    for r in sorted(sizes, key=lambda r: (-sizes[r], r)):  # largest first, into the emptiest fold
        k = load_.index(min(load_))
        fold_of[r] = k
        load_[k] += sizes[r]
    predicted: list[bool] = [False] * len(x)
    per_fold = []
    for k in range(folds):
        train = [i for i, r in enumerate(rec) if fold_of[r] != k]
        test = [i for i, r in enumerate(rec) if fold_of[r] == k]
        model = fit([x[i] for i in train], [labels[i] for i in train])
        for i in test:
            predicted[i] = model.score_features(x[i]) >= model.threshold
        per_fold.append(_counts([predicted[i] for i in test], [labels[i] for i in test])["accuracy"])
    typed = [i for i, w in enumerate(windows) if w[-1].kind == "user_input"]
    printed = [i for i, w in enumerate(windows) if w[-1].kind == "system_output"]
    pick = lambda idx, values: [values[i] for i in idx]  # noqa: E731
    return {"recordings": len(sizes), "folds": folds, "fold_sizes": load_, "per_fold_accuracy": per_fold,
            "held_out": _counts(predicted, labels),
            "typed_targets": _counts(pick(typed, predicted), pick(typed, labels)),
            "printed_targets": _counts(pick(printed, predicted), pick(printed, labels)),
            "always_old": _counts([False] * len(labels), labels)}


def speed(model: LightModel, windows: list[list[Chunk]], repeat: int = 3) -> dict:
    """Milliseconds per decision, features included, over every window ``repeat`` times."""
    times = []
    for _ in range(repeat):
        for w in windows:
            t0 = time.perf_counter()
            model.score(w)
            times.append((time.perf_counter() - t0) * 1000)
    times.sort()
    return {"decisions": len(times), "p50_ms": round(times[len(times) // 2], 4),
            "p95_ms": round(times[int(len(times) * 0.95) - 1], 4), "max_ms": round(times[-1], 4)}


def main(argv: list[str] | None = None) -> int:
    from model0.dataset import read_rows

    parser = argparse.ArgumentParser(prog="python -m model0.light", description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("train", "eval"))
    parser.add_argument("path", type=Path, help="train.jsonl from " + DATASET["name"])
    parser.add_argument("--out", type=Path, default=None, help="train: the weights file; eval: a JSON report")
    args = parser.parse_args(argv)
    rows = read_rows(args.path)
    windows, labels = [r.window for r in rows], [r.new_event for r in rows]
    data = {**DATASET, "rows": len(rows), "new_events": sum(labels)}
    if args.command == "train":
        model = fit([features(w) for w in windows], labels)
        out = args.out or WEIGHTS
        body = {"version": model.version, "what": "Model 0 light: ridge logistic regression over window-shape features",
                "trained_on": data, "l2": L2, "threshold": model.threshold, "features": list(FEATURES),
                "mean": [round(v, 6) for v in model.mean], "scale": [round(v, 6) for v in model.scale],
                "weights": [round(v, 6) for v in model.weights]}
        out.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8", newline="\n")
        fitted = load(out)
        on_train = _counts([fitted.score(w) >= fitted.threshold for w in windows], labels)
        print(f"wrote {out} ({len(FEATURES)} features); on its own training rows: accuracy {on_train['accuracy']}")
        return 0
    report = {"ticket": "KAN-50", "what": "Model 0 light, held-out by recording (5 folds); numbers only, no row text",
              "model": VERSION, "dataset": data, **evaluate(windows, labels), "speed": speed(load(), windows)}
    held = report["held_out"]
    print(f"{report['recordings']} recordings, {len(rows)} rows. Held out: accuracy {held['accuracy']}, new-event "
          f"precision {held['new_event']['precision']}, recall {held['new_event']['recall']}, F1 {held['new_event']['f1']}. "
          f"Always answering old: {report['always_old']['accuracy']}. "
          f"One decision: {report['speed']['p50_ms']} ms (p95 {report['speed']['p95_ms']} ms).")
    if args.out:
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
