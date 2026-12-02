"""What gets typed in the SYNTHETIC step recordings (KAN-153). Data only: nothing here touches a terminal.

Every scenario is a made-up session in a throwaway home folder: user ``dev`` on host ``devbox``, a small
fake project, no network. ``record.py`` types each one into real shells and lets AutoDocs' own shell hooks
say which typed lines ran as commands.

A scenario is a list of three kinds of action:

* ``Shell``: a line typed at the hooked shell's prompt. Whether it ran is the hooks' answer, not ours.
* ``Program``: keys typed into a program the shell is running (an answer, a REPL line, a pager key).
  Never a command; if a hook fires for one, recording stops with an error.
* ``Nested``: a line typed at the prompt of a shell started inside the session (``bash --norc``, ``sh``).
  The hooks do not reach in there, so the truth says nothing about these lines either way.
"""

from __future__ import annotations

from dataclasses import dataclass

ENTER, TAB, ESC, BS = "\r", "\t", "\x1b", "\x7f"
UP, DOWN, RIGHT, LEFT = "\x1b[A", "\x1b[B", "\x1b[C", "\x1b[D"
CTRL_A, CTRL_C, CTRL_D, CTRL_L, CTRL_R, CTRL_U, CTRL_W, CTRL_Z = "\x01", "\x03", "\x04", "\x0c", "\x12", "\x15", "\x17", "\x1a"


@dataclass(frozen=True)
class Raw:
    """Keys sent in one write: an arrow, a control key."""

    keys: str


@dataclass(frozen=True)
class Paste:
    """Text that arrives in one write, inside the bracketed-paste markers when the shell has turned them on."""

    text: str


@dataclass(frozen=True)
class Pause:
    seconds: float


@dataclass(frozen=True)
class Resize:
    """The window changes size (possibly in the middle of a line)."""

    cols: int
    rows: int


@dataclass(frozen=True)
class Shell:
    parts: tuple = ()  # str (typed a key at a time), Raw, Paste, Pause, Resize
    end: str = ENTER  # the key that ends the line: Enter, or Ctrl-C to give it up
    until: str | None = None  # the line starts a program: wait for this text ("" = just a moment), not for the shell
    wait: bool = True  # False: go straight on to the next line while this one still runs (type-ahead)
    unhooked: bool = False  # the hooks leave this line out on purpose (it starts with a space)
    think: float | None = None  # seconds before the first key; None = a short random pause
    how: str = "typed"  # how the line was entered, for the report
    expect: str | None = None  # the command the hooks must report, when the keys alone do not say it
    last: bool = False  # the line that ends the session
    mark: str = ""  # the sessions set's truth: "T" a task starts here, "s" a step group starts, "" neither


@dataclass(frozen=True)
class Program:
    parts: tuple = ()
    end: str = ENTER
    until: str | None = None  # wait for this text; None = a short quiet moment
    back: bool = False  # these keys end the program: wait for the shell to come back
    does: tuple = ()  # what these keys do in the program, e.g. (("save", "todo.txt"),): the screen set's truth
    mark: str = ""  # the sessions set's truth: "T" a task starts here, "s" a step group starts, "" neither


@dataclass(frozen=True)
class Nested(Program):
    pass


def sh(*parts, **kw) -> Shell:
    return Shell(tuple(parts), **kw)


def prog(*parts, **kw) -> Program:
    return Program(tuple(parts), **kw)


def nested(*parts, **kw) -> Nested:
    return Nested(tuple(parts), **kw)


def raw(*keys: str) -> tuple:
    return tuple(Raw(k) for k in keys)


NEWLINE = Raw(ENTER)  # Enter in the middle of a command the shell is still reading (a heredoc, an open quote)

# -- the fake project every session starts with --------------------------------------------------------

_NOTES = "".join(f"line {n}: note about item {n}, nothing special\n" for n in range(1, 81))

