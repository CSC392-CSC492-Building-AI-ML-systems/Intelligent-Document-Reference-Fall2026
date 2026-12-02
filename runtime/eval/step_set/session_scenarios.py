"""What gets typed in the SYNTHETIC session recordings (KAN-153): whole working sessions, each with the event starts
written into the script before anything was recorded or scored. Data only, like ``scenarios.py``, whose action types,
keys and files it reuses.

The step and screen sets check single readings: is this typed line a command, what was done inside vim. These sessions
check Model 0 from end to end, the way the mentors' labelled recordings do: find the steps, then say which of them
starts a new event. Each scripted action can carry a ``mark``:

* ``"T"``: a new task starts here (and so a new step group);
* ``"s"``: a new step group starts here, inside the current task;
* no mark: the action continues the step group before it.

The marks follow ``runtime/model0/GROUP_LABEL_RULES.md``, with one rule added for what those recordings showed: leaving a
host with Ctrl-D is a step of its own (``s``), and the first command after coming back starts a task (``T``) when it
works towards something else. Commands typed in a shell on another host are steps too (``Nested``); the hooks do not
reach there, so the truth for those is the script.

Programs the image lacks, or that would need a network or root, are stand-ins installed by ``tools/fakes.sh`` before
recording: ``ssh`` (a login banner, a busybox shell with the host's prompt, then ``logout``), ``sudo`` (asks the
password once per host, nothing echoed), ``apk``, ``make``, ``systemctl`` and the built ``greet``. A terminal recording
shows them as it would show the real ones; that is all Model 0 reads.

Written on 2026-11-30, before any recording of it and before any reader was run on it. Its prompt themes are ones
no reader was shaped on. Do not change a reader to fit this set and then quote it as held out.

``held_out_2`` (8 more sessions, other jobs, other prompt themes, two more stand-ins: ``pip`` and a ``make`` for the
``tally`` package) was written on 2026-12-01, after ``held_out`` had been scored and used to change Model 0, and
before any recording of it or any reader was run on it. Its marks follow the same rules, rule 8 included, and Use
Case 1 where the rules are silent: the step that failed, the fix and the retry are one step group whatever the job
(rule 8 names only configure, build and install steps; ``report_needs_a_module`` fixes a script run).

``held_out_3`` (8 more sessions, more tasks in each, other prompt themes, one more stand-in: ``scp``) was written on
2026-12-02, after ``held_out_2`` had been used to change Model 0 (v5), and before any recording of it or any reader
was run on it. Its marks follow ``GROUP_LABEL_RULES.md`` as it stood after v5, the section "Moving between hosts"
included. It has more task starts than the first two parts (21 per shell): another job on the same host, two long
breaks (one before the next step of the same change, one before another job), and short jobs one after another.

``held_out_4`` (8 more sessions, 22 task starts per shell, other prompt themes, no new stand-in) was written on
2026-12-02, after all three parts before it had been used to change Model 0 (v7), and before any recording of it or
any reader was run on it. It is the blind check for work on task starts. Its marks follow ``GROUP_LABEL_RULES.md`` as
it stood after v7. Besides the cases of the parts before it, it has task starts with no commit or ``cd`` between them
(three changes in one folder), and a first command back from another host that carries on the job the trip was part
of (``git tag`` after checking a deploy), which starts only a step group.
"""

from __future__ import annotations

import scenarios as _steps
from scenarios import *  # noqa: F401,F403  (the recorder reads the action types, keys and FILES from this module)
from scenarios import BS, CTRL_D, CTRL_R, ENTER, ESC, GIT_SETUP, UP, Raw, nested, prog, sh

TITLE = "SYNTHETIC sessions v1"
MARKS = True  # the recorder writes each line's mark and how it ended
SHELLS = {name: _steps.SHELLS[name] for name in ("bash5.0", "bash5.2", "zsh")}  # the ones in Dockerfile.screens
PASSWORD = "tide-pool-42"  # made up; typed where nothing echoes, like a real sudo password

BASH_THEMES: dict[str, str] = {
    "work": r"PS1='(work) \u@\h:\w\$ '",
    "branchy": r"PS1='\u \W ± '",
}
ZSH_THEMES: dict[str, str] = {
    "guillemet": "PROMPT='%1~ » '",
    "fullpath": "PROMPT='%n@%m %/ %# '",
}

_FAKES = r"""#!/bin/sh
# Stand-ins for programs the made-up sessions use (see session_scenarios.py). Copied into the recorder's bin folder,
# which is first on PATH, before recording starts.
set -e
bin="${PATH%%:*}"
here="$(cd "$(dirname "$0")" && pwd)"
for f in ssh sudo apk make systemctl greet; do
  cp "$here/fake-$f" "$bin/$f"
  chmod 755 "$bin/$f"
done
chmod 755 "$here/greet-1.4/configure"
mkdir -p "$HOME/dl"
tar czf "$HOME/dl/greet-1.4.tar.gz" -C "$here" greet-1.4
"""

_SSH = r"""#!/bin/sh
# ssh, as far as a terminal recording can tell: a login banner, a shell with the host's prompt, and the goodbye.
host="${1#*@}"
if [ -z "$host" ] || [ ! -d "$HOME/hosts/$host" ]; then
  echo "ssh: Could not resolve hostname $host: Name or service not known" >&2
  exit 255
fi
echo "Linux $host 6.1.0-18-amd64 #1 SMP PREEMPT_DYNAMIC Debian 6.1.76-1 (2024-02-01) x86_64"
echo
echo "Last login: Mon Nov  2 09:12:44 2026 from laptop.lan"
cd "$HOME/hosts/$host"
HOME="$HOME/hosts/$host" PS1="dev@$host:\w\$ " sh -i
echo "logout"
echo "Connection to $host closed."
"""

_SUDO = r"""#!/bin/sh
# sudo, as a recording shows it: the password asked once per host, nothing echoed, then the command.
if [ ! -f "$HOME/.sudo_ok" ]; then
  printf '[sudo] password for dev: '
  stty -echo
  read -r pw
  stty echo
  printf '\n'
  touch "$HOME/.sudo_ok"
fi
SUDO_USER=dev exec "$@"
"""

_APK = r"""#!/bin/sh
case "$1" in
  add)
    if [ -z "$SUDO_USER" ]; then
      echo "ERROR: Unable to lock database: Permission denied"
      echo "ERROR: Failed to open apk database: Permission denied"
      exit 99
    fi
    shift
    echo "fetch https://dl-cdn.alpinelinux.org/alpine/v3.19/main/x86_64/APKINDEX.tar.gz"
    n=0
    for p in "$@"; do
      n=$((n + 1))
      echo "($n/$#) Installing $p (1.2.4-r0)"
      mkdir -p "$HOME/.pkgs" && touch "$HOME/.pkgs/$p"
      sleep 0.2
    done
    echo "OK: 61 MiB in 48 packages";;
  info) ls "$HOME/.pkgs" 2>/dev/null;;
  *) echo "usage: apk add PACKAGE..." >&2; exit 1;;
esac
"""

