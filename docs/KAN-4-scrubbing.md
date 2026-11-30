# Design: scrubbing at capture time (1.2.1)

Jira: epic [KAN-4](https://alexsworkspace-43428909.atlassian.net/browse/KAN-4) · design and acceptance test [KAN-33](https://alexsworkspace-43428909.atlassian.net/browse/KAN-33) · implementation [KAN-34](https://alexsworkspace-43428909.atlassian.net/browse/KAN-34)
Status: **draft for team sign-off** (section 7 lists the decisions we need to agree on)
Code: [`capture/scrubbing/`](../capture/scrubbing) · Tests: [`capture/scrubbing/tests/test_planted_secrets.py`](../capture/scrubbing/tests/test_planted_secrets.py), [`capture/scrubbing/tests/test_scrubber.py`](../capture/scrubbing/tests/test_scrubber.py)

## 1. Goal

Remove secrets and personal identifiers from a recording **before anything is stored, indexed, logged or sent to a model**. Replacements must keep the structure the models need: the same secret always becomes the same placeholder, so "set the password, then use it to log in" still reads as one story.

The scrubber runs in two places:

1. **Capture step.** It scrubs each `.cast` file as soon as recording stops (`python -m capture.scrubbing in.cast -o out.cast`, or `scrub_recording()` from the 1.1.9 capture code). Only the scrubbed file is kept.
2. **Diff step.** The file-edit diffs from #50 go through `Scrubber.scrub_text()`, using the same placeholder map as their recording (see [file-edit-detection.md](KAN-3-file-edit.md)).

Until this is in the capture path, we only use synthetic or already-sanitized recordings.

## 2. What gets scrubbed

| Category | How it is detected | Placeholder | Example |
|---|---|---|---|
| **Typed passwords** | The output ends in a password-style prompt (`password:`, `passphrase for key`, `[sudo] password for`, `PIN:`, `token:`, and since KAN-157 the Wi-Fi tools' `Network key:`, `Wi-Fi key for HomeNet:`, `Security key:`, which must end in a colon, since `Use a network key?` asks yes or no; and `wpa_passphrase`'s `# reading passphrase from stdin`), so the next line of *input* up to Enter is secret. Backspaces, Ctrl-U and Ctrl-W are applied. | `<PASSWORD_n>` | `[sudo] password for <USER_1>: ` + `<PASSWORD_1>` |
| **A password typed at the shell** (KAN-157) | A one-word line the shell answered with "command not found" (bash, `-bash`, zsh, sh/dash, busybox ash, ksh, fish, tcsh, Debian's command-not-found handler), when the line before the answer ends with the word or the keystrokes of a line are exactly the word. Kept: a known command name (`python`, `kubectl`, `quit`), one edit from one without a digit (`pyhton`, `dokcer`), a versioned interpreter (`python3.11`), a path (`./configure`), anything under 4 characters (`gti`, `sl`), a line with arguments (`terraform plan`), a script's error (`./run.sh: line 3: x: command not found`), a word the session runs with arguments or installs (`s3cmd` not found, then `apt install s3cmd`), `cd..`, and a plain lower-case word the session uses anywhere else, the prompt's directory included (`hello` while building GNU hello, `rails` in `~/rails-app`). Live capture without a `.cast` applies the same rule to a one-word command that exited 127; with a `.cast`, the recording's own answer decides. An edited echo (`maple`, `x`, backspace, `kitten42`) is removed by position. A command that is only a placeholder is not tagged, not a script step and not an incident. | `<PASSWORD_n>` | `bash: <PASSWORD_1>: command not found` |
| **Typed usernames** | Same as above, after a `Username…:` / `login:` prompt. | `<USER_n>` | git credential prompt |
| **Tokens and API keys** | Known formats: AWS key IDs, GitHub (`ghp_`, `github_pat_`), GitLab, Slack, Google, Stripe, OpenAI/Anthropic-style `sk-…`, npm, Hugging Face, JWTs, `Authorization: Bearer/Basic`. | `<TOKEN_n>` | `export GITHUB_TOKEN=<TOKEN_1>` |
| **Secrets in assignments and flags** | Any `key=value` / `key: value` / `--flag value` where the key contains password, passwd, passphrase, pwd, secret, token, api_key, access_key, private_key, client_secret, credential, or (KAN-157) names a Wi-Fi key as a word of its own, with nothing after it: `psk` (`psk=` in wpa_supplicant.conf and `.nmconnection` files, `WIFI_PSK=`, nmcli's `802-11-wireless-security.psk:`), `wep-key0`, `wifi_key`, `wlan_key`, `wpa_key`, `network_key`, `pre_shared_key`; not `wpa_key_mgmt`, `wpa_psk_file` or `tls-psk-identity`. Also `mysql -pVALUE`. Values like `$VAR`, `true`, `***`, and Wi-Fi settings (`WPA-PSK`, `SAE`, `Present`, `Absent`) are skipped. | `<PASSWORD_n>` if the key says pass/pwd or names a Wi-Fi key, otherwise `<SECRET_n>` | `"access_token": "<SECRET_1>"` |
| **Private keys** | The body of `-----BEGIN … PRIVATE KEY-----` blocks. The BEGIN/END lines are kept so the reader knows what it was. | `<PRIVATE_KEY_n>` | |
| **Connection strings** | `scheme://user:password@host` with the user, password and host each replaced. | `<USER_n>`, `<PASSWORD_n>`, `<HOST_n>`/`<IP_n>` | `postgres://<USER_1>:<PASSWORD_1>@<HOST_1>:5432/orders` |
| **Inline credentials** (KAN-145) | **SQL**, quoted values only (so `PASSWORD NULL` stays): `PASSWORD '…'` and `IDENTIFIED [WITH plugin] BY '…'` inside a `CREATE`/`ALTER USER\|ROLE\|GROUP\|LOGIN <name>` or `GRANT` statement (so prose like `grep "password 'reset'"` stays; the keywords may be split over lines and the name may be quoted and hold a `;`), PostgreSQL `E'…'`, `SET PASSWORD [FOR …] = '…'` or `= PASSWORD('…')`, PostgreSQL `$$…$$` / `$tag$…$tag$`, doubled-quote escapes (`'it''s'`), and the value on the next line. **Commands**, parsed as shell words: `curl -u` / `--user` / `--proxy-user user:pass`, including option clusters (`-su`, `-ksSu`, `-ubob:…`), quoted or partly quoted values (also `$'…'` and `$"…"`) and a variable user (`"$USER:pass"`), plus curl's `-E`/`--cert file:pass` and `--pass`/`--proxy-pass`; the command word may be `\curl` or `"curl"` where a command starts, and inside `` `…` `` or `$(…)`; `-p VALUE`, `-pVALUE`, `-p=VALUE`, `--password[=]VALUE` after the `login` (or `registry login`) subcommand of `docker`/`podman`/`nerdctl`/`buildah`/`skopeo`/`helm`/`oras`, after any global options (so `docker exec -it login psql -p 5432` and `docker run --name login -p 8080:80` stay); `sshpass -p`, `http`/`xh -a user:pass`, `mysqladmin … password VALUE`, `htpasswd -b … USER VALUE`; Wi-Fi (KAN-157): nmcli's `password VALUE`, `wifi-sec.psk VALUE`, `802-1x.password VALUE`, `wifi-sec.wep-key0 VALUE` (a property after `-g`/`-f` is a field to print, and nmcli's own words such as `connection` are never learned), `wpa_passphrase SSID VALUE`, `wpa_cli set_network N psk '"VALUE"'` and `password N VALUE`, also typed at wpa_cli's own `>` prompt. A flag counts only as an argument of its own command, up to the next `;` `&&` `\|\|` `\|` `&` or line break, so `docker exec -u root:root web curl …`, `docker login x && docker run -p 8080:80`, `mkdir -p`, `ssh -p` stay; a `\`-continued line is one command, and so is a quoted value that runs over several lines (`curl -d '{…}' -u …`, up to 8 KB). Example values (`password`, `passwd`, `pass`, `secret`, `changeme`, …) are not learned, so `curl -u user:password` from a man page doesn't rewrite every later "password". | `<PASSWORD_n>`, and `<USER_n>` for a non-generic user in `user:pass` | `curl -u <USER_1>:<PASSWORD_1> https://…` |
| **Secrets shown in full-screen programs** (KAN-146) | Output on the alternate screen (vim, less, htop, anything that sends `ESC[?1049h`, `?1047h` or `?47h`) is rendered with a terminal emulator ([pyte](https://pypi.org/project/pyte/)). Each screen cell remembers the raw output offset that drew it, the screen is scanned with the same rules after every event that changed it, and each finding is mapped back to the offsets of its cells. | Same kinds as above | `DB_PASSWORD=<PASSWORD_1>` in vim, even when vim drew the value in three pieces |
| **Wi-Fi keys printed on their own** (KAN-157) | The first line that shows anything after `security find-generic-password … -w` (macOS keychain) or `nmcli … -g …psk …` (bash and zsh print a carriage return or an empty line first), and netsh's `Key Content : VALUE`, unless it reads as an error or a setting. In text with no keystrokes (the router's prompts), a key echoed after a `Network key:`, `Wi-Fi key …:`, `Wireless key:` or `WLAN key:` prompt; `Security key:` is left to the keystrokes, because netsh prints `Security key : Present`. | `<PASSWORD_n>` | `Key Content            : <PASSWORD_1>` |
| **High-randomness strings** | Tokens of 20+ characters that mix upper case, lower case and digits, with Shannon entropy ≥ 3.9 bits/char (≥ 4.2 when 32+ chars long). This catches secrets in formats we don't recognise. | `<SECRET_n>` | |
| **IP addresses** | IPv4 and IPv6, validated with Python's `ipaddress`. | `<IP_n>` | `ping <IP_1>` |
| **Hostnames** | FQDNs ending in a common or internal TLD (`.com .io .net … .internal .lan .corp .local .svc`), plus the host in `user@host` (shell prompts, ssh, e-mail). | `<HOST_n>` | `ssh <USER_1>@<HOST_1>` |
| **Usernames** | `user@host`, the user part of e-mail addresses and connection strings, and home directories (`/home/x`, `/Users/x`, `C:\Users\x`). | `<USER_n>` | `/home/<USER_1>/clients/…` |
| **Paths** | Paths are kept, because they are what a learner needs to see (`/etc/nginx/sites-available/default`). The personal parts inside them (the username, and customer or project names) are scrubbed. | as above | |
| **Extra terms** | Names passed with `--term` (customer names, project code names) are replaced wherever they appear, ignoring case. | `<NAME_n>` | `/clients/<NAME_1>` |

**Learn once, replace everywhere.** Once a value is found anywhere in a recording (for example a password at a prompt, or a username in the prompt), every other literal occurrence of it is replaced too. That covers the output and input streams, the title and the markers. It catches `echo $PASSWORD` output, the window title escape code, and usernames echoed back by the terminal. Values shorter than 3 characters are not spread this way.

**Not covered by the inline rule** (still leaks unless another rule catches the value): unquoted SQL values (Oracle `IDENTIFIED BY pw`), a password piped into `--password-stdin` (`echo pw | docker login …`), commands nested inside a quoted string other than SQL (`sh -c "curl -u …"`, `bash -c`, `ssh host "…"`, `docker exec … sh -c`, `watch "…"`, `eval "…"`, `alias x='…'`, `make VAR='-u …'`, `echo "$(curl -u …)"`), shell variables and command substitutions that expand to a password, a multi-line quoted value longer than 8 KB (or that starts within 8 KB of another unclosed quote), and tools not listed above.

**The model router** (`runtime/model_router/scrub.py`) runs this scrubber and also redacts `PASSWORD '…'`, `PASSPHRASE '…'` and `IDENTIFIED BY '…'` outside any SQL statement (prose, comments, `gpg --passphrase`), keeping values under 4 characters and common words such as `'reset'`: text sent to a model gets the stricter rule.

### Deliberately kept (and why)

| Kept | Reason |
|---|---|
| `127.0.0.0/8`, `::1`, `0.0.0.0`, `::`, netmasks like `255.255.255.0` | Generic. A learner needs them to understand networking commands. |
| Public infrastructure domains (`github.com`, `ubuntu.com`, `docker.io`, `pypi.org`, `example.com`, … full list in `detect.py`) | They say what tool was used and identify nobody. |
| Generic system users (`root`, `git`, `ubuntu`, `postgres`, `www-data`, …) | Same reason. |
| Pure hex strings (git SHAs, image digests, container IDs, UUIDs) | Very common in sessions and needed to follow them. Hex secrets usually sit behind a keyword (`token=…`), and the keyword rule catches those. |
| File paths with no personal parts | They are what the session teaches. |

## 3. Placeholders and consistency

* The format is `<KIND_n>`, numbered per kind in order of first appearance: `<PASSWORD_1>`, `<IP_2>`.
* The same original value gets the same placeholder everywhere in the recording (output, input, title, markers, and later its diffs).
* The value→placeholder map exists **only in memory** while one recording is processed. It is never written, logged or returned by the CLI.
* Numbering is **per recording**. The same IP in two recordings may get different numbers (see open question 7.3).
* A secret split across events (keystrokes arrive one per event; output chunks break anywhere) is detected on the joined stream. The placeholder goes into the event where the secret started, and the rest is removed from the following events. **Timestamps never change**, so playback timing, which the mentors care about, is preserved.
* **Hidden input is collapsed.** A secret typed at a no-echo prompt (password, passphrase, OTP) keeps only two input events: the placeholder, in the event of its first keystroke, and Enter. The emptied keystroke events are dropped, so the recording does not reveal how long the password is or how it was typed. For asciicast v3 (relative times) a dropped event's interval moves to the next event, so playback length is unchanged.
* **Everything stored is scrubbed**, not only what is shown: every string in the header at any depth, list items included (title, command, `env`, theme, provenance, unknown keys), markers, and OSC payloads (window titles, hyperlinks, clipboard writes) inside the output. A header value under a secret-looking key is replaced whole, and so is every string anywhere below such a key (`env.DB_PASSWORD`, every item of `"password": [...]`, `"password": [{"value": ...}]`).
* **Quoted values are taken whole**: `DB_PASSWORD="correct horse battery staple"` becomes `DB_PASSWORD="<PASSWORD_1>"`, never `<PASSWORD_1> horse battery staple`. A quoted value may span lines (up to 512 characters); an unclosed quote falls back to the unquoted rule, so it can't swallow the rest of the output.
* **Full-screen secrets drawn in pieces** (KAN-146): the placeholder goes where the value starts on screen the last time it was seen whole (so a re-render shows it after its key) and the other pieces are removed, the escape codes around them stay. Window resizes (`r` events) are applied to the emulator at the point in the output where they happened, so a program redrawn for a wider window is rendered at its real width. A secret seen growing (a key paged in line by line, a value typed key by key) is one value with one placeholder, and only that full value is learned and spread, not the prefixes seen on the way. A value that wraps at the right edge is found too: rows that fill the last column and run on into the next row are also read joined, whatever order the rows were drawn in (`less` scrolling back with `ESC M`, a program writing CRLF at the edge), also behind a blank number gutter as wide as the one above (vim `:set number`) or a showbreak marker such as `> ` or `↪ `. Unless the terminal wrapped the row itself (the next raw character drew the next row), the part on the next row must look like the rest of a value (no `:` `,` `;` quotes or brackets), and the value on the full row alone is learned as well; so a full row followed by an unrelated line (`less -S`, a table) keeps that line (`Status:ok`), and the value is still replaced elsewhere. Characters drawn in the same run as a secret and then drawn over (hidden, but still in the file) are removed with it, and so are earlier draws of the secret's cells (a value drawn before its key, then the whole line redrawn): the same character drawn in that cell before, and any run of 4 or more characters shared with the value. A re-scrub ignores a placeholder next to a key or to the visible rest of another placeholder, so it finds nothing new (the reviewer's overdraw fuzzer, 300 cases: no piece left, every re-scrub a no-op; over 2,000 cases 3 re-scrubs still differ, when a filler drawn later sits after the emptied `KEY=` with spaces between). Cells shifted by insert/delete-character codes (readline and `screen` editing a typed line in the middle) keep their raw offsets since KAN-159. If a finding still can't be mapped back exactly (a cell never drawn, or pyte not installed), the whole full-screen segment's text is replaced by one `<SCREEN_n>` and the escape codes are kept; the values seen on it are still learned, one per secret (findings on the same cells are one secret only when one value contains the other or misses at most two letters of it, so two different secrets shown on the same cells are both learned), so `hunting season` stays when `hunt3r…` was typed. Losing a vim screen is better than leaking a key.
* **Re-scrubbing is a no-op.** Placeholders already in a recording keep their numbers, a placeholder is never mistaken for a prompt or a secret, the `redaction` counts are kept, and anything new is numbered after the existing placeholders.

## 4. Metadata written into each recording

The scrubbed `.cast` header gets:

```json
"provenance": {"source": "julia-laptop", "consent": "recorded-by-owner", "license": "CC-BY-SA-4.0"},
"redaction": {"version": "scrub-0.7.0", "replaced": {"IP": 3, "PASSWORD": 1, "USER": 2}}
```

`replaced` holds counts of distinct values only. A recording with no `redaction` block has **not** been scrubbed and must not be stored or used. Bump `REDACTION_VERSION` whenever detection changes, so we know which recordings to re-scrub.

## 5. Acceptance test: planted-secret test set

[`capture/scrubbing/planted_set.py`](../capture/scrubbing/planted_set.py) builds **15 synthetic recordings** that look like real sessions: coloured prompts with window titles, keystroke-by-keystroke input with echo, no-echo password prompts, and output split across events. **84 fake values** (secrets and identifiers) are planted in them. One recording, `hard_negatives`, contains only things that must **not** be scrubbed. The secrets are random values generated at test time from a fixed seed, so nothing secret-shaped is committed to the repo.

| Recording | What is planted |
|---|---|
| `sudo_password` | sudo password (no echo), prompt user/host |
| `ssh_and_mysql` | ssh password, mysql prompt password, inline `mysqldump -p…`, remote user/host, IP |
| `exported_tokens` | GitHub, AWS key ID + secret, OpenAI-style key; typed, echoed, then printed split over 4–7 events |
| `connection_strings` | Postgres and Redis URLs typed and inside a `.env` |
| `private_key` | OpenSSH private key printed with `cat`, split across events |
| `http_auth` | Bearer JWT in curl, `access_token` in JSON, e-mail address, internal API host |
| `network` | IPv4, IPv6 link-local, broadcast, internal k8s node hostname |
| `git_https_prompts` | git credential username (echoed) and password (hidden) |
| `home_paths_and_terms` | usernames in Linux, macOS and Windows home paths; a customer name passed as an extra term |
| `inline_credentials` | SQL `ALTER USER … WITH PASSWORD`, `CREATE ROLE … PASSWORD`, MySQL `IDENTIFIED BY` (typed and in a query log), `IDENTIFIED WITH caching_sha2_password BY`, `SET PASSWORD FOR … =`, `curl -u`, `-ksSu` and `--user user:pass`, `docker login -p VALUE` and `-pVALUE`, `podman login -p` |
| `vim_env` | a password in a `.env` file shown in vim, drawn in three pieces with cursor moves |
| `less_pem` | a private key paged with `less`, each line drawn right half first |
| `htop_token` | a GitHub token in a process list, redrawn in four pieces out of order with other cells updated in between |
| `wifi_keys` | a Wi-Fi password passed to `nmcli … password`, one typed at a `Wi-Fi key for HomeNet:` prompt (echoed), one typed at the shell itself and answered `command not found`, a sudo password, the same key again as `psk=` in an `.nmconnection` file; kept: `gti status` and `pyhton` answered `command not found`, a connection UUID (KAN-157) |
| `hard_negatives` | git SHAs, sha256 digest, UUID, kernel and package versions, pod names, `0.0.0.0:80`, `localhost`, GitHub URL, `PasswordAuthentication no`, `DB_PASSWORD=$(…)`, `/etc/passwd` lines, `mkdir -p`/`cp -p`/`ssh -p`, `curl -u admin` with no password, `docker login --password-stdin`, `PASSWORD NULL`, `PASSWORD_REUSE_TIME`, `-u uid:gid` / `-p` of another command on a curl or `login` line (`docker exec -u root:root web curl`, `docker login …; ssh -p 2222`, `… && docker run -p`, `helm registry login …; mkdir -p`), `ls -ld /root` output, `grep "password 'reset'"` and other SQL-like prose, a container named `login` (`docker exec -it login psql -p 5432`), `curl -u user:password` from the docs followed by `Changing password for user.`, a vim screen of an nginx config with no secrets |

**Pass criteria** (`pytest`, all must hold for every recording):

| | Criterion |
|---|---|
| A1 | No planted value appears anywhere in the output: events, header or markers, raw or with ANSI codes stripped. This covers "never shows up in storage, prompts, logs or search", since everything downstream reads from this file. |
| A2 | No 8-character fragment of a planted secret survives (no partial leaks). |
| A3 | Each planted value maps to one placeholder of the expected kind, and that placeholder appears at least as many times as the value did. |
| A4 | Every "keep" string is still there (no over-scrubbing of what learners need). |
| A5 | The written metadata contains no original values, and provenance is recorded. |
| A6 | Codes and timestamps are unchanged; the only events removed are the keystrokes of a secret typed at a no-echo prompt (section 3). |
| A7 | `hard_negatives` comes out byte-for-byte unchanged, with zero replacements. |

**Current result:** all pass. Recall is 84/84 (100%) with 0 false positives on the hard-negative set. The same set was also regenerated with 300 different seeds (4,500 recordings, 27 Nov 2026): 0 leaks and 0 over-scrubbed strings. Of the mentors' 46 recordings (29 raw, 12 that exist only as Parser 0 XML, 5 GNU sessions), 42 import with both versions, and on those scrub-0.6.0 stores the same commands and the same placeholder counts as 0.5.0: none of them has a password typed at the shell. The other 4 are XML-only and fail the same way in both versions (pyte raises `TypeError` on a cursor sequence, in our copies with ESC restored). These numbers measure the syntax listed in section 2 and planted here, not every way a credential can be typed: see "Not covered by the inline rule" above.

```
pip install -r capture/requirements.txt              # pytest, and pyte for full-screen programs
python -m pytest capture/scrubbing                     # unit, regression and acceptance tests
python -m capture.scrubbing.planted_set /tmp/planted   # write the set to disk to inspect it or test another tool
```

When we find a new kind of leak, we add it to the planted set first and then fix the detector.

## 6. Known limitations

1. **Input is only scrubbed if it was recorded.** asciinema records keystrokes only with `--stdin` (v2) or input capture on (v3). Without it, passwords typed with echo off never reach the file, so there is nothing to scrub. Live capture (1.1.9) should record input, because typed passwords are a top risk.
2. **Full-screen programs** (vim, htop, less) are rendered and scanned since KAN-146 (section 2). What's left: only the alternate screen is rendered, so a program that draws with cursor moves on the normal screen (some prompts, progress bars) is still scanned as a stream. A secret drawn and erased within one event is never on screen at an event boundary. **Keystrokes are not covered by the screen pass**: a value typed into vim in pieces (two inserts, or a typo fixed with backspace) is scrubbed on screen, but its `i` (input) events are scanned only as one contiguous stream, so the pieces can stay raw there. A value wrapped across rows on the normal screen (not the alternate screen) is also not joined, nor one wrapped at a pane edge that is not the last column (vim `:vsplit`, tmux panes), nor one behind a gutter other than blank numbers or a showbreak marker (signs, fold columns). A wrapped value whose next-row part holds `:` `,` `;`, a quote or a bracket is joined only when the terminal wrapped it itself. Rendering costs about 1.4 s per 1,000 redraw events of a 120×32 screen; the live daemon renders a finished segment once, but an open vim session is re-rendered on each re-scrub.
3. **Secrets with no structure.** A plain password passed as an argument with no keyword and no prompt (`./deploy summer2024`, `echo summer2024`) is not detected. Typing it at a prompt is caught, and so is typing it alone at the shell (KAN-157), except when it is a known command name, one edit from one, or a plain lower-case word the session also uses somewhere the other rules don't hide. Typed alone at the shell, it also stays when: the line was edited with arrow keys (neither the echo nor the keystrokes then read as the word); it holds a character the shell acts on (`!`, `;`, `$`, a space, zsh's `*`), so the shell answers with another error; it was typed at fish, which repeats the line under its error; or it was typed at PowerShell, whose "is not recognized" answer isn't read. A key typed after `wpa_passphrase SSID >> file` with echo on is not caught either.
4. **Hostnames with uncommon TLDs**, and single-label hostnames that appear only outside `user@host`, are not detected unless they were already learned from a prompt.
5. **Four-part version numbers** (`4.15.0.142`) are scrubbed as IPs. This is a safe-side false positive.
6. **Base64 data printed in output** (certificates, `kubectl get secret -o yaml`) is replaced as `<SECRET_n>`. That is correct for secrets but also hides public certificates.

## 7. Decisions for the team to agree (KAN-33 "done when: agreed")

1. **Private IP ranges** (10/8, 172.16/12, 192.168/16): these are scrubbed now. They reveal network layout, but they also teach subnetting. Proposal: keep scrubbing them, since structure such as `/24` is kept.
2. **Public-domain allowlist**: is the list in `detect.py` right? Should the mentors' own domains (wire.com, copyleft.ai) be kept?
3. **Consistency across recordings**: right now it is per recording. If the Q&A and benchmark work needs "the same host across sessions", we switch to a keyed HMAC (`<HOST_7f3a>`), with the key held only on the capture machine.
4. **Extra terms**: who keeps the customer/project name list for Julia's recordings, and where does it live (outside the repo)?
5. **Provenance values**: agree on the allowed values for `consent` and `license`.