FILES: dict[str, str] = {
    "proj/README.md": (
        "# demo app\n\nInstall:\n\n    $ pip install -r requirements.txt\n    dev@devbox:~/proj$ make test\n\n"
        "Run `python3 app.py`. It prints one line.\n\nSteps:\n1. build\n2. deploy\n"
    ),
    "proj/app.py": 'def total():\n    return 40 + 1\n\n\ndef main():\n    print("total:", total())\n\n\nmain()\n',
    "proj/requirements.txt": "requests==2.31.0\nflask==3.0.0\n",
    "proj/notes.txt": _NOTES,
    "proj/data.csv": "id,name,size\n1,alpha,3\n2,beta,5\n3,gamma,8\n",
    "proj/output.log": "started\nloaded 3 rows\nfinished\n",
    "proj/transcript.txt": "dev@devbox:~/proj$ make test\nran 12 tests\ndev@devbox:~/proj$ git push\n$ ls\napp.py  notes.txt\n",
    "proj/out/status.txt": "old\n",
    "proj/build.sh": (
        "#!/bin/sh\n"
        'for stage in "Fetching sources" "Resolving packages" "Compiling 14 files" "Running 32 tests" "Packaging build/app.tar"; do\n'
        '  echo "==> $stage"\n  sleep 0.35\n  echo "    ok"\ndone\n'
        'echo "Build finished"\n'
    ),
    "proj/deploy.sh": (
        "#!/bin/sh\n"
        "printf 'Target environment [staging]: '\nread -r target\n"
        "stty -echo\nprintf 'Deploy password: '\nread -r pw\nstty echo\nprintf '\\n'\n"
        'echo "==> Checking ${target:-staging}"\nsleep 0.4\n'
        'echo "Building dependency tree... done"\nsleep 0.4\n'
        "printf 'Proceed with deploy? [y/N] '\nread -r ok\n"
        '[ "$ok" = y ] || { echo "Aborted."; exit 1; }\n'
        'echo "==> Copying files"\nsleep 0.5\necho "==> Restarting service"\nsleep 0.5\n'
        "printf 'Tag for this release: '\nread -r tag\n"
        'echo "Deployed ${tag} to ${target:-staging}."\n'
    ),
    "proj/ask.sh": (
        "#!/bin/sh\n"
        "printf 'Name: '\nread -r name\n"
        'echo "Pick a size for $name:"\necho "  1) small"\necho "  2) medium"\necho "  3) large"\n'
        "printf 'Size (1-3): '\nread -r size\n"
        'echo "Saved: $name, size $size" | tee release.txt\n'
    ),
}

# run once in the home folder before recording starts; never recorded
GIT_SETUP = (
    "cd proj && git init -q -b main . && git add -A && git commit -q -m 'Start the demo app' && "
    "for n in 1 2 3 4 5 6 7 8 9 10 11 12; do echo \"change $n\" >> CHANGES && git add CHANGES && "
    "git commit -q -m \"Record change $n\"; done"
)

# -- prompt themes ------------------------------------------------------------------------------------

BASH_THEMES: dict[str, str] = {
    # Debian's default: a window-title escape, colours, user@host:dir$
    "debian": r"HISTCONTROL=ignoreboth; PS1='\[\e]0;\u@\h: \w\a\]\[\033[01;32m\]\u@\h\[\033[00m\]:\[\033[01;34m\]\w\[\033[00m\]\$ '",
    "plain": r"PS1='$ '",
    "bracket": r"PS1='[\u@\h \W]\$ '",
    # two lines, ending in an arrow no prompt pattern knows
    "twoline": "PS1='\\n\\[\\033[36m\\]\u250c\u2500[\\u@\\h]\u2500[\\w]\\[\\033[0m\\]\\n\u2514\u2500\u25b6 '",
    "status": r"PS1='[$?] \W > '",
}
ZSH_THEMES: dict[str, str] = {
    "default": "PROMPT='%m%# '",
    "arrow": "PROMPT='%F{green}\u279c%f  %F{cyan}%1~%f '",
    "rprompt": "PROMPT='%n@%m:%~%# '; RPROMPT='[%?]'",
    "userhost": "PROMPT='%B%n@%m%b %~ %# '",
}