_MAKE = r"""#!/bin/sh
if [ ! -f Makefile ]; then
  echo "make: *** No targets specified and no makefile found.  Stop." >&2
  exit 2
fi
case "${1:-all}" in
  all)
    for f in main greet util; do
      echo "gcc -DHAVE_CONFIG_H -I. -g -O2 -MT src/$f.o -MD -MP -c -o src/$f.o src/$f.c"
      sleep 0.25
    done
    echo "gcc -g -O2 -o greet src/main.o src/greet.o src/util.o -lgreet"
    touch greet.built;;
  check)
    if [ ! -f greet.built ]; then echo "make: *** [Makefile:12: check] Error 1"; exit 2; fi
    for t in basic unicode empty long; do echo "PASS: tests/$t.sh"; sleep 0.15; done
    echo "============================================================================"
    echo "# TOTAL: 4"
    echo "# PASS:  4"
    echo "# FAIL:  0";;
  install)
    if [ -z "$SUDO_USER" ]; then
      echo "install: cannot create regular file '/usr/local/bin/greet': Permission denied"
      echo "make: *** [Makefile:20: install] Error 1"
      exit 2
    fi
    echo " /usr/bin/mkdir -p '/usr/local/bin'"
    echo "  /usr/bin/install -c greet '/usr/local/bin'"
    touch "$HOME/.greet_installed";;
  clean) echo "rm -f src/*.o greet"; rm -f greet.built;;
  *) echo "make: *** No rule to make target '$1'.  Stop." >&2; exit 2;;
esac
"""

_SYSTEMCTL = r"""#!/bin/sh
conf="$HOME/app/config.ini"
port=$(sed -n 's/^port *= *//p' "$conf" 2>/dev/null)
case "$1" in
  restart|reload)
    if [ -z "$SUDO_USER" ]; then echo "Failed to $1 $2.service: Access denied"; exit 4; fi
    echo "Nov 02 10:14:03 app[812]: listening on port $port" >> "$HOME/app/logs/app.log";;
  status)
    echo "* $2.service - demo app"
    echo "     Loaded: loaded (/etc/systemd/system/$2.service; enabled; preset: enabled)"
    echo "     Active: active (running) since Mon 2026-11-02 10:14:03 UTC; 4s ago"
    echo "   Main PID: 812 (app)"
    echo "Nov 02 10:14:03 app[812]: listening on port $port";;
  *) echo "Unknown command verb $1." >&2; exit 1;;
esac
"""

_GREET = r"""#!/bin/sh
if [ ! -f "$HOME/.greet_installed" ]; then echo "sh: greet: not found" >&2; exit 127; fi
case "$1" in
  --version) echo "greet (GNU greet) 1.4";;
  *) echo "Hello, ${1:-world}!";;
esac
"""

_CONFIGURE = r"""#!/bin/sh
echo "checking for a BSD-compatible install... /usr/bin/install -c"
echo "checking whether build environment is sane... yes"
echo "checking for gcc... gcc"
echo "checking whether the C compiler works... yes"
echo "checking for C compiler default output file name... a.out"
sleep 0.3
printf 'checking for libgreet... '
if [ -f "$HOME/.pkgs/libgreet-dev" ]; then
  echo "yes"
  echo "configure: creating ./config.status"
  echo "config.status: creating Makefile"
  echo "config.status: creating config.h"
  printf 'all:\n\tcc -o greet src/main.c\n' > Makefile
else
  echo "no"
  echo "configure: error: libgreet is required to build greet; install libgreet-dev" >&2
  exit 1
fi
"""

_LOG_LINES = "".join(f"Nov 01 {h:02d}:{m:02d}:00 app[640]: served {r} requests\n" for h, m, r in
                     ((8, 0, 12), (9, 30, 48), (11, 0, 95), (13, 15, 31), (15, 45, 77)))

FILES: dict[str, str] = {
    **_steps.FILES,
    "tools/fakes.sh": _FAKES,
    "tools/fake-ssh": _SSH,
    "tools/fake-sudo": _SUDO,
    "tools/fake-apk": _APK,
    "tools/fake-make": _MAKE,
    "tools/fake-systemctl": _SYSTEMCTL,
    "tools/fake-greet": _GREET,
    "tools/greet-1.4/configure": _CONFIGURE,
    "tools/greet-1.4/README": "greet 1.4\n\nBuild:\n  ./configure && make && make check\n  sudo make install\n\nNeeds libgreet.\n",
    "tools/greet-1.4/src/main.c": '#include <greet.h>\nint main(int argc, char **argv) { return greet(argc > 1 ? argv[1] : "world"); }\n',
    "hosts/buildhost/app/config.ini": "[server]\nport = 8080\nworkers = 4\n\n[log]\nlevel = info\n",
    "hosts/buildhost/app/logs/app.log": _LOG_LINES + "Nov 02 10:02:11 app[790]: error: port 8080 already in use\n"
                                        "Nov 02 10:02:11 app[790]: exiting\n",
    "hosts/web1/logs/access.log": "".join(f"GET /item/{n} 200\n" for n in range(1, 41)),
    "hosts/web1/logs/error.log": "upstream timed out\nupstream timed out\nno live upstreams\n",
    "hosts/web1/logs/old-2026-10-01.log": "old\n",
    "hosts/web1/logs/old-2026-10-08.log": "old\n",
    "hosts/web1/logs/old-2026-10-15.log": "old\n",
    "proj/logs/run-1.log": "started\nloaded 3 rows\nfinished\n",
    "proj/logs/run-2.log": "started\nerror: data.csv: line 3: bad size\nstopped\n",
    "proj/logs/run-3.log": "started\nloaded 3 rows\nfinished\n",
}

SETUP = "sh tools/fakes.sh && " + GIT_SETUP


def _sudo_password(host: str | None = None):
    """The password typed at sudo's question; nothing echoes. On another host, wait for that host's prompt: the
    recorder's ``back`` waits for the hooked shell, which is not the one asking."""
    return prog(PASSWORD, back=True) if host is None else prog(PASSWORD, until=f"@{host}:")


# -- the sessions ---------------------------------------------------------------------------------------


