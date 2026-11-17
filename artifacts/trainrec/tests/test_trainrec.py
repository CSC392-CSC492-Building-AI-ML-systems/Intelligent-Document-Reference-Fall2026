"""Training-record export acceptance tests (docs/KAN-16-training-records.md section 4)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from contracts import parse_evidence_id, validate_session
from contracts.fixtures import load_sessions
from artifacts.trainrec import NotScrubbed, allowed, export_preferences, export_sft, validate_record
from artifacts.trainrec.core import time_order

SESSIONS = load_sessions()
REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
ALL = [(sid, h, evs) for sid, (h, evs) in sorted(SESSIONS.items())]


def all_records():
    for sid, h, evs in ALL:
        for r in export_sft(h, evs) + export_preferences(h, evs):
            yield sid, evs, r


def test_t1_records_validate():
    recs = [r for _, _, r in all_records()]
    assert len(recs) > 20
    for r in recs:
        assert validate_record(r) == [], r["id"]


def test_t2_no_future_leakage():
    for sid, evs, r in all_records():
        steps = time_order(evs)  # completion order: what existed when the target closed
        pos = {e["id"]: i for i, e in enumerate(steps)}
        tgt = r["input"]["target"]["id"]
        assert all(pos[c["id"]] < pos[tgt] for c in r["input"]["context"])
        later = steps[pos[tgt] + 1 :]
        leaves = _strings(r["input"])  # decoded strings: multi-line values compare as they are (F39)
        earlier = _strings(steps[: pos[tgt] + 1])
        for e in later:
            # text unique to a later event must not appear anywhere in the input, even inside another field
            for key in ("output", "diff", "command", "path"):
                val = e.get(key)
                if val and len(val) > 12 and not any(val in s for s in earlier):
                    assert not any(val in s for s in leaves), (sid, tgt, key)


def test_t3_corrections():
    h, evs = SESSIONS["mock-nginx-port"]
    sft = {r["provenance"]["annotation"]: r for r in export_sft(h, evs)}
    (pref,) = export_preferences(h, evs)
    ann = pref["provenance"]["annotation"]
    assert sft[ann]["output"]["summary"].startswith("Changed the port to 8080")
    assert sft[ann]["provenance"]["label_source"] == "human-corrected"
    assert pref["chosen"]["summary"] != pref["rejected"]["summary"]
    assert pref["rejected"]["summary"] == "Changed the port but dropped the semicolon."
    assert pref["provenance"]["correction_authors"] == ["reviewer-1"]
    # a no-op correction gives no preference signal
    noop = {"type": "correction", "id": "x99", "target": ann, "field": "summary", "author": "r",
            "new": pref["chosen"]["summary"], "t_created": "2026-12-01T00:00:00Z"}
    assert len(export_preferences(h, evs + [noop])) == 1  # re-confirming the same value: still one pair
    # a correction that sets the model's own value back: corrected == original, no pair
    reverted = [e for e in evs if e["type"] != "correction"] + [
        {**noop, "new": "Changed the port but dropped the semicolon."}]
    assert export_preferences(h, reverted) == []


def test_t3_only_trained_fields_make_pairs():
    """docs/KAN-12-flywheel.md section 2.1 R4: a correction to depth alone gives an SFT change but no pair."""
    from artifacts.trainrec.core import TRAINED_FIELDS

    h, evs = SESSIONS["mock-nginx-port"]
    base = [e for e in evs if e["type"] != "correction"]
    ann = next(e for e in base if e["type"] == "annotation")
    depth = {"type": "correction", "id": "x98", "target": ann["id"], "field": "depth", "author": "r",
             "new": (ann.get("depth") or 0) + 1, "t_created": "2026-12-01T00:00:00Z"}
    sft = {r["provenance"]["annotation"]: r for r in export_sft(h, base + [depth])}
    assert sft[ann["id"]]["output"]["depth"] == depth["new"]
    assert export_preferences(h, base + [depth]) == []
    for r in export_preferences(h, evs):
        assert {f for f in r["chosen"] if r["chosen"][f] != r["rejected"][f]} <= set(TRAINED_FIELDS)


def test_t4_policy():
    h, evs = SESSIONS["mock-docker-build"]
    with pytest.raises(NotScrubbed):
        export_sft({**h, "redaction": {}}, evs)
    assert allowed(h) == (True, "ok")
    assert allowed({**h, "provenance": {**h["provenance"], "consent": "unknown"}})[0] is False
    assert allowed({**h, "provenance": {**h["provenance"], "license": "All-Rights-Reserved"}})[0] is False


def test_t4_cli_skips_disallowed(tmp_path):
    d = tmp_path / "s"
    d.mkdir()
    for sid in ("mock-docker-build", "mock-git-conflict"):
        src = REPO / "data/samples/schema_v1_sessions" / f"{sid}.events.jsonl"
        text = src.read_text(encoding="utf-8")
        if sid == "mock-git-conflict":
            text = text.replace('"license": "CC0-1.0"', '"license": "none"', 1)
        (d / src.name).write_text(text, encoding="utf-8")
    out = tmp_path / "r.jsonl"
    r = subprocess.run([sys.executable, "-m", "artifacts.trainrec", "export", str(d), "-o", str(out)],
                       capture_output=True, text=True, cwd=REPO)
    assert r.returncode == 0, r.stderr
    summary = json.loads(r.stderr)
    assert summary["skipped"] == [{"session": "mock-git-conflict", "reason": "license 'none' not allowed"}]
    sessions = {json.loads(l)["provenance"]["session"] for l in out.read_text(encoding="utf-8").splitlines()}
    assert sessions == {"mock-docker-build"}


def test_t5_deterministic():
    first = [r for _, _, r in all_records()]
    assert first == [r for _, _, r in all_records()]
    assert len({r["id"] for r in first}) == len(first)


def test_t6_evidence_exists():
    for sid, evs, r in all_records():
        ids = {e["id"] for e in evs}
        for eid in r["provenance"]["evidence"]:
            s, e = parse_evidence_id(eid)
            assert s == sid and e in ids


def test_context_limit_and_trimming():
    h, evs = SESSIONS["mock-nginx-port"]
    assert max(len(r["input"]["context"]) for r in export_sft(h, evs, n_context=2)) == 2
    long = [dict(e) for e in evs]
    for e in long:
        if e["type"] == "command":
            e["output"] = "x" * 5000
    r = export_sft(h, long)[-1]
    assert all(len(c.get("output") or "") < 1100 for c in r["input"]["context"] if c["type"] == "command")


def test_validate_record_catches_problems():
    assert validate_record([]) == ["record: not an object"]
    assert "missing 'input'" in validate_record({"schema": "trainrec-v1", "kind": "sft", "task": "a", "id": "x", "provenance": {}})
    base = next(r for _, _, r in all_records() if r["kind"] == "preference")
    assert "chosen == rejected" in validate_record({**base, "rejected": base["chosen"]})



def _strings(obj) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        return [s for v in obj.values() for s in _strings(v)]
    if isinstance(obj, list):
        return [s for v in obj for s in _strings(v)]
    return []


def test_t2_catches_injected_multiline_future_text(monkeypatch):
    """Negative control for F39: if the exporter leaked a later multi-line output, T2's check must see it."""
    import artifacts.trainrec.core as core

    real = core._input

    def leaky(header, steps, order, ann_by_target, target, n_context):
        inp = real(header, steps, order, ann_by_target, target, n_context)
        later = steps[order[target["id"]] + 1 :]
        if later and later[-1].get("output"):
            inp["target"] = {**inp["target"], "output": (inp["target"].get("output") or "") + "\n" + later[-1]["output"]}
        return inp

    monkeypatch.setattr(core, "_input", leaky)
    with pytest.raises(AssertionError):
        test_t2_no_future_leakage()