# -- scenarios ----------------------------------------------------------------------------------------


def plain(family: str) -> list:
    return [sh("cd proj"), sh("ls"), sh("ls -la"), sh("cat requirements.txt"), sh("grep -n def app.py", think=2.5),
            sh("wc -l notes.txt"), sh("mkdir -p out/logs"), sh("cp data.csv out/"), sh('echo "built" > out/status.txt'),
            sh("cat out/status.txt"), sh("python3 app.py", think=3.0), sh("cd .."), sh("pwd")]


def typos(family: str) -> list:
    return [
        sh("cd proj"),
        sh("sl"),  # runs, and the shell says it is not a command
        sh("ls"),
        sh("cta", BS, BS, "at notes.txt | head -3", expect="cat notes.txt | head -3", how="corrected"),
        sh("grpe total app.py", Raw(CTRL_U), "grep total app.py", expect="grep total app.py", how="corrected"),
        sh("wc -l notes.txt data.cvs", Raw(CTRL_W), "data.csv", expect="wc -l notes.txt data.csv", how="corrected"),
        sh("ech hello", *raw(*[LEFT] * 6), "o", expect="echo hello", how="corrected"),
        sh("mkdri tmp"),
        sh(Raw(UP), *[BS] * 6, "ir tmp", expect="mkdir tmp", how="history, edited"),
        sh("cat notes.txt | hed -2"),
        sh("cat notes.txt | head -2"),
    ]


def history(family: str) -> list:
    return [
        sh("cd proj"), sh("ls -la"), sh("grep -c line notes.txt"), sh("echo one"),
        sh(Raw(UP), how="history"),
        sh(*raw(UP, UP, UP), how="history"),
        sh(*raw(UP, UP, DOWN), how="history"),
        sh("!!", how="history"),
        sh(Raw(CTRL_R), "grep", how="history search"),
        sh(Raw(UP), BS, BS, BS, "csv", how="history, edited"),
        sh(*raw(UP, DOWN), "pwd", expect="pwd", how="typed after browsing history"),
    ]


def completion(family: str) -> list:
    return [
        sh("cd pr", Raw(TAB), how="completed"),
        sh("cat req", Raw(TAB), how="completed"),
        sh("ls o", Raw(TAB), Raw(TAB), "put.log", how="completed, choices listed"),
        sh("./bu", Raw(TAB), how="completed"),
        sh("wc -l n", Raw(TAB), " da", Raw(TAB), how="completed"),
        sh("ls ou", Raw(TAB), Raw(TAB), Raw(TAB), how="completed, choices listed"),
        sh("cat out/st", Raw(TAB), how="completed"),
    ]


def empty_and_abandoned(family: str) -> list:
    return [
        sh(how="empty"), sh(how="empty"),
        sh("ls"),
        sh("rm -rf proj/out", end=CTRL_C, how="given up with Ctrl-C"),
        sh(how="empty"),
        sh(" echo not recorded", unhooked=True, how="leading space"),
        sh("# check the build next", how="comment"),
        sh("true"),
        sh("cd nowhere", Raw(CTRL_U), how="erased, then Enter"),
        sh(end=CTRL_C, how="given up with Ctrl-C"),
        sh("echo ok"),
        sh("   ", how="only spaces"),
        sh("false"),
        sh("echo $?"),
    ]


def long_output(family: str) -> list:
    return [
        sh("cd proj"), sh("./build.sh"), sh("seq 1 120"), sh("cat README.md", think=2.0),
        sh('for i in 1 2 3; do echo "pass $i"; sleep 0.4; done'),
        sh("tail -5 notes.txt"),
        sh("printf 'ready > '"),  # output that ends like a prompt, with no newline
        sh("echo '$ not a prompt'"),
        sh("find . -name '*.py'"),
        sh("sleep 1.5"),
        sh("python3 app.py"),
    ]


