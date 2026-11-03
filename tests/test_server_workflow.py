"""The governed editing workflow through the MCP tool handlers."""

import json

import httpx
import mcp.types as types
import pytest

from heretto_ccms_mcp import server as server_module
from heretto_ccms_mcp.client import HerettoCCMSClient
from heretto_ccms_mcp.policy import Access, Policy, PolicyConfig
from heretto_ccms_mcp.state import AgentState
from heretto_ccms_mcp.workflow import WorkManager, build_workflow_settings

from .fake_heretto import FakeHeretto


@pytest.fixture
def fake():
    return FakeHeretto()


@pytest.fixture
async def tools(monkeypatch, settings, fake, tmp_path):
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake.handler))
    ccms = HerettoCCMSClient(
        settings, http_client=http, policy=Policy(Access.WRITE, Access.WRITE)
    )
    state = AgentState(tmp_path, "acct")
    work = WorkManager(
        ccms,
        build_workflow_settings(PolicyConfig(version=1)),
        state,
        agent_id="docs-bot",
        client_info=lambda: "claude-code/2.1",
    )
    monkeypatch.setattr(server_module, "client", ccms)
    monkeypatch.setattr(server_module, "settings", settings)
    monkeypatch.setattr(server_module, "manager", work)

    async def call(tool, /, **arguments):
        handler = server_module.server.request_handlers[types.CallToolRequest]
        request = types.CallToolRequest(
            method="tools/call",
            params=types.CallToolRequestParams(name=tool, arguments=arguments),
        )
        result = (await handler(request)).root
        text = result.content[0].text
        if result.isError:
            return {"error": text}
        return json.loads(text)

    yield call
    await ccms.aclose()


async def test_agent_workflow(tools, fake):
    folder = fake.add_folder()
    doc = fake.add_doc(folder, "install.dita", content=b"<topic>v1</topic>")

    work = await tools(
        "begin_work",
        title="Update install prerequisites",
        intent="v4.2 needs Java 21",
        ticket="DOC-1432",
    )
    checked_out = await tools("checkout_document", document_id=doc)
    assert checked_out["content"] == "<topic>v1</topic>"

    updated = await tools(
        "update_document_content",
        document_id=doc,
        content="<topic>v2</topic>",
        reason="Java 21 is now required (DOC-1432)",
    )
    assert updated["status"] == "committed"

    created = await tools(
        "create_document",
        folder_id=folder,
        name="upgrade.dita",
        content="<topic/>",
        reason="Add upgrade notes for v4.2",
    )
    report = await tools("finish_work", summary="Prerequisites and upgrade notes")

    assert report["work_id"] == work["work_id"]
    assert report["documents_changed"] == [doc, created["document_id"]]
    messages = [r["message"] for r in fake.revisions]
    assert messages[0].startswith("Java 21 is now required (DOC-1432)")
    assert "Client: claude-code/2.1" in messages[0]
    assert all(f"Work-Id: {work['work_id']}" in m for m in messages)
    assert fake.docs[doc].lock is None


async def test_write_without_work_is_an_error_that_explains(tools, fake):
    doc = fake.add_doc(fake.add_folder(), "a.dita")
    result = await tools(
        "update_metadata", document_id=doc, metadata={"status": "draft"}, reason="r"
    )
    assert "begin_work" in result["error"]


async def test_blocked_document_is_a_result_not_an_error(tools, fake):
    doc = fake.add_doc(fake.add_folder(), "a.dita")
    fake.lock(doc, "collaborative", "SYSTEM")
    await tools("begin_work", title="t", intent="i")
    result = await tools(
        "update_document_content", document_id=doc, content="<topic/>", reason="r"
    )
    assert result["status"] == "blocked"
    assert result["reason"] == "being_edited"


async def test_missing_reason_is_rejected(tools, fake):
    doc = fake.add_doc(fake.add_folder(), "a.dita")
    await tools("begin_work", title="t", intent="i")
    result = await tools("update_document_content", document_id=doc, content="x")
    assert "reason" in result["error"]


async def test_reads_during_work_are_audited(tools, fake, tmp_path):
    doc = fake.add_doc(fake.add_folder(), "a.dita")
    work = await tools("begin_work", title="t", intent="i")
    await tools("get_document", document_id=doc)
    log = (tmp_path / "work" / f"{work['work_id']}.jsonl").read_text()
    reads = [json.loads(line) for line in log.splitlines() if '"read"' in line]
    assert reads == [
        {
            "ts": reads[0]["ts"],
            "event": "read",
            "tool": "get_document",
            "document_id": doc,
        }
    ]


async def test_change_group_through_tools(tools, fake):
    folder = fake.add_folder()
    a = fake.add_doc(folder, "a.dita")
    b = fake.add_doc(folder, "b.ditamap")
    await tools("begin_work", title="t", intent="i")
    await tools("begin_change", reason="Add topic to map")
    await tools(
        "update_document_content", document_id=a, content="<topic/>", reason="body"
    )
    await tools(
        "update_document_content", document_id=b, content="<map/>", reason="ref"
    )
    assert (await tools("current_work"))["open_change"]["documents"] == [a, b]
    committed = await tools("commit_change")
    assert committed["documents"] == [a, b]
    assert len(fake.revisions) == 2 and len({r["commit"] for r in fake.revisions}) == 1


async def test_denied_calls_are_audited(tools, fake, tmp_path):
    import heretto_ccms_mcp.server as server_module
    from heretto_ccms_mcp.policy import Access, Policy, Scope

    folder = fake.add_folder()
    doc = fake.add_doc(folder, "a.dita")
    work = await tools("begin_work", title="t", intent="i")
    server_module.client.policy = Policy(
        Access.WRITE,
        Access.READ,
        scopes=(Scope(("dev", "docs", "documents", "elsewhere"), Access.WRITE),),
    )
    result = await tools(
        "update_document_content", document_id=doc, content="<t/>", reason="r"
    )
    assert "error" in result
    log = (tmp_path / "work" / f"{work['work_id']}.jsonl").read_text()
    denied = [json.loads(line) for line in log.splitlines() if '"denied"' in line]
    assert denied and denied[0]["tool"] == "update_document_content"


async def test_large_json_results_are_refused(tools, fake, monkeypatch):
    import heretto_ccms_mcp.server as server_module

    folder = fake.add_folder()
    for i in range(30):
        fake.add_doc(folder, f"doc-{i}.dita")
    monkeypatch.setattr(server_module, "MAX_RESULT_BYTES", 500)
    result = await tools("get_folder", folder_id=folder)
    assert "too large" in result["error"]


async def test_audit_entries_are_bounded(tools, fake, tmp_path):
    import heretto_ccms_mcp.server as server_module

    work = await tools("begin_work", title="t", intent="i")
    server_module._audit_call(
        "denied", "get_document", {"document_id": "d" * 50_000}, reason="r" * 50_000
    )
    log = (tmp_path / "work" / f"{work['work_id']}.jsonl").read_text()
    assert max(len(line) for line in log.splitlines()) < 2000
