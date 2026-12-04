"""Unit tests for the scrubber's building blocks."""

from __future__ import annotations

import json

from capture.scrubbing import PlaceholderMap, Recording, Scrubber, read_cast, scrub_cast_text, scrub_recording
from capture.scrubbing.cast import typed_value
from capture.scrubbing.detect import detect_ips, looks_random, strip_controls


def _cast(*events) -> str:
    header = {"version": 2, "width": 80, "height": 24}
    return "\n".join(json.dumps(x) for x in [header, *[[i * 0.1, c, d] for i, (c, d) in enumerate(events)]]) + "\n"


def test_same_value_same_placeholder():
    m = PlaceholderMap()
    assert m.get("IP", "10.1.1.1") == "<IP_1>"
    assert m.get("IP", "10.1.1.2") == "<IP_2>"
    assert m.get("IP", "10.1.1.1") == "<IP_1>"
    assert m.counts() == {"IP": 2}


def test_scrub_text_keeps_structure():
    out = Scrubber().scrub_text("ping 10.9.8.7 && ssh ops@10.9.8.7")
    assert out == "ping <IP_1> && ssh <USER_1>@<IP_1>"


def test_mapping_shared_across_texts():
    s = Scrubber()
    a, b = s.scrub_texts(["host 10.2.2.2 up", "connect to 10.2.2.2"])
    assert a == "host <IP_1> up" and b == "connect to <IP_1>"


def test_strip_controls_index_maps_back():
    raw = "\x1b[01;32mab\x1b[0mc"
    clean, idx = strip_controls(raw)
    assert clean == "abc"
    assert [raw[i] for i in idx] == list("abc")


def test_secret_inside_colour_codes_is_found():
    out = Scrubber().scrub_text("\x1b[32m10.0.\x1b[0m0.9 ok")
    assert "10.0." not in out and "0.9 ok" not in out.replace("<IP_1>", "")


def test_secret_split_across_events():
    text = _cast(("o", "token=Ab3dE"), ("o", "fGh1jKlm"), ("o", "Np\r\nok\r\n"))
    rec = read_cast(scrub_cast_text(text))
    data = [e[2] for e in rec.events]
    assert data[0] == "token=<SECRET_1>"
    assert data[1] == ""
    assert data[2] == "\r\nok\r\n"


def test_backspaces_in_typed_password():
    assert typed_value("hunx\x7fter2") == "hunter2"
    assert typed_value("\x1b[Dab") == "ab"


def test_password_prompt_capture_and_reuse():
    text = _cast(("o", "Password: "), ("i", "s"), ("i", "3"), ("i", "cr"), ("i", "et9\r"),
                 ("o", "\r\n$ "), ("o", "echo s3cret9\r\ns3cret9\r\n"))
    rec, s = scrub_recording(read_cast(text))
    joined = "".join(e[2] for e in rec.events)
    assert "s3cret9" not in joined
    assert s.map.lookup("s3cret9") == "<PASSWORD_1>"
    # the emptied keystroke events are dropped: the password's length is not kept
    assert [e[2] for e in rec.events[1:3]] == ["<PASSWORD_1>", "\r"]
    assert len(rec.events) == len(read_cast(text).events) - 2


def test_input_without_prompt_not_captured():
    rec, s = scrub_recording(read_cast(_cast(("o", "$ "), ("i", "ls -la\r"))))
    assert s.map.counts() == {}


def test_header_title_and_markers_scrubbed():
    text = _cast(("o", "x"), ("m", "fixed 10.3.3.3"))
    obj = [json.loads(l) for l in text.splitlines()]
    obj[0]["title"] = "debug on 10.3.3.3"
    rec = read_cast(scrub_cast_text("\n".join(json.dumps(o) for o in obj)))
    assert rec.header["title"] == "debug on <IP_1>"
    assert rec.events[1][2] == "fixed <IP_1>"


def test_ips_allowlist():
    vals = [f.value for f in detect_ips("127.0.0.1 0.0.0.0 255.255.0.0 ::1 10.0.0.1 2001:db8::5 12:30:45")]
    assert vals == ["10.0.0.1", "2001:db8::5"]


def test_entropy_heuristic():
    assert looks_random("q8ZrT2vLx9WmA4kPf7Bn")
    assert not looks_random("e83c5163316f89bfbde7d9ab23ca2e25604af290")  # git sha
    assert not looks_random("MyApplicationService")  # no digit, low entropy
    assert not looks_random("/usr/lib/Python3/site-packages")