def questions(family: str) -> list:
    return [
        sh("cd proj"),
        sh("./deploy.sh", until="Target environment [staging]: "),
        prog("production", until="Deploy password: "),
        prog("correct-horse-demo", until="[y/N] "),  # a made-up password, typed where nothing echoes
        prog("y", until="Tag for this release: "),
        prog("v1.2", back=True),
        sh("rm -i output.log", until="? "),
        prog("y", back=True),
        sh("./ask.sh", until="Name: "),
        prog("Sam", until="(1-3): "),
        prog("2", back=True),
        sh("cat release.txt"),
    ]


def repl(family: str) -> list:
    return [
        sh("cd proj"),
        sh("python3 -q", until=">>> "),
        prog("x = 21", until=">>> "), prog("print(x * 2)", until=">>> "),
        prog("for i in range(2):", until="... "), prog("    print(i)", until="... "), prog(until=">>> "),
        prog("import os", until=">>> "), prog("os.path.basename(os.getcwd())", until=">>> "),
        prog("exit()", back=True),
        sh("echo back in the shell"),
        sh("cat > typed.txt", until=""),
        prog("first line"), prog("second line"), prog(Raw(CTRL_D), end="", back=True),
        sh("wc -l typed.txt"),
    ]


def pager_editor(family: str) -> list:
    return [
        sh("cd proj"),
        sh("less notes.txt", until=""),
        prog(" ", end=""), prog("j", end=""), prog("j", end=""), prog("k", end=""), prog("/line 60"), prog("n", end=""),
        prog("q", end="", back=True),
        sh("vi todo.txt", until=""),
        prog("i", end=""), prog("buy milk"), prog("call sam", end=""), prog(Raw(ESC), end=""), prog(":wq", back=True),
        sh("cat todo.txt"),
        sh("git log", until=""),
        prog(" ", end=""), prog("q", end="", back=True),
        sh("git status"),
    ]


def multiline(family: str) -> list:
    return [
        sh("cd proj"),
        sh("cat > hello.txt <<EOF", NEWLINE, "line one", NEWLINE, "line two", NEWLINE, "EOF", how="several lines"),
        sh("cat hello.txt"),
        sh("echo one \\", NEWLINE, "two", how="several lines"),
        sh('echo "an unclosed', NEWLINE, 'quote"', how="several lines"),
        sh("for f in *.txt; do", NEWLINE, "echo $f", NEWLINE, "done", how="several lines"),
        sh("mkdir -p a/b && cd a/b && pwd; cd ../.."),
        sh("ls | sort | head -3"),
        sh("(cd out && ls)"),
        sh("{ echo a; echo b; }"),
        sh("echo first; echo second; echo third"),
    ]


def typeahead_paste(family: str) -> list:
    return [
        sh("cd proj"),
        sh("sleep 1.2; echo first", wait=False),
        sh("echo second", think=0.15, how="typed ahead"),  # typed while the line before is still running
        sh(Paste("ls -la out"), how="pasted"),
        sh("sleep 1; echo slow", wait=False),
        sh("echo a", wait=False, think=0.1, how="typed ahead"),
        sh("echo b", think=0.1, how="typed ahead"),
        sh(Paste("grep -n total app.py"), how="pasted"),
        sh("echo typed after a paste"),
    ]


def background(family: str) -> list:
    return [
        sh("cd proj"),
        sh("sleep 1 &"),
        sh("echo typing while it runs", think=0.3),
        sh("jobs"),
        sh("sleep 2 &"), sh("wait"),
        sh("sleep 30", until=""), prog(Raw(CTRL_Z), end="", back=True),  # stopped: the shell comes back
        sh("jobs"),
        sh("fg", until=""), prog(Raw(CTRL_C), end="", back=True),
        sh("sleep 20", until=""), prog(Raw(CTRL_C), end="", back=True),
        sh("echo done"),
    ]


def nested_shells(family: str) -> list:
    inner = sh("bash --norc --noprofile", until="$ ") if family == "bash" else sh("zsh -f", until="% ")
    return [
        sh("cd proj"), sh("ls"),
        inner,
        nested("ls"), nested("echo inside"), nested("cd out && pwd"), nested("exit", back=True),
        sh("sh", until="$ "),
        nested("date +%Y"), nested("ls out"), nested("exit", back=True),
        sh("echo back outside"),
    ]


