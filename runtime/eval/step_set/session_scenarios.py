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

PARTS = ("held_out",)


def scenarios(part: str) -> dict[str, tuple]:
    return {"held_out": HELD_OUT}[part]


def themes(part: str, family: str) -> dict[str, str]:
    return BASH_THEMES if family == "bash" else ZSH_THEMES


def script(part: str, name: str, family: str) -> list:
    return scenarios(part)[name][1](family) + [sh("exit", last=True)]


def theme_for(part: str, scenario: str, shell: str) -> str:
    names = list(themes(part, SHELLS[shell][0]))
    return names[(list(scenarios(part)).index(scenario) + list(SHELLS).index(shell)) % len(names)]


def plan(part: str) -> list[tuple[str, str, str]]:
    return [(s, shell, theme_for(part, s, shell)) for s in scenarios(part) for shell in SHELLS]