def test_v3_header_accepted():
    text = '{"version": 3, "term": {"cols": 80, "rows": 24}}\n[0.1, "o", "ip 10.4.4.4"]\n'
    assert "<IP_1>" in scrub_cast_text(text)


# --- audit regressions (F01-F03, F13-F15) ------------------------------------


def test_quoted_password_with_spaces_is_removed_whole():
    for text in ('DB_PASSWORD="correct horse battery staple"', "export DB_PASSWORD='correct horse battery staple'",
                 '{"password": "correct horse battery staple"}', 'mysql --password "correct horse battery staple"'):
        out = Scrubber().scrub_text(text)
        assert "<PASSWORD_1>" in out
        for word in ("correct", "horse", "battery", "staple"):
            assert word not in out, (text, out)


def test_quoted_value_does_not_teach_its_first_word():
    out = Scrubber().scrub_text('password="correct horse battery staple"\nthe correct answer')
    assert out.endswith("the correct answer")


def test_header_environment_and_provenance_are_scrubbed():
    h = {"version": 2, "width": 80, "height": 24, "env": {"DB_PASSWORD": "audit-header-password", "SHELL": "/bin/bash"},
         "provenance": {"note": "laptop of alice@corp-box.internal"}, "custom": ["ssh ops@10.9.9.9"]}
    text = json.dumps(h) + "\n" + json.dumps([0.1, "o", "ok"]) + "\n"
    out = scrub_cast_text(text, source="alice@corp-box.internal")
    for leaked in ("audit-header-password", "10.9.9.9", "corp-box.internal", "alice"):
        assert leaked not in out
    assert '"SHELL": "/bin/bash"' in out


def test_secret_only_in_osc_title_is_removed():
    for osc in ("\x1b]0;DB_PASSWORD=audit-window-password\x07ok", "\x1b]2;token: ghp_" + "a" * 36 + "\x1b\\ok",
                "\x1b]8;;https://user:audit-link-password@db.example.org/\x07link\x1b]8;;\x07"):
        out = scrub_cast_text(_cast(("o", osc)))
        assert "audit-" not in out and "ghp_aaaa" not in out, out


def test_osc_split_across_events():
    out = scrub_cast_text(_cast(("o", "\x1b]0;DB_PASS"), ("o", "WORD=audit-split-pw\x07"), ("o", "$ ")))
    assert "audit-split" not in out and "split-pw" not in out


def test_rescrub_is_a_no_op():
    from capture.scrubbing.planted_set import build_cases

    for case in build_cases():
        once = scrub_cast_text(case.cast, extra_terms=case.extra_terms, source="t", consent="c", license="l")
        twice = scrub_cast_text(once, extra_terms=case.extra_terms, source="t", consent="c", license="l")
        a, b = read_cast(once), read_cast(twice)
        assert b.events == a.events, case.name
        assert b.header == a.header, case.name


def test_scrubbing_later_text_continues_numbering():
    once = scrub_cast_text(_cast(("o", "ping 10.1.1.1\r\n")))
    again = scrub_cast_text(once + json.dumps([9, "o", "ping 10.2.2.2"]) + "\n")
    assert "<IP_1>" in again and "<IP_2>" in again
    assert read_cast(again).header["redaction"]["replaced"] == {"IP": 2}


def test_hidden_password_does_not_reveal_character_count():
    keys = [("i", ch) for ch in "correct horse battery"] + [("i", "\r")]
    rec, _ = scrub_recording(read_cast(_cast(("o", "Password: "), *keys, ("o", "\r\nok\r\n"))))
    assert [e[2] for e in rec.events if e[1] == "i"] == ["<PASSWORD_1>", "\r"]


def test_hidden_password_v3_keeps_playback_length():
    events = [[0.5, "o", "Password: "]] + [[0.1, "i", ch] for ch in "hunter22"] + [[0.1, "i", "\r"], [1.0, "o", "ok"]]
    text = "\n".join(json.dumps(x) for x in [{"version": 3, "term": {"cols": 80, "rows": 24}}, *events]) + "\n"
    rec = read_cast(scrub_cast_text(text))
    assert round(sum(e[0] for e in rec.events), 6) == round(sum(e[0] for e in events), 6)
    assert [e[2] for e in rec.events if e[1] == "i"] == ["<PASSWORD_1>", "\r"]