def redraw(family: str) -> list:
    return [
        sh("cd proj"), sh("ls"),
        sh("clear"),
        sh("echo par", Raw(CTRL_L), "tial", expect="echo partial", how="screen redrawn mid-line"),
        sh("echo before", Resize(120, 40), " after", expect="echo before after", how="window resized mid-line"),
        sh("printf '\\033[2J\\033[H'"),
        sh("ls", Resize(100, 30), " -la", expect="ls -la", how="window resized mid-line"),
        sh("stty size"),
    ]


def git_work(family: str) -> list:
    return [
        sh("cd proj"), sh("git status"), sh("git log --oneline | head -5"), sh("git checkout -b fix-total", think=2.5),
        sh("sed -i 's/40 + 1/40 + 2/' app.py"), sh("python3 app.py"), sh("git diff"),
        sh("git add app.py"), sh('git commit -m "Fix the total"'), sh("git log --oneline | head -3"),
        sh("git checkout main", think=3.0), sh("git merge fix-total"), sh("git branch -d fix-total"), sh("git status"),
    ]


SCENARIOS: dict[str, tuple] = {  # name -> (what it is for, script, set-up command or "")
    "plain": ("ordinary commands, one after another", plain, ""),
    "typos": ("mistyped commands, fixed before or after Enter", typos, ""),
    "history": ("commands brought back with the arrow keys, !! and Ctrl-R", history, ""),
    "completion": ("Tab completion, including the list of choices that reprints the prompt", completion, ""),
    "empty_and_abandoned": ("lines that never run: empty Enter, Ctrl-C, a comment, a leading space", empty_and_abandoned, ""),
    "long_output": ("long and slow output, and output that looks like a prompt", long_output, ""),
    "questions": ("programs that ask: a name, a hidden password, yes or no", questions, ""),
    "repl": ("lines typed into Python and into cat, not the shell", repl, ""),
    "pager_editor": ("keys typed into less, vi and git's pager", pager_editor, GIT_SETUP),
    "multiline": ("one command over several lines: a heredoc, an open quote, a loop", multiline, ""),
    "typeahead_paste": ("typing before the prompt is back, and pasted lines", typeahead_paste, ""),
    "background": ("background jobs, Ctrl-Z and Ctrl-C on a running command", background, ""),
    "nested_shells": ("a shell started inside the session, where the hooks do not reach", nested_shells, ""),
    "redraw": ("the screen cleared or the window resized in the middle of a line", redraw, ""),
    "git_work": ("a short git task from branch to merge", git_work, GIT_SETUP),
}

# -- the held-out part -----------------------------------------------------------------------------------
# Written after ``model0.steps``'s ``rule.typed_line`` was fixed, and recorded after that. Different
# situations and different prompts from the part above, so a score here is not a score on what the rule
# was shaped on. Do not change a splitter to fit these and then quote the same recordings as held out.

HELD_OUT_BASH_THEMES: dict[str, str] = {
    "lambda": "PS1='λ \\W → '",
    "clock": r"PS1='\A \w\n\$ '",
}
HELD_OUT_ZSH_THEMES: dict[str, str] = {
    "chevron": "PROMPT='%F{blue}%~%f %F{magenta}❯%f '",
    "twolines": "PROMPT=$'%n@%m %~\\n%# '",
}


def mixed_day(family: str) -> list:
    return [
        sh("cd proj"), sh("ls"), sh("cat app.py"),
        sh("vi app.py", until=""),
        prog("G", end=""), prog("o", end=""), prog("# reviewed", end=""), prog(Raw(ESC), end=""), prog(":wq", back=True),
        sh("python3 app.py"), sh("grep -rn total ."),
        sh(*raw(UP, UP), how="history"),
        sh("cp app.py app.bak"), sh("diff app.py app.bak"), sh("ls -l | wc -l"),
        sh("sleep 5", until=""), prog(Raw(CTRL_C), end="", back=True),
        sh("history | tail -4"),
        sh("rm app.bak"), sh("ls"),
    ]


