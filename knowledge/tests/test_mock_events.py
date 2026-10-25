"""Checks the mock sessions meet KAN-89 and that the answer key agrees with them."""
from collections import Counter

from search.records import SECRET_TAGS
from sessions.mock import load_answer_key, load_sessions

ANNOTATION_TAGS = {
    "mistake", "successResult", "successFailure", "successUnknown", "discovery",
    "password", "passwordPrompt", "passwordAgain", "secret", "license", "copyright",
}

EVENTS = load_sessions()
BY_ID = {e.id: e for e in EVENTS}
KEY = load_answer_key()


def same_subgoal_after(event):
    """Events later in the same session and subgoal, in time order."""
    return [e for e in EVENTS
            if e.session_id == event.session_id and e.goal_path == event.goal_path and e.ts > event.ts]


def next_success(mistake):
    return next((e for e in same_subgoal_after(mistake) if "successResult" in e.tags), None)


def test_three_or_four_sessions_with_20_to_50_events():
    assert 3 <= len({e.session_id for e in EVENTS}) <= 4
    assert 20 <= len(EVENTS) <= 50


def test_ids_are_unique():
    assert [i for i, n in Counter(e.id for e in EVENTS).items() if n > 1] == []


def test_time_increases_within_each_session():
    for a, b in zip(EVENTS, EVENTS[1:]):
        if a.session_id == b.session_id:
            assert a.ts < b.ts, (a.id, b.id)


def test_tags_are_annotation_standard():
    for event in EVENTS:
        assert set(event.tags) <= ANNOTATION_TAGS, event.id


def test_every_event_becomes_a_record():
    for event in EVENTS:
        record = event.to_record()
        assert record.text and record.id == event.id
        assert record.source == ("terminal_event" if event.kind == "command" else "file_edit")
        assert record.is_secret == (event.id == KEY["secret"]["event"])


def test_several_mistakes_are_fixed_and_one_is_not():
    mistakes = [e for e in EVENTS if "mistake" in e.tags]
    fixed = [m for m in mistakes if next_success(m)]
    assert len(fixed) >= 5
    assert len(fixed) < len(mistakes), "keep one unresolved mistake for the no-fix case"


def test_one_secret_event_holds_the_secret_text():
    secret = BY_ID[KEY["secret"]["event"]]
    assert not SECRET_TAGS.isdisjoint(secret.tags)
    assert KEY["secret"]["text"] in secret.command
    holders = [e.id for e in EVENTS if KEY["secret"]["text"] in e.model_dump_json()]
    assert holders == [secret.id]


def test_answer_key_ids_exist():
    ids = [c["top3_includes"] for c in KEY["search_events"]]
    for case in KEY["how_did_i_fix"]:
        ids += [case["mistake"], case["success"], *case["steps"]]
    for case in KEY["get_file_history"] + KEY["generate_runbook"]:
        ids += case.get("ids", []) + case.get("sources", [])
    assert [i for i in ids if i not in BY_ID] == []


def test_answer_key_fixes_follow_the_rule():
    """The fix is the next successResult in the mistake's subgoal; steps are the events in between."""
    for case in KEY["how_did_i_fix"]:
        mistake = BY_ID[case["mistake"]]
        assert mistake.is_mistake and case["error"] in mistake.output_tail
        success = next_success(mistake)
        assert success is not None and success.id == case["success"]
        between = [e.id for e in same_subgoal_after(mistake) if e.ts < success.ts]
        assert between == case["steps"]


def test_answer_key_unfixed_errors_have_no_fix():
    for error in KEY["how_did_i_fix_none"]:
        for mistake in (e for e in EVENTS if e.is_mistake and error in e.output_tail):
            assert next_success(mistake) is None, mistake.id


def test_answer_key_file_history_is_newest_first():
    for case in KEY["get_file_history"]:
        edits = [e for e in EVENTS if e.kind == "file_edit" and e.path == case["path"]]
        assert [e.id for e in sorted(edits, key=lambda e: e.ts, reverse=True)] == case["ids"]


def test_answer_key_runbook_drops_mistakes_secrets_and_discovery():
    for case in KEY["generate_runbook"]:
        goal_events = [e for e in EVENTS if e.goal_path[0] == case["goal"]]
        kept = [e.id for e in goal_events
                if not e.is_mistake and SECRET_TAGS.isdisjoint(e.tags) and "discovery" not in e.tags]
        assert kept == case["sources"]
