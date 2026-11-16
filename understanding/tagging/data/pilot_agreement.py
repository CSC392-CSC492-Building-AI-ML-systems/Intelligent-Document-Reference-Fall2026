"""KAN-105: check a pilot label form, and measure agreement between two labellers.

Kappa and raw agreement per scored field come from ``tagging.score`` (``agreement``,
``cohen_kappa``, ``SCORED_FIELDS``, ``key``), the same code the tagging work already uses,
so the pilot and KAN-37's ``--agreement`` cannot disagree on what kappa is. Around that,
this module adds what a 25-row, two-person pilot needs to be read honestly:

* **validation** of each form against the frozen schema, the packet's manifest and the
  source sessions (every row converts to an events-v1 annotation with
  ``contracts.annotation_v1.from_standard``), before anything is scored;
* **validity**: whether the two forms really are two named people. A synthetic, unfilled
  or one-person pair is scored (so the tooling can be exercised) but marked
  ``valid_as_inter_annotator_agreement: false``;
* **per-tag agreement**: for each value of each field, how often the two agree when
  either uses it (specific agreement), so a field-level kappa can be traced to the tags
  that drive it;
* **PABAK** and a **leave-one-excerpt-out** range, because ``mistake`` is mostly
  ``none`` and 4 excerpts is a tiny sample;
* the **disagreement list**, which is what the two labellers actually discuss.

Usage, from ``understanding/``::

    python -m tagging.data.pilot_agreement validate FORM.csv
    python -m tagging.data.pilot_agreement score FORM_A.csv FORM_B.csv [--json OUT.json]

Exit status: 0 when a form is ready / the report is valid human agreement, 2 otherwise.
There is no pass threshold: none has been agreed for the project.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Sequence

from tagging.data import pilot_packet as packet
from tagging.score import SCORED_FIELDS, agreement, cohen_kappa, key

from contracts.annotation_v1 import from_standard

REQUIRED_CELLS = ("tool", "result", "mistake", "goal")

KAPPA_BANDS = (
    (-1.01, 0.00, "poor"),
    (0.00, 0.21, "slight"),
    (0.21, 0.41, "fair"),
    (0.41, 0.61, "moderate"),
    (0.61, 0.81, "substantial"),
    (0.81, 1.01, "almost perfect"),
)

CAVEATS = [
    "Agreement is consistency, not correctness: two people can agree and both be wrong.",
    "A pilot is a few dozen rows from a handful of short synthetic sessions, and rows inside one session "
    "are not independent. Quote the leave-one-excerpt-out range next to any kappa: it shows how much a "
    "single session moves the number.",
    "mistake is mostly 'none' and result mostly 'success', so kappa can be low while raw agreement is "
    "high (the kappa paradox). Read kappa, raw agreement, PABAK and the per-tag table together.",
    "goal, mistake_note, subtools and secrets are not scored. Goals are listed side by side for "
    "discussion only.",
    "No pass/fail: no kappa threshold has been agreed. The Landis-Koch bands are vocabulary, not a rule.",
]


def band(kappa: float) -> str:
    for low, high, name in KAPPA_BANDS:
        if low <= kappa < high:
            return name
    return "out of range"


# --- reading a form ------------------------------------------------------------


def read_form(path: str | Path) -> tuple[list[dict], list[str]]:
    """A label form as AnnotationStandard records, plus problems that stop a row being read."""
    problems: list[str] = []
    records: list[dict] = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = [c for c in packet.CSV_COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            return [], [f"{path}: missing columns {missing}; start from the packet's labels_*.csv"]
        for line, row in enumerate(reader, 2):
            cells = {k: (v or "").strip() for k, v in row.items() if k is not None}
            try:
                idx = int(cells["idx"])
            except ValueError:
                problems.append(f"line {line}: idx {cells['idx']!r} is not a number")
                continue
            rec: dict[str, Any] = {
                "schema_version": "1.0",
                "recording_id": cells["recording_id"],
                "event_id": cells["event_id"],
                "idx": idx,
                "goal": cells["goal"],
                "tool": cells["tool"].lower(),
                "result": cells["result"].lower(),
                "mistake": cells["mistake"].lower(),
                "meta": {"labeler": cells["labeller"], "line": line, "command": cells["command"]},
            }
            if cells["mistake_note"]:
                rec["mistake_note"] = cells["mistake_note"]
            records.append(rec)
    return records, problems


def labeller_of(records: Sequence[dict]) -> str:
    names = sorted({r["meta"]["labeler"] for r in records})
    return names[0] if len(names) == 1 else ("<none>" if not names else "<mixed: " + ", ".join(names) + ">")


# --- validation ----------------------------------------------------------------


def _sessions() -> dict[str, dict]:
    return {x["session_id"]: x for x in packet.load_all()}


def validate_form(path: str | Path, sessions: dict[str, dict] | None = None) -> dict:
    """Is this form complete and well formed? Never looks at another labeller's form."""
    from jsonschema import Draft202012Validator

    sessions = sessions if sessions is not None else _sessions()
    validator = Draft202012Validator(packet.schema())
    records, errors = read_form(path)
    wanted = {(sid, u["idx"]): u["event_id"] for sid, x in sessions.items() for u in x["units"]}
    counts = Counter(key(r) for r in records)
    unfilled: list[str] = []

    for r in records:
        where = f"line {r['meta']['line']} ({r['recording_id']}#{r['idx']})"
        blank = [c for c in REQUIRED_CELLS if not r[c]]
        if blank:
            unfilled.append(f"{where}: fill {', '.join(blank)}")
            continue
        if key(r) not in wanted:
            errors.append(f"{where}: not a row of this packet; do not add rows")
            continue
        if r["event_id"] != wanted[key(r)]:
            errors.append(f"{where}: event_id {r['event_id']!r} should be {wanted[key(r)]!r}; do not edit it")
            continue
        body = {k: v for k, v in r.items() if k != "meta"}
        for e in validator.iter_errors(body):
            field = ".".join(str(p) for p in e.path) or "<row>"
            errors.append(f"{where}: {field}: {e.message}")
        x = sessions[r["recording_id"]]
        try:
            from_standard(body, x["events"], ann_id=f"pilot-{r['idx']}")
        except ValueError as exc:
            errors.append(f"{where}: does not map onto the session: {exc}")

    handle = labeller_of(records)
    if handle in ("<none>", "", packet.NAME_PLACEHOLDER) or handle.startswith("<mixed"):
        errors.append(f"labeller column: write one name in every row (found {handle!r})")
    missing = sorted(f"{sid}#{i}" for sid, i in set(wanted) - set(counts))
    extra = sorted(f"{sid}#{i}" for sid, i in set(counts) - set(wanted))
    dupes = sorted(f"{sid}#{i}" for (sid, i), n in counts.items() if n > 1)
    if missing:
        errors.append(f"rows missing: {', '.join(missing)}")
    if dupes:
        errors.append(f"rows repeated: {', '.join(dupes)}")
    return {
        "path": packet.rel(Path(path)),
        "labeller": handle,
        "n_rows": len(records),
        "n_expected": len(wanted),
        "n_unfilled": len(unfilled),
        "unfilled": unfilled,
        "errors": errors,
        "extra_rows": extra,
        "ready": not errors and not unfilled,
    }


