"""python -m web.dashboard [--sessions DIR] [--port 8398] [--host 127.0.0.1]

Local web dashboard. Sessions (KAN-111, KAN-23, KAN-154) is the home: add a
recording, and every session with how far it has come. Capture records a
terminal live. Both land on the session's own page: its steps and tag review
(KAN-112), its graphs (KAN-152) and its documents (KAN-113/KAN-79). Search
(KAN-114) asks across sessions and documents, with Records and the document
page under it. Privacy settings (KAN-115) and System (the demo checks and the
services) are the two settings screens.
Binds to 127.0.0.1 by default. Standard library, no build step.

    python -m web.dashboard                                     # the session store; Sessions can record and add to it
    python -m web.dashboard --recordings ~/casts                # Sessions also offers the .cast files in that folder

    python -m web.dashboard --sessions runs/ --docs ~/notes     # Ask also searches the notes folder
    python -m web.dashboard --sessions runs/ --answers          # Ask answers through the model router

Ask needs knowledge/requirements.txt. Without it the screen says so and the rest works.

``--host 0.0.0.0`` exists only for the docker-compose stack (KAN-51): a server
bound to 127.0.0.1 inside a container can't be reached through a published
port. It is refused outside a container, where it would put the dashboard on the
network, and compose publishes the port on the host's 127.0.0.1 only. The Host
and Origin checks don't change: requests must still be addressed to a loopback
name and this port.
"""

from __future__ import annotations

import argparse
import ipaddress
import re
import secrets
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from html import escape
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlencode, urlparse

from contracts import store as session_store
from contracts.events import apply_corrections
from understanding.review import ReviewError, accept, make_corrections
from understanding.review.core import load

from . import router_policy
from . import settings as settings_mod
from .ask import EMBEDDERS, Asker, AskUnavailable, parse_sort
from .graphs import render_graphs
from .generator import KINDS, NotGenerated, generate, render_generator, session_files, session_name
from .pages import THEMES, apply_theme, cloud_from_form, page, render_appearance, render_ask, render_privacy, settings_from_form
from . import explore, live, pipeline
from .review import changes_from_form, next_to_review, render_delete, render_review

MAX_FORM = 64 * 1024
IMPORT_ID = re.compile(r"[A-Za-z0-9_-]{8,40}")  # an import's id in its progress address (secrets.token_urlsafe)
# Docker creates /.dockerenv in every container, Podman /run/.containerenv.
CONTAINER_MARKERS = (Path("/.dockerenv"), Path("/run/.containerenv"))


def in_container() -> bool:
    return any(m.exists() for m in CONTAINER_MARKERS)


REVIEWER = re.compile(r"[A-Za-z0-9_.\-]{1,40}")  # the same rule the review form's name field has


def bind_host_ok(host: str) -> bool:
    """A loopback address always; any other address only inside a container (KAN-51).

    "Inside a container" only means a container marker file exists. It does not prove the published
    port is loopback-only: under `docker run --network host`, or a devcontainer that publishes the
    port on all interfaces, a non-loopback bind puts the dashboard on the LAN. The compose file
    publishes on 127.0.0.1 only (its test forbids host networking); don't run it any other way.
    """
    if host == "localhost":
        return True
    try:
        if ipaddress.ip_address(host).is_loopback:
            return True
    except ValueError:
        return False
    return in_container()


