"""Ask screen (KAN-114): results come from Group 6's search and link back to the step they came from."""

from __future__ import annotations

import json
import re
import sys
import threading
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from web.dashboard.ask import Asker, AskUnavailable, Reply, Source, _without_goal
from web.dashboard.pages import render_ask
from web.dashboard.review import render_review
from web.dashboard.server import make_handler

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
SESSIONS = REPO / "data/samples/schema_v1_sessions"
DOCS = REPO / "data/samples/docs"
HEADER = {"type": "session", "schema": "events-v1", "origin": "mock", "started": "2026-11-01T10:00:00+00:00",
          "shell": "bash", "term": {"cols": 120, "rows": 32},
          "provenance": {"source": "tests", "consent": "synthetic", "license": "CC0-1.0"},
          "redaction": {"version": "synthetic", "replaced": {}}}


def write_session(path: Path, session_id: str, command: str, output: str, **annotation) -> None:
    """One command and its annotation, in the shared event format."""
    lines = [{**HEADER, "id": session_id},
             {"type": "command", "id": "c1", "t": 1.0, "t_end": 2.0, "duration": 1.0, "command": command, "cwd": "/srv",
              "exit_code": 0, "output": output, "output_truncated": False},
             {"type": "annotation", "id": "a2", "target": "c1", "goal": "Try the thing", "tool": command.split()[0],
              "result": "success", "summary": "Tried the thing.", "model": "test", "mistake": "none", "depth": 0,
              "schema_version": "1.0", **annotation}]
    path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")


@pytest.fixture(scope="module")
def asker():
    """Keyword search over the synthetic sessions and the invented documents. No model and no download."""
    return Asker(SESSIONS, [DOCS])


def test_a_result_links_to_a_step_that_exists_on_its_session_page(asker):
    reply = asker.ask("why did the nginx config test fail")
    first = reply.sources[0]
    assert (first.kind, first.title, first.exit_code) == ("terminal_event", "sudo nginx -t", 1)
    assert first.summary  # what the tagger said about the step
    name, _, step = first.href.removeprefix("/session/").partition("?step=")
    step = step.removesuffix("#detail")
    assert (SESSIONS / name).is_file()
    assert f"<section id=detail><h2>Step {step} " in render_review(SESSIONS / name, step)  # Session review opens it


def test_the_excerpt_is_what_the_terminal_printed(asker):
    first = asker.ask("why did the nginx config test fail").sources[0]
    assert "nginx:" in first.excerpt
    assert not first.excerpt.startswith("sudo nginx -t")  # the title already says the command
    assert "Serve the site" not in first.excerpt  # the goal is indexed for search, not shown as output


def test_documents_are_searched_and_shown_by_section(asker):
    reply = asker.ask("how do I rotate the TLS certificate")
    documents = [s for s in reply.sources if s.kind == "document"]
    assert documents and documents[0].where == "tls-certificate-rotation.md"
    assert documents[0].href.startswith("/document?id=")  # its document page, with this section marked (KAN-154)
    assert not documents[0].excerpt.startswith("#")
    html = render_ask(reply, has_docs=True)
    assert "Document from tls-certificate-rotation.md" in html and "sessions and documents" in html


def test_no_model_means_plain_results_and_no_claim_about_one(asker):
    reply = asker.ask("nginx")
    assert reply.sources and reply.text == "" and reply.model_tried is False
    assert "local model" not in render_ask(reply)


def test_empty_and_unmatched_questions(asker):
    assert asker.ask("   ") == Reply("")
    assert "Nothing matched" not in render_ask(asker.ask(""))
    nothing = asker.ask("zzqxv wwkpj")
    assert nothing.sources == [] and "Nothing matched" in render_ask(nothing)


def test_a_long_question_is_cut_not_refused(asker):
    assert len(asker.ask("nginx " * 400).question) <= 500


def test_a_step_marked_as_showing_a_secret_is_never_a_result(tmp_path):
    write_session(tmp_path / "safe.events.jsonl", "safe", "echo quokka", "quokka ready")
    write_session(tmp_path / "leaky.events.jsonl", "leaky", "mysql -e status", "quokka wombat-credential",
                  secrets=["credential_in_output"])
    reply = Asker(tmp_path).ask("quokka")
    assert [s.where.split(",")[0] for s in reply.sources] == ["safe"]
    assert "wombat" not in render_ask(reply)


def test_a_session_recorded_after_the_first_question_is_found(tmp_path):
    write_session(tmp_path / "one.events.jsonl", "one", "echo first", "first run")
    live = Asker(tmp_path)
    assert live.ask("platypus").sources == []
    write_session(tmp_path / "two.events.jsonl", "two", "echo platypus", "platypus found")
    assert live.ask("platypus").sources[0].href == "/session/two.events.jsonl?step=c1#detail"


def test_a_session_in_a_subfolder_links_to_its_step(tmp_path):
    # The session store keeps one sub-folder per capture (<run>/session.events.jsonl), and the dashboard
    # serves every finished file under its folder, so a result from one must link to that file's page.
    (tmp_path / "run 1").mkdir()
    write_session(tmp_path / "run 1" / "session.events.jsonl", "nested", "echo echidna", "echidna here")
    asker = Asker(tmp_path)
    source = asker.ask("echidna").sources[0]
    assert source.href == "/session/run%201/session.events.jsonl?step=c1#detail"
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(tmp_path, tmp_path / "privacy.json", asker))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        status, html, _ = get(f"http://127.0.0.1:{srv.server_address[1]}{source.href.removesuffix('#detail')}")
        assert status == 200 and "<section id=detail><h2>Step c1 " in html
    finally:
        srv.shutdown()