def test_context_follows_time_not_file_order():
    """F23: an event listed first but recorded later is never context for an earlier one."""
    h, evs = SESSIONS["mock-python-venv"]
    cmds = [e for e in evs if e["type"] == "command"]
    shuffled = list(reversed(cmds)) + [e for e in evs if e["type"] != "command"]
    recs = export_sft(h, shuffled)
    t_of = {e["id"]: e["t"] for e in cmds}
    for r in recs:
        tgt = r["input"]["target"]["id"]
        assert all(t_of[c["id"]] < t_of[tgt] for c in r["input"]["context"])
    assert [r["output"] for r in recs] == [r["output"] for r in export_sft(h, evs)]


# -- second review (F23, N4) -----------------------------------------------------------


def _cmd(i, t, t_end, command, output=""):
    return {"type": "command", "id": f"c{i}", "t": t, "t_end": t_end, "duration": t_end - t, "command": command,
            "cwd": "/srv", "exit_code": 0, "output": output, "output_truncated": False}


def _ann(i, target, **kw):
    return {"type": "annotation", "id": f"a{i}", "target": target, "goal": "Run it", "tool": "ls", "result": "success",
            "mistake": "none", "depth": 0, "schema_version": "1.0", "model": "m", **kw}


HDR = {"type": "session", "schema": "events-v1", "id": "s1", "origin": "import",
       "provenance": {"source": "t", "consent": "synthetic", "license": "none"},
       "redaction": {"version": "scrub-0.3.1", "replaced": {}}}


