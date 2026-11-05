"""The governed editing workflow through the MCP tool handlers."""

import base64
import json
from xml.etree import ElementTree as ET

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


# Files: uploads from the upload folders, types from names and bytes

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32


@pytest.fixture
def uploads(tmp_path, settings):
    root = (tmp_path / "uploads").resolve()
    root.mkdir()
    settings.heretto_upload_dirs = str(root)
    return root


def _created_mime(fake):
    post = [
        r for r in fake.requests if r.method == "POST" and b"<resource" in r.content
    ]
    return ET.fromstring(post[-1].content).findtext("mime-type")


async def test_upload_tools_are_listed_only_with_upload_folders(
    tools, settings, tmp_path
):
    names = {t.name for t in await server_module.handle_list_tools()}
    assert not names & {"upload_file", "replace_file"}
    settings.heretto_upload_dirs = str(tmp_path)
    names = {t.name for t in await server_module.handle_list_tools()}
    assert {"upload_file", "replace_file"} <= names


async def test_upload_without_upload_folders_is_refused(tools, fake, tmp_path):
    folder = fake.add_folder()
    (tmp_path / "logo.png").write_bytes(PNG)
    await tools("begin_work", title="Add logo", intent="i")
    result = await tools(
        "upload_file", folder_id=folder, path=str(tmp_path / "logo.png"), reason="r"
    )
    assert "HERETTO_UPLOAD_DIRS" in result["error"]
    assert not any(d.path.endswith("/logo.png") for d in fake.docs.values())


async def test_upload_file_stores_the_bytes_with_the_right_type(tools, fake, uploads):
    folder = fake.add_folder()
    (uploads / "panel.png").write_bytes(PNG)
    await tools("begin_work", title="Add panel image", intent="i")
    result = await tools(
        "upload_file",
        folder_id=folder,
        path=str(uploads / "panel.png"),
        reason="Front panel diagram for the install task",
    )
    assert result["status"] == "committed"
    doc = fake.docs[result["document_id"]]
    assert doc.path.endswith("/panel.png")
    assert doc.content == PNG
    assert doc.mime_type == "image/png"
    put = [r for r in fake.requests if r.method == "PUT"][-1]
    assert put.headers["Content-Type"] == "image/png"
    report = await tools("finish_work", summary="s")
    assert result["document_id"] in report["documents_changed"]


async def test_upload_file_can_rename_but_not_retype(tools, fake, uploads):
    folder = fake.add_folder()
    (uploads / "shot.png").write_bytes(PNG)
    await tools("begin_work", title="t", intent="i")
    ok = await tools(
        "upload_file",
        folder_id=folder,
        path=str(uploads / "shot.png"),
        name="fm200-panel.png",
        reason="r",
    )
    assert fake.docs[ok["document_id"]].path.endswith("/fm200-panel.png")
    bad = await tools(
        "upload_file",
        folder_id=folder,
        path=str(uploads / "shot.png"),
        name="fm200-panel.jpg",
        reason="r",
    )
    assert "doesn't look like image/jpeg" in bad["error"]


async def test_upload_file_refuses_paths_outside_the_upload_folders(
    tools, fake, uploads, tmp_path
):
    folder = fake.add_folder()
    (tmp_path / "secret.png").write_bytes(PNG)
    await tools("begin_work", title="t", intent="i")
    before = len(fake.writes())
    result = await tools(
        "upload_file", folder_id=folder, path=str(tmp_path / "secret.png"), reason="r"
    )
    assert "outside the upload folders" in result["error"]
    assert len(fake.writes()) == before


async def test_replace_file_swaps_the_bytes_of_the_same_type(tools, fake, uploads):
    folder = fake.add_folder()
    img = fake.add_doc(folder, "logo.png", content=PNG, mime_type="image/png")
    (uploads / "logo-v2.png").write_bytes(PNG + b"v2")
    (uploads / "logo.jpg").write_bytes(JPEG)
    await tools("begin_work", title="t", intent="i")
    result = await tools(
        "replace_file", document_id=img, path=str(uploads / "logo-v2.png"), reason="r"
    )
    assert result["status"] == "committed"
    assert fake.docs[img].content == PNG + b"v2"
    bad = await tools(
        "replace_file", document_id=img, path=str(uploads / "logo.jpg"), reason="r"
    )
    assert "is image/png, but the file is image/jpeg" in bad["error"]
    assert fake.docs[img].content == PNG + b"v2"


async def test_create_document_takes_its_type_from_the_name(tools, fake):
    folder = fake.add_folder()
    await tools("begin_work", title="t", intent="i")
    svg = await tools(
        "create_document",
        folder_id=folder,
        name="icon.svg",
        content='<svg xmlns="http://www.w3.org/2000/svg"/>',
        reason="r",
    )
    assert fake.docs[svg["document_id"]].mime_type == "image/svg+xml"
    await tools(
        "create_document",
        folder_id=folder,
        name="guide.ditamap",
        content="<map/>",
        reason="r",
    )
    assert _created_mime(fake) == "application/xml"
    png = await tools(
        "create_document", folder_id=folder, name="logo.png", content="x", reason="r"
    )
    assert "use upload_file" in png["error"]
    typed = await tools(
        "create_document",
        folder_id=folder,
        name="a.dita",
        content="<topic/>",
        mime_type="text/plain",
        reason="r",
    )
    assert "mime_type" in typed["error"]


async def test_text_updates_into_images_are_refused(tools, fake):
    folder = fake.add_folder()
    img = fake.add_doc(folder, "logo.png", content=PNG, mime_type="image/png")
    await tools("begin_work", title="t", intent="i")
    result = await tools(
        "update_document_content", document_id=img, content="<svg/>", reason="r"
    )
    assert "replace_file" in result["error"]
    assert fake.docs[img].content == PNG