def test_everything_from_a_session_or_the_question_is_escaped():
    bad = "<script>alert(1)</script>"
    source = Source(1, "terminal_event", bad, bad, bad, href='/session/x"onmouseover="y', summary=bad)
    html = render_ask(Reply(bad + '"', [source], text=bad + " [1]"))
    assert "<script>" not in html and 'x"onmouseover' not in html
    assert html.count("&lt;script&gt;") == 6  # question, answer, title, summary, where, excerpt


def test_an_answer_links_its_numbers_to_the_sources_listed():
    sources = [Source(1, "terminal_event", "sudo nginx -t", "s, t", "out", href="/session/s.events.jsonl?step=c7#detail")]
    html = render_ask(Reply("q", sources, text="The semicolon was missing [1].\nSee also [2].", model_tried=True))
    assert '<a href="#s1">[1]</a>' in html and '<li id="s1">' in html
    assert "[2]" in html and 'href="#s2"' not in html  # no source 2, so no link to nowhere


def test_a_model_that_did_not_answer_is_said_plainly():
    sources = [Source(1, "document", "Install nginx", "nginx.md", "text")]
    assert "did not answer" in render_ask(Reply("q", sources, model_tried=True))


def test_only_a_failed_command_shows_its_exit_code():
    def html(code):
        return render_ask(Reply("q", [Source(1, "terminal_event", "make", "s, t", "out", exit_code=code)]))

    assert "exit 2" in html(2) and "exit 0" not in html(0) and "exit" not in html(None).split("<ol")[1]


def test_the_question_box_takes_focus_only_before_a_question():
    assert "autofocus" in render_ask() and "autofocus" not in render_ask(Reply("q"))


def test_screen_text_uses_plain_hyphens():
    reply = Reply("q", [Source(1, "document", "Title", "a.md", "text", last_changed="mock-nginx-port")], model_tried=True)
    for html in (render_ask(), render_ask(reply, has_docs=True), render_ask(Reply("q")), render_ask(problem="x")):
        assert "—" not in html and "–" not in html


@pytest.mark.parametrize("excerpt, goal, shown", [
    ("syntax is ok Serve the site on port 8080", "Serve the site on port 8080", "syntax is ok"),
    ("syntax is ok Serve the site on ...", "Serve the site on port 8080", "syntax is ok ..."),
    ("syntax is ok", "Serve the site on port 8080", "syntax is ok"),
    ("syntax is ok", "", "syntax is ok"),
])
def test_the_goal_is_taken_off_the_end_of_an_excerpt(excerpt, goal, shown):
    assert _without_goal(excerpt, goal) == shown


@pytest.fixture
def server(tmp_path, asker):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(SESSIONS, tmp_path / "privacy.json", asker))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def get(url: str) -> tuple[int, str, dict]:
    with urllib.request.urlopen(url, timeout=30) as r:
        return r.status, r.read().decode("utf-8"), dict(r.headers)


def test_ask_over_http_and_follow_a_result_to_its_step(server):
    status, html, headers = get(server + "/ask")
    assert status == 200 and "<form class=ask" in html and 'href="/ask"' in html
    assert "script-src" not in headers["Content-Security-Policy"]  # still no scripts allowed
    status, html, _ = get(server + "/ask?q=" + urllib.parse.quote("why did the nginx config test fail"))
    link = re.search(r'<li id="s1">.*?<a href="(/session/[^"?#]+\?step=([^"#&]+)#detail)">', html, re.S)
    assert status == 200 and link
    assert f"<section id=detail><h2>Step {link.group(2)} " in get(server + link.group(1))[1]  # opens that step
    assert get(server + "/")[1].count('href="/ask"') == 1  # the nav reaches it from every screen


def test_the_screen_says_what_to_install_when_search_cannot_load(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "agent.ask", None)  # what a missing package looks like to an import
    with pytest.raises(AskUnavailable, match="knowledge/requirements.txt"):
        Asker(SESSIONS).ask("nginx")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(SESSIONS, tmp_path / "privacy.json", Asker(SESSIONS)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        status, html, _ = get(base + "/ask?q=nginx")
        assert status == 200 and "pip install -r knowledge/requirements.txt" in html
        assert get(base + "/")[0] == 200  # the rest of the dashboard still works
    finally:
        srv.shutdown()


def test_a_written_answer_keeps_its_sources(asker, monkeypatch):
    monkeypatch.setattr(asker, "_complete", lambda prompt: "The listen line lost its semicolon [1].")
    reply = asker.ask("why did the nginx config test fail")
    assert reply.text.startswith("The listen line") and reply.model_tried and reply.sources
    assert '<a href="#s1">[1]</a>' in render_ask(reply)


def test_answers_without_a_router_fall_back_to_the_results(monkeypatch):
    monkeypatch.setenv("ROUTER_URL", "http://127.0.0.1:9")  # nothing listens there
    reply = Asker(SESSIONS, answers=True).ask("why did the nginx config test fail")
    assert reply.text == "" and reply.model_tried and reply.sources
    assert "did not answer" in render_ask(reply)


def test_an_answer_citing_only_a_later_source_still_links_to_it():
    """The model cited source 2 only, so the list starts at 2: [2] must link there, and [1] is left as text."""
    from web.dashboard.ask import Reply, Source
    from web.dashboard.pages import render_ask

    reply = Reply("why did it fail", [Source(2, "terminal_event", "sudo nginx -t", "s1, 2026-10-20 15:00", "emerg")],
                  text="It failed on the root line [2], not the port [1].", model_tried=True)
    html = render_ask(reply)
    assert '<a href="#s2">[2]</a>' in html and 'id="s2"' in html
    assert '<a href="#s1">' not in html and "[1]" in html