def build_from_source(family: str) -> list:
    """Unpack a source package, configure fails for want of a library, install it (again with sudo), build, test,
    install (again with sudo), check the result."""
    return [
        sh("cd ~/dl", mark="T"), sh("ls -l"),
        sh("tar xzf greet-1.4.tar.gz", mark="s"),
        sh("cd greet-1.4", mark="s"), sh("ls"),
        sh("cat README", mark="s"),
        sh("./configure", mark="s"),
        sh("apk add libgreet-dev"),  # the fix belongs to the job that failed
        sh("sudo apk add libgreet-dev", until="password for dev: "), _sudo_password(),
        sh("./configure"),
        sh("make", mark="s"),
        sh("make check", mark="s"),
        sh("make install", mark="s"),
        sh("sudo make install"),
        sh("greet --version", mark="s"), sh("greet team"),
    ]


def remote_config_fix(family: str) -> list:
    """On another host: find why the app will not start, change its port, restart it, check, leave with Ctrl-D;
    then note the change in the local project."""
    return [
        sh("ssh buildhost", until="@buildhost:", mark="T"),
        nested("cd app", mark="s"), nested("ls"),
        nested("tail -3 logs/app.log", mark="s"),
        nested("cat config.ini", mark="s"),
        nested("vim config.ini", until="", mark="s"),
        prog(":%s/8080/8081/"), prog(":wq", until="@buildhost:"),
        nested("sudo systemctl restart app", until="password for dev: ", mark="s"), _sudo_password("buildhost"),
        nested("systemctl status app", mark="s"), nested("tail -1 logs/app.log"),
        nested(end=CTRL_D, back=True, mark="s"),
        sh("cd proj", mark="T"),
        sh("echo 'buildhost: app moved to port 8081' >> CHANGES", mark="s"),
        sh("git diff --stat", mark="s"), sh("git commit -qam 'Note the app port on buildhost'"),
        sh("git log --oneline -1"),
    ]


def history_day(family: str) -> list:
    """A day of short jobs, most of them run again from history: Ctrl-R, the Up arrow, an edit of a recalled line."""
    return [
        sh("cd proj", mark="T"), sh("ls"),
        sh("sh build.sh", mark="s"),
        sh("ls out", mark="s"),
        sh("grep -c item notes.txt", mark="T"),
        sh("grep -c 'item 1' notes.txt"),
        sh(Raw(UP), *[BS] * 12, "2' notes.txt", expect="grep -c 'item 2' notes.txt", how="history, edited"),
        sh(Raw(CTRL_R), "build", how="history search", mark="T"),
        sh(Raw(UP), Raw(UP), Raw(UP), how="history", mark="s"),
        sh("python3 app.py", mark="T"),
        sh(Raw(CTRL_R), "grep -c", how="history search", mark="s"),
    ]


def logs_and_manuals(family: str) -> list:
    """Why did one run fail: read the logs, search one in less, look up a grep flag in its manual, count lines."""
    return [
        sh("cd proj/logs", mark="T"), sh("ls -l"),
        sh("grep -l error *.log", mark="s"),
        sh("less run-2.log", until="", mark="s"), prog("/bad"), prog("q", end="", back=True),
        sh("man nano", until="", mark="s"), prog("/backup"), prog("q", end="", back=True),
        sh("grep -c started *.log", mark="s"),
        sh("cd ..", mark="T"),
        sh("sed -n 3p data.csv", mark="s"),
        sh("awk -F, 'NR > 1 { s += $3 } END { print s }' data.csv", mark="s"),
    ]


def python_venv(family: str) -> list:
    """Make a virtual environment (the prompt grows a prefix), try an idea in the REPL, change the script in nano,
    run it, leave the environment."""
    return [
        sh("cd proj", mark="T"),
        sh("python3 -m venv .venv", mark="s"),
        sh(". .venv/bin/activate"),
        sh("python3 -q", until=">>> ", mark="s"),
        prog("40 + 2", until=">>> "), prog("sum([40, 1, 1])", until=">>> "),
        prog("exit()", back=True),
        sh("nano app.py", until="", mark="s"),
        prog(Raw("\x1b/"), end=""), prog("# checked in the venv"),  # M-/ goes to the end of the file
        prog(Raw("\x0f"), end=""), prog(""), prog(Raw("\x18"), end="", back=True),  # Ctrl-O, Enter keeps the name; Ctrl-X
        sh("python3 app.py", mark="s"),
        sh("deactivate", mark="s"),
        sh("rm -r .venv"),
    ]


def two_hosts(family: str) -> list:
    """Clear old logs on one web host and leave with Ctrl-D; look at the other host's errors and leave with exit."""
    return [
        sh("ssh web1", until="@web1:", mark="T"),
        nested("df -h .", mark="s"),
        nested("cd logs", mark="s"), nested("ls -l"),
        nested("rm old-2026-10-01.log", mark="s"), nested("rm old-2026-10-08.log"), nested("rm old-2026-10-15.log"),
        nested("ls", mark="s"),
        nested(end=CTRL_D, back=True, mark="s"),
        sh("ssh buildhost", until="@buildhost:", mark="T"),
        nested("grep -c error app/logs/app.log", mark="s"),
        nested("exit", back=True, mark="s"),
        sh("echo 'web1: old logs removed' >> notes.txt", mark="T"),
    ]


def git_branch(family: str) -> list:
    """A change on a branch: edit in vim, review, commit, merge back, and a push that has nowhere to go."""
    return [
        sh("cd proj", mark="T"), sh("git status -s"),
        sh("git switch -c fix-total", mark="s"),
        sh("vim app.py", until="", mark="s"), prog(":%s/40 + 1/41/"), prog(":wq", back=True),
        sh("python3 app.py", mark="s"),
        sh("git diff", mark="s"),  # short: git's pager (less -F) shows it and ends by itself
        sh("git commit -qam 'Return 41 directly'"),
        sh("git switch main", mark="s"), sh("git merge -q fix-total"),
        sh("git log --oneline -2", mark="s"),
        sh("git push", mark="s"),
        sh("git remote -v"),
    ]


def nested_shells_left(family: str) -> list:
    """Shells started inside the session and left in different ways: Ctrl-D, exit, and Ctrl-D in a program first."""
    return [
        sh("cd proj", mark="T"),
        sh("sh", until="$ ", mark="s"),
        nested("echo inside", mark="s"), nested("ls out"),
        nested(end=CTRL_D, back=True, mark="s"),
        sh("cat > scratch.txt", until="", mark="T"),
        prog("a line"), prog(Raw(CTRL_D), end="", back=True),
        sh("wc -l scratch.txt", mark="s"),
        sh("sh", until="$ ", mark="T"),
        nested("date +%Y", mark="s"),
        nested("exit", back=True, mark="s"),
        sh("rm scratch.txt", mark="T"),
    ]


