"""KAN-105 pilot labelling packet: excerpts, worksheets, blank label forms, instructions.

Two people label the same 4 short synthetic terminal sessions with the extended
AnnotationStandard tags (goal, tool, result, mistake), each on their own copy of the
form, without seeing the other's. ``pilot_agreement`` then checks the forms and
measures how far the two agree. Everything here is deterministic: the packet is a pure
function of the four session files in ``data/samples/schema_v1_sessions/`` (pinned by
SHA-256 in the manifest) and the frozen schema.

The sessions are synthetic (``provenance.consent = "synthetic"``, CC0), so the
packet, the filled forms and the report can all be committed. Each source file also
carries ``mock-model-1`` annotation events; the worksheets leave them out, so a
labeller never sees a model's answer.

Usage, from ``understanding/``::

    python -m tagging.data.pilot_packet build [--out DIR] [--labellers jack,sam]
    python -m tagging.data.pilot_packet synthetic-demo [--out DIR]

``build`` writes to ``tagging/data/pilot_packet/`` by default (the committed copy).
``synthetic-demo`` writes two machine-made label files and their agreement report to
``tagging/results/pilot_SYNTHETIC_demo/``; those numbers describe a perturbation rule,
never people.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
from pathlib import Path
from typing import Any, Iterable, Sequence

HERE = Path(__file__).resolve().parent  # understanding/tagging/data
UNDERSTANDING = HERE.parents[1]
REPO_ROOT = HERE.parents[2]
for _p in (str(UNDERSTANDING), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.append(_p)

from contracts.annotation_v1 import command_order, to_standard  # noqa: E402
from contracts.events import read_session, validate_session  # noqa: E402

SAMPLES = REPO_ROOT / "data" / "samples" / "schema_v1_sessions"
SCHEMA_PATH = UNDERSTANDING / "tagging" / "schema" / "annotation_v1.schema.json"
DEFAULT_PACKET = HERE / "pilot_packet"
DEFAULT_DEMO = UNDERSTANDING / "tagging" / "results" / "pilot_SYNTHETIC_demo"

#: The pilot excerpts, in labelling order, and why each one is in the set. Four sessions
#: (the ticket asks for 3-5), 25 commands in all, chosen so every result value except
#: "unknown" and four different mistake categories can come up.
EXCERPTS: tuple[tuple[str, str], ...] = (
    ("mock-nginx-port", "Config edit with a typo, a failed check, a fix and a retry: tests result=partial vs "
                        "failure and whether the typo is charged to the edit or to the check that exposed it."),
    ("mock-docker-build", "A build that fails on a misspelled file name inside the Dockerfile: typo vs "
                          "missing_dependency, and docker vs vim as the tool."),
    ("mock-python-venv", "pip refuses an externally managed Python: environment vs permission vs "
                         "wrong_usage, then a clean venv recovery."),
    ("mock-git-conflict", "A merge conflict: is a conflict a mistake at all (other) or just a failure with "
                          "mistake=none?"),
)

#: What a blank cell in the labeller column holds until the labeller writes their name.
NAME_PLACEHOLDER = "__YOUR_NAME__"
#: Handles that mark a machine-made label file. pilot_agreement refuses to call these people.
SYNTHETIC_PREFIX = "SYNTHETIC_NOT_A_HUMAN"

#: The label form. ``command`` is there only so a row can be found on the worksheet.
CSV_COLUMNS = ("excerpt", "recording_id", "idx", "event_id", "command",
               "tool", "result", "mistake", "goal", "mistake_note", "labeller")
LABEL_COLUMNS = ("tool", "result", "mistake", "goal", "mistake_note")

MAX_OUTPUT_LINES = 40


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def session_path(session_id: str) -> Path:
    return SAMPLES / f"{session_id}.events.jsonl"


def rel(path: Path) -> str:
    try:
        return Path(path).resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return str(path)


def schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


# --- excerpts ----------------------------------------------------------------


def load_excerpt(session_id: str) -> dict:
    """One session as labelling units: its commands in AnnotationStandard ``idx`` order."""
    path = session_path(session_id)
    header, events = read_session(path)
    errors = validate_session(header, events)
    if errors:
        raise ValueError(f"{rel(path)} is not a valid events-v1 session: {errors[:3]}")
    if (header.get("provenance") or {}).get("consent") != "synthetic":
        raise ValueError(f"{rel(path)}: the pilot packet only uses synthetic sessions (provenance.consent)")
    by_id = {e["id"]: e for e in events}
    units = []
    for idx, cid in enumerate(command_order(events)):
        cmd = by_id[cid]
        edits = [e for e in events if e.get("type") == "file_edit" and e.get("command_id") == cid]
        units.append({"idx": idx, "event_id": f"{session_id}#{cid}", "command": cmd, "edits": edits})
    return {"session_id": session_id, "path": path, "header": header, "events": events, "units": units,
            "sha256": sha256_file(path)}


def load_all() -> list[dict]:
    return [load_excerpt(sid) for sid, _ in EXCERPTS]


def manifest(excerpts: Sequence[dict] | None = None) -> dict:
    excerpts = list(excerpts) if excerpts is not None else load_all()
    why = dict(EXCERPTS)
    return {
        "ticket": "KAN-105",
        "version": 1,
        "generated_by": "understanding/tagging/data/pilot_packet.py build",
        "schema": {"path": rel(SCHEMA_PATH), "sha256": sha256_file(SCHEMA_PATH)},
        "scored_fields": ["tool", "result", "mistake"],
        "n_excerpts": len(excerpts),
        "n_units": sum(len(x["units"]) for x in excerpts),
        "excerpts": [
            {
                "n": n,
                "recording_id": x["session_id"],
                "source": rel(x["path"]),
                "sha256": x["sha256"],
                "consent": x["header"]["provenance"]["consent"],
                "license": x["header"]["provenance"].get("license"),
                "why": why[x["session_id"]],
                "worksheet": worksheet_name(n, x["session_id"]),
                "units": [[u["idx"], u["event_id"]] for u in x["units"]],
            }
            for n, x in enumerate(excerpts, 1)
        ],
    }


# --- worksheets --------------------------------------------------------------


def worksheet_name(n: int, session_id: str) -> str:
    return f"excerpt_{n}_{session_id}.md"


def _fence(text: str) -> str:
    longest = max((len(run) for run in text.split("\n") if set(run) == {"`"}), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}\n{text}\n{fence}"


def _clip(text: str) -> str:
    lines = text.split("\n")
    if len(lines) <= MAX_OUTPUT_LINES:
        return text
    return "\n".join(lines[:MAX_OUTPUT_LINES] + [f"... ({len(lines) - MAX_OUTPUT_LINES} more lines)"])


def render_worksheet(n: int, total: int, excerpt: dict) -> str:
    h = excerpt["header"]
    out = [
        f"# Excerpt {n} of {total}: `{excerpt['session_id']}`",
        "",
        f"Synthetic session ({h['provenance'].get('license', 'no licence stated')}), "
        f"shell `{h.get('shell') or '?'}`. {len(excerpt['units'])} commands to label, rows "
        f"`excerpt = {n}` in your form. Model annotations in the source file are left out on purpose.",
        "",
        "Read the whole excerpt once before labelling: a later command often shows whether an earlier one worked.",
        "",
    ]
    for u in excerpt["units"]:
        c = u["command"]
        exit_code = "unknown" if c.get("exit_code") is None else str(c["exit_code"])
        out += [f"## idx {u['idx']} · `{u['event_id']}` · t = {c['t']:g}s", ""]
        out += [f"cwd `{c.get('cwd') or '?'}` · exit code **{exit_code}**", ""]
        output = (c.get("output") or "").rstrip("\n")
        body = f"$ {c['command']}" + (f"\n{_clip(output)}" if output else "")
        out += [_fence(body), ""]
        if c.get("output_truncated"):
            out += ["_(output was truncated by the recorder)_", ""]
        for e in u["edits"]:
            out += [f"This command {e['change']} `{e['path']}` with `{e['tool']}`:", ""]
            diff = e.get("diff")
            out += [_fence(_clip(diff.rstrip("\n"))) if diff else "_(no diff recorded)_", ""]
    return "\n".join(out).rstrip("\n") + "\n"


# --- instructions ------------------------------------------------------------


def _enum_lines(field: str) -> list[str]:
    prop = schema()["properties"][field]
    return [f"Allowed: {', '.join(f'`{v}`' for v in prop['enum'])}.", "", prop["description"]]


def render_instructions(labellers: Sequence[str], excerpts: Sequence[dict]) -> str:
    props = schema()["properties"]
    forms = ", ".join(f"`labels_{h}.csv`" for h in labellers)
    total = sum(len(x["units"]) for x in excerpts)
    lines = [
        "# KAN-105 pilot labelling: instructions",
        "",
        "_Generated by `python -m tagging.data.pilot_packet build` (run from `understanding/`). "
        "Do not edit by hand; edit `pilot_packet.py` and rebuild._",
        "",
        f"Two people label the same {len(excerpts)} short terminal sessions ({total} commands) with the "
        "extended tags, **independently**. The point is to see whether two readers of the tag rules give "
        "the same tags; where they don't, the rules need a clearer sentence. Budget about 30 minutes.",
        "",
        "## Steps",
        "",
        f"1. Take one form each: {forms}. Open it in a spreadsheet (Google Sheets, Numbers, Excel: "
        "import as CSV, all columns as text) or a text editor.",
        f"2. Write your name in the `labeller` column of every row (replace `{NAME_PLACEHOLDER}`). "
        "Use the same short handle both of you will recognise, e.g. `jack`.",
        "3. Read the field rules below once.",
        "4. For each excerpt, read the whole worksheet "
        + ", ".join(f"[`{worksheet_name(n, x['session_id'])}`]({worksheet_name(n, x['session_id'])})"
                    for n, x in enumerate(excerpts, 1))
        + " first, then fill its rows: `tool`, `result`, `mistake` and a short `goal`. "
          "`mistake_note` is optional.",
        "5. Leave `excerpt`, `recording_id`, `idx`, `event_id` and `command` as they are. Do not add or "
        "remove rows.",
        "6. Save as CSV (UTF-8) and check it (from `understanding/`):",
        "",
        "   ```sh",
        f"   python -m tagging.data.pilot_agreement validate tagging/data/pilot_packet/labels_{labellers[0]}.csv",
        "   ```",
        "",
        f"   (or `labels_{labellers[1]}.csv`). It says `READY` or lists what to fix. It never shows the other "
        "person's labels.",
        "7. When **both** forms are READY, either of you runs:",
        "",
        "   ```sh",
        f"   python -m tagging.data.pilot_agreement score tagging/data/pilot_packet/labels_{labellers[0]}.csv "
        f"tagging/data/pilot_packet/labels_{labellers[1]}.csv --json tagging/results/pilot_agreement_v1.json",
        "   ```",
        "",
        "   then sit down together with the disagreement list it prints. Each disagreement is either a slip "
        "(fix nothing) or a sentence the rules should have said; write the second kind down as a "
        "schema v1.1 proposal. The schema is frozen at v1.0, so do not edit it.",
        "",
        "## Keep it independent",
        "",
        "- Do not look at, or talk about, the other person's form until both are READY.",
        "- Do not open the source session files under `data/samples/schema_v1_sessions/`, "
        "`data/samples/schema_v1_sessions/model_replies.jsonl`, or "
        "`understanding/tagging/results/pilot_SYNTHETIC_demo/`: they contain a mock model's tags, "
        "which would anchor you.",
        "- Questions about a rule: write the question in `mistake_note` and decide on your own. "
        "The question itself is a finding.",
        "- A model must not fill a form. Agreement between a person and a model is a different "
        "measurement (KAN-40), and the report cannot tell the difference.",
        "",
        "## Field rules (from the frozen schema v1.0)",
        "",
        "Scored: `tool`, `result`, `mistake`. Asked for but not scored: `goal`, `mistake_note`.",
        "",
        "### tool",
        "",
        props["tool"]["description"],
        "",
        "Write it in lowercase. A command such as `cd` or `ls` on its own is its own tool.",
        "",
        "### result",
        "",
        *_enum_lines("result"),
        "",
        "Judge each command on its own goal, but you may use what later commands show "
        "(a check that fails right after an edit says the edit did not work).",
        "",
        "### mistake",
        "",
        *_enum_lines("mistake"),
        "",
        "### goal",
        "",
        props["goal"]["description"].split(" Free text;")[0],
        "A few words is enough.",
        "",
        "## Files in this packet",
        "",
        "- `README.md`: this page.",
        "- `manifest.json`: which sessions, pinned by SHA-256, and the (recording_id, idx) of every row.",
        "- `excerpt_*.md`: one worksheet per session.",
        f"- {forms}: one blank form per labeller.",
        "",
        "Rebuild with other handles: `python -m tagging.data.pilot_packet build --labellers jack,<teammate>`.",
    ]
    return "\n".join(lines) + "\n"


# --- forms -------------------------------------------------------------------


def template_rows(labeller: str, excerpts: Sequence[dict]) -> list[dict]:
    rows = []
    for n, x in enumerate(excerpts, 1):
        for u in x["units"]:
            rows.append({
                "excerpt": str(n), "recording_id": x["session_id"], "idx": str(u["idx"]),
                "event_id": u["event_id"], "command": u["command"]["command"],
                "tool": "", "result": "", "mistake": "", "goal": "", "mistake_note": "",
                "labeller": labeller,
            })
    return rows


def csv_text(rows: Iterable[dict]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: row.get(k, "") for k in CSV_COLUMNS})
    return buf.getvalue()


def _check_handle(handle: str) -> str:
    if not handle or any(ch in handle for ch in "/\\ ") or handle.startswith("."):
        raise ValueError(f"labeller handle {handle!r} must be a short name without spaces or slashes")
    return handle


def build_packet(out: Path = DEFAULT_PACKET, labellers: Sequence[str] = ("A", "B")) -> list[Path]:
    """Write the packet. Returns the files written, in a stable order."""
    labellers = [_check_handle(h) for h in labellers]
    if len(labellers) != 2 or labellers[0] == labellers[1]:
        raise ValueError("the pilot needs exactly two different labeller handles")
    excerpts = load_all()
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    files: dict[str, str] = {
        "README.md": render_instructions(labellers, excerpts),
        "manifest.json": json.dumps(manifest(excerpts), indent=2) + "\n",
    }
    for n, x in enumerate(excerpts, 1):
        files[worksheet_name(n, x["session_id"])] = render_worksheet(n, len(excerpts), x)
    for h in labellers:
        files[f"labels_{h}.csv"] = csv_text(template_rows(NAME_PLACEHOLDER, excerpts))
    written = []
    for name, text in files.items():
        path = out / name
        path.write_text(text, encoding="utf-8")
        written.append(path)
    return written


# --- synthetic demo ------------------------------------------------------------


def _first_word(command: str) -> str:
    words = [w for w in command.split() if w not in ("sudo", "env")]
    return (words[0].rsplit("/", 1)[-1].lower() if words else "none")


def synthetic_rows() -> tuple[list[dict], list[dict]]:
    """Two machine-made forms, clearly marked, for exercising the scorer end to end.

    A: the source files' ``mock-model-1`` annotations, converted with
    ``contracts.annotation_v1.to_standard``; commands the mock left unannotated (the
    ``cd`` lines) get the command's first word, success/failure from the exit code, no
    mistake. B: A with a fixed perturbation (every 4th row's result, every 5th row's
    mistake, every 7th row's tool). The resulting kappas describe that rule, not people.
    """
    excerpts = load_all()
    a_rows = template_rows(f"{SYNTHETIC_PREFIX}_A", excerpts)
    by_key: dict[tuple[str, int], dict] = {}
    for x in excerpts:
        for ev in x["events"]:
            if ev.get("type") == "annotation":
                std = to_standard(x["session_id"], ev, x["events"])
                by_key[(x["session_id"], std["idx"])] = std
    units = {(x["session_id"], u["idx"]): u for x in excerpts for u in x["units"]}
    for row in a_rows:
        k = (row["recording_id"], int(row["idx"]))
        std = by_key.get(k)
        if std is None:
            cmd = units[k]["command"]
            std = {"tool": _first_word(cmd["command"]), "result": "success" if cmd["exit_code"] == 0 else "failure",
                   "mistake": "none", "goal": f"Run {_first_word(cmd['command'])}"}
        row.update({f: std.get(f, "") for f in LABEL_COLUMNS})
    b_rows = []
    for k, row in enumerate(a_rows):
        b = dict(row, labeller=f"{SYNTHETIC_PREFIX}_B")
        if k % 4 == 1:
            b["result"] = "partial" if row["result"] != "partial" else "failure"
        if k % 5 == 2:
            b["mistake"] = "wrong_usage" if row["mistake"] == "none" else "none"
        if k % 7 == 3:
            b["tool"] = "sudo" if row["tool"] != "sudo" else "bash"
        b_rows.append(b)
    return a_rows, b_rows


def build_synthetic_demo(out: Path = DEFAULT_DEMO) -> list[Path]:
    from tagging.data import pilot_agreement

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    a_rows, b_rows = synthetic_rows()
    pa, pb = out / "labels_SYNTHETIC_A.csv", out / "labels_SYNTHETIC_B.csv"
    pa.write_text(csv_text(a_rows), encoding="utf-8")
    pb.write_text(csv_text(b_rows), encoding="utf-8")
    report = pilot_agreement.build_report(pa, pb)
    pr = out / "report_SYNTHETIC.json"
    pr.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    readme = out / "README.md"
    readme.write_text(
        "# SYNTHETIC demo: not a labelling result\n\n"
        "Both label files here were made by `python -m tagging.data.pilot_packet synthetic-demo`, "
        "not by people. A is the mock model's tags from the sample sessions; B is A with a fixed "
        "perturbation. `report_SYNTHETIC.json` only shows that the scorer runs end to end. "
        "Its kappas describe the perturbation rule and must not be quoted anywhere as agreement.\n\n"
        "Labellers: do not open these files before you finish your own form.\n",
        encoding="utf-8",
    )
    return [pa, pb, pr, readme]


# --- CLI ---------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tagging.data.pilot_packet", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="write the labelling packet")
    b.add_argument("--out", type=Path, default=DEFAULT_PACKET)
    b.add_argument("--labellers", default="A,B", help="two comma-separated handles (default A,B)")
    d = sub.add_parser("synthetic-demo", help="write machine-made demo labels and their report")
    d.add_argument("--out", type=Path, default=DEFAULT_DEMO)
    args = parser.parse_args(argv)

    if args.cmd == "build":
        written = build_packet(args.out, [h.strip() for h in args.labellers.split(",")])
        m = json.loads((Path(args.out) / "manifest.json").read_text(encoding="utf-8"))
        print(f"packet: {m['n_excerpts']} excerpts, {m['n_units']} rows per labeller")
        for e in m["excerpts"]:
            print(f"  excerpt {e['n']}: {e['recording_id']:<20} {len(e['units'])} rows  sha256 {e['sha256'][:12]}")
    else:
        written = build_synthetic_demo(args.out)
        print("SYNTHETIC demo (machine-made labels, not a measurement of people):")
    for p in written:
        print(f"  wrote {rel(p)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
