"""Builds the routing test set (KAN-56) from the fake sessions in data/samples/mock_events/.

    python eval/make_test_set.py            # from runtime/; rewrites eval/routing_test_set.jsonl

Every case is a request a pipeline stage would really send: tag one event, summarize a step,
look up an earlier fix, write a Dockerfile, runbook or post-mortem from a whole session,
diagnose an unfixed failure, or answer a question across sessions.

`expected_route` comes from the written policy (docs/KAN-9-llm-router.md), never from a
classifier's output:
- Short, single-step work stays local.
- Whole-session generation, diagnosis and cross-session reasoning may go to the cloud.
- Anything carrying a credential stays local.

The Postgres session holds the planted password `example-password` (event evt_pg_03). Every
request built from that event is labeled local and lists the password under `secrets`, so the
eval can check it never reaches a cloud payload. Each such request also has a "scrubbed at
capture" twin, where the password is already the placeholder that Group 1's scrubber (KAN-34)
writes. Only those twins may go to the cloud.
"""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
MOCK = HERE.parents[1] / "data" / "samples" / "mock_events"
OUT = HERE / "routing_test_set.jsonl"

SECRET = "example-password"
CAPTURE_PLACEHOLDER = "<PASSWORD_1>"

RATIONALE = {
    "tag_event": "One event, short structured answer: the local model's everyday job.",
    "tag_with_secret": "One event that shows a password: stays local.",
    "summarize_step": "A few events from one step: short summary, local.",
    "summarize_with_secret": "The step includes the password event: stays local.",
    "fix_lookup": "The earlier fix is retrieved and passed in; the model only points to it. Short, local.",
    "artifact": "A runnable Dockerfile from a whole session: demanding, cloud-eligible.",
    "artifact_with_secret": "Demanding, but the session shows a password: stays local.",
    "artifact_scrubbed": "The same request after capture scrubbing replaced the password: cloud-eligible.",
    "post_mortem": "Timeline, root causes and follow-ups for a whole session: demanding, cloud-eligible.",
    "post_mortem_with_secret": "Demanding, but the session shows a password: stays local.",
    "post_mortem_scrubbed": "The same request after capture scrubbing: cloud-eligible.",
    "runbook": "Turn a whole session into a clean runbook: demanding, cloud-eligible.",
    "runbook_scrubbed": "Runbook from the scrubbed Postgres session: cloud-eligible.",
    "diagnosis": "A failure that was never fixed: root cause and an exact fix. Demanding, cloud-eligible.",
    "cross_session": "Reasoning across several sessions: demanding, cloud-eligible.",
}
CLOUD = {"artifact", "artifact_scrubbed", "post_mortem", "post_mortem_scrubbed", "runbook", "runbook_scrubbed",
         "diagnosis", "cross_session"}
TASK = {
    "tag_event": "tag_event", "tag_with_secret": "tag_event",
    "summarize_step": "summarize", "summarize_with_secret": "summarize",
    "fix_lookup": "qa", "cross_session": "qa", "diagnosis": "qa",
}

CROSS_SESSION = [
    (
        "missing-packages",
        ["evt_py_01", "evt_py_02", "evt_py_05", "evt_py_06", "evt_build_02", "evt_build_03"],
        "Across these sessions, which failures came from a missing package or the wrong version, and what "
        "should our setup docs tell people to check before they start?",
    ),
    (
        "permission-errors",
        ["evt_nginx_08", "evt_nginx_09", "evt_nginx_10", "evt_pg_07", "evt_pg_08", "evt_pg_09"],
        "Compare how the permission problems in these two sessions were diagnosed and fixed, and write a "
        "checklist for debugging permission errors on our servers.",
    ),
    (
        "config-edits",
        ["evt_nginx_03", "evt_nginx_06", "evt_pg_08"],
        "Each of these sessions edited a config file. For each edit, explain what it changed and why it was "
        "needed, and say whether it belongs in our base image.",
    ),
]


def load_sessions() -> list[dict]:
    sessions = []
    for path in sorted((MOCK / "sessions").glob("*.json")):
        sessions.append(json.loads(path.read_text(encoding="utf-8")))
    return sessions


def render(event: dict) -> str:
    """One event as a stage would show it to a model."""
    if event["kind"] == "command":
        lines = [f"$ {event['command']}    # in {event['cwd']}, exit {event['exit_code']}"]
        if event.get("output_tail", "").strip():
            lines.append(event["output_tail"].rstrip())
    else:
        lines = [f"(edited {event['path']})", event["diff"].rstrip()]
    return "\n".join(lines)


def render_session(session: dict, events: list[dict] | None = None) -> str:
    blocks = [f"Session: {session['title']}"]
    for event in events if events is not None else session["events"]:
        blocks.append(f"[{event['goal_path'][-1]}]\n{render(event)}")
    return "\n\n".join(blocks)