async def test_images_are_returned_as_images_the_agent_can_see(tools, fake):
    folder = fake.add_folder()
    img = fake.add_doc(folder, "logo.png", content=PNG, mime_type="image/png")
    handler = server_module.server.request_handlers[types.CallToolRequest]
    request = types.CallToolRequest(
        method="tools/call",
        params=types.CallToolRequestParams(
            name="get_document_content", arguments={"document_id": img}
        ),
    )
    result = (await handler(request)).root
    assert not result.isError
    image = result.content[0]
    assert image.type == "image"
    assert image.mimeType == "image/png"
    assert base64.b64decode(image.data) == PNG


# Reviews: comments and suggestions anchored in content

REVIEWED = (
    b"<topic><title>t</title><body><p>Press "
    b"<?ezd-review-start 11111111-1111-4111-8111-111111111111:comment:"
    b"pat@example.com:1793808077060?>ZERO"
    b"<?ezd-review-end 11111111-1111-4111-8111-111111111111?> now.</p></body></topic>"
)


async def test_list_reviews_reports_anchored_comments_and_changes(tools, fake):
    folder = fake.add_folder()
    doc = fake.add_doc(folder, "a.dita", content=REVIEWED)
    result = await tools("list_reviews", document_id=doc)
    assert result["document_id"] == doc
    assert result["reviews"] == [
        {
            "id": "11111111-1111-4111-8111-111111111111",
            "type": "comment",
            "author": "pat@example.com",
            "created": "2026-11-04T16:01:17Z",
            "text": "ZERO",
        }
    ]
    assert "Review panel" in result["note"]


async def test_list_reviews_needs_content_read_access(tools, fake, monkeypatch):
    folder = fake.add_folder()
    doc = fake.add_doc(folder, "a.dita", content=REVIEWED)
    monkeypatch.setattr(
        server_module.client,
        "policy",
        Policy(Access.READ, Access.READ, deny=frozenset({"get_document_content"})),
    )
    result = await tools("list_reviews", document_id=doc)
    assert "error" in result


async def test_review_round_trip_through_the_tools(tools, fake):
    folder = fake.add_folder()
    doc = fake.add_doc(
        folder,
        "a.dita",
        content=b"<topic><title>t</title><body><p>Press CAL for three seconds.</p>"
        b"</body></topic>",
    )
    await tools("begin_work", title="Review", intent="i")
    suggested = await tools(
        "suggest_change",
        document_id=doc,
        find="three seconds",
        replace_with="five seconds",
        reason="Calibration takes five seconds",
    )
    assert (suggested["deleted"], suggested["inserted"]) == ("three", "five")
    noted = await tools(
        "add_draft_comment",
        document_id=doc,
        find="Press CAL",
        comment="Is the button labelled CAL?",
        reason="Question",
    )
    listed = await tools("list_reviews", document_id=doc)
    assert [r["type"] for r in listed["reviews"]] == ["insertion", "deletion"]
    assert listed["draft_comments"][0]["text"] == "Is the button labelled CAL?"
    assert listed["draft_comments"][0]["disposition"] == "open"
    await tools(
        "resolve_draft_comment",
        document_id=doc,
        comment_id=noted["comment_id"],
        disposition="completed",
        reason="Checked the panel",
    )
    listed = await tools("list_reviews", document_id=doc)
    assert listed["draft_comments"][0]["disposition"] == "completed"
    report = await tools("finish_work", summary="s")
    assert len(report["commits"]) == 3


# Style guide

GUIDE = (
    __import__("pathlib").Path(__file__).parent.parent / "examples" / "style-guide.md"
)


async def test_style_rules_are_listed_only_when_configured(tools, settings):
    names = {t.name for t in await server_module.handle_list_tools()}
    assert "get_style_rules" not in names
    result = await tools("get_style_rules", about="task")
    assert "HERETTO_STYLE_GUIDE" in result["error"]
    settings.heretto_style_guide = str(GUIDE)
    names = {t.name for t in await server_module.handle_list_tools()}
    assert "get_style_rules" in names


async def test_style_rules_ignore_the_access_policy(tools, settings, monkeypatch):
    settings.heretto_style_guide = str(GUIDE)
    monkeypatch.setattr(
        server_module.client, "policy", Policy(Access.NONE, Access.NONE)
    )
    handler = server_module.server.request_handlers[types.CallToolRequest]
    request = types.CallToolRequest(
        method="tools/call",
        params=types.CallToolRequestParams(
            name="get_style_rules", arguments={"about": "TASK-CMD"}
        ),
    )
    result = (await handler(request)).root
    assert not result.isError
    assert "[TASK-CMD]" in result.content[0].text


async def test_suggestions_are_accepted_and_rejected(tools, fake):
    folder = fake.add_folder()
    doc = fake.add_doc(
        folder,
        "a.dita",
        content=b"<topic><title>t</title><body><p>Hold CAL for three seconds.</p>"
        b"<p>Press MODE once.</p></body></topic>",
    )
    await tools("begin_work", title="Review", intent="i")
    first = await tools(
        "suggest_change", document_id=doc, find="three", replace_with="five", reason="r"
    )
    second = await tools(
        "suggest_change", document_id=doc, find="once", replace_with="twice", reason="r"
    )
    await tools(
        "resolve_suggestion",
        document_id=doc,
        suggestion_id=first["id"],
        action="accept",
        reason="Confirmed",
    )
    await tools(
        "resolve_suggestion",
        document_id=doc,
        suggestion_id=second["id"],
        action="reject",
        reason="Once is right",
    )
    assert fake.docs[doc].content == (
        b"<topic><title>t</title><body><p>Hold CAL for five seconds.</p>"
        b"<p>Press MODE once.</p></body></topic>"
    )
