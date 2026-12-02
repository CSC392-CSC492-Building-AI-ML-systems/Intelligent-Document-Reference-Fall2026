"""Handoff §7 step 5, the dashboard end to end (KAN-143, over KAN-111/112/113/114).

A live capture (real bash on a pty, tagged by the rule annotator as it streams) is the store. The dashboard
runs as a real subprocess, `python -u -m web.dashboard --port 0`, on that store's default location
($AUTODOCS_SESSIONS), and the test is the browser, over plain HTTP with no proxy:

1. Sessions home lists the session; its link opens Session review.
2. The first tag's goal is corrected with the review form, posted as a browser posts it (every field of the
   form, the page's CSRF token, Host and Origin of the server). The answer is 303 to the same step; the
   correction is appended to the session file; on reload the goal is the new one, marked "corrected".
3. Generate previews the post-mortem and downloads it as Markdown; its incident is named after the
   corrected goal (a correction is also what makes a session "reviewed", which Generate requires).
4. Ask finds the session by a word only one recorded step printed; the first result's link opens Session
   review with exactly that step in the detail pane.

No page and no file in the sandbox shows the planted secret. Waits are on conditions (the URL the server
prints), never sleeps, and the server is killed whatever happens."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urljoin, urlparse

import pytest

pytestmark = pytest.mark.e2e

CORRECTED_GOAL = "Greet the zanzibar quokka"
AUTHOR = "e2e-reviewer"
ASK_WORD = "periwinkle"  # printed by one step only, so search has exactly one right answer
ASK_STEP = f"echo {ASK_WORD} lighthouse"
HTTP_TIMEOUT_S = 60


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Hand 3xx answers back to the test, the way a browser's network panel shows them."""

    def redirect_request(self, *args, **kwargs):
        return None


class _Forms(HTMLParser):
    """Every <form> on a page with the fields a browser would submit, plus every link's href."""

    def __init__(self):
        super().__init__()
        self.forms: list[dict] = []
        self.links: list[str] = []
        self._select: str | None = None
        self._option: tuple[bool, str | None] | None = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
        elif tag == "form":
            self.forms.append({"action": a.get("action"), "method": (a.get("method") or "get").lower(),
                               "fields": {}, "buttons": []})
        elif not self.forms:
            return
        elif tag == "input" and a.get("name"):
            self.forms[-1]["fields"][a["name"]] = a.get("value") or ""
        elif tag == "select" and a.get("name"):
            self._select = a["name"]
            self.forms[-1]["fields"].setdefault(self._select, None)
        elif tag == "option" and self._select:
            self._option = ("selected" in a, a.get("value"))
            if a.get("value") is not None:
                self._choose(a["value"])
        elif tag == "button" and a.get("name"):
            self.forms[-1]["buttons"].append((a["name"], a.get("value") or ""))

    def _choose(self, value: str) -> None:
        """The first option is the default; a ``selected`` one wins."""
        fields = self.forms[-1]["fields"]
        if self._option[0] or fields[self._select] is None:
            fields[self._select] = value
        self._option = None

    def handle_data(self, data):  # an <option> without value= submits its text, as the review form's do
        if self._select and self._option is not None:
            self._choose(data)

    def handle_endtag(self, tag):
        if tag == "select":
            self._select = None


def parse(html: str) -> _Forms:
    p = _Forms()
    p.feed(html)
    return p


class Browser:
    """urllib with no proxy and no automatic redirects; remembers every body it was served."""

    def __init__(self, base: str):
        self.base = base
        self.origin = base.rstrip("/")
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
        self.bodies: list[str] = []

    def request(self, path: str, data: dict | None = None, headers: dict | None = None):
        body = urlencode(data).encode() if data is not None else None
        req = urllib.request.Request(urljoin(self.base, path), data=body, headers=headers or {})
        try:
            resp = self.opener.open(req, timeout=HTTP_TIMEOUT_S)
        except urllib.error.HTTPError as e:  # 3xx/4xx/5xx: still an answer to look at
            resp = e
        with resp:
            text = resp.read().decode("utf-8", "replace")
        self.bodies.append(text)
        return resp.status, resp.headers, text

    def get(self, path: str) -> str:
        status, _, text = self.request(path)
        assert status == 200, f"GET {path} -> {status}\n{text[:2000]}"
        return text

    def post_form(self, form: dict, button: tuple[str, str], **changes: str):
        """Submit ``form`` as a browser does: its fields (with ``changes``), the pressed button, same-origin."""
        fields = {**form["fields"], **changes, button[0]: button[1]}
        return self.request(form["action"], fields, {"Origin": self.origin,
                                                    "Content-Type": "application/x-www-form-urlencoded"})