def test_learned_username_inside_hyphenated_name():
    out = Scrubber().scrub_texts(["alice@devbox:~$ curl api", '{"login": "alice-dev"}'])
    assert "alice" not in "".join(out)


# -- second review (F01, F02) --------------------------------------------------------


def test_quoted_secret_with_a_line_break_is_replaced_whole():
    out = scrub_cast_text(_cast(("o", 'DB_PASSWORD="fakeFirstWord\nfakeSecretSuffix" ok\r\n')))
    assert "fakeFirstWord" not in out and "fakeSecretSuffix" not in out and "<PASSWORD_1>" in out


def test_unclosed_quote_does_not_swallow_the_rest():
    out = scrub_cast_text(_cast(("o", 'DB_PASSWORD="fakeOpenValue\r\n' + "plain line\r\n" * 200)))
    assert "fakeOpenValue" not in out and out.count("plain line") == 200


def test_secrets_in_header_lists_are_replaced():
    header = {"version": 2, "provenance": {"password": ["fakeSensitiveMarker123", "fakeOther456"]},
              "env": {"TOKENS": [{"note": "x"}]}, "tags": ["demo"]}
    text = json.dumps(header) + "\n" + json.dumps([0.1, "o", "ok"]) + "\n"
    rec = read_cast(scrub_cast_text(text))
    assert "fakeSensitive" not in json.dumps(rec.header) and "fakeOther" not in json.dumps(rec.header)
    assert rec.header["tags"] == ["demo"] and rec.header["version"] == 2


def test_secrets_nested_in_objects_under_a_secret_key_are_replaced():
    """F02 (round 3): a secret key is inherited by everything below it, dicts included."""
    header = {"version": 2, "provenance": {"password": [{"value": "fakeSensitiveMarker123"}],
                                           "token": {"current": {"v": "fakeTokenMarker456"}}},
              "env": {"HOME": "/home/x"}}
    text = json.dumps(header) + "\n" + json.dumps([0.1, "o", "ok"]) + "\n"
    out = json.dumps(read_cast(scrub_cast_text(text)).header)
    assert "fakeSensitiveMarker123" not in out and "fakeTokenMarker456" not in out


# KAN-145: credentials passed inline, with no key=value shape --------------

def test_sql_password_literals():
    s = Scrubber()
    assert s.scrub_text("ALTER USER bob WITH PASSWORD 'Hunter2xyz';") == "ALTER USER bob WITH PASSWORD '<PASSWORD_1>';"
    assert s.scrub_text("GRANT ALL ON *.* TO 'u'@'%' IDENTIFIED BY \"two words here\";").endswith(
        'IDENTIFIED BY "<PASSWORD_2>";')


def test_sql_password_settings_are_kept():
    s = Scrubber()
    for text in ("ALTER USER bob PASSWORD NULL;", "SET GLOBAL PASSWORD_REUSE_TIME = 90;", "CREATE ROLE r PASSWORD '$1';"):
        assert s.scrub_text(text) == text


def test_curl_user_and_password():
    client = "cu" + "rl"  # split so a Gitleaks rule doesn't flag these fake user:password pairs
    s = Scrubber()
    assert s.scrub_text(f"{client} -u ci-bot:Sup3rSecret https://example.com/x") == \
        f"{client} -u <USER_1>:<PASSWORD_1> https://example.com/x"
    assert s.scrub_text(f"{client} --user 'admin:Tr0ub4dor3' https://example.com") == \
        f"{client} --user 'admin:<PASSWORD_2>' https://example.com"
    assert s.scrub_text(f"{client} -u admin https://example.com") == f"{client} -u admin https://example.com"


def test_dash_p_only_on_registry_login_lines():
    s = Scrubber()
    assert s.scrub_text("docker login -u bob -p Hunter2xyz ghcr.io") == "docker login -u bob -p <PASSWORD_1> ghcr.io"
    for text in ("mkdir -p build/out", "ssh -p 2222 git@github.com", "docker run -p 8080:80 nginx",
                 "docker login --password-stdin ghcr.io"):
        assert s.scrub_text(text) == text


# Review round 5, N8: a -u / -p flag counts only as an argument of its own command
# (curl, <registry> login), up to the next ; && || |. Fake values only.
_CLIENT = "cu" + "rl"  # split so a Gitleaks rule doesn't flag the fake user:password pairs


