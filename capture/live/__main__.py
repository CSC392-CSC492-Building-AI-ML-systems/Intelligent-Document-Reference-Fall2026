"""python -m capture.live <start|hook|stop|record|import|list|validate|purge> ...

  eval "$(python -m capture.live start --source laptop --consent recorded-by-owner --license CC-BY-SA-4.0)"
  ... work in this shell ...
  python -m capture.live stop

With no ``--dir``, a capture runs in ``<store>/live/<new folder>`` and ``stop``
writes ``<store>/<session id>.events.jsonl``, the one file every stage reads
(the session store, contracts/store.py, KAN-124; ``<store>`` is
``$AUTODOCS_SESSIONS``, else ~/.autodocs/sessions, or ``--store``). ``stop``
finds the capture through ``$CAPTURE_DIR``, which ``start`` exports. An
explicit ``--dir runs/s1`` still writes ``runs/s1/session.events.jsonl``, as
before, unless ``--store`` is given too.

``start`` uses the in-memory capture daemon when it is installed (KAN-27), so
nothing raw is written between hooks. ``--spool`` (or no daemon) keeps raw
state in <dir>/.spool (mode 0700) until ``stop`` scrubs it; ``purge`` deletes
raw capture data if a capture can't be stopped.

  python -m capture.live record --dir runs/s1 --source ... --consent ... --license ...   # asciinema + hooks, then stop
  python -m capture.live import old.cast -o old.events.jsonl --source ... --consent ... --license ... [--cast-out old.clean.cast]
  python -m capture.live list [--json]          # the sessions in the store, and captures not stopped yet

Hooks never print secrets and never fail the user's shell: errors are
reported by exception type only, and the exit status is always 0.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from contracts import dumps_session, loads_session, validate_session
from contracts import store as session_store

from .importer import import_cast
from .listing import cmd_list
from .session import SPOOL, Session
from .status import reply_line

HOOKS = Path(__file__).resolve().parent / "hooks"
HOOK_TIMEOUT_S = 5.0  # the longest a hook waits for the daemon; its model calls are bounded well below this
ANNOTATE_CHOICES = ["rules", "model1"]  # --annotate: the rule stand-in, or Model 1 through the router (KAN-127)
ANNOTATE_TIMEOUT_S = 2.0  # default limit for one live annotation call (KAN-139)
ANNOTATE_TIMEOUT_MAX_S = 4.0  # leaves a second of the hook's wait for Python start-up and the rest of the hook
REPO = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())


def _prov(p: argparse.ArgumentParser) -> None:
    p.add_argument("--source", required=True)
    p.add_argument("--consent", required=True)
    p.add_argument("--license", required=True)
    p.add_argument("--term", action="append", default=[], help="extra name to scrub (repeatable)")


def _terms(a: argparse.Namespace) -> list[str]:
    """--term values plus the always-scrub list from the Privacy settings (KAN-115), if installed."""
    try:
        from web.dashboard import settings
    except ImportError:
        return list(a.term)
    return list(dict.fromkeys(a.term + settings.load()["extra_terms"]))


def daemon_available() -> bool:
    import importlib.util

    return importlib.util.find_spec("capture.live.daemon") is not None


def _daemon_client():
    """(running, send) from the capture daemon (KAN-27), or a stub when it isn't installed."""
    try:
        from .daemon import running, send
    except ImportError:
        return (lambda d: False), None
    return running, send


def _shell_name(explicit: str | None) -> str:
    name = explicit or Path(os.environ.get("SHELL", "bash")).name
    return "zsh" if "zsh" in name else "bash"