HELD_OUT: dict[str, tuple] = {
    "build_from_source": ("a source package: a failed configure, a missing library, sudo, build, test, install",
                          build_from_source, SETUP),
    "remote_config_fix": ("on another host: read a log, edit a config in vim, restart with sudo, leave with Ctrl-D",
                          remote_config_fix, SETUP),
    "history_day": ("short jobs run again from history: Ctrl-R, the Up arrow, a recalled line edited", history_day, SETUP),
    "logs_and_manuals": ("read logs, search in less, look something up in man, count with awk", logs_and_manuals, SETUP),
    "python_venv": ("a virtual environment, the REPL, an edit in nano", python_venv, SETUP),
    "two_hosts": ("two hosts: a batch of deletions, one left with Ctrl-D and one with exit", two_hosts, SETUP),
    "git_branch": ("a branch, an edit, a review in the pager, a merge, a push that fails", git_branch, SETUP),
    "nested_shells_left": ("shells started inside the session, left with Ctrl-D and with exit", nested_shells_left, SETUP),
}

# -- held_out_2: written on 2026-12-01, before recording; see the module's docstring --------------------------

BASH_THEMES_2: dict[str, str] = {
    "clock": r"PS1='[\A] \u@\h \W\$ '",  # the time in the prompt: its text changes from minute to minute
    "arrow": "PS1='\\W ➜ '",
}
ZSH_THEMES_2: dict[str, str] = {
    "robby": "PROMPT='➜  %1~ '",
    "fedora": "PROMPT='[%n@%m %1~]%# '",
}

_FAKES_2 = r"""#!/bin/sh
# held_out_2: the first part's stand-ins, then pip and a make for the tally package, and their files.
set -e
here="$(cd "$(dirname "$0")" && pwd)"
sh "$here/fakes.sh"
bin="${PATH%%:*}"
cp "$here/fake-pip" "$bin/pip"
cp "$here/fake-make2" "$bin/make"
chmod 755 "$bin/pip" "$bin/make" "$here/part2/tally-2.0/configure"
tar czf "$HOME/dl/tally-2.0.tar.gz" -C "$here/part2" tally-2.0
cp -R "$here/part2/hosts/." "$HOME/hosts/"
cp "$here/part2/report.py" "$HOME/proj/report.py"
mkdir -p "$HOME/usb"
"""

_PIP = r"""#!/bin/sh
# pip, as a recording shows it: Alpine's Python refuses a system-wide install; --user (or a venv) is let through.
case "$1" in
  install)
    shift
    user=""; pkgs=""
    for a in "$@"; do
      case "$a" in --user) user=1;; -*) ;; *) pkgs="$pkgs $a";; esac
    done
    if [ -z "$user" ] && [ -z "$VIRTUAL_ENV" ]; then
      echo "error: externally-managed-environment"
      echo
      echo "x This environment is externally managed"
      echo "  To install Python packages system-wide, try 'apk add py3-xyz', where xyz is the package"
      echo "  you are trying to install."
      exit 1
    fi
    for p in $pkgs; do
      echo "Collecting $p"
      echo "  Downloading $p-0.9.0-py3-none-any.whl (35 kB)"
      sleep 0.2
      mkdir -p "$HOME/.pkgs" && touch "$HOME/.pkgs/py-$p"
    done
    echo "Installing collected packages:$pkgs"
    echo "Successfully installed$(for p in $pkgs; do printf ' %s-0.9.0' "$p"; done)";;
  *) echo "Usage: pip <command> [options]" >&2; exit 1;;
esac
"""

_MAKE_2 = r"""#!/bin/sh
# make for the tally package: the build needs zlib's header, which zlib-dev brings.
if [ ! -f Makefile ]; then
  echo "make: *** No targets specified and no makefile found.  Stop." >&2
  exit 2
fi
case "${1:-all}" in
  all)
    for f in main count io; do
      echo "cc -O2 -Wall -c -o src/$f.o src/$f.c"
      sleep 0.2
      if [ "$f" = io ] && [ ! -f "$HOME/.pkgs/zlib-dev" ]; then
        echo "src/io.c:4:10: fatal error: zlib.h: No such file or directory"
        echo "    4 | #include <zlib.h>"
        echo "      |          ^~~~~~~~"
        echo "compilation terminated."
        echo "make: *** [Makefile:9: src/io.o] Error 1"
        exit 2
      fi
    done
    echo "cc -o tally src/main.o src/count.o src/io.o -lz"
    printf '#!/bin/sh\necho "tally 2.0"\n' > tally
    chmod 755 tally;;
  check)
    if [ ! -x tally ]; then echo "make: *** [Makefile:14: check] Error 1"; exit 2; fi
    for t in words lines bytes; do echo "PASS: t/$t.sh"; sleep 0.15; done
    echo "# TOTAL: 3"
    echo "# PASS:  3"
    echo "# FAIL:  0";;
  *) echo "make: *** No rule to make target '$1'.  Stop." >&2; exit 2;;
esac
"""

_CONFIGURE_2 = r"""#!/bin/sh
echo "checking for gcc... gcc"
echo "checking whether the C compiler works... yes"
echo "checking for gcc option to enable C11 features... none needed"
sleep 0.3
echo "checking for a working make... yes"
echo "configure: creating Makefile"
printf 'all:\n\tcc -o tally src/main.c src/count.c src/io.c -lz\n' > Makefile
"""

_REPORT = '''import os
import sys

if not os.path.exists(os.path.expanduser("~/.pkgs/py-tabulate")):
    print("Traceback (most recent call last):")
    print('  File "/home/dev/proj/report.py", line 1, in <module>')
    print("    from tabulate import tabulate")
    print("ModuleNotFoundError: No module named 'tabulate'")
    sys.exit(1)
rows = [line.strip().split(",") for line in open("data.csv")][1:]
print("id  name    size")
print("--  ------  ----")
for r in rows:
    print(f"{r[0]:<3} {r[1]:<7} {r[2]:>4}")
'''

_QUERIES = "".join(f"2026-10-{d:02d} {h:02d}:00:00 query id={d * 100 + h} rows={(d * h) % 97} took {(d + h) % 40} ms\n"
                   for d in range(1, 29) for h in range(24))

FILES.update({
    "tools/fakes2.sh": _FAKES_2,
    "tools/fake-pip": _PIP,
    "tools/fake-make2": _MAKE_2,
    "tools/part2/tally-2.0/configure": _CONFIGURE_2,
    "tools/part2/tally-2.0/README": "tally 2.0: count words, lines and bytes\n\nBuild:\n  ./configure && make && make check\n\nNeeds zlib.\n",
    "tools/part2/tally-2.0/src/io.c": '#include <stdio.h>\n#include <string.h>\n#include <errno.h>\n#include <zlib.h>\n',
    "tools/part2/report.py": _REPORT,
    "tools/part2/hosts/db1/logs/query-2026-10-01.log": _QUERIES,
    "tools/part2/hosts/db1/logs/query-2026-10-08.log": _QUERIES,
    "tools/part2/hosts/db1/logs/query-2026-10-15.log": _QUERIES,
    "tools/part2/hosts/db1/logs/query-2026-11-30.log": _QUERIES[:4000],
    "tools/part2/hosts/web2/app/config.ini": "[server]\nport = 9090\nworkers = 2\n",
    "tools/part2/hosts/web2/app/logs/app.log": _LOG_LINES + "Nov 02 09:58:40 app[701]: error: worker 2 stopped responding\n"
                                               "Nov 02 09:58:41 app[701]: error: worker 2 stopped responding\n",
})

