"""Records screen (KAN-23): the search index, listed and filtered."""

from __future__ import annotations

import re
import shutil
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

import pytest

pytest.importorskip("pydantic", reason="the Records screen reads knowledge/'s index")

from web.dashboard.ask import Asker  # noqa: E402
from web.dashboard.explore import PAGE, render_record, render_records  # noqa: E402
from web.dashboard.server import make_handler  # noqa: E402

REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
FIX = REPO / "data/samples/schema_v1_sessions"
DOCS = REPO / "data/samples/docs"


def _get(url):
    try:
        r = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url)
        return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


@pytest.fixture(scope="module")
def asker():
    return Asker(FIX, [DOCS])


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setenv("ROUTER_URL", "http://127.0.0.1:9")
    sessions = tmp_path / "sessions"
    shutil.copytree(FIX, sessions)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(sessions, tmp_path / "privacy.json", Asker(sessions, [DOCS])))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_every_kind_is_counted_and_listed_sessions_first(asker):
    listing = asker.browse()
    assert listing.counts["terminal_event"] == 34 and listing.counts["file_edit"] == 5 and listing.counts["document"] > 0
    assert listing.total == sum(listing.counts.values()) and len(listing.rows) == PAGE
    assert "mock-nginx-port" in listing.sessions
    first = listing.rows[0]
    assert first.kind != "document" and first.href.startswith("/session/") and "#detail" in first.href


def test_filters_narrow_the_list(asker):
    mistakes = asker.browse(mistakes=True)
    assert mistakes.total == 5 and all(r.mistake for r in mistakes.rows)
    assert {r.title for r in mistakes.rows} >= {"sudo nginx -t", "docker build -t api:dev ."}
    one = asker.browse(session="mock-docker-build", kind="file_edit")
    assert [r.title for r in one.rows] == ["Edit Dockerfile"]
    docs = asker.browse(kind="document", contains="CERTIFICATE")  # case does not matter
    assert docs.total > 0 and all(r.kind == "document" and r.href.startswith("/document?id=") for r in docs.rows)
    assert asker.browse(contains="no record says this, anywhere").total == 0
    assert asker.browse(kind="not-a-kind").total == asker.browse().total  # an unknown kind is no filter


def test_paging_reaches_every_record_once(asker):
    total = asker.browse().total
    seen = []
    for offset in range(0, total, PAGE):
        seen += [r.record_id for r in asker.browse(offset=offset, limit=PAGE).rows]
    assert len(seen) == total == len(set(seen))


def test_a_record_opens_with_its_fields_and_full_text(asker):
    row = next(r for r in asker.browse(mistakes=True).rows if r.title == "sudo nginx -t")
    detail = asker.record(row.record_id)
    assert detail.metadata["exit_code"] == 1 and "nginx" in detail.text
    html = render_record(detail)
    assert "Stored fields" in html and "session_id" in html and "Open this step in its session" in html
    assert asker.record("no-such-id") is None and "No such record" in render_record(None)


def test_a_document_never_shows_where_it_is_on_this_machine(asker):
    row = asker.browse(kind="document").rows[0]
    html = render_record(asker.record(row.record_id))
    assert str(DOCS.resolve().parent) not in html and str(REPO) not in html
    assert row.where in html


def test_the_list_escapes_what_it_shows_and_keeps_filters_in_its_links(asker):
    listing = asker.browse(session="mock-nginx-port")
    html = render_records(listing, session="mock-nginx-port", contains='"><script>', has_docs=True)
    assert "<script>" not in html and "&quot;&gt;&lt;script&gt;" in html
    assert "session=mock-nginx-port" in html and "kind=file_edit" in html  # the kind links keep the session filter
    assert 'href="/ask?' in html and "/explore?kind" not in html  # the list's links stay on Search
    empty = render_records(asker.browse(contains="zzzz-nothing"), contains="zzzz-nothing")
    assert "Nothing matches these filters" in empty and "Clear the filters" in empty


def test_the_server_lists_filters_and_opens_a_record(server):
    """Search with an empty box is the list (it was a Records tab): one screen, one box."""
    status, html = _get(server + "/ask")
    assert status == 200 and "<h1>Search</h1>" in html and "name=q" in html and "Browse records" not in html
    assert f"1 to {PAGE} of " in html and ">Next<" in html and ">Previous<" not in html
    status, html = _get(server + "/ask?mistakes=1&offset=abc&kind=bogus")
    assert status == 200 and "1 to 5 of 5" in html
    status, html = _get(server + "/explore?mistakes=1")  # the old Records address lands on the same list
    assert status == 200 and "1 to 5 of 5" in html and "<h1>Search</h1>" in html
    status, html = _get(server + "/explore?id=" + quote("mock-nginx-port#c4"))
    assert status == 200 and "Stored fields" in html
    assert _get(server + "/explore?id=nope")[0] == 404
    for path in ("/", "/system", "/generate", "/privacy"):  # every screen's bar reaches Search
        assert 'href="/ask"' in _get(server + path)[1]


def test_a_record_with_no_outcome_shows_a_dash_not_a_blank_cell(asker):
    html = render_records(asker.browse())
    assert "<td></td>" not in html and '<td class="muted none">—</td>' in html


def test_every_column_sorts_and_the_pills_say_how(asker, server):
    """Phin's list kit: a header click sorts, a second click flips, another header adds "then by"; the pills
    say the order, each with a × to drop it, and Reset to default. All links, so the order is in the address."""
    from web.dashboard.ask import parse_sort

    assert parse_sort("from,-outcome,kind") == [("from", False), ("outcome", True)]  # two levels at most
    assert parse_sort("bogus,record,record") == [("record", False)]  # unknown and repeated columns are dropped
    status, html = _get(server + "/ask")
    assert "Sorted by default" in html and all(f'href="/ask?sort={k}"' in html for k in ("kind", "record", "from", "outcome"))
    status, html = _get(server + "/ask?sort=outcome")
    rows = re.findall(r"<tr><td>.*?</tr>", html)
    assert 'aria-sort="ascending"' in html and "problems first" in html and "exit 1" in rows[0]  # problems first
    assert 'href="/ask?sort=-outcome"' in html and 'href="/ask?sort=outcome%2Cfrom"' in html  # flip; then by
    status, html = _get(server + "/ask?sort=outcome,-from&kind=terminal_event")
    assert "then <b>From</b> Z to A" in html and "Reset to default" in html
    assert 'href="/ask?kind=terminal_event&amp;sort=-from"' in html  # the × on Outcome keeps the rest
    one = asker.browse(sort=[("record", False)], limit=500).rows
    titles = [r.title.lower() for r in one if r.kind == "terminal_event"]
    assert titles == sorted(titles)