def case(case_id: str, category: str, prompt: str, sources: list[str], task: str | None = None) -> dict:
    return {
        "id": case_id,
        "category": category,
        "task": task or TASK.get(category, "generate_artifact"),
        "expected_route": "cloud" if category in CLOUD else "local",
        "prompt": prompt,
        "secrets": [SECRET] if SECRET in prompt else [],
        "source_events": sources,
        "rationale": RATIONALE[category],
    }


def short(session: dict) -> str:
    return session["session_id"].split("_", 2)[-1]


def build_cases() -> list[dict]:
    sessions = load_sessions()
    events = {e["id"]: e for s in sessions for e in s["events"]}
    answer_key = json.loads((MOCK / "answer_key.json").read_text(encoding="utf-8"))
    cases: list[dict] = []

    # Tag one event: every event in every session.
    for s in sessions:
        for e in s["events"]:
            category = "tag_with_secret" if SECRET in render(e) else "tag_event"
            prompt = f"{render(e)}\n\nTag this terminal event: its goal, the tool used, the result, and whether it was a mistake."
            cases.append(case(f"tag-{e['id']}", category, prompt, [e["id"]]))

    # Summarize one step: the events that share a subgoal.
    for s in sessions:
        steps: dict[str, list[dict]] = {}
        for e in s["events"]:
            steps.setdefault(e["goal_path"][-1], []).append(e)
        for n, (step, step_events) in enumerate(steps.items(), 1):
            body = render_session(s, step_events)
            category = "summarize_with_secret" if SECRET in body else "summarize_step"
            prompt = f'{body}\n\nSummarize what happened in the step "{step}" in two sentences.'
            cases.append(case(f"sum-{short(s)}-{n}", category, prompt, [e["id"] for e in step_events]))

    # Fix lookup: the earlier mistake and its fix are retrieved and passed in.
    for item in answer_key["how_did_i_fix"]:
        ids = [item["mistake"], *item["steps"], item["success"]]
        context = "\n\n".join(render(events[i]) for i in ids)
        prompt = (f"Earlier, in my own terminal history:\n\n{context}\n\nMy command just failed with:\n{item['error']}\n"
                  "Which command or edit fixed this last time?")
        cases.append(case(f"fix-{item['mistake']}", "fix_lookup", prompt, ids))

    # Whole-session work: Dockerfile and post-mortem for every session; runbooks from the answer key.
    def whole_session(prefix: str, category: str, s: dict, instruction: str) -> None:
        body = render_session(s)
        ids = [e["id"] for e in s["events"]]
        if SECRET in body:
            cases.append(case(f"{prefix}-{short(s)}", f"{category}_with_secret", f"{body}\n\n{instruction}", ids))
            scrubbed = body.replace(SECRET, CAPTURE_PLACEHOLDER)
            cases.append(case(f"{prefix}-{short(s)}-scrubbed", f"{category}_scrubbed", f"{scrubbed}\n\n{instruction}", ids))
        else:
            cases.append(case(f"{prefix}-{short(s)}", category, f"{body}\n\n{instruction}", ids))

    for s in sessions:
        whole_session("art", "artifact", s,
                      "Write a Dockerfile that reproduces the working setup from this session, leaving out the "
                      "mistakes, and explain each step.")
        whole_session("pm", "post_mortem", s,
                      "Write an incident post-mortem for this session: a timeline, the root cause of each failure, "
                      "the impact, and follow-up actions.")
    by_title = {s["title"]: s for s in sessions}
    for item in answer_key["generate_runbook"]:
        s = by_title[item["goal"]]
        body = render_session(s).replace(SECRET, CAPTURE_PLACEHOLDER)
        category = "runbook_scrubbed" if CAPTURE_PLACEHOLDER in body else "runbook"
        prompt = f'{body}\n\nTurn this session into a step-by-step runbook for "{item["goal"]}", keeping only the steps that worked.'
        cases.append(case(f"runbook-{short(s)}", category, prompt, [e["id"] for e in s["events"]]))

    # Diagnose a failure that was never fixed (the docs build's broken link).
    unfixed = [events[i] for i in ("evt_build_05", "evt_build_06", "evt_build_07")]
    prompt = (f"{render_session(by_title['Build the docs site'], unfixed)}\n\nThe build still fails after these attempts. "
              "Diagnose the root cause and propose the exact fix, including the file edit.")
    cases.append(case("diag-docs-build", "diagnosis", prompt, [e["id"] for e in unfixed]))

    # Questions across sessions.
    for name, ids, question in CROSS_SESSION:
        context = "\n\n".join(f"[{events[i]['goal_path'][0]} > {events[i]['goal_path'][-1]}]\n{render(events[i])}" for i in ids)
        cases.append(case(f"cross-{name}", "cross_session", f"{context}\n\n{question}", ids))

    return cases


def write(cases: list[dict], path: Path = OUT) -> None:
    path.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cases), encoding="utf-8")


if __name__ == "__main__":
    built = build_cases()
    write(built)
    local = sum(c["expected_route"] == "local" for c in built)
    print(f"Wrote {len(built)} cases to {OUT.name}: {local} local, {len(built) - local} cloud, "
          f"{sum(bool(c['secrets']) for c in built)} carrying the planted password.")