def test_flags_of_other_commands_are_not_learned_or_spread():
    rec = read_cast(_cast(
        ("o", "$ "),
        ("o", f"docker exec -u root:root web {_CLIENT} -s localhost:8080/health\r\n"),  # router-exempt: scrubber test fixture, not a model call
        ("o", "ok\r\n$ "),
        ("o", "docker login ghcr.io && docker run -p 8080:80 nginx\r\n"),
        ("o", "Login Succeeded\r\n$ "),
        ("o", "ls -ld /root && ss -ltn | grep 8080\r\n"),
        ("o", "drwx------ 2 root root 4096 /root\r\nLISTEN 0 4096 0.0.0.0:8080\r\n$ "),
    ))
    clean, _ = scrub_recording(rec)
    assert [e[2] for e in clean.events] == [e[2] for e in rec.events]
    assert clean.header["redaction"]["replaced"] == {}


def test_inline_rule_false_positives_from_review_are_kept():
    for text in (
        "docker login ghcr.io; ssh -p 2222 git@github.com",
        "helm registry login ghcr.io; mkdir -p build/out",
        "docker login ghcr.io -u bob; cp -p logs logs.bak",
        "docker login ghcr.io && docker run -p 8080 nginx",
        f'docker run -u app:staff img sh -c "{_CLIENT} -s localhost/health"',
        f"docker run -u 1000:1000 alpine {_CLIENT} https://example.com",
        f"sudo -u deploy {_CLIENT} https://example.com",
        f"{_CLIENT} -s http://localhost:8080 | sort -u",  # router-exempt: scrubber test fixture, not a model call
        f"{_CLIENT} -o out.tar.gz https://example.com/a:b",
        f'{_CLIENT} -d "-u bob:fakePw7731" https://example.com',
        "sshpass -f pwfile ssh -p 2222 git@github.com",
        "grep -n \"password 'reset'\" app.log",
        "echo \"Forgot password 'help' link\"",
        "SELECT 'PASSWORD ' || name FROM t;",
    ):
        assert Scrubber().scrub_text(text) == text, text


# Review round 5, N9: common spellings of the credentials KAN-145 covers.

def test_curl_option_clusters_quotes_and_continued_lines():
    cases = {
        f"{_CLIENT} -su bob:fakePw7731 https://example.com": f"{_CLIENT} -su <USER_1>:<PASSWORD_1> https://example.com",
        f"{_CLIENT} -ksSu bob:fakePw7731 https://example.com": f"{_CLIENT} -ksSu <USER_1>:<PASSWORD_1> https://example.com",
        f"{_CLIENT} -sSubob:fakePw7731 https://example.com": f"{_CLIENT} -sSu<USER_1>:<PASSWORD_1> https://example.com",
        f"{_CLIENT} -u 'bob:fakePw7731 extra' https://example.com":
            f"{_CLIENT} -u '<USER_1>:<PASSWORD_1>' https://example.com",
        f"{_CLIENT} -u bob:'fakePw7731' https://example.com": f"{_CLIENT} -u <USER_1>:'<PASSWORD_1>' https://example.com",
        f"{_CLIENT} https://example.com \\\n  -u bob:fakePw7731": f"{_CLIENT} https://example.com \\\n  -u <USER_1>:<PASSWORD_1>",
        # echoed output ends lines with \r\n and shows a "> " continuation prompt; typed input ends them with \r
        f"{_CLIENT} https://example.com \\\r\n> -u bob:fakePw7731\r\n":
            f"{_CLIENT} https://example.com \\\r\n> -u <USER_1>:<PASSWORD_1>\r\n",
        f"{_CLIENT} https://example.com \\\r-u bob:fakePw7731\r": f"{_CLIENT} https://example.com \\\r-u <USER_1>:<PASSWORD_1>\r",
        # -o takes a value, so the u in -ou is not curl's -u
        f"{_CLIENT} -ou bob:fakePw7731 https://example.com": f"{_CLIENT} -ou bob:fakePw7731 https://example.com",
    }
    for text, want in cases.items():
        assert Scrubber().scrub_text(text) == want, text


