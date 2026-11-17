"""Import → scrub → annotate (rules) → postmortem → search on real recordings (KAN-129).

Set ``AUTODOCS_REAL_RECORDINGS_DIR`` to a directory of ``.cast`` files **outside git**.
Nothing from that directory is written into the repository; only a pass/fail log JSON
is printed (or written with ``-o``).

    set AUTODOCS_REAL_RECORDINGS_DIR=C:\\path\\to\\casts
    python -m evals.real_recordings.pipeline_run
    python -m evals.real_recordings.pipeline_run -o runs/real-pipeline-log.json
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
ENV_DIR = "AUTODOCS_REAL_RECORDINGS_DIR"
PROVENANCE = ["--source", "external", "--consent", "recorded-by-owner", "--license", "CC-BY-SA-4.0"]


def _run(cmd: list[str], *, cwd: Path | None = None) -> tuple[int, str]:
    done = subprocess.run(
        [sys.executable, *cmd],
        cwd=cwd or REPO,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    out = (done.stdout or "") + (done.stderr or "")
    return done.returncode, out[-2000:]


def _stage_import(cast: Path, events: Path) -> tuple[bool, str]:
    code, out = _run(["-m", "capture.live", "import", str(cast), "-o", str(events), *PROVENANCE])
    return code == 0, out


def _stage_annotate(events: Path) -> tuple[bool, str]:
    script = (
        "import sys\n"
        "from contracts import dumps_session, loads_session, validate_session\n"
        "from understanding.modelio.rules import RuleAnnotator\n"
        "from understanding.streaming import annotate_session\n"
        "p = sys.argv[1]\n"
        "text = open(p, encoding='utf-8').read()\n"
        "h, ev = loads_session(text)\n"
        "ann, _ = annotate_session(RuleAnnotator(), h, ev)\n"
        "errs = validate_session(h, ev + ann)\n"
        "if errs:\n"
        "    raise SystemExit('validate_session: ' + '; '.join(errs[:3]))\n"
        "open(p, 'w', encoding='utf-8', newline='\\n').write(dumps_session(h, ev + ann))\n"
    )
    code, out = _run(["-c", script, str(events)])
    return code == 0, out


def _stage_postmortem(events: Path) -> tuple[bool, str]:
    code, out = _run(["-m", "artifacts.postmortem", str(events)])
    return code == 0, out


def _stage_search(events: Path, sessions_dir: Path) -> tuple[bool, str]:
    dest = sessions_dir / events.name
    events.replace(dest)
    code, out = _run(
        ["-m", "sessions.tools", "--sessions", str(sessions_dir), "search", "error"],
        cwd=REPO / "knowledge",
    )
    return code == 0, out


def process_file(cast: Path, work: Path) -> dict:
    events = work / f"{cast.stem}.events.jsonl"
    sessions = work / "sessions"
    sessions.mkdir(parents=True, exist_ok=True)
    stages = {}
    ok = True
    steps = (
        ("import", lambda: _stage_import(cast, events)),
        ("annotate_rules", lambda: _stage_annotate(events)),
        ("postmortem", lambda: _stage_postmortem(events)),
        ("search", lambda: _stage_search(events, sessions)),
    )
    for name, fn in steps:
        passed, detail = fn()
        stages[name] = {"ok": passed, "detail": detail.strip() or None}
        ok = ok and passed
        if not passed:
            break
    return {"file": cast.name, "ok": ok, "stages": stages}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m evals.real_recordings.pipeline_run")
    p.add_argument("-o", "--output", type=Path, help="write the log JSON here (still no recording content)")
    a = p.parse_args(argv)
    src = os.environ.get(ENV_DIR)
    if not src:
        print(f"{ENV_DIR} is not set; skipping real-recording pipeline (exit 0).", file=sys.stderr)
        return 0
    root = Path(src)
    if not root.is_dir():
        print(f"{ENV_DIR}={root} is not a directory", file=sys.stderr)
        return 1
    casts = sorted(root.glob("*.cast"))
    if not casts:
        print(f"No .cast files under {root}", file=sys.stderr)
        return 1
    log = {
        "schema": "autodocs-real-recordings-pipeline/1",
        "at": datetime.now(timezone.utc).isoformat(),
        "source_dir": str(root),
        "n_files": len(casts),
        "files": [],
    }
    for cast in casts:
        with tempfile.TemporaryDirectory(prefix="autodocs-real-") as tmp:
            log["files"].append(process_file(cast, Path(tmp)))
    log["pass"] = all(f["ok"] for f in log["files"])
    text = json.dumps(log, indent=2) + "\n"
    print(text, end="")
    if a.output:
        a.output.parent.mkdir(parents=True, exist_ok=True)
        a.output.write_text(text, encoding="utf-8")
    return 0 if log["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())