def _spawn_daemon(a: argparse.Namespace, shell: str, cols: int, rows: int) -> None:
    """Start `python -m capture.live daemon` detached from this shell and wait until it answers."""
    from .daemon import wait_until_running

    args = [sys.executable, "-m", "capture.live", "daemon", "--dir", str(a.dir), "--shell", shell,
            "--source", a.source, "--consent", a.consent, "--license", a.license,
            "--cols", str(cols), "--rows", str(rows)] + [x for t in _terms(a) for x in ("--term", t)]
    if a.store:
        args += ["--store", str(a.store)]
    if a.annotate:
        args += ["--annotate", a.annotate, "--annotate-timeout", str(a.annotate_timeout)]
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [str(REPO), os.environ.get("PYTHONPATH")]))}
    kw: dict = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "env": env}
    if os.name == "nt":
        kw["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    subprocess.Popen(args, **kw)
    if not wait_until_running(a.dir):
        raise SystemExit("capture daemon did not start")


def _use_daemon(a: argparse.Namespace) -> bool:
    if a.spool:
        print("# capture: --spool keeps raw commands and file contents in .spool until stop", file=sys.stderr)
        return False
    if daemon_available():
        return True
    if a.daemon:
        raise SystemExit("the capture daemon (capture/live/daemon.py, KAN-27) is not installed")
    print("# capture: no capture daemon installed; raw state is kept in .spool (0700) until stop", file=sys.stderr)
    return False


def _capture_running(d: str | os.PathLike) -> bool:
    spool = Path(d) / ".spool"
    return (spool / "daemon.json").exists() or (spool / "state.json").exists()


def _place(a: argparse.Namespace) -> None:
    """No --dir: a new capture folder in the store, and the finished session goes to the store.

    Refuses while this shell (``$CAPTURE_DIR``) or ``--dir`` already has a capture running: a
    second start would re-point the hooks and leave the first daemon running for good."""
    for d in dict.fromkeys(filter(None, [a.dir, os.environ.get("CAPTURE_DIR")])):
        if _capture_running(d):
            q = shlex.quote(str(d))
            raise SystemExit(f"a capture is already running in {d}; stop it first: "
                             f"python -m capture.live stop --dir {q} (or purge it: python -m capture.live purge --dir {q})")
    if a.dir is None:
        a.store = a.store or session_store.default_dir()
        a.dir = session_store.new_capture_dir(a.store)


def cmd_start(a: argparse.Namespace) -> int:
    _place(a)
    shell = _shell_name(a.shell)
    cols, rows = shutil.get_terminal_size((0, 0))
    if _use_daemon(a):
        if a.annotate:
            try:  # fail here, where the user sees it, not in the detached daemon
                _annotator_factory(a.annotate)
            except RuntimeError as e:
                print(f"start: --annotate {a.annotate}: {e}", file=sys.stderr)
                return 2
        _spawn_daemon(a, shell, cols, rows)
        sid = "(daemon)"
        raw_cast = Path(a.dir) / ".spool" / "raw.cast"
    else:
        s = Session.start(a.dir, source=a.source, consent=a.consent, license=a.license,
                          extra_terms=_terms(a), shell=shell, cols=cols or None, rows=rows or None,
                          memory=False, store=a.store)  # spool mode: hooks are separate processes
        sid, raw_cast = s.state["id"], s.raw_cast_path
    d = str(Path(a.dir).resolve())
    lines = [
        f"export CAPTURE_DIR={shlex.quote(d)}",
        f"export CAPTURE_PY={shlex.quote(sys.executable)}",
        f"export PYTHONPATH={shlex.quote(str(REPO))}${{PYTHONPATH:+{os.pathsep}$PYTHONPATH}}",
        f"source {shlex.quote(str(HOOKS / ('capture.' + shell)))}",
    ]
    print("\n".join(lines))
    print(f"# capture {sid} started; raw cast path for asciinema: {raw_cast}", file=sys.stderr)
    return 0


def cmd_hook(a: argparse.Namespace) -> int:
    try:
        running, send = _daemon_client()
        if running(a.dir):
            from .recover import daemon_lost, note_missed

            if a.phase == "pre":
                msg = {"op": "pre", "cmd": a.cmd, "cwd": a.cwd}
            else:
                msg = {"op": "post", "exit": a.exit, "jobs": (a.jobs or "").split(), "cols": a.cols, "rows": a.rows}
            if daemon_lost(a.dir):
                note_missed(a.dir, msg)
                return 0
            try:
                reply = send(a.dir, msg, timeout=HOOK_TIMEOUT_S)
                if a.status and reply.get("ok"):
                    print(reply_line(reply.get("commands"), reply.get("hidden")))
                elif a.status and reply.get("error") == "stopped":
                    print("stopped")
            except ConnectionRefusedError:  # nobody listens: the daemon died (KAN-139); keep the event for stop
                note_missed(a.dir, msg)
            except OSError as e:  # stuck (TimeoutError) or a one-off error: this one hook is lost, but the
                # daemon isn't written off, so stop still asks it for the session
                print(f"capture hook: {type(e).__name__}", file=sys.stderr)
            return 0
        s = Session.load(a.dir)
        if a.phase == "pre":
            s.preexec(a.cmd, a.cwd)
        else:
            s.precmd(a.exit, jobs=(a.jobs or "").split(), cols=a.cols or None, rows=a.rows or None)
            if a.status:  # spool mode scrubs at stop: how many values are hidden isn't known yet
                print(reply_line(sum(e.get("type") == "command" for e in s.state["events"]), None))
    except FileNotFoundError:
        # the status line goes away only when the capture itself is gone (stopped or purged), not for any missing file
        if a.status and a.dir and not (Path(a.dir) / SPOOL).exists():
            print("stopped")
        print("capture hook: FileNotFoundError", file=sys.stderr)
    except Exception as e:  # never break the user's shell, never echo values
        print(f"capture hook: {type(e).__name__}", file=sys.stderr)
    return 0


def _capture_dir(a: argparse.Namespace) -> None:
    if a.dir is None:
        a.dir = os.environ.get("CAPTURE_DIR")
        if not a.dir:
            raise SystemExit("no --dir and no $CAPTURE_DIR: which capture? (start exports CAPTURE_DIR in its shell)")


def cmd_stop(a: argparse.Namespace) -> int:
    from .session import RawDataLeft

    _capture_dir(a)
    running, send = _daemon_client()
    try:
        if running(a.dir):
            from .recover import daemon_lost, daemon_state, recover, replay_missed, saved_store, saved_terms

            state = daemon_state(a.dir, send)
            if state == "busy":
                print(f"stop: the capture daemon in {a.dir} is running but not answering; nothing was deleted. "
                      "Try again; if it never answers, `purge --force` deletes the raw data", file=sys.stderr)
                return 1
            reply = None
            if state == "alive":  # trust the daemon over a daemon.lost mark: it still holds the session
                try:
                    if daemon_lost(a.dir):
                        replay_missed(a.dir, send)
                    reply = send(a.dir, {"op": "stop"}, timeout=120)
                except OSError as e:
                    if daemon_state(a.dir, send) != "dead":  # it may still be writing: don't rebuild under it
                        print(f"stop: the capture daemon didn't finish ({type(e).__name__}); nothing was deleted. "
                              "Try again", file=sys.stderr)
                        return 1
            if reply is None:  # the daemon is gone: rebuild from the live file and the hooks it missed
                terms = list(dict.fromkeys(saved_terms(a.dir) + _terms(argparse.Namespace(term=[]))))
                out = recover(a.dir, terms, store=saved_store(a.dir))
                print(f"# capture: the capture daemon had stopped; rebuilt {out} from the live file", file=sys.stderr)
            elif not reply.get("ok"):
                print(f"stop failed: {reply.get('error')}; raw data is still in {Path(a.dir) / '.spool'} "
                      f"(`python -m capture.live purge --dir {a.dir}` deletes it)", file=sys.stderr)
                return 1
            else:
                out = Path(reply["events"])
                if reply.get("warning") or reply.get("kept"):
                    print(f"stop: {reply.get('warning') or 'labels written during stop could not all be merged'}; "
                          f"kept: {', '.join(reply.get('kept') or [])}", file=sys.stderr)
        else:
            out = Session.load(a.dir).stop(cast_path=a.cast)
    except (RawDataLeft, FileNotFoundError) as e:  # FileNotFoundError: no capture here (or purged)
        print(f"stop: {e}", file=sys.stderr)
        return 1
    header, events = loads_session(out.read_text(encoding="utf-8"))
    print(json.dumps({"events": str(out), "count": len(events), "replaced": header["redaction"]["replaced"]}))
    return 0


def cmd_daemon(a: argparse.Namespace) -> int:
    """Foreground daemon (start --daemon runs this detached)."""
    from .daemon import CaptureDaemon, serve

    from .recover import save_store, save_terms

    s = Session.start(a.dir, source=a.source, consent=a.consent, license=a.license, extra_terms=a.term,
                      shell=a.shell, cols=a.cols or None, rows=a.rows or None, memory=True, store=a.store)
    save_terms(a.dir, a.term)  # a rebuild after a crash still scrubs them (KAN-139)
    save_store(a.dir, a.store)  # and still writes the session to the store (KAN-124)
    factory = _annotator_factory(a.annotate)
    serve(CaptureDaemon(s, factory, model_timeout_s=a.annotate_timeout))
    return 0


def _annotator_factory(kind: str | None):
    """header -> StreamingAnnotator for ``--annotate``. The model is made here, before the
    daemon starts, so a missing router client fails the start instead of every hook."""
    if not kind:
        return None
    from understanding.modelio import Guarded
    from understanding.streaming import StreamingAnnotator

    if kind == "rules":
        from understanding.modelio.rules import RuleAnnotator

        return lambda header: StreamingAnnotator(Guarded(RuleAnnotator()), header, model_name="rules-v1")
    if kind != "model1":
        raise ValueError(f"unknown --annotate {kind!r}")
    from understanding.modelio.router import MODEL1_NAME, model1

    model = Guarded(model1())  # Model 1 through the router (KAN-127); ROUTER_URL, default http://localhost:8000
    return lambda header: StreamingAnnotator(model, header, model_name=MODEL1_NAME)


def _annotate_timeout(text: str) -> float:
    v = float(text)
    if not 0 < v <= ANNOTATE_TIMEOUT_MAX_S:
        raise argparse.ArgumentTypeError(f"must be more than 0 and at most {ANNOTATE_TIMEOUT_MAX_S:g} "
                                         f"(a hook waits {HOOK_TIMEOUT_S:g} s for the daemon)")
    return v


def _kill_daemon(directory: str) -> None:
    """Stop the process daemon.json names: a daemon that takes connections but never answers."""
    import signal

    try:
        pid = int(json.loads((Path(directory) / ".spool" / "daemon.json").read_text(encoding="utf-8"))["pid"])
        os.kill(pid, signal.SIGTERM)  # TerminateProcess on Windows
    except (OSError, ValueError, KeyError, TypeError):
        pass


def cmd_purge(a: argparse.Namespace) -> int:
    """Delete raw capture data (the spool) without writing a session."""
    from .session import RawDataLeft, remove_raw

    _capture_dir(a)
    spool = Path(a.dir) / ".spool"
    running, send = _daemon_client()
    if running(a.dir):  # daemon.json stays behind when the daemon is killed: ask the daemon itself
        from .recover import daemon_state

        state = daemon_state(a.dir, send)
        if state == "alive" or (state == "busy" and not a.force):
            hint = "" if state == "alive" else " (it isn't answering: `purge --force` stops it and deletes anyway)"
            print(f"a capture daemon is running here; `stop` it first{hint}", file=sys.stderr)
            return 1
        if state == "busy":
            _kill_daemon(a.dir)
    if not spool.exists():
        print("nothing to purge")
        return 0
    try:
        remove_raw(spool)
    except RawDataLeft as e:
        print(str(e), file=sys.stderr)
        return 1
    print(f"deleted {spool}")
    return 0


def cmd_record(a: argparse.Namespace) -> int:
    asciinema = shutil.which("asciinema")
    if not asciinema:
        print("asciinema not found; use `start` + `stop` instead", file=sys.stderr)
        return 2
    _place(a)
    shell = _shell_name(a.shell)
    if _use_daemon(a):
        cols, rows = shutil.get_terminal_size((0, 0))
        a.annotate = None
        _spawn_daemon(a, shell, cols, rows)
        raw_cast = Path(a.dir) / ".spool" / "raw.cast"
        return _record(a, asciinema, shell, raw_cast)
    s = Session.start(a.dir, source=a.source, consent=a.consent, license=a.license, extra_terms=_terms(a), shell=shell,
                      memory=False, store=a.store)  # spool mode: hooks are separate processes
    return _record(a, asciinema, shell, s.raw_cast_path)


def _reset_scroll_region() -> None:
    """The recorded shell removes its status line when it ends; if it was killed instead, the bottom row is
    still reserved in this terminal. Give it back (the cursor stays where it is)."""
    try:
        if sys.stdout.isatty():
            sys.stdout.write("\x1b7\x1b[r\x1b8")
            sys.stdout.flush()
    except (OSError, ValueError):
        pass


def _record(a: argparse.Namespace, asciinema: str, shell: str, raw_cast: Path) -> int:
    env = {
        **os.environ,
        "CAPTURE_DIR": str(Path(a.dir).resolve()),
        "CAPTURE_PY": sys.executable,
        "PYTHONPATH": os.pathsep.join(filter(None, [str(REPO), os.environ.get("PYTHONPATH")])),
    }
    if shell == "zsh":
        env["ZDOTDIR"] = str(HOOKS / "zdotdir")
        child = "zsh -i"
    else:
        child = f"bash --rcfile {shlex.quote(str(HOOKS / 'bashrc'))} -i"
    try:
        subprocess.run([asciinema, "rec", "--stdin", "-q", "-c", child, str(raw_cast)], env=env, check=False)
    finally:
        _reset_scroll_region()
        stop_args = argparse.Namespace(dir=a.dir, cast=None)
        rc = cmd_stop(stop_args)
    return rc


def cmd_import(a: argparse.Namespace) -> int:
    text = a.input.read_text(encoding="utf-8", errors="replace")
    header, events, cast_text, scrubber = import_cast(
        text, source=a.source, consent=a.consent, license=a.license, extra_terms=_terms(a), prompt_regex=a.prompt
    )
    errs = validate_session(header, events)
    if errs:
        print("\n".join(errs[:20]), file=sys.stderr)
        return 1
    for out in filter(None, (a.output, a.cast_out)):  # `-o runs/x.events.jsonl` on a fresh clone: make runs/
        out.parent.mkdir(parents=True, exist_ok=True)
    if a.output is None:  # the session store, under the session id
        store = a.store or session_store.default_dir()
        a.output = session_store.session_path(store, header["id"])
        if a.output.exists() and not a.force:
            # the id is a hash of the cast: the same recording imported again. The file there may
            # hold annotations and corrections added since, so never overwrite it silently.
            print(f"refusing: {a.output} already exists (this recording was imported before); "
                  "pass --force to replace it, or -o to write somewhere else", file=sys.stderr)
            return 1
        session_store.make_private_dir(store)
        session_store.write_atomic(a.output, dumps_session(header, events))
    else:
        a.output.write_text(dumps_session(header, events), encoding="utf-8")
    if a.cast_out:
        a.cast_out.write_text(cast_text, encoding="utf-8")
    summary = {"events": str(a.output), "commands": sum(e["type"] == "command" for e in events),
               "replaced": scrubber.map.counts(), **header.get("import", {})}
    print(json.dumps(summary), file=sys.stderr)
    return 0


def cmd_validate(a: argparse.Namespace) -> int:
    bad = 0
    for path in a.files:
        header, events = loads_session(Path(path).read_text(encoding="utf-8"))
        errs = validate_session(header, events)
        bad += bool(errs)
        print(f"{path}: {'OK' if not errs else str(len(errs)) + ' error(s)'}")
        for e in errs[:20]:
            print("  " + e)
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m capture.live")
    sub = p.add_subparsers(dest="cmd", required=True)

    st = sub.add_parser("start", help="start a capture; prints shell lines to eval")
    st.add_argument("--dir", help="capture folder (default: a new one under <store>/live/)")
    st.add_argument("--store", type=Path, help="session store the finished session goes to "
                    "(default with no --dir: $AUTODOCS_SESSIONS, else ~/.autodocs/sessions)")
    st.add_argument("--shell", choices=["bash", "zsh"])
    st.add_argument("--daemon", action="store_true", help="require the in-memory capture daemon (the default when installed)")
    st.add_argument("--spool", action="store_true", help="keep raw state in <dir>/.spool between hooks instead (no daemon)")
    st.add_argument("--annotate", choices=ANNOTATE_CHOICES,
                    help="with the daemon: annotate events as they stream (rules: no model; "
                         "model1: Model 1 through the model router at $ROUTER_URL)")
    st.add_argument("--annotate-timeout", type=_annotate_timeout, default=ANNOTATE_TIMEOUT_S, metavar="SECONDS",
                    help=f"longest one annotation may hold up the shell; slower events are listed as unannotated "
                         f"(default {ANNOTATE_TIMEOUT_S:g}, at most {ANNOTATE_TIMEOUT_MAX_S:g})")
    _prov(st)
    st.set_defaults(fn=cmd_start)

    dm = sub.add_parser("daemon", help="run the capture daemon in the foreground")
    dm.add_argument("--dir", required=True)
    dm.add_argument("--store", type=Path)
    dm.add_argument("--shell", choices=["bash", "zsh"])
    dm.add_argument("--cols", type=int, default=0)
    dm.add_argument("--rows", type=int, default=0)
    dm.add_argument("--annotate", choices=ANNOTATE_CHOICES)
    dm.add_argument("--annotate-timeout", type=_annotate_timeout, default=ANNOTATE_TIMEOUT_S)
    _prov(dm)
    dm.set_defaults(fn=cmd_daemon)

    hk = sub.add_parser("hook", help="called by the shell hooks")
    hk.add_argument("phase", choices=["pre", "post"])
    hk.add_argument("--dir", required=True)
    hk.add_argument("--cwd", default=os.getcwd())
    hk.add_argument("--exit", type=int, default=0)
    hk.add_argument("--cols", type=int, default=0)
    hk.add_argument("--rows", type=int, default=0)
    hk.add_argument("--jobs", default="")
    hk.add_argument("--cmd", default="", help="the command line (pre); pass as --cmd=VALUE")
    hk.add_argument("--status", action="store_true",
                    help="post: print `status <commands> <values hidden>` (or `stopped`) for the status line")
    hk.set_defaults(fn=cmd_hook)

    sp = sub.add_parser("stop", help="scrub, write the finished session, delete the spool")
    sp.add_argument("--dir", help="capture folder (default: $CAPTURE_DIR)")
    sp.add_argument("--cast", help="raw .cast recorded alongside (default: <dir>/.spool/raw.cast if present)")
    sp.set_defaults(fn=cmd_stop)

    rc = sub.add_parser("record", help="run asciinema with the hooks, then stop")
    rc.add_argument("--dir", help="capture folder (default: a new one under <store>/live/)")
    rc.add_argument("--store", type=Path, help="session store the finished session goes to")
    rc.add_argument("--shell", choices=["bash", "zsh"])
    rc.add_argument("--daemon", action="store_true", help="require the in-memory capture daemon")
    rc.add_argument("--spool", action="store_true", help="keep raw state in <dir>/.spool between hooks")
    _prov(rc)
    rc.set_defaults(fn=cmd_record)

    im = sub.add_parser("import", help="convert an old .cast into schema v1 events (scrubbed)")
    im.add_argument("input", type=Path)
    im.add_argument("-o", "--output", type=Path, help="default: <store>/<session id>.events.jsonl")
    im.add_argument("--store", type=Path, help="session store (default: $AUTODOCS_SESSIONS, else ~/.autodocs/sessions)")
    im.add_argument("--force", action="store_true", help="replace a session already in the store with this id")
    im.add_argument("--cast-out", type=Path, help="also write the scrubbed .cast")
    im.add_argument("--prompt", help="regex for the shell prompt; must define a group named p. Commands are then "
                    "found by this prompt alone, not from the typed keys")
    _prov(im)
    im.set_defaults(fn=cmd_import)

    pg = sub.add_parser("purge", help="delete raw capture data (.spool) without writing a session")
    pg.add_argument("--dir", help="capture folder (default: $CAPTURE_DIR)")
    pg.add_argument("--force", action="store_true",
                    help="also when a daemon took the connection but doesn't answer: stop that process first")
    pg.set_defaults(fn=cmd_purge)

    ls = sub.add_parser("list", help="the sessions in the store, newest first, and captures not stopped yet")
    ls.add_argument("--store", type=Path, help="session store (default: $AUTODOCS_SESSIONS, else ~/.autodocs/sessions)")
    ls.add_argument("--json", action="store_true", help="print the list as JSON")
    ls.set_defaults(fn=cmd_list)

    va = sub.add_parser("validate", help="check session files against schema v1")
    va.add_argument("files", nargs="+")
    va.set_defaults(fn=cmd_validate)

    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