def make_handler(sessions_dir: Path, settings_path: Path, asker: Asker | None = None,
                 recordings: list[Path] | None = None, checks: pipeline.Checks | None = None,
                 recorder: live.Recorder | None = None, imports: pipeline.Imports | None = None,
                 import_wait: float | None = None):
    """``imports`` runs the recordings added from the Sessions page in the background (KAN-160); one that is
    stored within ``import_wait`` seconds of the post goes straight to its session, a longer one to a page
    that shows its stage."""
    folders = pipeline.recording_folders(recordings or [])  # where the Sessions page's picker looks for .cast files
    checks = checks or pipeline.Checks()
    recorder = recorder or live.Recorder()
    imports = imports or pipeline.Imports()
    wait = pipeline.ADD_WAIT_S if import_wait is None else import_wait
    csrf = secrets.token_urlsafe(24)  # per server instance; a page from this server is the only way to get it
    write_lock = threading.Lock()  # corrections pick the next free id, then append: one writer at a time
    asker = asker or Asker(sessions_dir)

    class Handler(BaseHTTPRequestHandler):
        def _allowed_hosts(self) -> set[str]:
            port = self.server.server_address[1]
            return {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}

        def _host_ok(self) -> bool:
            """Only requests addressed to this loopback server: a rebound DNS name (evil.example
            resolving to 127.0.0.1) carries its own Host and is refused."""
            return self.headers.get("Host", "").lower() in self._allowed_hosts()

        def _same_origin(self) -> bool:
            origin = self.headers.get("Origin")
            if origin is not None:
                return origin.lower() in {"http://" + h for h in self._allowed_hosts()}
            # no Origin (older browsers, curl): refuse anything the browser marks as cross-site
            return self.headers.get("Sec-Fetch-Site", "same-origin") in ("same-origin", "none")

        def _privacy(self, saved: bool, problem: str | None = None) -> str:
            policy = None
            try:
                policy = router_policy.get_policy()
            except router_policy.RouterUnavailable as e:
                problem = problem or str(e)
            return render_privacy(settings_mod.load(settings_path), settings_path, saved, csrf=csrf, policy=policy,
                                  problem=problem)

        def _session_file(self, name: str) -> Path | None:
            """One of the folder's session files (``generator.session_files``), or None: traversal, wrong suffix
            and missing files are all simply not in that list."""
            try:
                f = (sessions_dir / name).resolve()
            except (OSError, RuntimeError):  # a symlink loop
                return None
            # session_files leaves out anything whose real location is outside the folder (symlinks)
            return f if f in {p.resolve() for p in session_files(sessions_dir)} else None

        def _name(self, f: Path) -> str:
            return session_name(sessions_dir, f)

        def _reviewer(self) -> str:
            """The name the person last reviewed under, from the ``reviewer`` cookie, so it is typed once."""
            for part in self.headers.get("Cookie", "").split(";"):
                k, _, v = part.strip().partition("=")
                if k == "reviewer" and REVIEWER.fullmatch(v):
                    return v
            return ""

        def _theme(self) -> str | None:
            """The theme picked in the top bar, from the ``theme`` cookie; None means follow the system."""
            for part in self.headers.get("Cookie", "").split(";"):
                k, _, v = part.strip().partition("=")
                if k == "theme" and v in THEMES:
                    return v
            return None

        def _set_theme(self, q: dict) -> None:
            """GET /theme?set=light|dark|system: remember the choice for a year and go back to the page it was
            made on. Only a path on this server is followed back; anything else lands on Sessions."""
            theme = (q.get("set") or [""])[0]
            back = urlparse(self.headers.get("Referer", ""))
            to = back.path if back.netloc.lower() in self._allowed_hosts() and back.path.startswith("/")                 and not back.path.startswith("//") else "/"
            if back.query and to != "/":
                to += "?" + back.query
            cookie = (f"theme={theme}; Path=/; Max-Age=31536000; SameSite=Lax; HttpOnly" if theme in ("light", "dark")
                      else "theme=; Path=/; Max-Age=0; SameSite=Lax; HttpOnly")
            self._send(303, "", {"Location": to, "Set-Cookie": cookie})

        def _send(self, code: int, html: str, headers: dict | None = None) -> None:
            if html:
                html = apply_theme(html, self._theme())
            data = html.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
                             "frame-ancestors 'none'")
            self.send_header("X-Frame-Options", "DENY")  # no page of this server inside another site's frame
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802
            if not self._host_ok():
                return self._send(421, page("Wrong host", "home", "<h1>Wrong host</h1>"))
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if u.path == "/":
                saved = recorder.take_saved_on_close() if not live.discover(sessions_dir) else None
                if saved:  # the recorded terminal was closed and its session saved: open it, as Stop and save does
                    return self._send(303, "", {"Location": f"/session/{quote(saved)}?added=recorded"})
                return self._send(200, self._sessions(tagged=(q.get("tagged") or [None])[0],
                                                      deleted=(q.get("deleted") or [None])[0],
                                                      stored=(q.get("stored") or [None])[0],
                                                      opened="noterm" not in q, attach="attach" in q))
            if u.path == "/theme":
                return self._set_theme(q)
            if u.path == "/appearance":
                return self._send(200, render_appearance())
            if u.path == "/capture":  # Capture is the top of Sessions now; old links and bookmarks land there
                kept = "&".join(k for k in ("noterm", "attach") if k in q)
                return self._send(303, "", {"Location": "/" + (f"?{kept}" if kept else "") + "#add"})
            if u.path == "/pipeline":  # the Pipeline screen is now the Sessions page (KAN-154): old links still land
                return self._send(303, "", {"Location": "/"})
            if u.path.startswith("/sessions/import/"):  # a recording being added (KAN-160)
                job = u.path[len("/sessions/import/"):]
                snap = imports.get(job) if IMPORT_ID.fullmatch(job) else None
                if snap is None:
                    return self._send(404, page("Not found", "home", "<h1>Not found</h1><p>This dashboard is not "
                                                "adding that recording: it may have been restarted since. Its "
                                                '<a href="/">Sessions</a> page lists what was stored.</p>'))
                return self._import_answer(snap, failed=200)
            if u.path == "/system":
                return self._send(200, pipeline.render_system(checks.snapshot(), pipeline.services(), csrf=csrf))
            if u.path == "/document":
                return self._send(*self._document((q.get("id") or [""])[0]))
            if u.path == "/privacy":
                return self._send(200, self._privacy("saved" in q, (q.get("router") or [None])[0]))
            if u.path == "/ask":  # read-only, so a plain GET: the question stays in the address bar, never in a log
                if not " ".join((q.get("q") or [""])[0].split()):
                    return self._send(*self._records(q))  # an empty box lists everything, with its filters
                try:
                    reply = asker.ask((q.get("q") or [""])[0])
                except AskUnavailable as e:
                    return self._send(200, render_ask(problem=str(e), has_docs=bool(asker.docs)))
                return self._send(200, render_ask(reply, has_docs=bool(asker.docs)))
            if u.path.startswith("/session/"):
                one = lambda k: (q.get(k) or [None])[0]  # noqa: E731
                for action in ("/download", "/delete"):  # KAN-168: the session file itself
                    if u.path.endswith(action):
                        f = self._session_file(unquote(u.path[len("/session/") : -len(action)]))
                        if f is None:
                            return self._send(404, page("Not found", "home", "<h1>Not found</h1>"))
                        if action == "/download":
                            return self._send_session_file(f)
                        return self._send(200, render_delete(f, self._name(f), csrf=csrf,
                                                             problem=pipeline.undeletable(sessions_dir)))
                if u.path.endswith("/graphs"):  # no session file is named "graphs": they all end in .jsonl
                    f = self._session_file(unquote(u.path[len("/session/") : -len("/graphs")]))
                    if f is None:
                        return self._send(404, page("Not found", "home", "<h1>Not found</h1>"))
                    return self._send(200, render_graphs(f, one("show"), one("x"), one("tool"), name=self._name(f),
                                                        view=one("view"), selected=one("step"), csrf=csrf))
                f = self._session_file(unquote(u.path[len("/session/") :]))
                if f is None:
                    return self._send(404, page("Not found", "home", "<h1>Not found</h1>"))
                # the handle is never taken from the address: a link or a framing page must not pick it
                return self._send(200, render_review(f, one("step"), csrf=csrf, saved="saved" in q, name=self._name(f),
                                                     author=self._reviewer(),
                                                     tagged="tagged" in q, added=one("added"),
                                                     model=pipeline.local_model(pipeline.services())))
            if u.path == "/explore":
                one_record = self._explore(q)
                if one_record is None:  # the old Records list: Search lists everything now
                    kept = {k: v[0] for k, v in q.items() if k in ("kind", "session", "mistakes", "offset", "sort") and v}
                    if q.get("q"):
                        kept["contains"] = q["q"][0]
                    return self._send(303, "", {"Location": "/ask" + ("?" + urlencode(kept) if kept else "")})
                return self._send(*one_record)
            if u.path == "/generate":
                return self._send(200, render_generator(sessions_dir, (q.get("session") or [None])[0],
                                                        (q.get("kind") or [None])[0]))
            if u.path == "/generate/download":
                return self._download((q.get("session") or [""])[0], (q.get("kind") or [""])[0])
            self._send(404, page("Not found", "home", "<h1>Not found</h1>"))

        def _send_session_file(self, f: Path) -> None:
            """The session file as it is on disk, as an attachment (KAN-168). Only files in the session list are
            served, and every one of those went through the scrubber on its way in."""
            data = f.read_bytes()
            filename = re.sub(r"[^A-Za-z0-9._-]", "_", f.name)
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Content-Security-Policy", "default-src 'none'; sandbox; frame-ancestors 'none'")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def _delete(self, f: Path) -> None:
            """POST /session/<name>/delete: remove the session file and its scrubbed .cast beside it (KAN-168)."""
            form = self._read_form()
            if form is None:
                return self._send(413, page("Too large", "home", "<h1>Form too large</h1>"))
            if not secrets.compare_digest((form.get("csrf") or [""])[0], csrf):
                return self._send(403, page("Forbidden", "home", "<h1>Forbidden</h1><p>Reload the page and try again.</p>"))
            problem = pipeline.undeletable(sessions_dir)
            if problem:
                return self._send(409, render_delete(f, self._name(f), csrf=csrf, problem=problem))
            try:
                with write_lock:  # not while a correction, a tagging or an import writes to the folder
                    sid = pipeline.delete_session(f)
            except OSError as e:
                return self._send(500, render_delete(f, self._name(f), csrf=csrf,
                                                     problem=f"Not deleted ({type(e).__name__})."))
            self._send(303, "", {"Location": "/?" + urlencode({"deleted": sid})})

        def _download(self, name: str, kind: str) -> None:
            f = self._session_file(name)
            if f is None or kind not in KINDS:
                return self._send(404, page("Not found", "generate", "<h1>Not found</h1>"))
            try:
                art = generate(f, kind, self._name(f))
            except NotGenerated as e:
                return self._send(409, page("Can't generate", "generate", f"<h1>Can't generate</h1><p>{escape(str(e))}</p>"))
            data = art.text.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", art.media_type)
            self.send_header("Content-Length", str(len(data)))
            # filename is [A-Za-z0-9._-] only (generator._safe_name), so it needs no quoting rules
            self.send_header("Content-Disposition", f'attachment; filename="{art.filename}"')
            self.send_header("Content-Security-Policy", "default-src 'none'; sandbox; frame-ancestors 'none'")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def _explore(self, q: dict) -> tuple[int, str] | None:
            """One record when ``id`` is given. The list that was here (Records) is now Search with an empty box:
            None tells do_GET to send the old address there, filters kept."""
            one = lambda k: (q.get(k) or [""])[0]  # noqa: E731
            if not one("id"):
                return None
            try:
                detail = asker.record(one("id"))
            except AskUnavailable as e:
                return 200, page("Search", "ask", f"<h1>Search</h1><p class=bad>{escape(str(e))}</p>")
            return (200 if detail else 404), explore.render_record(detail)

        def _records(self, q: dict) -> tuple[int, str]:
            """Search with an empty box (KAN-23's Records list): every record, filtered by kind, session and
            mistakes, a page at a time."""
            one = lambda k: (q.get(k) or [""])[0]  # noqa: E731
            try:
                try:
                    offset = max(0, int(one("offset") or 0))
                except ValueError:
                    offset = 0
                kind = one("kind") if one("kind") in explore.KINDS else ""
                filters = {"kind": kind, "session": one("session")[:200], "mistakes": bool(one("mistakes")),
                           "contains": " ".join(one("contains").split())[:200]}
                sort = parse_sort(one("sort"))
                listing = asker.browse(offset=offset, limit=explore.PAGE, sort=sort, **filters)
                return 200, explore.render_records(listing, offset=offset, has_docs=bool(asker.docs), sort=sort, **filters)
            except AskUnavailable as e:
                return 200, render_ask(problem=str(e), has_docs=bool(asker.docs))

        def _document(self, record_id: str) -> tuple[int, str]:
            """The document page (KAN-154): the whole document a result's section belongs to."""
            try:
                doc = asker.document(record_id) if record_id else None
            except AskUnavailable as e:
                return 200, page("Document", "explore", f"<h1>Document</h1><p class=bad>{escape(str(e))}</p>")
            return (200 if doc else 404), explore.render_document(doc)

        def _sessions(self, **kw) -> str:
            return pipeline.render_sessions(sessions_dir, folders, pipeline.services(), csrf=csrf,
                                            captures=live.discover(sessions_dir), adding=imports.running(), **kw)

        def _import_answer(self, snap: dict, failed: int) -> None:
            """Where an import has got: on to the stored session, its progress page while it runs, or the
            Sessions page with the reason it was not stored (status ``failed``) and the form filled again."""
            if snap["finished"] is None:
                return self._send(200, pipeline.render_import(snap))
            if snap["problem"] is not None:
                return self._send(failed, self._sessions(problem=f"Not stored: {snap['problem']}.", form=snap["kept"]))
            if pipeline.stored_elsewhere(sessions_dir) is not None:  # not in the folder shown: say where it went
                return self._send(303, "", {"Location": "/?" + urlencode({"stored": snap["name"]}) + "#add"})
            # straight to the session: what was done to the recording is on its page, with its steps under it
            added = "existed" if snap["existed"] else "stored"
            self._send(303, "", {"Location": f"/session/{quote(snap['name'])}?added={added}"})

        def _sessions_post(self, path: str) -> None:
            """Record, stop, add a recording, tag a session, or start the checks. Host and origin were checked by do_POST."""
            importing = path == "/sessions/import"
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if n < 0 or n > (pipeline.MAX_RECORDING + MAX_FORM if importing else MAX_FORM):
                return self._send(413, page("Too large", "home", "<h1>Too large</h1><p>A recording can be at most "
                                            f"{pipeline.MAX_RECORDING // (1024 * 1024)} MB.</p>"))
            form, files = pipeline.parse_form(self.headers.get("Content-Type", ""), self.rfile.read(n))
            one = lambda k: (form.get(k) or [""])[0]  # noqa: E731
            if not secrets.compare_digest(one("csrf"), csrf):
                return self._send(403, page("Forbidden", "home", "<h1>Forbidden</h1><p>Reload the page and try again.</p>"))
            if path == "/system/checks":
                checks.start()  # a run already going is left alone
                return self._send(303, "", {"Location": "/system#checks"})
            tagger = one("tagger") if one("tagger") in pipeline.TAGGERS else "rules"
            if path == "/sessions/tag":
                f = self._session_file(one("session"))
                if f is None:
                    return self._send(404, page("Not found", "home", "<h1>Not found</h1>"))
                try:
                    with write_lock:  # the same lock as corrections: one writer per session file at a time
                        pipeline.tag_session(f, tagger)
                except pipeline.PipelineError as e:
                    if one("back") == "review":
                        return self._send(400, render_review(f, None, csrf=csrf, problem=f"Not tagged: {e}.",
                                                             name=self._name(f),
                                                             model=pipeline.local_model(pipeline.services())))
                    return self._send(400, self._sessions(problem=f"Not tagged: {e}."))
                if one("back") == "review":
                    return self._send(303, "", {"Location": f"/session/{quote(self._name(f))}?tagged=1"})
                return self._send(303, "", {"Location": f"/?tagged={quote(self._name(f))}"})
            kept = {k: one(k) for k in ("recording", "source", "consent", "license", "tagger")}
            if path == "/sessions/record":
                try:
                    started = recorder.start(sessions_dir, source=one("source"), consent=one("consent"),
                                             license=one("license"), tagger=tagger,
                                             extra_terms=settings_mod.load(settings_path)["extra_terms"])
                except pipeline.PipelineError as e:
                    return self._send(400, self._sessions(problem=f"Not recording: {e}.", form={**kept, "_from": "record"}))
                return self._send(303, "", {"Location": "/" + ("" if started.opened else "?noterm=1") + "#add"})
            if path == "/sessions/stop":
                try:
                    name = recorder.stop(sessions_dir, one("capture"))
                except pipeline.PipelineError as e:
                    return self._send(400, self._sessions(problem=f"Not saved: {e}."))
                return self._send(303, "", {"Location": f"/session/{quote(name)}?added=recorded"})
            try:
                req = pipeline.import_request(form, files, sessions_dir, folders)
                del files  # the upload is the request's now, and the import thread's once it starts
                job = imports.start(req, pipeline.add_target(sessions_dir), settings_mod.load(settings_path)["extra_terms"],
                                    lock=write_lock)
            except pipeline.ImportBusy as e:
                return self._send(409, self._sessions(problem=f"Not stored: {e}.", form=kept))
            except pipeline.PipelineError as e:
                return self._send(400, self._sessions(problem=f"Not stored: {e}.", form=kept))
            snap = imports.wait(job, wait)
            if snap is None or snap["finished"] is None:  # still going: its page shows the stage it is at
                return self._send(303, "", {"Location": f"/sessions/import/{job}"})
            self._import_answer(snap, failed=400)

        def _read_form(self) -> dict | None:
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = MAX_FORM + 1
            if n > MAX_FORM or n < 0:
                return None
            return parse_qs(self.rfile.read(n).decode("utf-8", "replace"), keep_blank_values=True)

        def _correct(self, f: Path) -> None:
            form = self._read_form()
            if form is None:
                return self._send(413, page("Too large", "home", "<h1>Form too large</h1>"))
            if not secrets.compare_digest((form.get("csrf") or [""])[0], csrf):
                return self._send(403, page("Forbidden", "home", "<h1>Forbidden</h1><p>Reload the page and try again.</p>"))
            ann_id = (form.get("annotation") or [""])[0]
            author = (form.get("author") or [""])[0].strip()
            action = (form.get("action") or ["correct"])[0]
            step = None
            try:
                with write_lock:
                    _, events = load(f)
                    current = {a["id"]: a for a in apply_corrections(events) if a.get("type") == "annotation"}
                    if ann_id not in current:
                        raise ReviewError(f"{ann_id!r} is not an annotation in this session")
                    step = current[ann_id].get("target")
                    if action == "accept":
                        accept(f, ann_id, author)
                    else:
                        changes = changes_from_form(form, current[ann_id])
                        if not changes:
                            raise ReviewError("nothing changed: edit a field, or press “Tags are right”")
                        make_corrections(f, ann_id, changes, author)
            except ReviewError as e:
                return self._send(400, render_review(f, step, csrf=csrf, author=author, problem=f"Not saved: {e}",
                                                     name=self._name(f)))
            where = f"/session/{quote(self._name(f))}?step={quote(step or '')}&saved=1#detail"
            if action == "accept":  # on to the next step that still needs a look; none left: its documents
                nxt = next_to_review(f, step)
                where = (f"/session/{quote(self._name(f))}?step={quote(nxt)}&saved=1#detail" if nxt
                         else f"/generate?session={quote(self._name(f))}")
            cookie = {"Set-Cookie": f"reviewer={author}; Path=/; Max-Age=31536000; SameSite=Lax; HttpOnly"} \
                if REVIEWER.fullmatch(author) else {}
            self._send(303, "", {"Location": where, **cookie})

        def do_POST(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            correcting = path.startswith("/session/") and path.endswith("/correct")
            deleting = path.startswith("/session/") and path.endswith("/delete")
            chatting = path.startswith("/session/") and path.endswith("/ask")
            piping = path in ("/sessions/import", "/sessions/tag", "/sessions/record", "/sessions/stop", "/system/checks")
            if path != "/privacy" and not correcting and not deleting and not piping and not chatting:
                return self._send(404, page("Not found", "home", "<h1>Not found</h1>"))
            if not self._host_ok() or not self._same_origin():  # another site posting to localhost
                return self._send(403, page("Forbidden", "privacy", "<h1>Forbidden</h1>"))
            if piping:
                return self._sessions_post(path)
            if deleting:
                f = self._session_file(unquote(path[len("/session/") : -len("/delete")]))
                if f is None:
                    return self._send(404, page("Not found", "home", "<h1>Not found</h1>"))
                return self._delete(f)
            if correcting:
                f = self._session_file(unquote(path[len("/session/") : -len("/correct")]))
                if f is None:
                    return self._send(404, page("Not found", "home", "<h1>Not found</h1>"))
                return self._correct(f)
            form = self._read_form()
            if form is None:
                return self._send(413, page("Too large", "privacy", "<h1>Form too large</h1>"))
            if not secrets.compare_digest((form.get("csrf") or [""])[0], csrf):
                return self._send(403, page("Forbidden", "privacy", "<h1>Forbidden</h1><p>Reload the page and try again.</p>"))
            if chatting:
                return self._session_ask(path, form)
            settings_mod.save(settings_from_form(form), settings_path)
            where = "/privacy?saved=1"
            cloud = cloud_from_form(form)
            if cloud is not None:
                try:
                    router_policy.set_policy(*cloud)
                except router_policy.RouterUnavailable as e:
                    from urllib.parse import quote

                    where += "&router=" + quote(str(e)[:200])
            self._send(303, "", {"Location": where})

        def _session_ask(self, path, form):
            from .review import _steps, is_scrubbed
            from .session_chat import MAX_QUESTION, TOO_LONG, answer, too_long

            f = self._session_file(unquote(path[len("/session/"):-len("/ask")]))
            if f is None:
                return self._send(404, page("Not found", "home", "<h1>Session not found</h1>"))
            one = lambda key: (form.get(key) or [""])[0]  # noqa: E731
            asked = one("q").strip()
            question = asked[:MAX_QUESTION] if too_long(asked) else asked  # a refused one is shown back cut short
            step = one("step") or None
            try:
                header, events, _ = _steps(f)
                if too_long(asked):  # the textarea stops at its maxlength; a request sent another way is refused here
                    raise ValueError(TOO_LONG)
                if not question or not is_scrubbed(header):
                    raise ValueError("A question and scrubbed evidence are required.")
                reply, evidence = answer(question, events, step)
            except ValueError as error:
                reply, evidence = str(error), []
            except Exception:
                reply, evidence = "The model could not answer. Check that the router is running (see System).", []
            result = (question, reply, evidence)
            if one("graph") == "1":
                return self._send(200, render_graphs(f, name=self._name(f), view=one("view"), selected=step,
                                                    csrf=csrf, chat_result=result))
            return self._send(200, render_review(f, step, name=self._name(f), csrf=csrf, chat_result=result))

        def log_message(self, fmt: str, *args) -> None:  # keep request paths out of logs
            pass

    return Handler


def build(argv: list[str] | None = None) -> ThreadingHTTPServer:
    """The server ``main`` runs, with its defaults applied (``--port 0`` picks a free port)."""
    p = argparse.ArgumentParser(prog="python -m web.dashboard")
    p.add_argument("--sessions", type=Path, default=None,
                   help="session folder (default: the session store, $AUTODOCS_SESSIONS or ~/.autodocs/sessions)")
    p.add_argument("--settings", type=Path, default=None)
    p.add_argument("--port", type=int, default=8398)
    p.add_argument("--host", default="127.0.0.1",
                   help="address to bind; anything but loopback is refused outside a container (default 127.0.0.1)")
    p.add_argument("--docs", type=Path, action="append", default=[], help="a folder of documents Ask also searches (repeatable)")
    p.add_argument("--embedder", choices=EMBEDDERS, default="none",
                   help="none (default) is keyword search; bge-small adds search by meaning and downloads a model once")
    p.add_argument("--answers", action="store_true", help="Ask answers through the model router at ROUTER_URL, with sources")
    p.add_argument("--recordings", type=Path, action="append", default=[],
                   help="a folder of .cast recordings the Sessions page offers to add (repeatable); keep it outside git")
    a = p.parse_args(argv)
    if not bind_host_ok(a.host):
        print(f"refusing --host {a.host}: outside a container only a loopback address may be bound", file=sys.stderr)
        raise SystemExit(2)
    if a.sessions is None:
        a.sessions = session_store.default_dir()
    srv = ThreadingHTTPServer((a.host, a.port), make_handler(a.sessions, a.settings or settings_mod.path(),
                                                             Asker(a.sessions, a.docs, a.embedder, a.answers), a.recordings))
    srv.sessions_dir = a.sessions  # type: ignore[attr-defined]
    return srv


def main(argv: list[str] | None = None) -> int:
    try:
        srv = build(argv)
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else 2
    print(f"http://127.0.0.1:{srv.server_address[1]}/  (sessions: {srv.sessions_dir})", flush=True)  # type: ignore[attr-defined]
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0
