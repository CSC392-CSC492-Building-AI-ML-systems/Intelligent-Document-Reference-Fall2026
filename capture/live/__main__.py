"""python -m capture.live <start|hook|stop|record|import|validate|purge> ...

  eval "$(python -m capture.live start --dir runs/s1 --source laptop --consent recorded-by-owner --license CC-BY-SA-4.0)"
  ... work in this shell ...
  python -m capture.live stop --dir runs/s1

``start`` uses the in-memory capture daemon when it is installed (KAN-27), so
nothing raw is written between hooks. ``--spool`` (or no daemon) keeps raw
state in <dir>/.spool (mode 0700) until ``stop`` scrubs it; ``purge`` deletes
raw capture data if a capture can't be stopped.

  python -m capture.live record --dir runs/s1 --source ... --consent ... --license ...   # asciinema + hooks, then stop
  python -m capture.live import old.cast -o old.events.jsonl --source ... --consent ... --license ... [--cast-out old.clean.cast]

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

from .importer import import_cast
from .session import Session

HOOKS = Path(__file__).resolve().parent / "hooks"
HOOK_TIMEOUT_S = 5.0  # the longest a hook waits for the daemon; its model calls are bounded well below this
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
    if a.annotate:
        args += ["--annotate", a.annotate]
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


def cmd_start(a: argparse.Namespace) -> int:
    shell = _shell_name(a.shell)
    cols, rows = shutil.get_terminal_size((0, 0))
    if _use_daemon(a):
        _spawn_daemon(a, shell, cols, rows)
        sid = "(daemon)"
        raw_cast = Path(a.dir) / ".spool" / "raw.cast"
    else:
        s = Session.start(a.dir, source=a.source, consent=a.consent, license=a.license,
                          extra_terms=_terms(a), shell=shell, cols=cols or None, rows=rows or None,
                          memory=False)  # spool mode: hooks are separate processes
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
                send(a.dir, msg, timeout=HOOK_TIMEOUT_S)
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
    except Exception as e:  # never break the user's shell, never echo values
        print(f"capture hook: {type(e).__name__}", file=sys.stderr)
    return 0


def cmd_stop(a: argparse.Namespace) -> int:
    from .session import RawDataLeft

    running, send = _daemon_client()
    try:
        if running(a.dir):
            from .recover import daemon_lost, daemon_state, recover, replay_missed, saved_terms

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
                out = recover(a.dir, terms)
                print(f"# capture: the capture daemon had stopped; rebuilt {out} from the live file", file=sys.stderr)
            elif not reply.get("ok"):
                print(f"stop failed: {reply.get('error')}; raw data is still in {Path(a.dir) / '.spool'} "
                      f"(`python -m capture.live purge --dir {a.dir}` deletes it)", file=sys.stderr)
                return 1
            else:
                out = Path(reply["events"])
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

    from .recover import save_terms

    s = Session.start(a.dir, source=a.source, consent=a.consent, license=a.license, extra_terms=a.term,
                      shell=a.shell, cols=a.cols or None, rows=a.rows or None, memory=True)
    save_terms(a.dir, a.term)  # a rebuild after a crash still scrubs them (KAN-139)
    factory = None
    if a.annotate == "rules":
        from understanding.modelio import Guarded
        from understanding.modelio.rules import RuleAnnotator
        from understanding.streaming import StreamingAnnotator

        factory = lambda header: StreamingAnnotator(Guarded(RuleAnnotator()), header, model_name="rules-v1")  # noqa: E731
    serve(CaptureDaemon(s, factory))
    return 0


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
    shell = _shell_name(a.shell)
    if _use_daemon(a):
        cols, rows = shutil.get_terminal_size((0, 0))
        a.annotate = None
        _spawn_daemon(a, shell, cols, rows)
        raw_cast = Path(a.dir) / ".spool" / "raw.cast"
        return _record(a, asciinema, shell, raw_cast)
    s = Session.start(a.dir, source=a.source, consent=a.consent, license=a.license, extra_terms=_terms(a), shell=shell,
                      memory=False)  # spool mode: hooks are separate processes
    return _record(a, asciinema, shell, s.raw_cast_path)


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
    st.add_argument("--dir", required=True)
    st.add_argument("--shell", choices=["bash", "zsh"])
    st.add_argument("--daemon", action="store_true", help="require the in-memory capture daemon (the default when installed)")
    st.add_argument("--spool", action="store_true", help="keep raw state in <dir>/.spool between hooks instead (no daemon)")
    st.add_argument("--annotate", choices=["rules"], help="with the daemon: annotate events as they stream")
    _prov(st)
    st.set_defaults(fn=cmd_start)

    dm = sub.add_parser("daemon", help="run the capture daemon in the foreground")
    dm.add_argument("--dir", required=True)
    dm.add_argument("--shell", choices=["bash", "zsh"])
    dm.add_argument("--cols", type=int, default=0)
    dm.add_argument("--rows", type=int, default=0)
    dm.add_argument("--annotate", choices=["rules"])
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
    hk.set_defaults(fn=cmd_hook)

    sp = sub.add_parser("stop", help="scrub, write session.events.jsonl, delete the spool")
    sp.add_argument("--dir", required=True)
    sp.add_argument("--cast", help="raw .cast recorded alongside (default: <dir>/.spool/raw.cast if present)")
    sp.set_defaults(fn=cmd_stop)

    rc = sub.add_parser("record", help="run asciinema with the hooks, then stop")
    rc.add_argument("--dir", required=True)
    rc.add_argument("--shell", choices=["bash", "zsh"])
    rc.add_argument("--daemon", action="store_true", help="require the in-memory capture daemon")
    rc.add_argument("--spool", action="store_true", help="keep raw state in <dir>/.spool between hooks")
    _prov(rc)
    rc.set_defaults(fn=cmd_record)

    im = sub.add_parser("import", help="convert an old .cast into schema v1 events (scrubbed)")
    im.add_argument("input", type=Path)
    im.add_argument("-o", "--output", type=Path, required=True)
    im.add_argument("--cast-out", type=Path, help="also write the scrubbed .cast")
    im.add_argument("--prompt", help="regex for an unusual shell prompt; must define a group named p")
    _prov(im)
    im.set_defaults(fn=cmd_import)

    pg = sub.add_parser("purge", help="delete raw capture data (.spool) without writing a session")
    pg.add_argument("--dir", required=True)
    pg.add_argument("--force", action="store_true",
                    help="also when a daemon took the connection but doesn't answer: stop that process first")
    pg.set_defaults(fn=cmd_purge)

    va = sub.add_parser("validate", help="check session files against schema v1")
    va.add_argument("files", nargs="+")
    va.set_defaults(fn=cmd_validate)

    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
