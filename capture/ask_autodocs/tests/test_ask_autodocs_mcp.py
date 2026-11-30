"""Ask-autodocs MCP server: check_command runs the real scrubber, docs stay inside the repo.

Every secret here is an obviously fake value. Tests of the tool logic need only capture/requirements.txt;
the MCP round trip needs the mcp package (knowledge/requirements.txt) and skips without it.
"""

from __future__ import annotations

import asyncio
import json

import pytest

from capture.ask_autodocs import checks, docs
from capture.ask_autodocs.checks import CheckError, check_command

FAKE = "fakePw7731"


def _no_value_in_safe_fields(result: dict, value: str) -> None:
    safe = {k: result[k] for k in ("hidden", "placeholders", "summary", "verdict", "notes")}
    assert value not in json.dumps(safe)


def test_env_assignment_is_hidden():
    r = check_command(f"DB_PASSWORD={FAKE} ./run.sh")
    assert r["verdict"] == "hidden"
    assert r["scrubbed_command"] == "DB_PASSWORD=<PASSWORD_1> ./run.sh"
    assert FAKE not in r["scrubbed_command"] + r["scrubbed_screen"]
    [h] = r["hidden"]
    assert (h["field"], h["start"], h["end"], h["kind"], h["placeholders"]) == ("command", 12, 22, "PASSWORD",
                                                                                ["<PASSWORD_1>"])
    assert r["still_visible"] == []
    _no_value_in_safe_fields(r, FAKE)


def test_nmcli_wifi_password_is_reported_as_still_visible():
    """`nmcli dev wifi connect SSID password VALUE` has no `=`, no `--flag` and no prompt, so scrub-0.5.0 keeps
    the value (a scrubber gap this tool surfaced). The tool must say so instead of claiming it is hidden."""
    cmd = f"nmcli dev wifi connect Home password {FAKE}"
    r = check_command(cmd)
    assert r["hidden"] == []
    assert r["verdict"] == "visible"
    [v] = r["still_visible"]
    assert (v["field"], v["start"], v["end"]) == ("command", cmd.index(FAKE), len(cmd))
    assert v["masked"] == "fa******31" and "password" in v["reason"]
    _no_value_in_safe_fields(r, FAKE)


def test_nmcli_psk_is_reported_as_still_visible():
    """`psk` (the Wi-Fi pre-shared key) is not one of the scrubber's keywords, so even `...psk=VALUE` is kept."""
    cmd = f"nmcli con modify Home wifi-sec.psk {FAKE} 802-11-wireless-security.psk={FAKE}"
    r = check_command(cmd)
    assert r["verdict"] == "visible"
    assert [(v["start"], v["end"]) for v in r["still_visible"]] == [
        (cmd.index(FAKE), cmd.index(FAKE) + len(FAKE)), (cmd.rindex(FAKE), len(cmd))]
    assert all("psk" in v["reason"] for v in r["still_visible"])


def test_value_wrapped_onto_the_next_line_is_flagged():
    """The scrubber's key=value rule stops at the line break, so the rest of a value wrapped onto the next
    line (on the normal screen) is kept: docs/KAN-4-scrubbing.md section 6, item 2."""
    out = "DB_PASSWORD=fakePw77\r\n31\r\n"
    r = check_command("cat .env", output=out)
    assert "<PASSWORD_1>" in r["scrubbed_screen"]
    assert r["verdict"] == "partly_visible"
    [v] = r["still_visible"]
    assert v["field"] == "output" and r["scrubbed_output"][v["start"]:v["end"]] == "31" and "wrapped" in v["reason"]


def test_password_typed_at_a_prompt_is_hidden():
    r = check_command("sudo apt update", output="[sudo] password for alice: ", typed_input=FAKE)
    assert r["verdict"] == "hidden"
    assert [(h["field"], h["kind"], h["length"]) for h in r["hidden"]] == [("typed_input", "PASSWORD", len(FAKE))]
    assert FAKE not in json.dumps(r)


def test_plain_argument_is_a_documented_gap():
    r = check_command("./deploy summer2024")
    assert r["verdict"] == "nothing_found"
    assert any("section 6" in n for n in r["notes"])


def test_check_command_refuses_without_echoing():
    with pytest.raises(CheckError) as e:
        check_command("x" * (checks.MAX_COMMAND + 1))
    assert "xxxx" not in str(e.value)
    with pytest.raises(CheckError):
        check_command("   ")