SETUP_2 = "sh tools/fakes2.sh && " + GIT_SETUP


def report_needs_a_module(family: str) -> list:
    """A script fails for want of a Python module; pip refuses, then installs it with --user; the script runs;
    note the need in requirements.txt and commit it."""
    return [
        sh("cd proj", mark="T"), sh("ls"),
        sh("head -3 data.csv", mark="s"),
        sh("python3 report.py", mark="s"),  # fails: No module named 'tabulate'
        sh("pip install tabulate"),  # the fix belongs with what failed (Use Case 1); refused
        sh("pip install --user tabulate"),  # the same with a flag changed (rule 5)
        sh("python3 report.py"),  # the retry
        sh("echo tabulate >> requirements.txt", mark="s"),
        sh("git diff --stat", mark="s"), sh("git commit -qam 'report.py needs tabulate'"),
    ]


def tally_build(family: str) -> list:
    """Unpack and configure a source package; the build fails for want of a header; install it with sudo; build
    again, test, run it."""
    return [
        sh("cd ~/dl", mark="T"), sh("ls"),
        sh("tar xzf tally-2.0.tar.gz", mark="s"),
        sh("cd tally-2.0", mark="s"), sh("ls"),
        sh("./configure", mark="s"),
        sh("make", mark="s"),  # fails: zlib.h missing
        sh("sudo apk add zlib-dev", until="password for dev: "), _sudo_password(),  # the fix (rule 8)
        sh("make"),  # the retry
        sh("make check", mark="s"),
        sh("./tally --version", mark="s"),
    ]


def db_logs_compress(family: str) -> list:
    """On a database host: how full is the disk, what fills it; compress three old logs; check; leave with exit;
    note it at home."""
    return [
        sh("ssh db1", until="@db1:", mark="T"),
        nested("df -h .", mark="s"), nested("du -sh logs"),
        nested("cd logs", mark="s"), nested("ls -lh"),
        nested("gzip query-2026-10-01.log", mark="s"), nested("gzip query-2026-10-08.log"),
        nested("gzip query-2026-10-15.log"),
        nested("ls -lh", mark="s"), nested("du -sh ."),
        nested("exit", back=True, mark="s"),
        sh("echo 'db1: October query logs compressed' >> notes.txt", mark="T"),
        sh("tail -1 notes.txt", mark="s"),
    ]


def search_and_replace(family: str) -> list:
    """Find a phrase, narrow the search, replace it in place, check, review and commit."""
    return [
        sh("cd proj", mark="T"),
        sh("grep -n 'item 7' notes.txt", mark="s"),
        sh("grep -n 'item 7,' notes.txt"),  # the same search narrowed (rule 5)
        sh("sed -i 's/item 7,/item seven,/' notes.txt", mark="s"),
        sh("grep -n 'item seven' notes.txt", mark="s"),
        sh("git diff --stat", mark="s"), sh("git commit -qam 'Spell out item seven'"),
    ]


def disk_cleanup(family: str) -> list:
    """What takes the space at home; find the project's logs; delete them; review, commit; check the size."""
    return [
        sh("du -sh *", mark="T"),
        sh("cd proj", mark="s"), sh("ls -a"),
        sh("find . -name '*.log' -not -path './.git/*'", mark="s"),
        sh("rm output.log", mark="s"), sh("rm logs/run-1.log"), sh("rm logs/run-3.log"),
        sh("git status -s", mark="s"), sh("git commit -qam 'Remove old run logs'"),
        sh("du -sh .", mark="s"),
    ]


def remote_restart_with_sudo(family: str) -> list:
    """On a web host: the service's state, its errors; a restart refused, then with sudo; check; leave with Ctrl-D;
    then other work at home."""
    return [
        sh("ssh web2", until="@web2:", mark="T"),
        nested("systemctl status app", mark="s"),
        nested("grep -c error app/logs/app.log", mark="s"),
        nested("systemctl restart app", mark="s"),  # Access denied
        nested("sudo systemctl restart app", until="password for dev: "), _sudo_password("web2"),  # retry with sudo
        nested("systemctl status app", mark="s"), nested("tail -2 app/logs/app.log"),
        nested(end=CTRL_D, back=True, mark="s"),
        sh("cd proj", mark="T"), sh("python3 app.py", mark="s"),
    ]


def typos_and_retries(family: str) -> list:
    """Commands mistyped and typed again, one recalled with the Up arrow and changed."""
    return [
        sh("cd proj", mark="T"),
        sh("gti status", mark="s"), sh("git status"),
        sh("sl", mark="s"), sh("ls"),
        sh("cat notse.txt", mark="s"), sh("cat notes.txt | head -3"),
        sh(Raw(UP), BS, "5", expect="cat notes.txt | head -5", how="history, edited"),
        sh("python3 ap.py", mark="s"), sh("python3 app.py"),
    ]


def archive_and_copy(family: str) -> list:
    """Pack the project, check the archive, copy it to a stick, compare the two, remove the local copy."""
    return [
        sh("cd proj", mark="T"),
        sh("tar czf ../proj-backup.tar.gz .", mark="s"),
        sh("ls -lh ../proj-backup.tar.gz", mark="s"),
        sh("cp ../proj-backup.tar.gz ~/usb/", mark="s"),
        sh("sha256sum ../proj-backup.tar.gz ~/usb/proj-backup.tar.gz", mark="s"),
        sh("rm ../proj-backup.tar.gz", mark="s"),
    ]


HELD_OUT_2: dict[str, tuple] = {
    "report_needs_a_module": ("a script fails for want of a module: pip refused, then --user, the script again, commit",
                              report_needs_a_module, SETUP_2),
    "tally_build": ("a source package: the build fails for want of a header, sudo apk add, build, test, run",
                    tally_build, SETUP_2),
    "db_logs_compress": ("on another host: disk use, a batch of gzip, check, leave with exit; a note at home",
                         db_logs_compress, SETUP_2),
    "search_and_replace": ("grep, a narrowed grep, sed -i, a check, a commit", search_and_replace, SETUP_2),
    "disk_cleanup": ("du, find, a batch of rm, git status and commit, du again", disk_cleanup, SETUP_2),
    "remote_restart_with_sudo": ("on another host: a restart refused, then with sudo; leave with Ctrl-D",
                                 remote_restart_with_sudo, SETUP_2),
    "typos_and_retries": ("mistyped commands typed again, one recalled and changed", typos_and_retries, SETUP_2),
    "archive_and_copy": ("tar, a check, a copy, sha256sum of both, a removal", archive_and_copy, SETUP_2),
}