def test_registry_login_attached_quoted_and_continued_passwords():
    cases = {
        "docker login -u bob -pfakePw7731 ghcr.io": "docker login -u bob -p<PASSWORD_1> ghcr.io",
        'docker login -u bob -p "fakePw7731 two" ghcr.io': 'docker login -u bob -p "<PASSWORD_1>" ghcr.io',
        "docker login ghcr.io \\\n  -u bob \\\n  -p fakePw7731": "docker login ghcr.io \\\n  -u bob \\\n  -p <PASSWORD_1>",
        "docker login ghcr.io \\\r  -p fakePw7731\r": "docker login ghcr.io \\\r  -p <PASSWORD_1>\r",
    }
    for text, want in cases.items():
        assert Scrubber().scrub_text(text) == want, text


def test_sql_password_spellings():
    cases = {
        "ALTER USER 'bob'@'%' IDENTIFIED WITH mysql_native_password BY 'fakePw7731';":
            "ALTER USER 'bob'@'%' IDENTIFIED WITH mysql_native_password BY '<PASSWORD_1>';",
        "CREATE USER 'bob'@'%' IDENTIFIED WITH caching_sha2_password BY 'fakePw7731';":
            "CREATE USER 'bob'@'%' IDENTIFIED WITH caching_sha2_password BY '<PASSWORD_1>';",
        "SET PASSWORD FOR 'bob'@'%' = 'fakePw7731';": "SET PASSWORD FOR 'bob'@'%' = '<PASSWORD_1>';",
        "SET PASSWORD FOR 'bob'@'localhost' = PASSWORD('fakePw7731');":
            "SET PASSWORD FOR 'bob'@'localhost' = PASSWORD('<PASSWORD_1>');",
        "SET PASSWORD = 'fakePw7731';": "SET PASSWORD = '<PASSWORD_1>';",
        "ALTER USER bob PASSWORD 'it''sfakePw7731';": "ALTER USER bob PASSWORD '<PASSWORD_1>';",
        "ALTER USER bob WITH PASSWORD\n  'fakePw7731';": "ALTER USER bob WITH PASSWORD\n  '<PASSWORD_1>';",
        "CREATE USER 'bob'@'%' IDENTIFIED BY\n'fakePw7731';": "CREATE USER 'bob'@'%' IDENTIFIED BY\n'<PASSWORD_1>';",
        "ALTER USER bob WITH PASSWORD $$fakePw7731$$;": "ALTER USER bob WITH PASSWORD $$<PASSWORD_1>$$;",
        "ALTER ROLE bob PASSWORD $pw$fakePw7731$pw$;": "ALTER ROLE bob PASSWORD $pw$<PASSWORD_1>$pw$;",
    }
    for text, want in cases.items():
        assert Scrubber().scrub_text(text) == want, text


def test_other_inline_password_commands():
    cases = {
        "sshpass -p fakePw7731 ssh -p 2222 git@github.com": "sshpass -p <PASSWORD_1> ssh -p 2222 git@github.com",
        "http -a bob:fakePw7731 https://example.com": "http -a <USER_1>:<PASSWORD_1> https://example.com",
        "mysqladmin -u bob password fakePw7731": "mysqladmin -u bob password <PASSWORD_1>",
        "htpasswd -b /etc/nginx/.htpasswd bob fakePw7731": "htpasswd -b /etc/nginx/.htpasswd bob <PASSWORD_1>",
        "htpasswd -nbB bob fakePw7731": "htpasswd -nbB bob <PASSWORD_1>",
    }
    for text, want in cases.items():
        assert Scrubber().scrub_text(text) == want, text
    for text in ("htpasswd -c /etc/nginx/.htpasswd bob", "mysqladmin -u bob -p status", "http -a bob https://example.com"):
        assert Scrubber().scrub_text(text) == text


# Review round 6 (R6-scrub-5..8). Fake values only.

def test_command_hint_cost_is_linear_on_long_lines():
    """R6-scrub-5: a `tool ... login` hint was quadratic on one long line with many
    registry-tool words and no `login` (40,000 words took 70+ s). Generous bound for CI."""
    import time

    lines = [
        "docker " * 40000,
        ('{"image":"docker.io/library/app:1.0","pad":"' + "z" * 480 + '"},') * 2000,  # ~1 MB minified JSON
        (_CLIENT + " ") * 20000,
        ("docker login " * 10000) + "-p fakePw7731",
    ]
    for line in lines:
        start = time.perf_counter()
        Scrubber().scrub_text(line)
        assert time.perf_counter() - start < 10, line[:40]


