"""The "why?" interviewer on fixtures (KAN-58)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from contracts import loads_session, validate_session
from contracts.fixtures import load_sessions
from understanding.interview import answer, questions
from artifacts.postmortem import check_wording, postmortems, render_markdown
from capture.scrubbing.planted_set import build_cases

S = load_sessions()
FIX = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir()) / "data/samples/schema_v1_sessions"


def test_questions_target_mistakes_and_discoveries():
    h, evs = S["mock-docker-build"]
    qs = questions(h, evs)
    assert [(q["kind"], q["target"]) for q in qs] == [("mistake", "c2"), ("discovery", "c4"), ("discovery", "f7")]
    assert all(q["question"].endswith("?") for q in qs)
    assert qs[1]["question"] == "After `docker build -t api:dev .` failed, you ran `ls`. What were you looking for?"


def test_nothing_to_ask_without_a_mistake():
    h, evs = S["mock-resize-htop"]
    assert questions(h, evs) == []


def test_max_questions():
    h, evs = S["mock-git-conflict"]
    assert len(questions(h, evs, max_questions=1)) == 1


@pytest.fixture
def nginx(tmp_path):
    p = tmp_path / "s.events.jsonl"
    shutil.copy(FIX / "mock-nginx-port.events.jsonl", p)
    return p


def test_answer_is_scrubbed_stored_and_not_asked_again(nginx):
    h, evs = loads_session(nginx.read_text(encoding="utf-8"))
    q = questions(h, evs)[0]
    secret = next(p.value for c in build_cases() for p in c.planted if p.kind == "TOKEN")
    ev = answer(nginx, q["target"], q["question"],
                f"I pasted the config from a ticket with token {secret} and lost the semicolon.", "phuc",
                now="2026-11-05T21:00:00+00:00")
    text = nginx.read_text(encoding="utf-8")
    assert secret not in text and "<TOKEN_1>" in ev["answer"]
    h, evs = loads_session(text)
    assert validate_session(h, evs) == []
    assert q["target"] not in {x["target"] for x in questions(h, evs)}  # already explained


def test_placeholder_numbering_continues_after_the_recording():
    from capture.scrubbing import PlaceholderMap, Scrubber

    s = Scrubber(mapping=PlaceholderMap.continuing({"HOST": 2}))
    assert "<HOST_3>" in s.scrub_text("ssh deploy@db-9.corp.internal")


def test_postmortem_quotes_the_answer_with_citation(nginx):
    h, evs = loads_session(nginx.read_text(encoding="utf-8"))
    q = questions(h, evs)[0]
    answer(nginx, q["target"], q["question"], "I retyped the line by hand and forgot the semicolon.", "phuc")
    h, evs = loads_session(nginx.read_text(encoding="utf-8"))
    (r,) = postmortems(h, evs)
    assert r["explanations"][0]["text"].startswith("I retyped")
    md = render_markdown(r)
    assert "In the author's words" in md and "[mock-nginx-port#e1]" in md
    assert check_wording(md, r) is None  # the quote is cited, so the report still passes the citation guard


@pytest.mark.parametrize("kw,msg", [
    ({"target": "c999"}, "not a command"),
    ({"author": "Jane Public"}, "handle"),
    ({"text": "   "}, "empty"),
    ({"source": "telepathy"}, "typed or voice"),
])
def test_bad_answers_rejected(nginx, kw, msg):
    args = {"target": "f5", "question": "Why?", "text": "Because.", "author": "phuc", **kw}
    before = nginx.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match=msg):
        answer(nginx, **args)
    assert nginx.read_text(encoding="utf-8") == before


def test_model_rephrasing_is_guarded():
    h, evs = S["mock-docker-build"]

    class Nice:
        def complete(self, task, ids, prompt):
            return "What did you expect the docker build to do, and what surprised you?"

    class Rambling:
        def complete(self, task, ids, prompt):
            return "Great job! Also, why did you use docker? And what about kubernetes?"

    assert questions(h, evs, model=Nice())[0]["question"].startswith("What did you expect")
    base = questions(h, evs)[0]["question"]
    assert questions(h, evs, model=Rambling())[0]["question"] == base


def test_each_new_secret_gets_its_own_placeholder(tmp_path):
    """F31: two answers with different passwords never share <PASSWORD_1>."""
    import shutil

    from contracts import loads_session as _ls

    src = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
    f = tmp_path / "s.events.jsonl"
    shutil.copy(src / "data/samples/schema_v1_sessions/mock-python-venv.events.jsonl", f)
    _, evs = _ls(f.read_text(encoding="utf-8"))
    target = next(e["id"] for e in evs if e["type"] == "command")
    one = answer(f, target, "why?", "DB_PASSWORD=FirstPlanted9Value", "me")
    two = answer(f, target, "why?", "DB_PASSWORD=SecondPlanted8Value", "me")
    assert one["answer"] != two["answer"]
    assert "Planted" not in f.read_text(encoding="utf-8")
    assert one["id"] != two["id"]


# --- R6-reconcile-3 and 4: secrets reach a question without a `secrets` tag, or through the rephrasing model ---

MARK = "fakeSensitiveMarker123"
SQL_PW = f"psql -c \"ALTER USER app PASSWORD '{MARK}'\""  # a form the scrubber misses (KAN-145)


def _nginx_with(command: str, *, annotated: bool) -> tuple[dict, list[dict]]:
    h, evs = S["mock-nginx-port"]
    evs = [dict(e, command=command) if e.get("id") == "c7" else e for e in evs]
    return h, evs if annotated else [e for e in evs if e["type"] != "annotation"]


def test_an_unannotated_credential_command_is_never_quoted():
    # The annotation stage was down (KAN-139), so no step has a `secrets` tag to go on.
    h, evs = _nginx_with(SQL_PW, annotated=False)
    qs = questions(h, evs, max_questions=20)  # before the fix: c7 is the chain's root and quoted verbatim
    assert all(MARK not in q["question"] and "PASSWORD" not in q["question"] for q in qs)
    assert "c7" not in {q["target"] for q in qs}


def test_an_unannotated_ordinary_command_is_still_quoted():
    h, evs = _nginx_with("sudo nginx -t", annotated=False)
    assert any("`sudo nginx -t`" in q["question"] for q in questions(h, evs, max_questions=20))


class _Says:
    def __init__(self, text):
        self.text = text

    def complete(self, task, ids, prompt):
        return self.text


@pytest.mark.parametrize("reply", [
    f"Was the password {MARK} the reason it failed?",  # a value pulled from the evidence
    f"Did {MARK} have anything to do with it?",  # the same value with no credential word around it
    "Did `cat /etc/nginx/nginx.conf` show you what was wrong?",  # a command the template never quoted
    "Was it the token in the config that made you change it?",  # a credential the template never mentioned
])
def test_a_rephrasing_that_adds_data_is_rejected(reply):
    h, evs = S["mock-nginx-port"]
    base = questions(h, evs)
    assert [q["question"] for q in questions(h, evs, model=_Says(reply))] == [q["question"] for q in base]


def test_a_rephrasing_may_keep_the_templates_own_quote():
    h, evs = S["mock-nginx-port"]
    reply = "What were you hoping to change in the edit to `default`, and what slipped past you?"
    assert questions(h, evs, model=_Says(reply))[0]["question"] == reply
