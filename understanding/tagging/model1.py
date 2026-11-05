"""KAN-38 runner: ask Model 1 for AnnotationStandard tags and score them later.

The 19 labels stay the gold set. They are not loaded into the prompt. Default
work is the dev split. The test split is only for a held-out score; do not
change the prompt because of test outputs. KAN-40 compares that score with the
week-1 rule baseline (mean macro-F1 0.390).

Usage, from understanding/:

    python -m tagging.model1 prompts --split dev --out ../data/private/tagging/model1_prompts_dev.jsonl
    python -m tagging.model1 generate --split dev --out tagging/results/model1_preds_dev.jsonl
    python -m tagging.score --gold tagging/data/labels_v1.jsonl --pred tagging/results/model1_preds_dev.jsonl --split dev

``prompts`` does not call a model. Each row is one event with an empty depth
stack, and the prompt contains the event XML. That file can hold secrets from
the recording, so it goes under the gitignored ``data/private/``.
``generate`` chains depth from the model's own previous summary. By default it
calls the model through the KAN-9 router (``pip install -e ../runtime`` and a
running router in front of a served Model 1). ``--backend vllm`` loads vLLM
in-process on a GPU instead, which is how the KAN-38/KAN-40 results were made.

A completion is saved only when it validates. A field that contains a private
key or an access-key token is dropped and not written.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from jsonschema import Draft202012Validator

from tagging.events import INPUTS
from tagging.model1_prompt import build_prompt
from tagging.model1_schema import (
    SPLIT_PATH,
    advance_depth,
    generation_schema,
)

TAG_MAX_TOKENS = 700

_TOOL = re.compile(r"^[a-z0-9][a-z0-9._+-]{0,39}$")
_SECRET = re.compile(r"-----BEGIN |PRIVATE KEY|ssh-rsa [A-Za-z0-9+/=]{20,}|AKIA[0-9A-Z]{16}")
_KEEP = (
    "schema_version",
    "recording_id",
    "idx",
    "goal",
    "tool",
    "subtools",
    "result",
    "mistake",
    "mistake_note",
    "secrets",
    "summary",
    "depth",
)


@dataclass
class TagRun:
    predictions: list[dict] = field(default_factory=list)
    failures: list[dict] = field(default_factory=list)


def recording_id_from_path(path: str | Path) -> str:
    stem = Path(path).stem
    if stem.endswith("_parsed"):
        stem = stem[: -len("_parsed")]
    return stem


def recordings_for(split: str) -> list[str]:
    data = json.loads(SPLIT_PATH.read_text(encoding="utf-8"))
    if split == "all":
        return list(data["dev"]) + list(data["test"])
    return list(data[split])


def event_xmls(path: str | Path) -> list[str]:
    root = ET.parse(path).getroot()
    return [ET.tostring(node, encoding="unicode") for node in root.iter("event")]


def extract_json_object(text: str) -> dict | None:
    """Last JSON object in a completion. Thinking text before it is ignored."""
    if "</think>" in text:
        text = text.split("</think>", 1)[1]
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    decoder = json.JSONDecoder()
    found: dict | None = None
    index = 0
    while True:
        start = text.find("{", index)
        if start < 0:
            return found
        try:
            obj, end = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            index = start + 1
            continue
        if isinstance(obj, dict):
            found = obj
        index = end


def _contains_secret(record: dict) -> bool:
    for key, value in record.items():
        if key == "secrets":
            continue
        values = value if isinstance(value, list) else [value]
        for item in values:
            if isinstance(item, str) and _SECRET.search(item):
                return True
    return False


def normalize_record(obj: dict, *, idx: int, recording_id: str) -> dict:
    """Force identity fields and drop anything the frozen schema does not score or store."""
    record = {key: obj[key] for key in _KEEP if key in obj}
    record["schema_version"] = "1.0"
    record["recording_id"] = recording_id
    record["idx"] = idx
    if isinstance(record.get("tool"), str):
        tool = record["tool"].strip().lower().replace("\\", "/")
        record["tool"] = tool.rstrip("/").split("/")[-1] if "/" in tool else tool
    for name in ("result", "mistake"):
        if isinstance(record.get(name), str):
            record[name] = record[name].strip().lower()
    if isinstance(record.get("goal"), str):
        record["goal"] = record["goal"].strip()[:200]
    if isinstance(record.get("summary"), str):
        record["summary"] = record["summary"].strip()
    if isinstance(record.get("mistake_note"), str):
        note = record["mistake_note"].strip()[:300]
        if note:
            record["mistake_note"] = note
        else:
            del record["mistake_note"]
    if "subtools" in record:
        cleaned: list[str] = []
        for item in record["subtools"] if isinstance(record["subtools"], list) else []:
            if isinstance(item, str):
                name = item.strip().lower()
                if _TOOL.fullmatch(name) and name not in cleaned:
                    cleaned.append(name)
        if cleaned:
            record["subtools"] = cleaned
        else:
            del record["subtools"]
    if "secrets" in record:
        allowed = [
            item
            for item in ("password_prompt", "credential_in_output")
            if isinstance(record["secrets"], list) and item in record["secrets"]
        ]
        if allowed:
            record["secrets"] = allowed
        else:
            del record["secrets"]
    if isinstance(record.get("depth"), str):
        try:
            record["depth"] = int(record["depth"].strip())
        except ValueError:
            pass
    return record


def parse_model_output(
    text: str, *, idx: int, recording_id: str, curr_depth: int
) -> tuple[dict | None, str]:
    obj = extract_json_object(text or "")
    if obj is None:
        return None, "no JSON object"
    record = normalize_record(obj, idx=idx, recording_id=recording_id)
    if _contains_secret(record):
        return None, "a field contained a secret"
    schema = generation_schema(idx=idx, recording_id=recording_id, curr_depth=curr_depth)
    problems = []
    for error in Draft202012Validator(schema).iter_errors(record):
        where = ".".join(str(part) for part in error.absolute_path) or "<root>"
        problems.append(f"{where}: {error.validator}")
    if problems:
        return None, "; ".join(problems)
    return record, ""


def annotate_recording(recording_id: str, xmls: list[str], complete) -> TagRun:
    """Tag events in order. ``complete(prompt, schema)`` returns the model text."""
    curr_depth = 0
    neighbors: list[dict] = []
    run = TagRun()
    for idx, xml in enumerate(xmls):
        prompt = build_prompt(
            event_xml=xml,
            idx=idx,
            recording_id=recording_id,
            curr_depth=curr_depth,
            neighbors=neighbors,
        )
        schema = generation_schema(idx=idx, recording_id=recording_id, curr_depth=curr_depth)
        try:
            text = complete(prompt, schema)
        except Exception as exc:
            run.failures.append({"recording_id": recording_id, "idx": idx, "reason": type(exc).__name__})
            continue
        record, reason = parse_model_output(
            text, idx=idx, recording_id=recording_id, curr_depth=curr_depth
        )
        if record is None:
            run.failures.append({"recording_id": recording_id, "idx": idx, "reason": reason})
            continue
        run.predictions.append(record)
        neighbors.append({"idx": idx, "depth": record["depth"], "summary": record["summary"]})
        curr_depth = advance_depth(curr_depth, record["depth"])
    return run


def prompt_rows(split: str) -> list[dict]:
    """One prompt per event with an empty stack. Live generation chains depth instead."""
    rows = []
    for recording_id in recordings_for(split):
        for idx, xml in enumerate(event_xmls(INPUTS / f"{recording_id}_parsed.xml")):
            rows.append(
                {
                    "recording_id": recording_id,
                    "idx": idx,
                    "curr_depth": 0,
                    "chained": False,
                    "prompt": build_prompt(
                        event_xml=xml,
                        idx=idx,
                        recording_id=recording_id,
                        curr_depth=0,
                        neighbors=[],
                    ),
                }
            )
    return rows


def write_records(path: str | Path, rows: list[dict], fmt: str = "jsonl") -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "json":
        path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    elif fmt == "jsonl":
        with path.open("w", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    else:
        raise ValueError(f"unsupported format: {fmt}")


DECODER_UNSUPPORTED_KEYS = ("uniqueItems",)


def decoder_schema(schema):
    """Copy of ``schema`` without keys xgrammar rejects. parse_model_output still checks them."""
    if isinstance(schema, dict):
        return {k: decoder_schema(v) for k, v in schema.items() if k not in DECODER_UNSUPPORTED_KEYS}
    if isinstance(schema, list):
        return [decoder_schema(v) for v in schema]
    return schema


def constrained_sampling_params(schema: dict):
    """vLLM sampling params that force this JSON schema. Raises if this vLLM cannot."""
    from vllm import SamplingParams  # router-exempt: --backend vllm reproduces the KAN-38/KAN-40 runs

    schema = decoder_schema(schema)
    payload = json.dumps(schema)
    candidates: list[dict] = []
    notes: list[str] = []
    try:
        from vllm.sampling_params import GuidedDecodingParams  # router-exempt: --backend vllm

        candidates.append({"guided_decoding": GuidedDecodingParams(json=schema)})
        candidates.append({"guided_decoding": GuidedDecodingParams(json=payload)})
    except Exception as exc:
        notes.append(f"GuidedDecodingParams: {type(exc).__name__}")
    try:
        try:
            from vllm.sampling_params import StructuredOutputsParams  # router-exempt: --backend vllm
        except ImportError:
            from vllm import StructuredOutputsParams  # router-exempt: --backend vllm

        candidates.append({"structured_outputs": StructuredOutputsParams(json=schema)})
    except Exception as exc:
        notes.append(f"StructuredOutputsParams: {type(exc).__name__}")
    candidates.append({"structured_outputs": {"json": schema}})

    last = "no candidate ran"
    for kwargs in candidates:
        try:
            return SamplingParams(temperature=0.0, max_tokens=TAG_MAX_TOKENS, seed=42, **kwargs)
        except Exception as exc:
            last = f"{type(exc).__name__}"
    detail = "; ".join(notes + [last])
    raise RuntimeError(f"This vLLM build cannot constrain output to the annotation schema ({detail})")


def load_vllm():
    """Same environment knobs as the previous team's ``model_1.py``. Imports vLLM only when called."""
    try:
        from vllm import LLM  # router-exempt: --backend vllm
    except ImportError as exc:
        raise RuntimeError(
            "vLLM is not installed. Write prompts with "
            "`python -m tagging.model1 prompts --split dev --out ../data/private/tagging/<file>` "
            "and run generate on a GPU machine."
        ) from exc
    return LLM(
        model=os.getenv("MODEL_ID", "openai/gpt-oss-20b"),
        tensor_parallel_size=int(os.getenv("VLLM_TP", "1")),
        gpu_memory_utilization=float(os.getenv("GPU_UTIL", "0.9")),
        max_model_len=int(os.getenv("MAX_MODEL_LEN", "131072")),
        trust_remote_code=True,
        dtype=os.getenv("DTYPE", "bfloat16"),
        seed=42,
        enforce_eager=os.getenv("ENFORCE_EAGER", "0") == "1",
        max_num_seqs=int(os.getenv("MAX_NUM_SEQS", "256")),
        max_num_batched_tokens=int(os.getenv("MAX_NUM_BATCHED_TOKENS", "8192")),
        cpu_offload_gb=float(os.getenv("CPU_OFFLOAD_GB", "0")),
    )