def test_registry_p_counts_only_after_the_login_subcommand():
    """R6-scrub-6: a container or service named `login` is not the login subcommand."""
    for text in (
        "docker exec -it login psql -p 5432 -U app",
        "docker run -d --name login -p 8080:80 nginx",
        "docker compose run login -p 5432:5432",
        "helm install login ./chart -p prod-values",
        "podman run --rm login -p 9000",
    ):
        assert Scrubber().scrub_text(text) == text, text
    cases = {
        "docker --config /tmp/cfg login -u bob -p fakePw7731 ghcr.io":
            "docker --config /tmp/cfg login -u bob -p <PASSWORD_1> ghcr.io",
        "helm registry login ghcr.io -u bob -p fakePw7731": "helm registry login ghcr.io -u bob -p <PASSWORD_1>",
        "sudo docker -H tcp://h:2375 login -p fakePw7731 ghcr.io": "sudo docker -H tcp://h:2375 login -p <PASSWORD_1> ghcr.io",
    }
    for text, want in cases.items():
        assert Scrubber().scrub_text(text) == want, text


def test_example_passwords_are_not_learned_or_spread():
    """R6-scrub-6: `-u user:password` (docs, man pages) would turn every later
    "password" in the recording into a placeholder."""
    rec = read_cast(_cast(
        ("o", f"$ {_CLIENT} -u user:password https://example.com/api\r\n"),
        ("o", "401 Unauthorized\r\n$ docker exec -it login psql -p 5432 -U app\r\n"),
        ("o", "psql: connection to server on port 5432 failed\r\n$ passwd\r\n"),
        ("o", "Changing password for user.\r\n"),
    ))
    clean, _ = scrub_recording(rec)
    assert [e[2] for e in clean.events] == [e[2] for e in rec.events]
    assert clean.header["redaction"]["replaced"] == {}
    for text in (f"{_CLIENT} -u admin:changeme https://example.com", "docker login -u bob -p secret ghcr.io",
                 "sshpass -p password ssh host"):
        assert Scrubber().scrub_text(text) == text, text


def test_inline_credential_bypasses_from_round_6():
    """R6-scrub-8: forms that leaked the literal password."""
    m = "fakePw7731"
    cases = {
        f'{_CLIENT} -u "$USER:{m}" https://example.com': f'{_CLIENT} -u "$USER:<PASSWORD_1>" https://example.com',
        f'{_CLIENT} -u "${{API_USER}}:{m}" https://example.com':
            f'{_CLIENT} -u "${{API_USER}}:<PASSWORD_1>" https://example.com',
        f'{_CLIENT} -u "${{API_USER:-bob}}:{m}" https://example.com':
            f'{_CLIENT} -u "${{API_USER:-bob}}:<PASSWORD_1>" https://example.com',
        f'{_CLIENT} -u "$(whoami):{m}" https://example.com': f'{_CLIENT} -u "$(whoami):<PASSWORD_1>" https://example.com',
        f"{_CLIENT} -u $'bob:{m}' https://example.com": f"{_CLIENT} -u $'<USER_1>:<PASSWORD_1>' https://example.com",
        f'{_CLIENT} -u $"bob:{m}" https://example.com': f'{_CLIENT} -u $"<USER_1>:<PASSWORD_1>" https://example.com',
        f"\\{_CLIENT} -u bob:{m} https://example.com": f"\\{_CLIENT} -u <USER_1>:<PASSWORD_1> https://example.com",
        f'"{_CLIENT}" -u bob:{m} https://example.com': f'"{_CLIENT}" -u <USER_1>:<PASSWORD_1> https://example.com',
        f"sudo \\{_CLIENT} -u bob:{m} https://example.com": f"sudo \\{_CLIENT} -u <USER_1>:<PASSWORD_1> https://example.com",
        f"out=`{_CLIENT} -u bob:{m} https://example.com`": f"out=`{_CLIENT} -u <USER_1>:<PASSWORD_1> https://example.com`",
        f"{_CLIENT} -X POST -d '{{\n\"a\": 1\n}}' -u bob:{m} https://example.com":
            f"{_CLIENT} -X POST -d '{{\n\"a\": 1\n}}' -u <USER_1>:<PASSWORD_1> https://example.com",
        f"{_CLIENT} -E client.pem:{m} https://example.com": f"{_CLIENT} -E client.pem:<PASSWORD_1> https://example.com",
        f"{_CLIENT} --cert 'C:\\certs\\c.pem:{m}' https://example.com":
            f"{_CLIENT} --cert 'C:\\certs\\c.pem:<PASSWORD_1>' https://example.com",
        f"{_CLIENT} --key k.pem --pass {m} https://example.com": f"{_CLIENT} --key k.pem --pass <PASSWORD_1> https://example.com",
        f"gpg --batch --passphrase '{m}' -d backup.gpg": f"gpg --batch --passphrase '<PASSWORD_1>' -d backup.gpg",
        f"CREATE\nUSER bob PASSWORD '{m}';": "CREATE\nUSER bob PASSWORD '<PASSWORD_1>';",
        f"CREATE USER \"a;b\" PASSWORD '{m}';": "CREATE USER \"a;b\" PASSWORD '<PASSWORD_1>';",
        f"ALTER ROLE bob PASSWORD E'{m}';": "ALTER ROLE bob PASSWORD E'<PASSWORD_1>';",
    }
    for text, want in cases.items():
        out = Scrubber().scrub_text(text)
        assert out == want, text
        assert Scrubber().scrub_text(out) == out, text
    for text in (
        f'echo "{_CLIENT}" -u bob:{m}',  # a quoted word is a command only where a command starts
        f"{_CLIENT} -E client.pem https://example.com",
        f"{_CLIENT} -X POST -d 'it''s' https://example.com\nunrelated -u bob:{m}",
    ):
        assert Scrubber().scrub_text(text) == text, text