def watching(family: str) -> list:
    return [
        sh("cd proj"),
        sh('(for i in 1 2 3 4 5 6; do echo "tick $i" >> run.log; sleep 0.3; done) &'),
        sh("tail -f run.log", until="tick"), prog(Pause(1.5), Raw(CTRL_C), end="", back=True),
        sh("top", until=""), prog(Pause(1.0), "q", end="", back=True),
        sh("while true; do date +%S; sleep 0.5; done", until=""), prog(Pause(1.2), Raw(CTRL_C), end="", back=True),
        sh("wc -l run.log"), sh("wait"), sh("cat run.log | tail -2"),
    ]


def prompt_changes(family: str) -> list:
    return [
        sh("cd proj"), sh("ls"),
        sh("PS1='work> '"),  # the prompt changes in the middle of the session
        sh("pwd"), sh("echo changed"),
        sh("cat transcript.txt"),  # a pasted terminal transcript: prompts and commands that nobody typed here
        sh("echo 'dev@devbox:~$ '"),
        sh("printf 'dev@devbox:~$ '"),  # output that ends exactly like a prompt
        sh("true"),
        sh("PS1='$ '"),
        sh("ls out"), sh("echo done"),
    ]


def tools(family: str) -> list:
    return [
        sh("cd proj"),
        sh('ll() { ls -l "$@"; }'), sh("ll out"),
        sh("alias la='ls -a'"), sh("la"),
        sh("python3 -c 'print(6 * 7)'"),
        sh('echo "today is $(date +%A)"'),
        sh("time sleep 0.3"),
        sh("yes | head -3"),
        sh("ls nosuchfile || echo missing"),
        sh("sh -c 'read -r x; echo got $x'", until=""), prog("hello", back=True),
        sh("cat <<< 'here string'"),
        sh("X=5 sh -c 'echo $X'"),
        sh("cd /tmp && cd -"),
        sh("env | grep -c HOME"),
    ]


HELD_OUT: dict[str, tuple] = {
    "mixed_day": ("an ordinary mix: an edit in vi, a rerun from history, a command stopped with Ctrl-C", mixed_day, ""),
    "watching": ("programs that keep printing: tail -f, top, a loop, a background writer", watching, ""),
    "prompt_changes": ("the prompt is changed mid-session, and output that looks like this user's prompt", prompt_changes, ""),
    "tools": ("functions, aliases, substitutions, here-strings, a one-line read", tools, ""),
}

SHELLS: dict[str, tuple[str, str]] = {  # name -> (family, path in the image)
    "bash4.4": ("bash", "/opt/bash-4.4/bash"),
    "bash5.0": ("bash", "/opt/bash-5.0/bash"),
    "bash5.2": ("bash", "/opt/bash-5.2/bash"),
    "zsh": ("zsh", "/bin/zsh"),
}
PARTS = ("tuned_on", "held_out")


def scenarios(part: str) -> dict[str, tuple]:
    return {"tuned_on": SCENARIOS, "held_out": HELD_OUT}[part]


def themes(part: str, family: str) -> dict[str, str]:
    if part == "tuned_on":
        return BASH_THEMES if family == "bash" else ZSH_THEMES
    return HELD_OUT_BASH_THEMES if family == "bash" else HELD_OUT_ZSH_THEMES


def script(part: str, name: str, family: str) -> list:
    return scenarios(part)[name][1](family) + [sh("exit", last=True)]


def theme_for(part: str, scenario: str, shell: str) -> str:
    """One theme per recording, rotated so every theme meets many scenarios."""
    names = list(themes(part, SHELLS[shell][0]))
    return names[(list(scenarios(part)).index(scenario) + list(SHELLS).index(shell)) % len(names)]


def plan(part: str) -> list[tuple[str, str, str]]:
    """(scenario, shell, theme) for every recording in one part of the set."""
    return [(s, shell, theme_for(part, s, shell)) for s in scenarios(part) for shell in SHELLS]
