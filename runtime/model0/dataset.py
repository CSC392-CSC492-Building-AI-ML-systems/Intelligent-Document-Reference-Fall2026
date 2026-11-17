"""Read Model 0's published training file and check that ``prompt.build_input`` rebuilds it.

    python -m model0.dataset train.jsonl          # from runtime/; exit 1 if any row differs
    python -m model0.dataset train.jsonl --service http://127.0.0.1:8081 --n 20 --out result.json

``train.jsonl`` is ``Jaiccc/model0_boundary_predict_streaming`` on Hugging Face (MIT). It is not
in git. Each row's window is parsed back into chunks (their text is already XML-escaped and already
cut, and cutting is idempotent), rendered again, and compared with the row byte for byte.

With ``--service``, it also sends ``--n`` rows (alternating new and old events, in file order) to a
running Model 0 service and records agreement with the row's label and the time per decision. These
are training rows, so this checks that the served, quantized model still answers like the trained one;
it is not a held-out accuracy. The output holds counts and timings only, no row text.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone
from dataclasses import dataclass
from pathlib import Path

from model0.prompt import CONTEXT_HEADER, INSTRUCTION, TARGET_HEADER, Chunk, build_input, parse_reply

_CHUNK = re.compile(r'<(user_input|system_output) timestamp="([^"]*)"(?:/>|>(.*?)</\1>)', re.S)


@dataclass(frozen=True)
class Row:
    window: list[Chunk]
    timestamp: str
    new_event: bool
    input: str
    instruction: str


def parse_chunks(text: str) -> list[Chunk]:
    return [Chunk(m.group(1), m.group(2), m.group(3) or "", xml=True) for m in _CHUNK.finditer(text)]


def parse_row(row: dict) -> Row:
    head, sep, target = row["input"].partition(TARGET_HEADER)
    if not sep or not head.startswith(CONTEXT_HEADER):
        raise ValueError("not a Model 0 training row")
    window = parse_chunks(head[len(CONTEXT_HEADER):]) + parse_chunks(target)
    timestamp, new_event = parse_reply(row["output"])
    return Row(window, timestamp, new_event, row["input"], row["instruction"])


def read_rows(path: Path) -> list[Row]:
    with path.open(encoding="utf-8") as f:
        return [parse_row(json.loads(line)) for line in f if line.strip()]


def check(rows: list[Row]) -> list[int]:
    """Indexes of rows that ``build_input`` does not rebuild exactly (or whose instruction differs)."""
    return [i for i, r in enumerate(rows) if build_input(r.window) != r.input or r.instruction != INSTRUCTION]


def balanced(rows: list[Row], n: int) -> list[tuple[int, Row]]:
    """The first n rows taking new and old events in turn, with their indexes in the file."""
    new = [(i, r) for i, r in enumerate(rows) if r.new_event]
    old = [(i, r) for i, r in enumerate(rows) if not r.new_event]
    picked: list[tuple[int, Row]] = []
    while len(picked) < n and (new or old):
        for pool in (new, old):
            if pool and len(picked) < n:
                picked.append(pool.pop(0))
    return picked


def agreement(rows: list[Row], n: int, service: str, timeout_s: float = 1800.0) -> dict:
    from model0.client import Model0Client

    client = Model0Client(service, timeout_s=timeout_s)
    health = client.health()
    samples = []
    for i, row in balanced(rows, n):
        t0 = time.perf_counter()
        out = client.boundary(row.window)
        ms = round((time.perf_counter() - t0) * 1000, 1)
        samples.append({"row": i, "gold_new": row.new_event, "pred_new": out["new_event"], "score": out["score"],
                        "ms": ms})
        print(f"  row {i}: gold {'new' if row.new_event else 'old'}, model {'new' if out['new_event'] else 'old'}, "
              f"{ms / 1000:.1f} s", file=sys.stderr)
    client.close()
    tp = sum(s["gold_new"] and s["pred_new"] for s in samples)
    fp = sum(not s["gold_new"] and s["pred_new"] for s in samples)
    fn = sum(s["gold_new"] and not s["pred_new"] for s in samples)
    return {"service_health": health, "n": len(samples),
            "agree": sum(s["gold_new"] == s["pred_new"] for s in samples),
            "new_event": {"tp": tp, "fp": fp, "fn": fn}, "samples": samples}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", type=Path)
    parser.add_argument("--service", default=None, help="a running Model 0 service, e.g. http://127.0.0.1:8081")
    parser.add_argument("--n", type=int, default=10)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    rows = read_rows(args.path)
    bad = check(rows)
    print(f"{len(rows) - len(bad)}/{len(rows)} rows rebuilt exactly" + (f"; first differing rows: {bad[:10]}" if bad else ""))
    if bad or not args.service:
        return 1 if bad else 0
    result = {"ticket": "KAN-50", "what": "agreement of the served Model 0 with training labels (not held-out)",
              "measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "dataset": {"file": args.path.name, "rows": len(rows), "rebuilt_exactly": len(rows) - len(bad)},
              **agreement(rows, args.n, args.service)}
    print(f"agreement {result['agree']}/{result['n']}")
    if args.out:
        args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