# --- agreement -----------------------------------------------------------------


def _pairs(a: Sequence[dict], b: Sequence[dict]) -> list[tuple[dict, dict]]:
    b_by = {key(r): r for r in b}
    return [(r, b_by[key(r)]) for r in a if key(r) in b_by]


def per_tag(pairs: Sequence[tuple[dict, dict]]) -> dict:
    """Specific agreement per value: 2 * both / (uses by A + uses by B)."""
    out: dict[str, dict] = {}
    for field in SCORED_FIELDS:
        ca = Counter(x[field] for x, _ in pairs)
        cb = Counter(y[field] for _, y in pairs)
        both = Counter(x[field] for x, y in pairs if x[field] == y[field])
        out[field] = {
            v: {"a": ca[v], "b": cb[v], "both": both[v],
                "specific_agreement": round(2 * both[v] / (ca[v] + cb[v]), 4)}
            for v in sorted(set(ca) | set(cb))
        }
    return out


def pabak(pairs: Sequence[tuple[dict, dict]]) -> dict:
    """Prevalence-adjusted bias-adjusted kappa, (k*p_o - 1)/(k - 1), for the enum fields."""
    props = packet.schema()["properties"]
    out: dict[str, float | None] = {}
    for field in SCORED_FIELDS:
        k = len(props[field].get("enum") or [])
        if not pairs or k < 2:
            out[field] = None  # tool is an open vocabulary: no category count
            continue
        p_o = sum(x[field] == y[field] for x, y in pairs) / len(pairs)
        out[field] = round((k * p_o - 1) / (k - 1), 4)
    return out