def test_rules_come_from_code_and_doc():
    rules = checks.list_rules()
    names = {r["name"] for r in rules["rules"]}
    assert {"assignments", "inline_credentials", "typed_at_prompt", "high_entropy"} <= names
    assert rules["detector_order"][0] == "detect_private_keys"
    assert any("Not covered" in g for g in rules["known_gaps"])
    a = checks.explain_rule("detect_assignments")
    assert "def detect_assignments" in a["source"] and a["file"] == "capture/scrubbing/detect.py"
    assert a["design_doc_rows"]
    with pytest.raises(CheckError):
        checks.explain_rule("no_such_rule")


def test_search_docs_finds_the_scrubbing_doc():
    hits = docs.search_docs("placeholders consistency same value same placeholder", k=10)["hits"]
    assert "docs/KAN-4-scrubbing.md" in {h["path"] for h in hits}


def test_read_doc_reads_repo_docs_in_ranges():
    r = docs.read_doc("docs/KAN-4-scrubbing.md", start_line=1, max_lines=5)
    assert r["text"].startswith("# Design: scrubbing at capture time")
    assert r["end_line"] == 5 and r["next_start_line"] == 6
    assert docs.read_doc("README.md")["path"] == "README.md"
    assert docs.read_doc("./docs\\KAN-4-scrubbing.md")["path"] == "docs/KAN-4-scrubbing.md"


@pytest.mark.parametrize("path", [
    "../README.md", "docs/../../etc/passwd", "/etc/passwd", "C:/Windows/win.ini", "C:\\Windows\\win.ini",
    ".env.example", "capture/scrubbing/detect.py", "data/samples/README.md", ".git/config", "docs/nope.md", "",
    "docs/\x00.md",
])
def test_read_doc_is_confined_to_repo_docs(path):
    with pytest.raises(CheckError):
        docs.read_doc(path)


def test_doc_set_has_no_code_or_data():
    paths = docs.doc_paths()
    assert "README.md" in paths and "docs/KAN-4-scrubbing.md" in paths and "capture/README.md" in paths
    assert all(p.endswith(".md") and not p.startswith(("data/", ".")) for p in paths)


# -- the MCP server --------------------------------------------------------------------------------


def test_mcp_round_trip_audits_without_arguments(tmp_path):
    pytest.importorskip("mcp")
    from mcp import Client

    from capture.ask_autodocs.server import Audit, RateLimiter, build_server

    log = tmp_path / "audit.log"
    server = build_server(RateLimiter(per_minute=4), Audit(log))

    async def call():
        async with Client(server) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
            prompts = {p.name for p in (await client.list_prompts()).prompts}
            nmcli = await client.call_tool("check_command", {"command": f"nmcli dev wifi connect Home password {FAKE}"})
            env = await client.call_tool("check_command", {"command": f"DB_PASSWORD={FAKE} ./run.sh"})
            bad = await client.call_tool("read_doc", {"path": "../../.ssh/id_rsa"})
            ok = await client.call_tool("list_rules", {})
            limited = await client.call_tool("list_docs", {})
            prompt = await client.get_prompt("will_this_be_hidden", {"command": "echo hi"})
            return tools, prompts, nmcli, env, bad, ok, limited, prompt

    tools, prompts, nmcli, env, bad, ok, limited, prompt = asyncio.run(call())
    assert {"check_command", "list_rules", "explain_rule", "search_docs", "read_doc", "list_docs",
            "how_to_use"} <= set(tools)
    assert all(t.annotations.read_only_hint for t in tools.values())
    assert {"will_this_be_hidden", "explain_component"} <= prompts
    assert "check_command" in prompt.messages[0].content.text
    assert nmcli.structured_content["verdict"] == "visible"
    assert env.structured_content["scrubbed_command"] == "DB_PASSWORD=<PASSWORD_1> ./run.sh"
    assert bad.is_error and not ok.is_error
    assert limited.is_error  # the fifth call in a minute, with a limit of 4

    rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert [(r["tool"], r["outcome"]) for r in rows] == [
        ("check_command", "ok"), ("check_command", "ok"), ("read_doc", "refused"), ("list_rules", "ok"),
        ("list_docs", "rate_limited")]
    assert all(isinstance(r["ms"], int) for r in rows)
    text = log.read_text(encoding="utf-8")
    assert FAKE not in text and "nmcli" not in text and "id_rsa" not in text
