"""Record a short made-up shell session inside tmux as an asciicast v2 file (input and output events).

Made inside-tmux.cast (KAN-159) with tmux 3.8 and macOS's bash 3.2:

    python capture/live/tests/data/record_tmux.py capture/live/tests/data/inside-tmux.cast

Needs tmux and bash. Runs in a throwaway HOME with a made-up prompt (dev@box), a one-line bashrc and a tmux
config whose status line shows no host name or clock. Every keystroke is an "i" event, every read from the
terminal an "o" event, as asciinema --stdin records them. Timings differ between runs.
"""
import json, os, pty, select, sys, tempfile, time, shutil, struct, fcntl, termios, subprocess

W, H = 80, 24
KEYS = [  # (keys, pause after) typed one character at a time, like a person
    ("cd proj\r", 0.6), ("ls\r", 0.6), ("echo hello from tmux\r", 0.6), ("mkdir demo && cd demo\r", 0.6),
    ("git init -q\r", 1.0), ("git status --short\r", 0.8), ("cd ..\r", 0.6), ("exit\r", 1.0),
]


def main(out_path):
    home = os.path.realpath(tempfile.mkdtemp(prefix="tmuxrec"))
    os.makedirs(os.path.join(home, "proj"))
    for name in ("README.md", "notes.txt"):
        open(os.path.join(home, "proj", name), "w").close()
    with open(os.path.join(home, ".bashrc"), "w") as f:
        f.write("PS1='dev@box:\\w\\$ '\n")
    conf = os.path.join(home, ".tmux.conf")
    with open(conf, "w") as f:
        f.write('set -g status-right ""\nset -g default-shell /bin/bash\nset -g default-command "/bin/bash --noprofile --rcfile ~/.bashrc"\n'
                'set -g set-titles off\nset -g allow-rename off\nset -g automatic-rename off\n')
    env = {"HOME": home, "PATH": "/usr/bin:/bin:/opt/homebrew/bin:/usr/local/bin", "TERM": "xterm-256color",
           "LANG": "en_US.UTF-8", "PS1": r"dev@box:\w\$ ", "SHELL": "/bin/bash", "BASH_SILENCE_DEPRECATION_WARNING": "1",
           "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "TMUX_TMPDIR": home}
    pid, fd = pty.fork()
    if pid == 0:
        os.chdir(home)
        os.execvpe("tmux", ["tmux", "-f", conf, "-L", "rec", "new-session", "-s", "work"], env)
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", H, W, 0, 0))
    t0 = time.monotonic()
    events = []

    def pump(seconds):
        end = time.monotonic() + seconds
        while True:
            left = end - time.monotonic()
            if left <= 0:
                return True
            r, _, _ = select.select([fd], [], [], left)
            if r:
                try:
                    data = os.read(fd, 65536)
                except OSError:
                    return False
                if not data:
                    return False
                events.append([round(time.monotonic() - t0, 6), "o", data.decode("utf-8", "replace")])

    pump(1.5)
    for keys, pause in KEYS:
        for ch in keys:
            events.append([round(time.monotonic() - t0, 6), "i", ch])
            os.write(fd, ch.encode())
            if not pump(0.08):
                break
        if not pump(pause):
            break
    pump(1.0)
    try:
        os.waitpid(pid, 0)
    except ChildProcessError:
        pass
    text = "\n".join(json.dumps(e) for e in [{"version": 2, "width": W, "height": H, "env": {"TERM": "xterm-256color", "SHELL": "/bin/bash"}}, *events]) + "\n"
    # the throwaway HOME's real path must not land in the recording
    if home in text:
        raise SystemExit("the temporary HOME path leaked into the recording")
    open(out_path, "w").write(text)
    subprocess.run(["tmux", "-L", "rec", "kill-server"], env=env, capture_output=True)
    shutil.rmtree(home, ignore_errors=True)


if __name__ == "__main__":
    main(sys.argv[1])