def leave_one_out(pairs: Sequence[tuple[dict, dict]]) -> dict:
    """Kappa per field with each excerpt left out in turn: how much one session moves the number."""
    recs = sorted({x["recording_id"] for x, _ in pairs})
    out: dict[str, Any] = {}
    for field in SCORED_FIELDS:
        drops = {}
        for rec in recs:
            kept = [(x, y) for x, y in pairs if x["recording_id"] != rec]
            # Leaving out the only excerpt leaves nothing to score: n/a (None), not kappa 0.0.
            drops[rec] = (round(cohen_kappa([x[field] for x, _ in kept], [y[field] for _, y in kept]), 4)
                          if kept else None)
        values = [v for v in drops.values() if v is not None]
        out[field] = {"without": drops, "range": [min(values), max(values)] if values else None}
    return out


def disagreements(pairs: Sequence[tuple[dict, dict]]) -> list[dict]:
    rows = []
    for x, y in pairs:
        for field in SCORED_FIELDS:
            if x[field] != y[field]:
                rows.append({"event_id": x["event_id"], "idx": x["idx"], "command": x["meta"]["command"],
                             "field": field, "a": x[field], "b": y[field],
                             "note_a": x.get("mistake_note", ""), "note_b": y.get("mistake_note", "")})
    return rows


def _handle(name: str) -> str:
    return name.strip().casefold()


def copy_warnings(pairs: Sequence[tuple[dict, dict]]) -> list[str]:
    """Not blocking (two people can agree everywhere), but worth a look: is B a copy of A?"""
    if pairs and all(x[f] == y[f] for x, y in pairs for f in SCORED_FIELDS):
        return [f"every scored cell of A equals B ({len(pairs)} shared rows): check that one form was "
                "not copied from the other before quoting these numbers"]
    return []


def check_validity(va: dict, vb: dict, a: Sequence[dict], b: Sequence[dict], path_a: Path, path_b: Path) -> dict:
    problems: list[str] = []
    for name, v in (("A", va), ("B", vb)):
        if not v["ready"]:
            problems.append(f"form {name} ({v['path']}) is not READY: run `validate` on it")
        if _handle(v["labeller"]).startswith(packet.SYNTHETIC_PREFIX.casefold()):
            problems.append(f"form {name} is machine-made ({v['labeller']}), not a person's labels")
    if _handle(va["labeller"]) == _handle(vb["labeller"]):
        problems.append(f"both forms name the same labeller ({va['labeller']!r}): that is not inter-annotator agreement")
    if Path(path_a).read_bytes() == Path(path_b).read_bytes():
        problems.append("the two forms are byte-identical")
    return {
        "valid_as_inter_annotator_agreement": not problems,
        "blocking_problems": problems,
        "statement": (
            "Two named labellers, both forms complete. The numbers below are KAN-105's pilot result, "
            "with the caveats listed."
            if not problems else
            "NOT A MEASUREMENT OF HUMAN AGREEMENT. These numbers only show the scorer running; they "
            "describe the input files and must not be quoted in Jira, a PR, the paper or a talk."
        ),
    }


