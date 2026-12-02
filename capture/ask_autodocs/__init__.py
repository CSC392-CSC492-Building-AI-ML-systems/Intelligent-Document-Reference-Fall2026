"""Ask autodocs: an MCP server that answers "will the recording hide this?" with the real scrubber.

    python -m capture.ask_autodocs            # stdio, for Claude Code or Claude Desktop
    python -m capture.ask_autodocs --http     # streamable HTTP on 127.0.0.1:8769/mcp, no auth: this machine only

The tool logic is in ``checks`` (scrubber) and ``docs`` (repo docs); neither needs the MCP SDK, so
their tests run with capture/requirements.txt alone. ``server`` wraps them for MCP.
See docs/ask-autodocs-mcp.md.
"""
