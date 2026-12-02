"""how_did_i_fix on imported recordings (KAN-165).

A .cast import records no exit statuses, so before this nothing in it was a mistake and `fix` never answered on the
README's own sample. A command that printed the error and was run again later without it now counts as fixed.
"""
from sessions.tools import SessionTools

ERROR = 'nginx: [emerg] invalid parameter "root"'
FAILED_OUTPUT = ('[sudo] password for <USER_1>:\nnginx: [emerg] invalid parameter "root" in '
                 '/etc/nginx/sites-enabled/default:3\nnginx: configuration file /etc/nginx/nginx.conf test failed')
OK_OUTPUT = 'nginx: the configuration file /etc/nginx/nginx.conf syntax is ok\nnginx: configuration file test is successful'


def imported(*steps, session="imp-1"):
    """Events as the adapter reads an untagged import: no exit status, no tags, no goal."""
    from sessions.events import Event
    return [Event(id=f"{session}-c{n}", session_id=session, ts=f"2025-10-09T08:53:{20 + n:02d}Z", kind="command",
                  goal_path=[], command=command, exit_code=None, output_tail=output, tags=list(tags))
            for n, (command, output, *tags) in enumerate(steps)]


def test_an_imported_failure_run_again_without_the_error_is_fixed():
    tools = SessionTools(imported(("cd /etc/nginx/sites-available", ""),
                                  ("sudo nginx -t", FAILED_OUTPUT),
                                  ("sudo sed -i 's/x$/x;/' default", ""),
                                  ("sudo nginx -t", OK_OUTPUT),
                                  ("sudo systemctl reload nginx", "")))
    fix = tools.how_did_i_fix(ERROR)
    assert fix is not None
    assert (fix.mistake.record_id, [s.record_id for s in fix.steps], fix.success.record_id) == \
        ("imp-1-c1", ["imp-1-c2"], "imp-1-c3")


def test_never_run_again_or_still_failing_is_not_a_fix():
    assert SessionTools(imported(("sudo nginx -t", FAILED_OUTPUT), ("vim default", ""))).how_did_i_fix(ERROR) is None
    still = imported(("sudo nginx -t", FAILED_OUTPUT), ("vim default", ""), ("sudo nginx -t", FAILED_OUTPUT))
    assert SessionTools(still).how_did_i_fix(ERROR) is None


def test_the_error_must_be_in_the_output_not_only_the_command_line():
    tools = SessionTools(imported(("grep -r emerg /var/log/nginx", ""), ("grep -r emerg /var/log/nginx", "")))
    assert tools.how_did_i_fix("grep emerg nginx") is None


def test_a_secret_tagged_rerun_is_never_returned():
    tools = SessionTools(imported(("sudo nginx -t", FAILED_OUTPUT), ("sudo nginx -t", OK_OUTPUT, "secret")))
    assert tools.how_did_i_fix(ERROR) is None


def test_the_cli_says_the_exit_status_was_not_recorded(tmp_path, capsys, monkeypatch):
    from sessions import tools as tools_module
    events = imported(("sudo nginx -t", FAILED_OUTPUT), ("sudo vi default", ""), ("sudo nginx -t", OK_OUTPUT))
    monkeypatch.setattr(tools_module, "load_events", lambda _folder: events)
    assert tools_module.main(["--sessions", str(tmp_path), "fix", "nginx: [emerg]"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "Same failure in session imp-1 @ 08:53:20Z"
    assert out[1] == "  FAILED  sudo nginx -t   (exit status not recorded; it printed the error)"
    assert out[2:] == ["  then    sudo vi default", "  WORKED  sudo nginx -t   (session imp-1 @ 08:53:22Z)"]