def start_dashboard(e2e) -> tuple[subprocess.Popen, str, Path]:
    """`python -u -m web.dashboard --port 0` in the sandbox (default store = $AUTODOCS_SESSIONS); its URL."""
    log = e2e.root / "dashboard.log"
    out = log.open("w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "-u", "-m", "web.dashboard", "--port", "0"], cwd=e2e.repo,
                            env=e2e.env, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    out.close()

    def printed_url():
        if proc.poll() is not None:
            pytest.fail(f"the dashboard exited {proc.returncode}:\n{log.read_text(encoding='utf-8')}")
        m = re.search(r"^(http://127\.0\.0\.1:\d+/)", log.read_text(encoding="utf-8"), re.M)
        return m and m.group(1)

    try:
        url = e2e.wait_for(printed_url, 60, "the dashboard to print its URL")
    except BaseException:
        stop(proc)
        raise
    return proc, url, log


def stop(proc: subprocess.Popen) -> None:
    if proc.poll() is None:
        proc.kill()
    proc.wait(timeout=30)


def selected_step(html: str) -> str | None:
    m = re.search(r"<section id=detail><h2>Step ([^ <]+)", html)
    return m and m.group(1)


def test_review_correct_generate_ask_over_http(e2e, planted):
    cap = e2e.live_capture("bash", e2e.live_steps(planted) + [ASK_STEP])
    asked = cap.command(ASK_STEP)
    assert ASK_WORD in asked["output"]
    proc, url, log = start_dashboard(e2e)
    web = Browser(url)
    try:
        # -- 1. Sessions home lists the session, and its link opens Session review ------------------------
        home = web.get("/")
        assert cap.header["id"] in home, home
        # a row links to its session from its name and from its next step (KAN-154): one session, one address
        review_links = list(dict.fromkeys(h for h in parse(home).links if h.startswith("/session/")))
        name = cap.session.resolve().relative_to(e2e.store.resolve()).as_posix()
        assert review_links == [f"/session/{quote(name)}"], review_links
        review_path = review_links[0]
        review = web.get(review_path)
        assert f"<h1>{cap.header['id']}</h1>" in review

        # -- 2. correct the first tag (the "echo hi" step) as a browser would --------------------------------
        first = cap.command("echo hi")["id"]
        page = web.get(f"{review_path}?step={first}")
        assert selected_step(page) == first
        forms = [f for f in parse(page).forms if f["method"] == "post"]
        # the tag correction, and the Ask overlay's question about this step (KAN-171)
        assert [f["action"] for f in forms] == [f"{review_path}/correct", f"{review_path}/ask#session-ask"], forms
        form = forms[0]
        assert form["fields"]["csrf"] and form["fields"]["annotation"], form
        model_goal = form["fields"]["goal"]
        assert model_goal and model_goal != CORRECTED_GOAL
        assert ("action", "correct") in form["buttons"]
        lines_before = cap.session.read_text(encoding="utf-8").splitlines()

        # the same post from another site (wrong Origin) or without the page's token is refused, and writes nothing
        fields = {**form["fields"], "goal": CORRECTED_GOAL, "author": AUTHOR, "action": "correct"}
        status, _, _ = web.request(form["action"], fields, {"Origin": "http://evil.example"})
        assert status == 403
        status, _, _ = web.request(form["action"], {**fields, "csrf": "not-the-token"}, {"Origin": web.origin})
        assert status == 403
        assert cap.session.read_text(encoding="utf-8").splitlines() == lines_before

        status, headers, _ = web.post_form(form, ("action", "correct"), goal=CORRECTED_GOAL, author=AUTHOR)
        assert status == 303, status
        where = headers["Location"]
        assert urlparse(where).path == review_path and parse_qs(urlparse(where).query)["step"] == [first], where

        # appended, not rewritten: the old lines are untouched and one correction (the goal only) follows them
        lines_after = cap.session.read_text(encoding="utf-8").splitlines()
        assert lines_after[: len(lines_before)] == lines_before
        added = [json.loads(line) for line in lines_after[len(lines_before):]]
        assert [(c["type"], c["target"], c["field"], c["old"], c["new"], c["author"]) for c in added] == [
            ("correction", form["fields"]["annotation"], "goal", model_goal, CORRECTED_GOAL, AUTHOR)], added

        reloaded = web.get(where)
        assert "<div class=note>Saved.</div>" in reloaded and selected_step(reloaded) == first
        assert re.search(rf"<dt>What you were doing</dt><dd>{re.escape(CORRECTED_GOAL)} <span class=\"tag warn\">corrected</span>",
                         reloaded), reloaded
        correct_form = next(f for f in parse(reloaded).forms if f["action"] == f"{review_path}/correct")
        assert correct_form["fields"]["goal"] == CORRECTED_GOAL
        assert "Correction history" in reloaded and AUTHOR in reloaded

        # -- 3. generate, preview and download the post-mortem ----------------------------------------------
        gen_links = [h for h in parse(reloaded).links if "kind=postmortem" in h]
        assert gen_links, "Session review has no link to the post-mortem"
        preview = web.get(gen_links[0])
        assert "Can't generate" not in preview, preview
        assert f"## Incident: {CORRECTED_GOAL}" in preview and f"## Incident: {model_goal}" not in preview
        downloads = [h for h in parse(preview).links if h.startswith("/generate/download")]
        assert len(downloads) == 1, downloads
        status, headers, md = web.request(downloads[0])
        assert status == 200
        assert headers.get_content_type() == "text/markdown"
        assert headers["Content-Disposition"].startswith("attachment;") and ".md" in headers["Content-Disposition"]
        assert f"## Incident: {CORRECTED_GOAL}" in md and f"## Incident: {model_goal}" not in md
        assert "`cat no-such-file` (exit 1)" in md  # the evidence is still the recorded failure

        # -- 4. ask, and follow the first citation back to its step ------------------------------------------
        answer = web.get(f"/ask?q={ASK_WORD}")
        assert "Ask needs the search packages" not in answer, answer
        cited = [h for h in parse(answer).links if h.startswith("/session/")]
        assert cited, f"Ask found nothing for {ASK_WORD!r}:\n{answer}"
        first_source = re.search(r'<li id="s1"><span class=n>1</span><div><a href="[^"]*"><code>([^<]*)</code>', answer)
        assert first_source and first_source.group(1) == ASK_STEP, answer  # the answer cites the right command
        target = urlparse(cited[0].replace("&amp;", "&"))
        assert target.path == review_path and target.fragment == "detail"
        assert parse_qs(target.query)["step"] == [asked["id"]]
        landed = web.get(cited[0])
        assert selected_step(landed) == asked["id"]
        assert f"<pre class=term>$ {ASK_STEP}\n" in landed and ASK_WORD in landed
        assert "is not in this session" not in landed

        # -- nothing served, and nothing in the sandbox, shows the planted secret -----------------------------
        # the steps that typed and printed it are served too (scrubbed), so this check has something to check
        for prefix in ("export API_TOKEN=", 'echo "token is'):
            step = next(c for c in cap.commands() if c["command"].startswith(prefix))["id"]
            assert selected_step(web.get(f"{review_path}?step={step}")) == step
        assert [i for i, b in enumerate(web.bodies) if planted in b] == []
        assert proc.poll() is None, "the dashboard died during the test"
    finally:
        stop(proc)
    assert e2e.leaks(planted) == [], "the planted secret reached a file"