# -- held_out_3: written on 2026-12-02, before recording; see the module's docstring --------------------------

BASH_THEMES_3: dict[str, str] = {
    "mac": r"PS1='\h:\W \u\$ '",  # devbox:proj dev$
    "lambda": r"PS1='λ \W '",
}
ZSH_THEMES_3: dict[str, str] = {
    "pure": "PROMPT='%F{blue}%~%f %F{magenta}❯%f '",
    "hostonly": "PROMPT='%m%# '",  # devbox%
}

_FAKES_3 = r"""#!/bin/sh
# held_out_3: the second part's stand-ins and files, then scp and a test for the demo app.
set -e
here="$(cd "$(dirname "$0")" && pwd)"
sh "$here/fakes2.sh"
bin="${PATH%%:*}"
cp "$here/fake-scp" "$bin/scp"
chmod 755 "$bin/scp"
cp "$here/part3/test_app.py" "$HOME/proj/test_app.py"
"""

_SCP = r"""#!/bin/sh
# scp, as a recording shows it: one progress line, and the file lands in the host's folder.
src="$1"; dest="$2"
host="${dest%%:*}"; path="${dest#*:}"
if [ -z "$host" ] || [ ! -d "$HOME/hosts/$host" ]; then
  echo "ssh: Could not resolve hostname $host: Name or service not known" >&2
  echo "scp: Connection closed" >&2
  exit 255
fi
if [ ! -f "$src" ]; then echo "scp: $src: No such file or directory" >&2; exit 1; fi
cp "$src" "$HOME/hosts/$host/$path"
sleep 0.3
printf '%-40s 100%% %7d   1.1MB/s   00:00\n' "$(basename "$src")" "$(wc -c < "$src")"
"""

_TEST_APP = '''import contextlib
import io

with contextlib.redirect_stdout(io.StringIO()):
    import app

assert app.total() == 42, f"total() is {app.total()}, want 42"
print("ok: total() is 42")
'''

FILES.update({
    "tools/fakes3.sh": _FAKES_3,
    "tools/fake-scp": _SCP,
    "tools/part3/test_app.py": _TEST_APP,
})

SETUP_3 = "sh tools/fakes3.sh && " + GIT_SETUP


def release_day(family: str) -> list:
    """Change the app and commit it; build; deploy with the script's questions answered; tag the release."""
    return [
        sh("cd proj", mark="T"), sh("git status -s"),
        sh("vim app.py", until="", mark="s"), prog(":%s/40 + 1/42/"), prog(":wq", back=True),
        sh("python3 app.py", mark="s"),
        sh("git diff --stat", mark="s"), sh("git commit -qam 'Total is 42'"),
        sh("sh build.sh", mark="T"),  # another job (task rule 2)
        sh("ls out", mark="s"),
        sh("./deploy.sh", until="Target environment [staging]: ", mark="T"),  # another job
        prog("production", until="Deploy password: "),
        prog(PASSWORD, until="[y/N] "),  # typed where nothing echoes
        prog("y", until="Tag for this release: "),
        prog("v1.2", back=True),
        sh("git tag v1.2", mark="s"),  # records the release just deployed: part of that task
    ]


def one_host_two_jobs(family: str) -> list:
    """On a web host: read why requests time out, then clear old logs (another job on the same host); leave with
    exit; note both at home."""
    return [
        sh("ssh web1", until="@web1:", mark="T"),
        nested("cd logs", mark="s"), nested("ls -l"),
        nested("tail -3 error.log", mark="s"), nested("grep -c 'timed out' error.log"),
        nested("rm old-2026-10-01.log", mark="T"),  # another job on the same host (task rule 2)
        nested("rm old-2026-10-08.log"), nested("rm old-2026-10-15.log"),
        nested("ls", mark="s"),
        nested("exit", back=True, mark="s"),
        sh("echo 'web1: upstream timeouts; old logs removed' >> proj/notes.txt", mark="T"),
        sh("tail -1 proj/notes.txt", mark="s"),
    ]


def breaks(family: str) -> list:
    """Edit notes; a long break, then the next step of the same change (no new task); another long break, then
    another job (a new task, task rule 4)."""
    return [
        sh("cd proj", mark="T"), sh("ls"),
        sh("vim notes.txt", until="", mark="s"), prog(":1,3d"), prog(":wq", back=True),
        sh("git diff --stat", think=130, mark="s"),  # back from a break to the next step of the same job
        sh("git commit -qam 'Drop the first three notes'"),
        sh("sh build.sh", think=130, mark="T"),  # back from a break to something else
        sh("ls out", mark="s"),
    ]


def failing_test(family: str) -> list:
    """A test fails; fix the code in vim; the test again; commit; then add a row to the data and commit it."""
    return [
        sh("cd proj", mark="T"),
        sh("python3 test_app.py", mark="s"),  # fails: total() is 41
        sh("vim app.py", until="", mark="s"), prog(":%s/40 + 1/40 + 2/"), prog(":wq", back=True),
        sh("python3 test_app.py", mark="s"),  # a job run again after an edit: not a retry (rule 5) nor rule 8
        sh("git diff --stat", mark="s"), sh("git commit -qam 'total() returns 42'"),
        sh("head -3 data.csv", mark="T"),  # another file to change
        sh("echo '4,delta,13' >> data.csv", mark="s"),
        sh("tail -2 data.csv", mark="s"),
        sh("git commit -qam 'Add delta'", mark="s"),
    ]


def ship_to_host(family: str) -> list:
    """Pack the app, check the archive, copy it to a web host with scp; unpack and run it there; leave; then clear
    out the downloads folder at home."""
    return [
        sh("cd proj", mark="T"), sh("ls"),
        sh("tar czf ../app-1.2.tar.gz app.py data.csv", mark="s"),
        sh("tar tzf ../app-1.2.tar.gz", mark="s"),
        sh("scp ../app-1.2.tar.gz web1:", mark="s"),  # copying to another machine is a job of its own (rule 7)
        sh("ssh web1", until="@web1:", mark="T"),
        nested("ls", mark="s"),
        nested("tar xzf app-1.2.tar.gz", mark="s"),
        nested("python3 app.py", mark="s"),
        nested("exit", back=True, mark="s"),
        sh("cd ~/dl", mark="T"), sh("ls"),
        sh("rm greet-1.4.tar.gz tally-2.0.tar.gz", mark="s"),
    ]


