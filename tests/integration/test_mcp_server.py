"""The MCP layer end to end: tool handlers, and the real server over stdio."""

import os
import sys

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .harness import REPO_ROOT, ToolError

SRC = REPO_ROOT / "src"


async def test_tool_workflow(tools, sandbox):
    """Author a topic through the tools an agent would use."""
    topic_xml = (
        '<?xml version="1.0"?>\n<!DOCTYPE topic PUBLIC "-//OASIS//DTD DITA Topic//EN" '
        '"topic.dtd">\n<topic id="tool"><title>Via tools</title></topic>'
    )
    work = await tools.call(
        "begin_work", title="Tool workflow", intent="Integration test"
    )
    created = await tools.call(
        "create_document",
        folder_id=sandbox.folder_id,
        name="tool.dita",
        content=topic_xml,
        reason="Integration: create a topic through the tools",
    )
    doc_id = created["document_id"]
    checked_out = await tools.call("checkout_document", document_id=doc_id)
    assert "Via tools" in checked_out["content"]
    updated = await tools.call(
        "update_metadata",
        document_id=doc_id,
        metadata={"status": "in_review"},
        reason="Integration: ready for review",
    )
    assert updated["status"] == "committed"
    report = await tools.call("finish_work", summary="Created and submitted a topic")

    assert report["work_id"] == work["work_id"]
    assert report["documents_changed"] == [doc_id]
    assert len(report["commits"]) == 2
    assert await tools.call("get_lock", resource_id=doc_id) == {"locked": False}
    listing = await tools.call("get_folder", folder_id=sandbox.folder_id)
    assert listing["children"]["resource"]["name"] == "tool.dita"


async def test_tool_errors_surface(tools, live_config):
    with pytest.raises(ToolError, match="begin_work"):
        await tools.call(
            "create_folder",
            parent_folder_id=live_config.sandbox_folder,
            name="nope",
            reason="should fail: no unit of work",
        )
    await tools.call("begin_work", title="Errors", intent="Integration test")
    with pytest.raises(ToolError, match="Policy does not allow"):
        await tools.call(
            "create_folder",
            parent_folder_id=live_config.sandbox_folder,
            name="nope",
            reason="should fail: outside the run folder",
        )
    await tools.call("finish_work", summary="done")


async def test_real_server_over_stdio(live_config, run_folder, tmp_path):
    """Launch the server as a client would, read-only, and call a tool."""
    env = {
        **os.environ,
        "HERETTO_ORG": live_config.org,
        "HERETTO_ACCOUNT": live_config.account,
        "HERETTO_API_TOKEN": live_config.api_token,
        "HERETTO_BASE_URL": live_config.base_url,
        "HERETTO_READ_PATHS": run_folder[1],
        "PYTHONPATH": str(SRC),
    }
    for var in ("HERETTO_ACCESS", "HERETTO_POLICY_FILE", "HERETTO_WRITE_PATHS"):
        env.pop(var, None)
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "heretto_ccms_mcp"],
        env=env,
        cwd=str(tmp_path),  # keep any local .env out of the server's config
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            assert init.serverInfo.name == "heretto-ccms"

            names = {t.name for t in (await session.list_tools()).tools}
            assert "get_folder" in names
            assert "update_metadata" not in names  # read-only by default

            result = await session.call_tool("get_folder", {"folder_id": run_folder[0]})
            assert not result.isError
            assert run_folder[1] in result.content[0].text


async def test_real_server_writes_over_stdio(live_config, run_folder, tmp_path):
    """Launch the server with writes limited to the run folder; do a unit of work."""
    import json

    state_dir = tmp_path / "state"
    env = {
        **os.environ,
        "HERETTO_ORG": live_config.org,
        "HERETTO_ACCOUNT": live_config.account,
        "HERETTO_API_TOKEN": live_config.api_token,
        "HERETTO_BASE_URL": live_config.base_url,
        "HERETTO_ACCESS": "write",
        "HERETTO_WRITE_PATHS": run_folder[1],
        "HERETTO_AGENT_ID": "stdio-integration",
        "HERETTO_ACCOUNTABLE_USER": "integration-owner@example.com",
        "HERETTO_STATE_DIR": str(state_dir),
        "PYTHONPATH": str(SRC),
    }
    env.pop("HERETTO_POLICY_FILE", None)
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "heretto_ccms_mcp"],
        env=env,
        cwd=str(tmp_path),
    )

    async def call(session, tool, **arguments):
        result = await session.call_tool(tool, arguments)
        assert not result.isError, result.content[0].text
        return json.loads(result.content[0].text)

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            names = {t.name for t in (await session.list_tools()).tools}
            assert {"begin_work", "update_document_content", "finish_work"} <= names
            assert not names & {"add_lock", "open_commit"}

            work = await call(
                session, "begin_work", title="Stdio integration", intent="End to end"
            )
            created = await call(
                session,
                "create_document",
                folder_id=run_folder[0],
                name="stdio-topic.dita",
                content=(
                    '<?xml version="1.0"?>\n<!DOCTYPE topic PUBLIC '
                    '"-//OASIS//DTD DITA Topic//EN" "topic.dtd">\n'
                    '<topic id="s"><title>Over stdio</title></topic>'
                ),
                reason="Integration: create over the MCP protocol",
            )
            assert created["validation"]["is_valid"] is True
            report = await call(session, "finish_work", summary="done")
            assert report["documents_changed"] == [created["document_id"]]

    entries = [
        json.loads(line)
        for line in (state_dir / "work" / f"{work['work_id']}.jsonl")
        .read_text()
        .splitlines()
    ]
    begin = entries[0]
    assert begin["agent"] == "stdio-integration"
    assert begin["client"] and "/" in begin["client"]  # the real MCP client name
    assert any(e.get("kind") == "create" for e in entries)
