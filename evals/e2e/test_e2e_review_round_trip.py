"""Handoff §7 step 3, the review + correction round trip (KAN-138), with the real CLIs only.

A live capture (real bash on a pty, annotated by the rule model as it streams) is reviewed with
`python -m understanding.review`: one annotation's goal is corrected. Search (knowledge's CLI, reading the
store) and the post-mortem (artifacts) are run before and after, and both must change: the post-mortem's
incident is renamed after the corrected goal, and search finds the session by words only that goal has."""

import json

import pytest

pytestmark = pytest.mark.e2e

CORRECTED_GOAL = "Greet the zanzibar quokka"
AUTHOR = "e2e-reviewer"


def test_one_correction_changes_search_and_postmortem(e2e, planted):
    cap = e2e.live_capture("bash", e2e.live_steps(planted))
    session = str(cap.session)

    listed = json.loads(e2e.run("understanding.review", "list", session, "--json").stdout)
    first = listed[0]
    assert first["target"] == cap.command("echo hi")["id"] and first["depth"] == 0
    assert first["reviewed"] is False and first["changed"] == []
    model_goal = first["goal"]

    before_search = e2e.search("zanzibar quokka")
    before_pm = e2e.run("artifacts.postmortem").stdout  # no argument: the newest session in the store
    assert f"## Incident: {model_goal}" in before_pm, before_pm
    assert CORRECTED_GOAL not in before_pm and cap.header["id"] not in before_search

    e2e.run("understanding.review", "correct", session, first["id"], "--author", AUTHOR,
            "--set", f"goal={CORRECTED_GOAL}")

    after = {a["id"]: a for a in json.loads(e2e.run("understanding.review", "list", session, "--json").stdout)}
    assert after[first["id"]]["goal"] == CORRECTED_GOAL and "goal" in after[first["id"]]["changed"]

    after_pm = e2e.run("artifacts.postmortem").stdout
    assert f"## Incident: {CORRECTED_GOAL}" in after_pm and f"## Incident: {model_goal}" not in after_pm
    # the evidence (which commands failed and fixed it) is unchanged: only the name moved
    assert "`cat no-such-file` (exit 1)" in before_pm and "`cat no-such-file` (exit 1)" in after_pm

    after_search = e2e.search("zanzibar quokka")
    assert f"session {cap.header['id']}" in after_search, after_search

    # the correction is in the session file itself, attributed, and the planted value is still nowhere
    text = cap.session.read_text(encoding="utf-8")
    corrections = [json.loads(line) for line in text.splitlines() if '"type": "correction"' in line]
    assert [(c["target"], c["field"], c["new"], c["author"]) for c in corrections] == [
        (first["id"], "goal", CORRECTED_GOAL, AUTHOR)]
    assert planted not in text + before_pm + after_pm + before_search + after_search
