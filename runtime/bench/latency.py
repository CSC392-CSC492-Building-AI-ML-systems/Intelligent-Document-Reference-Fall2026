"""Per-event latency benchmark for the current AutoDocs models (KAN-49).

Run from runtime/:

    python -m bench.latency --model model0 --backend unsloth --input ../data/samples/fake_session.cast
    python -m bench.latency --model model1 --backend vllm --input model0_segmented.xml --segmented
    python -m bench.latency --model model0 --backend echo --input ../data/samples/fake_session.cast

Writes a JSON report with per-call timings, a percentile summary, the
hardware it ran on, and the real-time factor (model time / session length).
"""
import argparse
import json
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Callable, Iterator, List, Optional, Tuple

from . import model0_prompts, model1_prompts
from .backends import Generation, make_backend
from .parser0 import cast_to_xml
from .stats import hardware_info, summarize


def load_xml(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    return cast_to_xml(text) if path.suffix == ".cast" else text


def session_duration_s(xml_content: str) -> float:
    stamps = [float(m.group(1)) for m in model0_prompts.TIME_RE.finditer(xml_content)]
    return max(stamps) - min(stamps) if stamps else 0.0


def segment_xml(xml_content: str, new_event_timestamps: List[str]) -> str:
    """Group chunks into <event> elements, as the pipeline does after Model 0."""
    root = ET.fromstring(xml_content.encode("utf-8"))
    new_root = ET.Element(root.tag, root.attrib)
    triggers = set(new_event_timestamps)
    current = None
    for child in root:
        if current is None or child.get("timestamp") in triggers:
            current = ET.SubElement(new_root, "event")
        current.append(child)
    ET.indent(new_root)
    return ET.tostring(new_root, encoding="unicode")


def model0_calls(xml_content: str, new_events: List[str]) -> Iterator[Tuple[str, Callable[[Generation], dict]]]:
    chunks = model0_prompts.extract_chunks(xml_content)
    for i, chunk in enumerate(chunks):
        def record(gen: Generation, ts: str = chunk["ts"]) -> dict:
            new = model0_prompts.is_new_event(gen.text)
            if new:
                new_events.append(ts)
            return {"timestamp": ts, "new_event": new}

        yield model0_prompts.build_prompt(chunks, i), record


def model1_calls(events: List[str]) -> Iterator[Tuple[str, Callable[[Generation], dict]]]:
    # Prompts depend on earlier answers through curr_depth, so they are built lazily.
    curr_depth = 0
    for idx, event_xml in enumerate(events):
        def record(gen: Generation, idx: int = idx) -> dict:
            nonlocal curr_depth
            parsed = model1_prompts.parse_output(gen.text)
            depth = parsed[0] if parsed else None
            curr_depth = model1_prompts.next_depth(curr_depth, depth)
            return {"event": idx, "parsed": parsed is not None, "depth": depth}

        yield model1_prompts.build_instruction(event_xml, idx, curr_depth), record


def run(args: argparse.Namespace) -> dict:
    xml_content = load_xml(args.input)
    new_events: List[str] = []
    if args.model == "model0":
        calls = model0_calls(xml_content, new_events)
    else:
        events = (
            model1_prompts.load_events(xml_content)
            if args.segmented
            else model1_prompts.segment_by_shell_prompt(xml_content)
        )
        calls = model1_calls(events)

    load_start = time.perf_counter()
    backend = make_backend(args.model, args.backend, args.device, args.base_model)
    load_s = time.perf_counter() - load_start

    records = []
    wall_start = time.perf_counter()
    for n, (prompt, record) in enumerate(calls):
        if args.limit is not None and n >= args.limit:
            break
        gen = backend.generate(prompt)
        row = {
            "latency_s": gen.latency_s,
            "prompt_tokens": gen.prompt_tokens,
            "output_tokens": gen.output_tokens,
            "warmup": n < args.warmup,
            **record(gen),
        }
        if args.keep_text:
            row["text"] = gen.text
        records.append(row)
        if args.verbose:
            print(f"[{n + 1}] {gen.latency_s:.3f}s in={gen.prompt_tokens} out={gen.output_tokens}", file=sys.stderr)
    wall_s = time.perf_counter() - wall_start

    measured = [r for r in records if not r["warmup"]]
    summary = summarize([r["latency_s"] for r in measured], [r["output_tokens"] for r in measured])
    duration = session_duration_s(xml_content)
    report = {
        "model": args.model,
        "backend": args.backend,
        "device": args.device,
        "base_model": args.base_model,
        "input": args.input.name,
        "hardware": hardware_info(),
        "model_load_s": load_s,
        "session_duration_s": duration,
        "wall_s": wall_s,
        # >1 means the model falls behind a live session of this length.
        "real_time_factor": wall_s / duration if duration and args.limit is None else None,
        "summary": summary,
        "calls": records,
    }
    if args.model == "model0" and args.save_segmented:
        args.save_segmented.write_text(segment_xml(xml_content, new_events), encoding="utf-8")
    return report


def main(argv: Optional[List[str]] = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--model", choices=["model0", "model1"], required=True)
    p.add_argument("--backend", choices=["echo", "unsloth", "hf", "vllm"], required=True)
    p.add_argument("--input", type=Path, required=True, help=".cast recording or Parser 0 / Model 0 XML")
    p.add_argument("--segmented", action="store_true", help="model1: input already has <event> tags from Model 0")
    p.add_argument("--device", default=None, help="model0 hf backend: cuda (default) or cpu")
    p.add_argument("--base-model", default=None, help="model0 hf backend: override the adapter's base, e.g. microsoft/phi-4")
    p.add_argument("--warmup", type=int, default=2, help="leading calls excluded from the summary")
    p.add_argument("--limit", type=int, default=None, help="stop after this many calls")
    p.add_argument("--save-segmented", type=Path, default=None, help="model0: write Model 0's segmented XML here")
    p.add_argument("--keep-text", action="store_true", help="include raw model output per call")
    p.add_argument("--out", type=Path, default=None, help="JSON report path (default: stdout)")
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args(argv)

    report = run(args)
    text = json.dumps(report, indent=2)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
        s = report["summary"]
        print(
            f"{report['model']}: {s['count']} calls, p50 {s['p50_s']:.3f}s, p95 {s['p95_s']:.3f}s, "
            f"real-time factor {report['real_time_factor']}",
            file=sys.stderr,
        )
    else:
        print(text)


if __name__ == "__main__":
    main()
