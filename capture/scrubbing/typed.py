"""A line typed at the shell that was not a command (KAN-157).

People type passwords at the wrong moment: the prompt had already gone, or the
password went to the shell instead of the program that asked. The shell answers
``bash: maplekitten42: command not found`` and the password is now in the
recording twice (the echo and the error), with nothing around it that says
"password". Mentors saw exactly this on Nov 26 with a Wi-Fi password.

So a one-word line the shell couldn't run is hidden, unless it is clearly a
command name: a known one (``python``), a near typo of one (``pyhton``, ``gti``
is too short to matter), a versioned one (``python3.11``), a path
(``./configure``), or a plain lower-case word that the session uses elsewhere
(``hello`` when the session builds GNU hello). A password that is a plain
dictionary word and also appears elsewhere is the case this keeps: the other
place is usually a prompt or a config line that the other rules already hide.
"""

from __future__ import annotations

import re

# Words people run, or type at a shell by habit (quit, cls, ipconfig). Not complete;
# a word missing here is hidden, which loses a typo, never a secret.
KNOWN_COMMANDS = frozenset("""
alias apt apt-get apt-cache aptitude apk ar arch awk base64 basename bash bat bc bg bind bmake brew builtin bunzip2
bundle bundler busybox bzip2 cal cargo cat cc cd cfdisk chattr chgrp chmod chown chroot chsh cksum clang clear cls
cmake cmp code column comm command composer conda cp cpan cpio crontab csh csplit curl cut dash date dc dd deno df
diff diff3 dig dir dirname dmesg dnf dnsdomainname docker doas dos2unix dpkg du dune echo ed egrep elixir emacs
emerge env erl ex exit expand export expr factor false fdisk fg fgrep file find fish flatpak fmt fold free fsck
ftp fuser g++ gawk gcc gdb gem getent gh ghc git go gpg gradle grep groupadd groups guile gunzip gzip halt hash
head help helm hexdump history host hostname htop iconv id ifconfig info install ip ipconfig iptables irb java
javac jobs join journalctl jq kill killall ksh kubectl last ldd less let link ln locale locate logname logout look
losetup ls lsattr lsblk lscpu lsof lsusb lua lynx m4 make makepkg man md5sum mesg mkdir mkfifo mkfs mknod mktemp
modprobe more mount mutt mv mvn mysql nano nc ncat neofetch net netcat netsh netstat nice nix nl nm nmap nmcli
node nohup npm npx nslookup nvim objdump od opam openssl pacman parted passwd paste patch perl pgrep php pico
pidof ping pip pipx pkill pkg pnpm podman poweroff pr printenv printf ps psql pushd popd pwd py pyenv python
python2 python3 quit read readlink realpath reboot rename renice reset rev rg rm rmdir rpm rsync ruby rustc
rustup scp screen script sed seq service set setsid sftp sh sha1sum sha256sum shasum shift shred shuf shutdown
sleep snap sort source split sqlite3 ss ssh ssh-add ssh-agent ssh-keygen stat strace strings stty su sudo sum
swift sync sysctl systemctl tac tail tar tcsh tee telnet terraform test time timeout tmux top touch tr traceroute
tree true truncate tsc tty type ulimit umask umount unalias uname uncompress unexpand uniq unlink unset unzip
uptime useradd userdel usermod vagrant vi view vim w wait watch wc wget whatis whereis which while who whoami
wpa_cli wpa_passphrase xargs xclip xdg-open xxd xz yarn yes yum zcat zip zsh zypper
bye close done stop help ok okay
""".split())

_PLAIN_WORD = re.compile(r"[a-z][a-z_-]*")
# Programs that are installed under a version number: python3.11, gcc-12, node18. Only these:
# passwd1 or docker2 is a password, not a version.
_VERSIONED = re.compile(r"(?P<base>python|pip|pypy|py|node|nodejs|ruby|perl|php|lua|java|javac|gcc|g\+\+|clang|"
                        r"clang\+\+|cc|llvm-config|go|psql|pg_dump|tclsh|wish|guile|emacs|vim)[-_.]?\d[\d.]*")
MIN_HIDDEN = 4  # shorter lines are typos (sl, gti, ll): too short to be a password, too short to spread


def _one_edit(a: str, b: str) -> bool:
    """a and b differ by one insertion, deletion, substitution or swap of two neighbours."""
    if a == b or abs(len(a) - len(b)) > 1:
        return a == b
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        return len(diff) == 1 or (len(diff) == 2 and diff[1] == diff[0] + 1
                                  and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]])
    if len(a) > len(b):
        a, b = b, a
    i = next((k for k in range(len(a)) if a[k] != b[k]), len(a))
    return a[i:] == b[i + 1 :]


def is_command_name(word: str) -> bool:
    """A known command, a versioned one, or one edit away from one (pyhton, dokcer). A typo
    has no digit in it: passwd1 is one edit from passwd and is a password."""
    low = word.lower()
    if low in KNOWN_COMMANDS or _VERSIONED.fullmatch(low):
        return True
    if any(ch.isdigit() for ch in low) or word != low:
        return False
    return any(len(c) >= MIN_HIDDEN and _one_edit(low, c) for c in KNOWN_COMMANDS if abs(len(c) - len(low)) <= 1)


def hide_unknown_command(word: str, used_elsewhere: bool, used_as_command: bool = False) -> bool:
    """Should a one-word line that the shell couldn't run be hidden?

    ``used_elsewhere``: the word also appears in the session outside the line
    and the shell's answer to it (a file, a package, a later command).
    ``used_as_command``: it starts a command with arguments, or is installed, somewhere in the session
    (`s3cmd` not found, then `apt install s3cmd`): a program, whatever its letters."""
    w = word.strip()
    if len(w) < MIN_HIDDEN or "/" in w or w[0] in "-<$~.%" or is_command_name(w) or used_as_command:
        return False
    if w.startswith("cd") and set(w[2:]) <= set("./"):
        return False  # cd.. typed without its space
    return not (used_elsewhere and _PLAIN_WORD.fullmatch(w))
