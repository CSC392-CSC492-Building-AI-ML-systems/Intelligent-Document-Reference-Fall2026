"""Week-1 tagging baselines (KAN-37): a majority-class baseline and a rule-based tagger.

Usage:
    python -m tagging.baseline                 # score both baselines, write tagging/results/baseline_v1.json
    python -m tagging.baseline --pred-out p.jsonl   # also write the rule-based predictions

Neither baseline uses a model. Predictions never copy command output, so no
secret printed in a recording can end up in them.
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from tagging.events import HIDDEN_INPUT, INPUTS, Event, load_events
from tagging.score import SCORED_FIELDS, filter_split, load_jsonl, score

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
LABELS = ROOT / "data" / "labels_v1.jsonl"
RESULTS = ROOT / "results" / "baseline_v1.json"

HELPERS = {"cd", "ls", "pwd", "clear", "man", "history", "which", "less", "more", "echo", "yes", "file", "help"}
WRAPPERS = {"sudo", "time", "nohup", "env", "command", "exec"}
EXIT_WORDS = {"exit", "logout"}

ERROR = re.compile(
    r"error|not found|permission denied|no such file|cannot|fatal|traceback|failed|unknown suffix"
    r"|you must specify|invalid|incompatible|exit status [1-9]|denied|requires an argument",
    re.IGNORECASE,
)
# Checked in order; the first match wins.
MISTAKE_PATTERNS = [
    ("permission", re.compile(r"permission denied|operation not permitted", re.IGNORECASE)),
    ("version_mismatch", re.compile(r"incompatible|expected version|unsupported version", re.IGNORECASE)),
    ("environment", re.compile(r"\.env\b|environ|keyerror|environment variable", re.IGNORECASE)),
    ("wrong_usage", re.compile(
        r"usage:|invalid option|unknown suffix|you must specify|requires an argument|unrecognized option|try '.*--help'",
        re.IGNORECASE,
    )),
    ("missing_dependency", re.compile(
        r"command not found|no module named|not installed|no such file|cannot stat|could not find",
        re.IGNORECASE,
    )),
]
_PROMPT = re.compile(r"^.*?[$#]\s+")


def program(command_text: str) -> str | None:
    """Normalized program name of a rebuilt command line, or None for hidden input."""
    if command_text == HIDDEN_INPUT:
        return None
    line = command_text.strip().split("\n")[-1]
    line = _PROMPT.sub("", line).strip()
    tokens = line.split("|")[0].split()
    while tokens and (tokens[0] in WRAPPERS or "=" in tokens[0]):
        tokens = tokens[1:]
    if not tokens:
        return None
    name = tokens[0].rsplit("/", 1)[-1].lower()
    name = re.sub(r"^(python|pip)[0-9.]*$", r"\1", name)
    if name in EXIT_WORDS:
        return "exit"
    if not re.fullmatch(r"[a-z0-9][a-z0-9._+-]*", name):
        return None
    return name[:40]


def rule_tag(recording_id: str, event: Event) -> dict:
    steps = [(program(c.text), c) for c in event.commands]
    visible = [(p, c) for p, c in steps if p]
    main = [(p, c) for p, c in visible if p not in HELPERS and p != "exit"]
    if not main:
        main = [(p, c) for p, c in visible if p == "exit"]

    if main:
        tool, main_cmd = main[-1]
    elif visible:
        tool, main_cmd = visible[-1]
    else:
        tool, main_cmd = "none", None

    main_failed = bool(main_cmd and ERROR.search(main_cmd.output))
    earlier_ok = any(not ERROR.search(c.output) for _, c in main[:-1])
    if main_failed:
        result = "partial" if earlier_ok else "failure"
    else:
        result = "success"

    mistake = "none"
    for _, c in steps:
        if ERROR.search(c.output):
            mistake = next((name for name, pat in MISTAKE_PATTERNS if pat.search(c.output)), "other")
            break

    goal = f"Run {tool}" if tool != "none" else "Respond to a prompt"
    return {
        "schema_version": "1.0",
        "recording_id": recording_id,
        "idx": event.idx,
        "goal": goal,
        "tool": tool,
        "result": result,
        "mistake": mistake,
    }


def rule_predictions(recording_ids: list[str], inputs_dir: Path = INPUTS) -> list[dict]:
    preds = []
    for rec in recording_ids:
        for event in load_events(inputs_dir / f"{rec}_parsed.xml"):
            preds.append(rule_tag(rec, event))
    return preds


def majority_values(train: list[dict]) -> dict[str, str]:
    """Most common value per field; ties go to the alphabetically first value."""
    out = {}
    for field in SCORED_FIELDS:
        counts = Counter(r[field] for r in train)
        out[field] = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    return out


def majority_predictions(gold: list[dict], values: dict[str, str]) -> list[dict]:
    return [
        {"schema_version": "1.0", "recording_id": r["recording_id"], "idx": r["idx"], "goal": "Unknown goal", **values}
        for r in gold
    ]


def run() -> tuple[dict, list[dict]]:
    gold_all = load_jsonl(LABELS)
    recordings = sorted({r["recording_id"] for r in gold_all})
    rule_preds = rule_predictions(recordings)
    values = majority_values(filter_split(gold_all, "dev"))

    report = {
        "labels": str(LABELS.relative_to(REPO)).replace("\\", "/"),
        "label_status": dict(Counter(r.get("meta", {}).get("status", "unknown") for r in gold_all)),
        "majority_values_from_dev": values,
        "splits": {},
    }
    for split in ("dev", "test", "all"):
        gold = filter_split(gold_all, split)
        report["splits"][split] = {
            "majority": score(gold, majority_predictions(gold, values)),
            "rule": score(gold, rule_preds),
        }
    return report, rule_preds


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pred-out", type=Path)
    args = parser.parse_args()

    report, rule_preds = run()
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.pred_out:
        args.pred_out.write_text("".join(json.dumps(p) + "\n" for p in rule_preds), encoding="utf-8")

    print(f"{'split':<6} {'baseline':<9} " + " ".join(f"{f:>8}" for f in SCORED_FIELDS) + "     mean")
    for split, by_name in report["splits"].items():
        for name, r in by_name.items():
            cells = " ".join(f"{r['fields'][f]['macro_f1']:>8.3f}" for f in SCORED_FIELDS)
            print(f"{split:<6} {name:<9} {cells} {r['mean_macro_f1']:>8.3f}   (n={r['n_events']})")
    print(f"wrote {RESULTS.relative_to(REPO)}")


if __name__ == "__main__":
    main()
