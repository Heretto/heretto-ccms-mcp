"""Levels for other people's content, and the agent's own drafts, on a live
instance: Heretto's <owner> must match the agent's account for its own topics,
and a topic another account created must get the place's level."""

import pytest
import pytest_asyncio

from heretto_ccms_mcp import server as server_module
from heretto_ccms_mcp.policy import PolicyDenied
from heretto_ccms_mcp.state import AgentState
from heretto_ccms_mcp.workflow import WorkManager, build_workflow_settings

from .conftest import make_client
from .harness import Sandbox, ToolError, Tools


@pytest_asyncio.fixture(loop_scope="session")
async def at_level(monkeypatch, live_settings, live_config, run_folder, tmp_path):
    """Wire the server's tools to a client whose run folder has ``level``."""
    clients = []

    async def make(level: str, create: bool):
        policy = {
            "access": "write",
            "default_access": "read",
            "scope": [
                {
                    "folder": run_folder[0],
                    "access": "write",
                    "level": level,
                    "create": create,
                }
            ],
        }
        client = await make_client(live_settings, live_config.org, policy)
        clients.append(client)
        from heretto_ccms_mcp.policy import PolicyConfig

        manager = WorkManager(
            client,
            build_workflow_settings(PolicyConfig(version=1, **policy)),
            AgentState(tmp_path / level, "integration"),
            agent_id="integration-tests",
            client_info=lambda: "pytest",
        )
        monkeypatch.setattr(server_module.here, "client", client)
        monkeypatch.setattr(server_module.here, "settings", live_settings)
        monkeypatch.setattr(server_module.here, "manager", manager)
        monkeypatch.setattr(server_module.here, "documents", manager.documents)
        monkeypatch.setattr(server_module.here, "ceiling", client.policy)
        monkeypatch.setattr(server_module.here, "access_picks", None)
        monkeypatch.setattr(server_module.here, "picks_seen", None)
        return Tools(server_module), manager

    yield make
    for client in clients:
        await client.aclose()


async def handle_of_p(tools, doc_id):
    found = await tools.call("find_in_document", document_id=doc_id, xpath="//p")
    return found["matches"][0]["handle"]


def edit(handle):
    return {
        "op": "replace_text",
        "target": handle,
        "find": "Old",
        "replace_with": "New",
    }


async def test_own_topic_is_edited_directly_at_view(sandbox, at_level, live_config):
    doc_id = await sandbox.create_topic("mine.dita", "Mine", "Old text")
    info = await sandbox.client.get_document_info(doc_id)
    # The owner Heretto records must be the agent's account, as written.
    assert info["owner"]["_text"].casefold() == live_config.account.casefold()

    tools, manager = await at_level("view", True)
    await tools.call("begin_work", title="Own draft", intent="test")
    handle = await handle_of_p(tools, doc_id)
    result = await tools.call(
        "edit_document",
        document_id=doc_id,
        operations=[edit(handle)],
        reason="Integration: edit own draft directly",
        targets=[{"handle": "e1"}],
    )
    assert result["track_changes"] is False
    assert b"New text" in await sandbox.client.get_document_content(doc_id)
    await tools.call("finish_work", summary="Integration: levels")


async def test_someone_elses_topic_gets_the_level(sandbox, reviewer_client, at_level):
    theirs = Sandbox(reviewer_client, sandbox.folder_id, sandbox.path, sandbox.org)
    doc_id = await theirs.create_topic("theirs.dita", "Theirs", "Old text")
    before = await sandbox.client.get_document_content(doc_id)

    tools, _ = await at_level("suggest", False)
    await tools.call("begin_work", title="Others' topic", intent="test")
    handle = await handle_of_p(tools, doc_id)
    with pytest.raises(ToolError, match="only suggestions"):
        await tools.call(
            "edit_document",
            document_id=doc_id,
            operations=[edit(handle)],
            reason="Integration: direct edit refused",
            targets=[{"handle": "e1"}],
        )
    assert await sandbox.client.get_document_content(doc_id) == before
    result = await tools.call(
        "edit_document",
        document_id=doc_id,
        operations=[edit(handle)],
        reason="Integration: suggestion allowed",
        track_changes=True,
        targets=[{"handle": "e1"}],
    )
    assert result["track_changes"] is True
    with pytest.raises(ToolError, match="can't be created"):
        await tools.call(
            "create_document",
            folder_id=sandbox.folder_id,
            name="new.dita",
            content=(
                '<!DOCTYPE topic PUBLIC "-//OASIS//DTD DITA Topic//EN" '
                '"topic.dtd"><topic id="n"><title>N</title></topic>'
            ),
            reason="Integration: create refused",
        )
    await tools.call("finish_work", summary="Integration: levels")


async def test_the_place_rule_runs_before_anything_is_sent(
    sandbox, reviewer_client, at_level
):
    theirs = Sandbox(reviewer_client, sandbox.folder_id, sandbox.path, sandbox.org)
    doc_id = await theirs.create_topic("view.dita", "View", "Old text")
    _, manager = await at_level("view", False)
    await manager.begin_work(title="View only", intent="test")
    with pytest.raises(PolicyDenied, match="only reading"):
        await manager.update_metadata(doc_id, {"status": "in_review"}, "r")
    await manager.finish_work("Integration: levels")