def test_overlapping_command_output_is_not_context_for_what_ran_meanwhile():
    """F23: c1 runs 0-100 (a server); c2 runs at 1-1.5. c2's record can't contain c1's later output or label."""
    evs = [_cmd(1, 0, 100, "./serve", "fakeFutureOutputMarker"), _cmd(2, 1, 1.5, "ls"),
           _ann(1, "c1", summary="fakeFutureLabelMarker"), _ann(2, "c2")]
    rec = next(r for r in export_sft(HDR, evs) if r["input"]["target"]["id"] == "c2")
    blob = json.dumps(rec["input"])
    assert "fakeFutureOutputMarker" not in blob and "fakeFutureLabelMarker" not in blob
    rec1 = next(r for r in export_sft(HDR, evs) if r["input"]["target"]["id"] == "c1")
    assert [c["id"] for c in rec1["input"]["context"]] == ["c2"]  # it had finished by then


def test_export_numbering_continues_after_placeholders_in_events():
    """N4: a header written before newer events must not make a new secret reuse <PASSWORD_1>."""
    evs = [_cmd(1, 0, 1, "ls"), _cmd(2, 2, 3, "ls"),
           _ann(1, "c1", summary="DB_PASSWORD=<PASSWORD_1>"), _ann(2, "c2", summary="DB_PASSWORD=fakeNewSecretValue")]
    recs = {r["input"]["target"]["id"]: r for r in export_sft(HDR, evs)}
    assert recs["c1"]["output"]["summary"] == "DB_PASSWORD=<PASSWORD_1>"
    assert recs["c2"]["output"]["summary"] == "DB_PASSWORD=<PASSWORD_2>"


def test_suspended_edit_saved_later_is_not_context_for_what_ran_meanwhile():
    """F23 (round 3): vim suspended at 0.5 (exit 148), the edit saved at 100; c2 at 1-1.5 can't see its diff."""
    c1 = {**_cmd(1, 0, 0.5, "vim app.cfg"), "exit_code": 148}
    f1 = {"type": "file_edit", "id": "f1", "t": 0, "t_end": 100, "command_id": "c1", "path": "/srv/app.cfg",
          "tool": "vim", "change": "modified", "is_config": True, "binary": False, "command": "vim app.cfg",
          "redaction": "scrub-0.3.1", "truncated": False,
          "diff": "--- a/srv/app.cfg\n+++ b/srv/app.cfg\n@@ -1 +1 @@\n-x\n+fakeFutureDiffMarker\n"}
    evs = [c1, f1, _cmd(2, 1, 1.5, "ls"), _ann(1, "f1", summary="fakeFutureLabelMarker"), _ann(2, "c2")]
    assert validate_session(HDR, evs) == []
    rec = next(r for r in export_sft(HDR, evs) if r["input"]["target"]["id"] == "c2")
    blob = json.dumps(rec["input"])
    assert "fakeFutureDiffMarker" not in blob and "fakeFutureLabelMarker" not in blob
