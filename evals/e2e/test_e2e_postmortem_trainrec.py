"""Handoff §7 step 4: the post-mortem of the newest session and the training export, from a real live capture.

The store holds the imported golden recording and then a live bash capture with a planted secret and one
failure. `python -m artifacts.postmortem` with no argument must pick the newest (the live one) and cite its
failing command; `python -m artifacts.trainrec export` must write non-empty, valid JSON lines from the whole
store, and the planted value must not be in either."""

import json

import pytest

pytestmark = pytest.mark.e2e


def test_postmortem_of_newest_and_training_export(e2e, planted):
    imported = e2e.import_cast()
    cap = e2e.live_capture("bash", e2e.live_steps(planted))
    sid = cap.header["id"]

    pm = e2e.run("artifacts.postmortem").stdout
    assert pm.startswith("## Incident:"), pm
    failing = cap.command("cat no-such-file")["id"]
    assert f"[{sid}#{failing}]" in pm and "No such file or directory" in pm
    assert "nginx" not in pm  # not the older imported session
    as_json = json.loads(e2e.run("artifacts.postmortem", "--json").stdout)
    assert as_json and {r["session"] for r in as_json} == {sid}

    out = e2e.root / "sft.jsonl"
    report = e2e.run("artifacts.trainrec", "export", "-o", str(out))  # no folder: the session store
    records = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert records, report.stdout + report.stderr
    assert all(r["schema"] == "trainrec-v1" and r["kind"] in ("sft", "preference") for r in records)
    sessions = {r["provenance"]["session"] for r in records}
    assert sid in sessions, sessions  # the live capture's rule annotations; the import has none to learn from
    assert imported.exists()

    assert planted not in pm + out.read_text(encoding="utf-8") + report.stdout + report.stderr
    assert e2e.leaks(planted, e2e.store, out) == []