def build_report(path_a: str | Path, path_b: str | Path) -> dict:
    sessions = _sessions()
    a, _ = read_form(path_a)
    b, _ = read_form(path_b)
    va, vb = validate_form(path_a, sessions), validate_form(path_b, sessions)
    pairs = _pairs(a, b)
    core = agreement(a, b)
    for field, entry in core["fields"].items():
        entry["band"] = band(entry["kappa"])
    report = {
        "ticket": "KAN-105",
        "generated_by": "python -m tagging.data.pilot_agreement score",
        "scorer": "kappa and raw agreement: tagging.score.agreement (shared with KAN-37 --agreement)",
        "validity": check_validity(va, vb, a, b, Path(path_a), Path(path_b)),
        "labellers": {"a": va["labeller"], "b": vb["labeller"]},
        "forms": {"a": va, "b": vb},
        "n_rows_expected": va["n_expected"],
        "agreement": core,
        "pabak": pabak(pairs),
        "leave_one_excerpt_out": leave_one_out(pairs),
        "per_tag": per_tag(pairs),
        "disagreements": disagreements(pairs),
        "goals_side_by_side": [{"event_id": x["event_id"], "a": x["goal"], "b": y["goal"]} for x, y in pairs],
        "caveats": CAVEATS,
    }
    warnings = copy_warnings(pairs)
    if warnings:  # only when there is one, so reports without a warning keep their shape
        report["warnings"] = warnings
    return report


# --- text output -----------------------------------------------------------------


def format_validation(v: dict) -> str:
    lines = [f"{v['path']}: labeller {v['labeller']!r}, {v['n_rows']}/{v['n_expected']} rows, "
             f"{v['n_unfilled']} unfilled -> {'READY' if v['ready'] else 'NOT READY'}"]
    lines += [f"  error: {e}" for e in v["errors"]]
    lines += [f"  todo:  {u}" for u in v["unfilled"][:10]]
    if len(v["unfilled"]) > 10:
        lines.append(f"  ... and {len(v['unfilled']) - 10} more unfilled rows")
    return "\n".join(lines)


def format_report(r: dict) -> str:
    v = r["validity"]
    lines = []
    if not v["valid_as_inter_annotator_agreement"]:
        lines += ["=" * 78, v["statement"], *[f"  - {p}" for p in v["blocking_problems"]], "=" * 78, ""]
    else:
        lines += [v["statement"], ""]
    lines += [f"WARNING: {w}" for w in r.get("warnings", [])]
    if r.get("warnings"):
        lines.append("")
    lines.append(f"labellers: A = {r['labellers']['a']}, B = {r['labellers']['b']}; "
                 f"{r['agreement']['n_shared_events']} shared rows of {r['n_rows_expected']}")
    lines += ["", f"{'field':<8} {'kappa':>7} {'band':<15} {'raw':>6} {'PABAK':>7}  leave-one-excerpt-out"]
    for field in SCORED_FIELDS:
        e = r["agreement"]["fields"][field]
        pb = r["pabak"][field]
        rng = r["leave_one_excerpt_out"][field]["range"]
        lines.append(f"{field:<8} {e['kappa']:>7.3f} {e['band']:<15} {e['raw_agreement']:>6.3f} "
                     f"{('-' if pb is None else f'{pb:.3f}'):>7}  "
                     f"{('n/a' if rng is None else f'[{rng[0]:.3f}, {rng[1]:.3f}]')}")
    lines += ["", "per-tag specific agreement (uses by A / B, both):"]
    for field in SCORED_FIELDS:
        cells = [f"{val} {t['specific_agreement']:.2f} ({t['a']}/{t['b']},{t['both']})"
                 for val, t in r["per_tag"][field].items()]
        lines.append(f"  {field}: " + "; ".join(cells))
    lines += ["", f"disagreements ({len(r['disagreements'])}):"]
    for d in r["disagreements"]:
        lines.append(f"  {d['event_id']:<24} {d['field']:<8} A={d['a']:<18} B={d['b']:<18} $ {d['command'][:40]}")
    lines += ["", "caveats:", *[f"  - {c}" for c in r["caveats"]]]
    return "\n".join(lines) + "\n"


# --- CLI ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tagging.data.pilot_agreement", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate", help="check one filled form")
    v.add_argument("form", type=Path)
    s = sub.add_parser("score", help="agreement between two filled forms")
    s.add_argument("form_a", type=Path)
    s.add_argument("form_b", type=Path)
    s.add_argument("--json", type=Path, help="also write the full report as JSON")
    args = parser.parse_args(argv)

    if args.cmd == "validate":
        result = validate_form(args.form)
        print(format_validation(result))
        return 0 if result["ready"] else 2
    report = build_report(args.form_a, args.form_b)
    sys.stdout.write(format_report(report))
    if args.json:
        args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {args.json}")
    return 0 if report["validity"]["valid_as_inter_annotator_agreement"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