def test_nested_version_strings_are_scrubbed():
    """F02 (round 4): only the top-level asciicast ``version`` is exempt."""
    for prov in ({"password": {"version": "fakeSensitiveMarker123"}},
                 {"version": "DB_PASSWORD=fakeSensitiveMarker123"}):
        header = {"version": 2, "provenance": prov}
        text = json.dumps(header) + "\n" + json.dumps([0.1, "o", "ok"]) + "\n"
        rec = read_cast(scrub_cast_text(text))
        assert "fakeSensitiveMarker123" not in json.dumps(rec.header)
        assert rec.header["redaction"]["replaced"] != {}
        assert rec.header["version"] == 2


def test_a_top_level_string_version_is_scrubbed():
    """R6-scrub-3: asciicast's version is an integer; a string there is ordinary recorded text."""
    rec, _ = scrub_recording(Recording({"version": "DB_PASSWORD=fakeSensitiveMarker123"}, []))
    assert "fakeSensitiveMarker123" not in json.dumps(rec.header)
    assert rec.header["redaction"]["replaced"] != {}


# --- KAN-174: a random part of a URL path ------------------------------------

# Made up at run time and split, so no token-shaped literal sits in the repo.
_WEBHOOK_TOKEN = "Xq7" + "Lm2Pz9Rk4Vt8Wn3Bc6Hy5Js1"


def test_slack_webhook_url_loses_its_token_only():
    text = f"curl -X POST https://hooks.slack.com/services/T01ABCDEF/B02GHIJKL/{_WEBHOOK_TOKEN}"
    out = Scrubber().scrub_text(text)
    assert _WEBHOOK_TOKEN not in out
    assert "/services/T01ABCDEF/B02GHIJKL/<" in out  # the ids before the token stay readable


def test_long_random_path_part_on_another_host_is_scrubbed():
    text = f"curl https://api.example.org/v1/hooks/{_WEBHOOK_TOKEN}/run"
    out = Scrubber().scrub_text(text)
    assert _WEBHOOK_TOKEN not in out
    assert out.endswith("/v1/hooks/<SECRET_1>/run")


def test_paths_digests_and_shas_in_urls_are_kept():
    for text in (
        "/usr/local/lib/python3.12/site-packages/pip/_internal",
        "ls ~/.cache/huggingface/hub/models--Qwen--Qwen2.5",
        "ls ~/.cache/huggingface/hub/models--Qwen--Qwen2.5-Coder-1.5B-Instruct-GGUF/snapshots",
        "open https://github.com/pyturtle/autodocs/commit/e83c5163316f89bfbde7d9ab23ca2e25604af290",
        "docker pull python@sha256:4b2f3c9e8d7a6b5c4d3e2f1a0b9c8d7e6f5a4b3c2d1e0f9a8b7c6d5e4f3a2b1c",
    ):
        assert Scrubber().scrub_text(text) == text, text