def small_jobs(family: str) -> list:
    """Three short jobs in one folder: raise a version pin and commit it; archive the run logs, remove them and
    commit; set the editor in the shell's profile."""
    return [
        sh("cd proj", mark="T"), sh("ls"),
        sh("cat requirements.txt", mark="s"),
        sh("sed -i 's/flask==3.0.0/flask==3.0.3/' requirements.txt", mark="s"),
        sh("git diff --stat", mark="s"), sh("git commit -qam 'Flask 3.0.3'"),
        sh("tar czf ~/logs-old.tar.gz logs", mark="T"),
        sh("tar tzf ~/logs-old.tar.gz", mark="s"),
        sh("rm -r logs", mark="s"),
        sh("git status -s", mark="s"), sh("git commit -qam 'Archive the run logs'"),
        sh("echo 'export EDITOR=vim' >> ~/.profile", mark="T"),
        sh("tail -1 ~/.profile", mark="s"),
    ]


def match_the_port(family: str) -> list:
    """Read the port on one host and leave with Ctrl-D; on a second host set the same port, restart with sudo,
    check, leave with exit; note the change at home and commit it."""
    return [
        sh("ssh web2", until="@web2:", mark="T"),
        nested("grep port app/config.ini", mark="s"),
        nested(end=CTRL_D, back=True, mark="s"),
        sh("ssh buildhost", until="@buildhost:", mark="T"),
        nested("grep port app/config.ini", mark="s"),
        nested("sed -i 's/8080/9090/' app/config.ini", mark="s"),
        nested("sudo systemctl restart app", until="password for dev: ", mark="s"), _sudo_password("buildhost"),
        nested("systemctl status app", mark="s"),
        nested("exit", back=True, mark="s"),
        sh("cd proj", mark="T"),
        sh("echo 'buildhost: port 9090, as on web2' >> CHANGES", mark="s"),
        sh("git commit -qam 'Note the port on buildhost'", mark="s"),
    ]


def report_then_docs(family: str) -> list:
    """A script fails for want of a module; install it with --user; the script again; then say in the README what
    the script does, and commit."""
    return [
        sh("cd proj", mark="T"), sh("ls"),
        sh("python3 report.py", mark="s"),  # fails: No module named 'tabulate'
        sh("pip install --user tabulate"),  # the fix (rule 8)
        sh("python3 report.py"),  # the retry (rule 8)
        sh("vim README.md", until="", mark="T"),  # another file to change
        prog(":%s/It prints one line./It prints one line. report.py prints a table./"), prog(":wq", back=True),
        sh("git diff --stat", mark="s"), sh("git commit -qam 'Mention report.py'"),
    ]


HELD_OUT_3: dict[str, tuple] = {
    "release_day": ("change and commit, build, deploy with its questions answered, tag", release_day, SETUP_3),
    "one_host_two_jobs": ("on another host: read errors, then a batch of rm; leave with exit; a note at home",
                          one_host_two_jobs, SETUP_3),
    "breaks": ("two long breaks: one before the next step of a change, one before another job", breaks, SETUP_3),
    "failing_test": ("a failing test, an edit, the test again, a commit; then a row added to the data", failing_test,
                     SETUP_3),
    "ship_to_host": ("tar, a check, scp to a host; unpack and run there; leave; clear the downloads", ship_to_host,
                     SETUP_3),
    "small_jobs": ("three short jobs: a version pin, archiving the logs, the shell's profile", small_jobs, SETUP_3),
    "match_the_port": ("two hosts: read a port and leave with Ctrl-D; set it, restart with sudo, leave with exit",
                       match_the_port, SETUP_3),
    "report_then_docs": ("a script fails for want of a module, pip --user, the script again; then the README",
                         report_then_docs, SETUP_3),
}

# -- held_out_4: written on 2026-12-02, before recording; see the module's docstring --------------------------

BASH_THEMES_4: dict[str, str] = {
    "kali": r"PS1='┌──(\u㉿\h)-[\w]\n└─\$ '",  # two lines
    "short": r"PS1='\W\$ '",  # proj$
}
ZSH_THEMES_4: dict[str, str] = {
    "seconds": "PROMPT='%* %1~ %# '",  # 14:03:22 proj %: the time to the second
    "twoline": "PROMPT=$'%~\\n%# '",
}


def tidy_then_build(family: str) -> list:
    """Clear two run logs and commit; build; then say in the README that deploy asks for a password."""
    return [
        sh("cd proj", mark="T"), sh("ls"),
        sh("du -sh logs out", mark="s"),
        sh("rm logs/run-1.log logs/run-3.log", mark="s"),
        sh("git status -s", mark="s"), sh("git commit -qam 'Drop two run logs'"),
        sh("sh build.sh", mark="T"),  # another job (task rule 2)
        sh("ls out", mark="s"),
        sh("cat README.md", mark="T"),  # reading the file about to change belongs to that task
        sh("vim README.md", until="", mark="s"), prog(":%s/2. deploy/2. deploy (asks for a password)/"),
        prog(":wq", back=True),
        sh("git commit -qam 'Say that deploy asks for a password'", mark="s"),
    ]


def test_then_report(family: str) -> list:
    """A test fails; fix the code, test again, commit; then the report script fails for want of a module; install it,
    run it again, note the need and commit."""
    return [
        sh("cd proj", mark="T"),
        sh("python3 test_app.py", mark="s"),  # fails: total() is 41
        sh("vim app.py", until="", mark="s"), prog(":%s/40 + 1/40 + 2/"), prog(":wq", back=True),
        sh("python3 test_app.py", mark="s"),
        sh("git commit -qam 'total() returns 42'", mark="s"),
        sh("python3 report.py", mark="T"),  # another component; fails: No module named 'tabulate'
        sh("pip install --user tabulate"),  # the fix (rule 8)
        sh("python3 report.py"),  # the retry (rule 8)
        sh("echo tabulate >> requirements.txt", mark="s"),
        sh("git commit -qam 'report.py needs tabulate'", mark="s"),
    ]


def logs_on_two_hosts(family: str) -> list:
    """Count timeouts on a web host and leave with exit; compress an old log on the database host and leave with
    Ctrl-D; note both in the project."""
    return [
        sh("ssh web1", until="@web1:", mark="T"),
        nested("cd logs", mark="s"), nested("ls -l"),
        nested("grep -c 'timed out' error.log", mark="s"),
        nested("exit", back=True, mark="s"),
        sh("ssh db1", until="@db1:", mark="T"),
        nested("df -h .", mark="s"), nested("du -sh logs"),
        nested("gzip logs/query-2026-10-01.log", mark="s"),
        nested(end=CTRL_D, back=True, mark="s"),
        sh("cd proj", mark="T"),
        sh("echo 'web1: timeouts counted; db1: one query log compressed' >> notes.txt", mark="s"),
    ]