def complete_with_vllm(llm, prompt: str, schema: dict) -> str:
    tokenizer = llm.get_tokenizer()
    messages = [{"role": "user", "content": prompt}]
    try:
        model_input = tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True
        )
    except Exception:
        model_input = prompt
    params = constrained_sampling_params(schema)
    outputs = llm.generate([model_input], params)
    return outputs[0].outputs[0].text.strip()


def load_router_complete():
    """``complete(prompt, schema)`` through the KAN-9 router, as task ``tag_event``."""
    try:
        from model_router.integrations.model1 import router_complete
    except ImportError as exc:
        raise RuntimeError(
            "The model router is not installed. From understanding/, run `pip install -e ../runtime`, "
            "or pass `--backend vllm` to load vLLM in-process."
        ) from exc
    return router_complete


def load_complete(backend: str):
    if backend == "router":
        return load_router_complete()
    if backend == "vllm":
        llm = load_vllm()
        return lambda prompt, schema: complete_with_vllm(llm, prompt, schema)
    raise ValueError(f"unsupported backend: {backend}")


def generate_split(
    split: str, out: str | Path, max_events: int | None = None, backend: str = "router"
) -> TagRun:
    if split == "test":
        print(
            "Test split. Do not change the prompt from these outputs. "
            "KAN-40 scores this split against the 0.390 baseline."
        )
    complete = load_complete(backend)
    run = TagRun()
    for recording_id in recordings_for(split):
        xmls = event_xmls(INPUTS / f"{recording_id}_parsed.xml")
        if max_events is not None:
            xmls = xmls[:max_events]
        part = annotate_recording(recording_id, xmls, complete)
        run.predictions.extend(part.predictions)
        run.failures.extend(part.failures)
        for failure in part.failures:
            print(f"[tags] {failure['recording_id']} idx={failure['idx']} not saved: {failure['reason']}")
    write_records(out, run.predictions, "jsonl")
    print(f"[tags] wrote {len(run.predictions)} records to {out}")
    return run


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)

    prompts = commands.add_parser("prompts", help="Write one prompt per event. Does not call a model.")
    prompts.add_argument("--split", default="dev", choices=["dev", "test", "all"])
    prompts.add_argument("--out", type=Path, required=True)

    generate = commands.add_parser("generate", help="Run Model 1 on a split and write tag JSONL.")
    generate.add_argument("--split", default="dev", choices=["dev", "test"])
    generate.add_argument("--out", type=Path, required=True)
    generate.add_argument("--max-events", type=int, default=None)
    generate.add_argument(
        "--backend",
        default="router",
        choices=["router", "vllm"],
        help="router: call Model 1 through the KAN-9 router (default). vllm: load vLLM in-process on this GPU.",
    )

    args = parser.parse_args(argv)
    if args.command == "prompts":
        if args.split == "test":
            print("Test prompts are for a held-out run. Do not edit the prompt from them.")
        rows = prompt_rows(args.split)
        write_records(args.out, rows, "jsonl")
        print(f"Wrote {len(rows)} unchained prompts to {args.out}")
        return
    generate_split(args.split, args.out, args.max_events, args.backend)


if __name__ == "__main__":
    main()