def break_then_package(family: str) -> list:
    """Edit notes; a long break, then the next step of the same change; another long break, then build a source
    package whose build needs a header installed with sudo."""
    return [
        sh("cd proj", mark="T"),
        sh("vim notes.txt", until="", mark="s"), prog(":1,2d"), prog(":wq", back=True),
        sh("git diff --stat", think=150, mark="s"),  # back from a break to the next step of the same change
        sh("git commit -qam 'Drop two notes'"),
        sh("cd ~/dl", think=140, mark="T"),  # back from a break to another job (task rule 4)
        sh("ls"),
        sh("tar xzf tally-2.0.tar.gz", mark="s"),
        sh("cd tally-2.0", mark="s"), sh("ls"),
        sh("./configure", mark="s"),
        sh("make", mark="s"),  # fails: zlib.h missing
        sh("sudo apk add zlib-dev", until="password for dev: "), _sudo_password(),  # the fix (rule 8)
        sh("make"),  # the retry
        sh("make check", mark="s"),
    ]


def one_folder_three_jobs(family: str) -> list:
    """In one folder and without a commit between them: add a row to the data; raise a version pin; build."""
    return [
        sh("cd proj", mark="T"), sh("ls"),
        sh("tail -2 data.csv", mark="s"),
        sh("echo '4,delta,13' >> data.csv", mark="s"),
        sh("grep -n flask requirements.txt", mark="T"),  # another file to change
        sh("sed -i 's/flask==3.0.0/flask==3.0.3/' requirements.txt", mark="s"),
        sh("sh build.sh", mark="T"),  # another job
        sh("ls out", mark="s"),
    ]


def deploy_and_check(family: str) -> list:
    """Deploy with the script's questions answered; check the service on the web host and leave with Ctrl-D; tag the
    release (the job the trip was part of); then note it in CHANGES and commit."""
    return [
        sh("cd proj", mark="T"),
        sh("git log --oneline -2", mark="s"),
        sh("./deploy.sh", until="Target environment [staging]: ", mark="s"),
        prog("production", until="Deploy password: "),
        prog(PASSWORD, until="[y/N] "),  # typed where nothing echoes
        prog("y", until="Tag for this release: "),
        prog("v1.3", back=True),
        sh("ssh web2", until="@web2:", mark="T"),
        nested("systemctl status app", mark="s"), nested("tail -2 app/logs/app.log"),
        nested(end=CTRL_D, back=True, mark="s"),
        sh("git tag v1.3", mark="s"),  # back to carry on the deploy the trip checked: a step group, not a task
        sh("vim CHANGES", until="", mark="T"), prog(":%s/change 12/change 12, then v1.3/"), prog(":wq", back=True),
        sh("git commit -qam 'Note v1.3'", mark="s"),
    ]


def copy_off_and_clear(family: str) -> list:
    """Pack the data, check the archive, copy it to the database host; look at it there and leave with exit; then
    clear out the downloads folder and check the space."""
    return [
        sh("cd proj", mark="T"),
        sh("tar czf ../data-dec.tar.gz data.csv notes.txt", mark="s"),
        sh("tar tzf ../data-dec.tar.gz", mark="s"),
        sh("scp ../data-dec.tar.gz db1:", mark="s"),  # copying to another machine is a job of its own (rule 7)
        sh("ssh db1", until="@db1:", mark="T"),
        nested("ls", mark="s"),
        nested("tar tzf data-dec.tar.gz", mark="s"),
        nested("exit", back=True, mark="s"),
        sh("cd ~/dl", mark="T"), sh("ls"),
        sh("rm greet-1.4.tar.gz", mark="s"),
        sh("du -sh ~", mark="s"),
    ]


def three_small_changes(family: str) -> list:
    """Three small changes in one folder, no commit: the app's total, a name in the data, a file to ignore."""
    return [
        sh("cd proj", mark="T"),
        sh("grep -n total app.py", mark="s"),
        sh("sed -i 's/40 + 1/41/' app.py", mark="s"),
        sh("python3 app.py", mark="s"),
        sh("sed -i 's/beta/bravo/' data.csv", mark="T"),  # another file to change
        sh("grep -c bravo data.csv", mark="s"),
        sh("echo output.log >> .gitignore", mark="T"),  # another file to change
        sh("git status -s", mark="s"),
    ]


HELD_OUT_4: dict[str, tuple] = {
    "tidy_then_build": ("rm two logs and commit; build; a line in the README", tidy_then_build, SETUP_3),
    "test_then_report": ("a failing test fixed and committed; a script that wants a module, pip --user, again",
                         test_then_report, SETUP_3),
    "logs_on_two_hosts": ("count timeouts on one host, leave with exit; gzip a log on another, leave with Ctrl-D; a note",
                          logs_on_two_hosts, SETUP_3),
    "break_then_package": ("two long breaks: the next step of an edit, then a source build that needs sudo apk",
                           break_then_package, SETUP_3),
    "one_folder_three_jobs": ("a row added, a version raised, a build: one folder, no commits", one_folder_three_jobs,
                              SETUP_3),
    "deploy_and_check": ("deploy, check on the host, leave with Ctrl-D, tag; then a line in CHANGES", deploy_and_check,
                         SETUP_3),
    "copy_off_and_clear": ("tar, a check, scp to a host; look there, leave with exit; clear the downloads",
                           copy_off_and_clear, SETUP_3),
    "three_small_changes": ("three small changes in one folder with sed and echo, no commit", three_small_changes,
                            SETUP_3),
}

PARTS = ("held_out", "held_out_2", "held_out_3", "held_out_4")


def scenarios(part: str) -> dict[str, tuple]:
    return {"held_out": HELD_OUT, "held_out_2": HELD_OUT_2, "held_out_3": HELD_OUT_3, "held_out_4": HELD_OUT_4}[part]


def themes(part: str, family: str) -> dict[str, str]:
    if part == "held_out_4":
        return BASH_THEMES_4 if family == "bash" else ZSH_THEMES_4
    if part == "held_out_3":
        return BASH_THEMES_3 if family == "bash" else ZSH_THEMES_3
    if part == "held_out_2":
        return BASH_THEMES_2 if family == "bash" else ZSH_THEMES_2
    return BASH_THEMES if family == "bash" else ZSH_THEMES


def script(part: str, name: str, family: str) -> list:
    return scenarios(part)[name][1](family) + [sh("exit", last=True)]


def theme_for(part: str, scenario: str, shell: str) -> str:
    names = list(themes(part, SHELLS[shell][0]))
    return names[(list(scenarios(part)).index(scenario) + list(SHELLS).index(shell)) % len(names)]


def plan(part: str) -> list[tuple[str, str, str]]:
    return [(s, shell, theme_for(part, s, shell)) for s in scenarios(part) for shell in SHELLS]
