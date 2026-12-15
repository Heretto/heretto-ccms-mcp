"""The governed editing workflow through the MCP tool handlers."""

import base64
import json
from urllib.parse import urlparse
from xml.etree import ElementTree as ET

import httpx
import mcp.types as types
import pytest

from heretto_ccms_mcp import server as server_module
from heretto_ccms_mcp.client import HerettoCCMSClient
from heretto_ccms_mcp.policy import Access, Policy
from heretto_ccms_mcp.state import AgentState
from heretto_ccms_mcp.workflow import WorkManager, build_workflow_settings

from .fake_heretto import ORG, ORG_ROOT, FakeHeretto
from .test_workflow import NEW_TOPIC, with_statuses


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
        build_workflow_settings(with_statuses()),
        state,
        agent_id="docs-bot",
        client_info=lambda: "claude-code/2.1",
    )
    settings.heretto_enable_tools = ",".join(sorted(server_module.BETA_TOOLS))
    monkeypatch.setattr(server_module.here, "client", ccms)
    monkeypatch.setattr(server_module.here, "settings", settings)
    monkeypatch.setattr(server_module.here, "manager", work)
    monkeypatch.setattr(server_module.here, "documents", work.documents)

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
    doc = fake.add_doc(
        folder,
        "install.dita",
        content=b"<topic><title>Install</title><p>v1</p></topic>",
    )

    work = await tools(
        "begin_work",
        title="Update install prerequisites",
        intent="v4.2 needs Java 21",
        ticket="DOC-1432",
    )
    read = await tools("read_document", document_id=doc)
    assert read["content"] == (
        '<topic mcp:h="e1"><title mcp:h="e2">Install</title><p mcp:h="e3">v1</p></topic>'
    )
    scope = await tools(
        "declare_scope",
        document_id=doc,
        targets=[{"handle": "e3"}],
        reason="The prerequisites paragraph names the old Java version",
    )
    assert scope["targets"][0]["xml"] == '<p mcp:h="e3">v1</p>'
    updated = await tools(
        "edit_document",
        document_id=doc,
        scope_id=scope["scope_id"],
        operations=[
            {"op": "replace_text", "target": "e3", "find": "v1", "replace_with": "v2"}
        ],
        reason="Java 21 is now required (DOC-1432)",
    )
    assert updated["status"] == "committed"
    assert updated["updated"][0]["xml"] == '<p mcp:h="e3">v2</p>'
    assert fake.docs[doc].content == b"<topic><title>Install</title><p>v2</p></topic>"

    created = await tools(
        "create_document",
        folder_id=folder,
        name="upgrade.dita",
        content=NEW_TOPIC.decode(),
        reason="Add upgrade notes for v4.2",
    )
    report = await tools("finish_work", summary="Prerequisites and upgrade notes")

    assert report["work_id"] == work["work_id"]
    assert report["scopes"][0]["reason"].startswith("The prerequisites paragraph")
    assert report["documents_changed"] == [doc, created["document_id"]]
    messages = [r["message"] for r in fake.revisions]
    assert messages[0].startswith("Java 21 is now required (DOC-1432)")
    assert "Scope: The prerequisites paragraph" in messages[0]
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
    scope = await tools(
        "declare_scope", document_id=doc, targets=[{"handle": "e1"}], reason="r"
    )
    result = await tools(
        "edit_document",
        document_id=doc,
        scope_id=scope["scope_id"],
        operations=[
            {"op": "set_attribute", "target": "e1", "name": "id", "value": "x"}
        ],
        reason="r",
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
    b = fake.add_doc(folder, "b.ditamap", content=b"<map/>")
    await tools("begin_work", title="t", intent="i")
    await tools("begin_change", reason="Add topic to map")
    for doc, op in (
        (
            a,
            {
                "op": "insert_element",
                "target": "e1",
                "position": "last_child",
                "xml": "<title>A</title>",
            },
        ),
        (
            b,
            {
                "op": "insert_element",
                "target": "e1",
                "position": "last_child",
                "xml": '<topicref href="a.dita"/>',
            },
        ),
    ):
        scope = await tools(
            "declare_scope", document_id=doc, targets=[{"handle": "e1"}], reason="r"
        )
        await tools(
            "edit_document",
            document_id=doc,
            scope_id=scope["scope_id"],
            operations=[op],
            reason="part of the group",
        )
    assert (await tools("current_work"))["open_change"]["documents"] == [a, b]
    committed = await tools("commit_change")
    assert committed["documents"] == [a, b]
    assert len(fake.revisions) == 2 and len({r["commit"] for r in fake.revisions}) == 1


async def test_denied_calls_are_audited(tools, fake, tmp_path):
    import heretto_ccms_mcp.server as server_module
    from heretto_ccms_mcp.policy import Access, Policy, Scope

    folder = fake.add_folder()
    doc = fake.add_doc(folder, "a.txt", content=b"x", mime_type="text/plain")
    work = await tools("begin_work", title="t", intent="i")
    server_module.here.client.policy = Policy(
        Access.WRITE,
        Access.READ,
        scopes=(Scope(("dev", "docs", "documents", "elsewhere"), Access.WRITE),),
    )
    result = await tools(
        "update_document_content", document_id=doc, content="y", reason="r"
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


def _web_uploads(fake):
    return [r for r in fake.requests if r.url.path == "/ezdnxtgen/database-upload"]


async def test_upload_file_goes_through_the_web_upload_for_its_type(
    tools, fake, uploads
):
    # The REST create stores binary files as application/octet-stream; the
    # web app's upload stores the real type.
    folder = fake.add_folder()
    (uploads / "panel.png").write_bytes(PNG)
    await tools("begin_work", title="t", intent="i")
    result = await tools(
        "upload_file",
        folder_id=folder,
        path=str(uploads / "panel.png"),
        metadata={"audience": "installers"},
        reason="Front panel diagram",
    )
    assert result["stored_type"] == "image/png"
    assert "warning" not in result
    [upload] = _web_uploads(fake)
    params = upload.url.params
    assert (
        params["location"] == f"/db/organizations/{ORG}/repositories/{ORG_ROOT}/sandbox"
    )
    assert params["commit"] == "false" and params["overwrite"] == "[]"
    assert fake.web_uploads == [{"name": "panel.png", "part_type": "image/png"}]
    doc = fake.docs[result["document_id"]]
    assert (doc.content, doc.mime_type) == (PNG, "image/png")
    assert doc.meta["audience"] == "installers"
    # The content and metadata are recorded in the unit of work's commit.
    assert fake.revisions[-1]["doc"] == doc.id
    assert fake.revisions[-1]["message"].startswith("Front panel diagram")
    assert not any(b"<resource" in r.content for r in fake.writes())


async def test_upload_file_warns_when_the_type_could_not_be_stored(
    tools, fake, uploads
):
    folder = fake.add_folder()
    (uploads / "front panel.png").write_bytes(PNG)
    await tools("begin_work", title="t", intent="i")
    result = await tools(
        "upload_file",
        folder_id=folder,
        path=str(uploads / "front panel.png"),
        reason="r",
    )
    # A name the web upload would change goes over REST, and Heretto stores
    # it as octet-stream: the result says so.
    assert not _web_uploads(fake)
    assert result["status"] == "committed"
    assert result["stored_type"] == "application/octet-stream"
    assert "not image/png" in result["warning"]
    assert "can't go through Heretto's web upload" in result["warning"]


async def test_upload_file_reports_a_refused_web_upload(tools, fake, uploads):
    folder = fake.add_folder()
    fake.web_upload_refusal = "File type is not allowed"
    (uploads / "panel.png").write_bytes(PNG)
    await tools("begin_work", title="t", intent="i")
    result = await tools(
        "upload_file", folder_id=folder, path=str(uploads / "panel.png"), reason="r"
    )
    assert "refused the upload of 'panel.png'" in result["error"]
    assert "File type is not allowed" in result["error"]
    assert not any(d.path.endswith("/panel.png") for d in fake.docs.values())


async def test_web_uploads_follow_the_policy(tools, fake, uploads):
    from heretto_ccms_mcp.policy import Scope

    folder = fake.add_folder()
    img = fake.add_doc(
        folder, "logo.png", content=PNG, mime_type="application/octet-stream"
    )
    (uploads / "panel.png").write_bytes(PNG)
    await tools("begin_work", title="t", intent="i")
    server_module.here.client.policy = Policy(
        Access.WRITE,
        Access.READ,
        scopes=(Scope(("dev", "docs", "documents", "elsewhere"), Access.WRITE),),
    )
    created = await tools(
        "upload_file", folder_id=folder, path=str(uploads / "panel.png"), reason="r"
    )
    replaced = await tools(
        "replace_file", document_id=img, path=str(uploads / "panel.png"), reason="r"
    )
    assert "error" in created and "error" in replaced
    assert not _web_uploads(fake)
    assert fake.docs[img].content == PNG


async def test_replace_file_corrects_a_file_stored_as_octet_stream(
    tools, fake, uploads
):
    folder = fake.add_folder()
    img = fake.add_doc(
        folder, "logo.png", content=PNG, mime_type="application/octet-stream"
    )
    (uploads / "logo-v2.png").write_bytes(PNG + b"v2")
    await tools("begin_work", title="t", intent="i")
    result = await tools(
        "replace_file",
        document_id=img,
        path=str(uploads / "logo-v2.png"),
        reason="New logo colour",
    )
    assert result["status"] == "committed"
    assert result["stored_type"] == "image/png" and "warning" not in result
    [upload] = _web_uploads(fake)
    assert upload.url.params["overwrite"] == "[logo.png]"
    assert upload.url.params["commit"] == "false"
    doc = fake.docs[img]  # replaced in place: same document
    assert (doc.content, doc.mime_type) == (PNG + b"v2", "image/png")
    assert sum(d.path.endswith(".png") for d in fake.docs.values()) == 1
    assert fake.revisions[-1]["doc"] == img
    assert fake.revisions[-1]["message"].startswith("New logo colour")


async def test_bytes_already_stored_as_octet_stream_keep_that_type(
    tools, fake, uploads
):
    # Heretto stores each distinct content once, with its first type: an
    # image uploaded over REST before keeps application/octet-stream.
    folder = fake.add_folder()
    old = fake.add_doc(
        folder, "logo.png", content=PNG, mime_type="application/octet-stream"
    )
    (uploads / "copy.png").write_bytes(PNG)
    (uploads / "logo.png").write_bytes(PNG)
    await tools("begin_work", title="t", intent="i")
    copy = await tools(
        "upload_file", folder_id=folder, path=str(uploads / "copy.png"), reason="r"
    )
    same = await tools(
        "replace_file", document_id=old, path=str(uploads / "logo.png"), reason="r"
    )
    for result in (copy, same):
        assert result["status"] == "committed"
        assert result["stored_type"] == "application/octet-stream"
        assert "these exact bytes are most likely already stored" in result["warning"]
    assert len(_web_uploads(fake)) == 2


async def test_replace_file_keeps_a_correct_type_without_the_web_upload(
    tools, fake, uploads
):
    folder = fake.add_folder()
    img = fake.add_doc(folder, "logo.png", content=PNG, mime_type="image/png")
    (uploads / "logo-v2.png").write_bytes(PNG + b"v2")
    await tools("begin_work", title="t", intent="i")
    result = await tools(
        "replace_file", document_id=img, path=str(uploads / "logo-v2.png"), reason="r"
    )
    assert result["stored_type"] == "image/png"
    assert not _web_uploads(fake)


async def test_replace_file_still_replaces_when_the_correction_fails(
    tools, fake, uploads
):
    folder = fake.add_folder()
    img = fake.add_doc(
        folder, "logo.png", content=PNG, mime_type="application/octet-stream"
    )
    fake.web_upload_refusal = "File type is not allowed"
    (uploads / "logo-v2.png").write_bytes(PNG + b"v2")
    await tools("begin_work", title="t", intent="i")
    result = await tools(
        "replace_file", document_id=img, path=str(uploads / "logo-v2.png"), reason="r"
    )
    assert result["status"] == "committed"
    assert fake.docs[img].content == PNG + b"v2"
    assert result["stored_type"] == "application/octet-stream"
    assert "Correcting the stored type failed" in result["warning"]
    assert "not image/png" in result["warning"]


async def test_a_new_svg_is_uploaded_as_the_web_app_does(tools, fake):
    # Seen live 2026-12-13: an SVG made by the REST create isn't drawn by
    # Heretto's PDF generator (the figure shows its alt text); the same SVG
    # uploaded the web app's way is.
    folder = fake.add_folder()
    await tools("begin_work", title="t", intent="i")
    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64"/>'
    result = await tools(
        "create_document", folder_id=folder, name="parts.svg", content=svg, reason="r"
    )
    assert result["status"] == "committed"
    assert fake.web_uploads[-1]["name"] == "parts.svg"
    doc = fake.docs[result["document_id"]]
    assert doc.content == svg.encode()
    assert doc.mime_type == "image/svg+xml"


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
        content='<!DOCTYPE map PUBLIC "-//OASIS//DTD DITA Map//EN" "map.dtd"><map/>',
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
        content=NEW_TOPIC.decode(),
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
    assert "list_comments" in result["note"]


async def test_list_reviews_needs_content_read_access(tools, fake, monkeypatch):
    folder = fake.add_folder()
    doc = fake.add_doc(folder, "a.dita", content=REVIEWED)
    monkeypatch.setattr(
        server_module.here.client,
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
        server_module.here.client, "policy", Policy(Access.NONE, Access.NONE)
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
        suggestion_id=first["suggestion_id"],
        action="accept",
        reason="Confirmed",
    )
    await tools(
        "resolve_suggestion",
        document_id=doc,
        suggestion_id=second["suggestion_id"],
        action="reject",
        reason="Once is right",
    )
    assert fake.docs[doc].content == (
        b"<topic><title>t</title><body><p>Hold CAL for five seconds.</p>"
        b"<p>Press MODE once.</p></body></topic>"
    )


# Reading with handles, scopes and atomic edits

TOPIC = (
    b'<task id="cal"><title>Calibrating</title><taskbody><steps>'
    b"<step><cmd>Press CAL for three seconds.</cmd></step>"
    b"<step><cmd>Wait for the display.</cmd></step></steps></taskbody></task>"
)
# task e1, title e2, taskbody e3, steps e4, step e5, cmd e6, step e7, cmd e8


async def scoped(tools, doc, *handles, reason="Fix the steps"):
    scope = await tools(
        "declare_scope",
        document_id=doc,
        targets=[{"handle": h} for h in handles],
        reason=reason,
    )
    return scope["scope_id"]


async def test_read_and_find_with_handles(tools, fake):
    doc = fake.add_doc(fake.add_folder(), "t.dita", content=TOPIC)
    part = await tools("read_document", document_id=doc, handle="e7")
    assert (
        part["content"]
        == '<step mcp:h="e7"><cmd mcp:h="e8">Wait for the display.</cmd></step>'
    )
    assert part["path"] == "/task/taskbody/steps/step[2]"
    found = await tools("find_in_document", document_id=doc, xpath="//step[2]/cmd")
    assert [m["handle"] for m in found["matches"]] == ["e8"]
    found = await tools("find_in_document", document_id=doc, text="three seconds")
    assert found["matches"][0]["handle"] == "e6" and found["matches"][0]["matches"] == 1
    found = await tools("find_in_document", document_id=doc, xpath="//task/@id")
    assert found["matches"] == [
        {
            "handle": "e1",
            "element": "task",
            "path": "/task",
            "attribute": "id",
            "value": "cal",
        }
    ]
    assert (await tools("find_in_document", document_id=doc, xpath="count(//step)"))[
        "value"
    ] == 2
    both = await tools("find_in_document", document_id=doc, xpath="//step", text="x")
    assert "exactly one" in both["error"]


async def test_reading_works_without_write_access(tools, fake, monkeypatch):
    from heretto_ccms_mcp.documents import Documents

    doc = fake.add_doc(fake.add_folder(), "t.dita", content=TOPIC)
    monkeypatch.setattr(server_module.here, "manager", None)
    monkeypatch.setattr(server_module.here, "documents", Documents(server_module.here.client))
    read = await tools("read_document", document_id=doc, handle="e2")
    assert read["content"] == '<title mcp:h="e2">Calibrating</title>'
    assert (
        "writes"
        in (
            await tools(
                "declare_scope", document_id=doc, targets=[{"handle": "e2"}], reason="r"
            )
        )["error"]
    )


async def test_read_document_needs_xml(tools, fake):
    doc = fake.add_doc(
        fake.add_folder(), "n.txt", content=b"notes", mime_type="text/plain"
    )
    result = await tools("read_document", document_id=doc)
    assert (
        "XML documents" in result["error"] and "get_document_content" in result["error"]
    )


async def test_xml_documents_are_not_rewritten_whole(tools, fake):
    doc = fake.add_doc(fake.add_folder(), "t.dita", content=TOPIC)
    await tools("begin_work", title="t", intent="i")
    result = await tools(
        "update_document_content", document_id=doc, content="<task/>", reason="r"
    )
    assert "edit_document" in result["error"]
    assert fake.docs[doc].content == TOPIC
    text = fake.add_doc(
        fake.add_folder(), "n.txt", content=b"a", mime_type="text/plain"
    )
    assert (
        await tools(
            "update_document_content", document_id=text, content="b", reason="r"
        )
    )["status"] == "committed"


async def test_handles_survive_heretto_normalizing_what_it_stores(tools, fake):
    doc = fake.add_doc(fake.add_folder(), "t.dita", content=TOPIC)
    original = fake.handler

    def normalizing(request):
        response = original(request)
        if request.method == "PUT" and request.url.path.endswith("/content"):
            stored = fake.docs[doc].content
            fake.docs[doc].content = stored.replace(
                b"<step>", b'<step class="- topic/li task/step ">'
            )
        return response

    fake.handler = normalizing
    server_module.here.client._http._transport = httpx.MockTransport(normalizing)
    await tools("begin_work", title="t", intent="i")
    scope = await scoped(tools, doc, "e4")
    first = await tools(
        "edit_document",
        document_id=doc,
        scope_id=scope,
        operations=[
            {
                "op": "insert_element",
                "target": "e7",
                "position": "after",
                "xml": "<step><cmd>Read it.</cmd></step>",
            }
        ],
        reason="Add the reading step",
    )
    assert first["operations"][0]["handle"] == "e9"
    assert b'class="- topic/li task/step "' in fake.docs[doc].content
    # The same handles still work, including the new element's.
    second = await tools(
        "edit_document",
        document_id=doc,
        scope_id=scope,
        operations=[
            {
                "op": "replace_text",
                "target": "e10",
                "find": "Read it.",
                "replace_with": "Read the value.",
            }
        ],
        reason="Clearer",
    )
    assert second["status"] == "committed"
    assert b"<cmd>Read the value.</cmd>" in fake.docs[doc].content


async def test_edits_after_someone_else_changed_the_element_are_refused(tools, fake):
    doc = fake.add_doc(fake.add_folder(), "t.dita", content=TOPIC)
    await tools("begin_work", title="t", intent="i")
    scope = await scoped(tools, doc, "e5")
    fake.docs[doc].content = TOPIC.replace(b"three seconds", b"four seconds")
    result = await tools(
        "edit_document",
        document_id=doc,
        scope_id=scope,
        operations=[
            {
                "op": "replace_text",
                "target": "e6",
                "find": "four",
                "replace_with": "five",
            }
        ],
        reason="r",
    )
    assert "changed by someone else" in result["error"]
    assert fake.docs[doc].content == TOPIC.replace(b"three seconds", b"four seconds")
    assert fake.docs[doc].lock is None
    # Elements nobody touched keep their handles.
    assert (await tools("read_document", document_id=doc, handle="e7"))[
        "element"
    ] == "step"


async def test_edits_outside_the_scope_write_nothing(tools, fake):
    doc = fake.add_doc(fake.add_folder(), "t.dita", content=TOPIC)
    await tools("begin_work", title="t", intent="i")
    scope = await scoped(tools, doc, "e5")
    result = await tools(
        "edit_document",
        document_id=doc,
        scope_id=scope,
        operations=[
            {
                "op": "replace_text",
                "target": "e6",
                "find": "three",
                "replace_with": "five",
            },
            {"op": "remove_element", "target": "e7"},
        ],
        reason="r",
    )
    assert "outside the declared scope" in result["error"]
    assert "Operation 2" in result["error"]
    assert fake.docs[doc].content == TOPIC
    assert not [w for w in fake.writes() if "/content" in w.url.path]


async def test_scopes_belong_to_their_document_and_work(tools, fake):
    folder = fake.add_folder()
    a = fake.add_doc(folder, "a.dita", content=TOPIC)
    b = fake.add_doc(folder, "b.dita", content=TOPIC)
    assert (
        "begin_work"
        in (
            await tools(
                "declare_scope", document_id=a, targets=[{"handle": "e1"}], reason="r"
            )
        )["error"]
    )
    await tools("begin_work", title="t", intent="i")
    scope = await scoped(tools, a, "e2")
    op = [
        {
            "op": "replace_text",
            "target": "e2",
            "find": "Calibrating",
            "replace_with": "Calibrate",
        }
    ]
    wrong = await tools(
        "edit_document", document_id=b, scope_id=scope, operations=op, reason="r"
    )
    assert "is for document" in wrong["error"]
    report = await tools("finish_work", summary="s")
    assert report["scopes"][0]["targets"] == [
        {"handle": "e2", "element": "title", "path": "/task/title"}
    ]
    await tools("begin_work", title="t2", intent="i")
    stale = await tools(
        "edit_document", document_id=a, scope_id=scope, operations=op, reason="r"
    )
    assert "Unknown scope" in stale["error"]


async def test_unknown_handles_and_no_op_edits(tools, fake):
    doc = fake.add_doc(fake.add_folder(), "t.dita", content=TOPIC)
    await tools("begin_work", title="t", intent="i")
    bad = await tools(
        "declare_scope", document_id=doc, targets=[{"handle": "e99"}], reason="r"
    )
    assert "isn't a handle" in bad["error"]
    scope = await scoped(tools, doc, "e1")
    same = await tools(
        "edit_document",
        document_id=doc,
        scope_id=scope,
        operations=[
            {"op": "set_attribute", "target": "e1", "name": "id", "value": "cal"}
        ],
        reason="r",
    )
    assert "as it was" in same["error"]


async def test_tracked_edits_become_suggestions(tools, fake):
    doc = fake.add_doc(fake.add_folder(), "t.dita", content=TOPIC)
    await tools("begin_work", title="t", intent="i")
    scope = await scoped(tools, doc, "e4")
    result = await tools(
        "edit_document",
        document_id=doc,
        scope_id=scope,
        operations=[
            {
                "op": "replace_text",
                "target": "e6",
                "find": "three",
                "replace_with": "five",
            },
            {"op": "remove_element", "target": "e7"},
        ],
        reason="Firmware 2 timings",
        track_changes=True,
    )
    assert result["track_changes"] is True
    ids = [r["suggestion_ids"][0] for r in result["operations"]]
    listed = await tools("list_reviews", document_id=doc)
    assert [(r["id"], r["type"], r["text"]) for r in listed["reviews"]] == [
        (ids[0], "insertion", "five"),
        (ids[0], "deletion", "three"),
        (ids[1], "deletion", "Wait for the display."),
    ]
    await tools(
        "resolve_suggestion",
        document_id=doc,
        suggestion_id=ids[0],
        action="accept",
        reason="ok",
    )
    await tools(
        "resolve_suggestion",
        document_id=doc,
        suggestion_id=ids[1],
        action="reject",
        reason="keep it",
    )
    assert fake.docs[doc].content == TOPIC.replace(b"three", b"five")


async def test_other_peoples_review_markup_is_protected(tools, fake):
    reviewed = TOPIC.replace(
        b"Wait for",
        b"<?ezd-review-change 11111111-1111-4111-8111-111111111111:ct-att-ins:"
        b"pat@example.com:1:[att-name='audience']?>Wait for",
    )
    doc = fake.add_doc(fake.add_folder(), "t.dita", content=reviewed)
    await tools("begin_work", title="t", intent="i")
    scope = await scoped(tools, doc, "e4")
    result = await tools(
        "edit_document",
        document_id=doc,
        scope_id=scope,
        operations=[{"op": "replace_content", "target": "e8", "xml": "Wait."}],
        reason="r",
    )
    assert "pat@example.com" in result["error"]
    assert fake.docs[doc].content == reviewed


async def test_edits_are_audited_with_whole_document_rewrites_flagged(
    tools, fake, tmp_path
):
    doc = fake.add_doc(fake.add_folder(), "t.dita", content=TOPIC)
    work = await tools("begin_work", title="t", intent="i")
    scope = await scoped(tools, doc, "e1")
    await tools(
        "edit_document",
        document_id=doc,
        scope_id=scope,
        operations=[
            {
                "op": "replace_text",
                "target": "e6",
                "find": "three",
                "replace_with": "five",
            }
        ],
        reason="r",
    )
    await tools(
        "edit_document",
        document_id=doc,
        scope_id=scope,
        operations=[
            {"op": "replace_content", "target": "e1", "xml": "<title>New</title>"}
        ],
        reason="Start over",
    )
    log = (tmp_path / "work" / f"{work['work_id']}.jsonl").read_text()
    edits = [json.loads(line) for line in log.splitlines() if '"event": "edit"' in line]
    assert [e["rewrites_document"] for e in edits] == [False, True]
    assert edits[0]["operations"] == [{"op": "replace_text", "target": "e6"}]
    scopes = [
        json.loads(line) for line in log.splitlines() if '"declare_scope"' in line
    ]
    assert scopes[0]["targets"] == [
        {"handle": "e1", "element": "task", "path": "/task"}
    ]


async def test_replace_file_doesnt_rewrite_xml_documents(tools, fake, uploads):
    doc = fake.add_doc(fake.add_folder(), "t.dita", content=TOPIC)
    (uploads / "t.dita").write_bytes(b"<task id='cal'><title>Other</title></task>")
    await tools("begin_work", title="t", intent="i")
    result = await tools(
        "replace_file", document_id=doc, path=str(uploads / "t.dita"), reason="r"
    )
    assert "edit_document" in result["error"]
    assert fake.docs[doc].content == TOPIC


# Inline scope on edit_document (an edit with none is refused: see
# test_guarantees_workflow)


async def test_inline_targets_confine_the_edit(tools, fake):
    doc = fake.add_doc(fake.add_folder(), "t.dita", content=TOPIC)
    await tools("begin_work", title="t", intent="i")
    result = await tools(
        "edit_document",
        document_id=doc,
        targets=[{"handle": "e5"}],
        operations=[
            {
                "op": "replace_text",
                "target": "e6",
                "find": "three",
                "replace_with": "five",
            },
            {"op": "remove_element", "target": "e7"},
        ],
        reason="r",
    )
    assert "outside the declared scope" in result["error"]
    assert fake.docs[doc].content == TOPIC
    ok = await tools(
        "edit_document",
        document_id=doc,
        targets=[{"handle": "e5"}],
        operations=[
            {
                "op": "replace_text",
                "target": "e6",
                "find": "three",
                "replace_with": "five",
            }
        ],
        reason="r",
    )
    assert ok["status"] == "committed"


async def test_an_element_added_next_to_a_target_is_shown(tools, fake):
    """A target covers inserting right after it; the new element is outside
    the target, so the result shows it too, with its handle."""
    doc = fake.add_doc(fake.add_folder(), "t.dita", content=TOPIC)
    await tools("begin_work", title="t", intent="i")
    result = await tools(
        "edit_document",
        document_id=doc,
        targets=[{"handle": "e7"}],
        operations=[
            {
                "op": "insert_element",
                "target": "e7",
                "position": "after",
                "xml": "<step><cmd>Release CAL.</cmd></step>",
            }
        ],
        reason="r",
    )
    assert result["status"] == "committed", result
    shown = [u["handle"] for u in result["updated"]]
    new = result["operations"][0]["handle"]
    assert shown == ["e7", new]
    assert "Release CAL." in result["updated"][1]["xml"]


async def test_scope_id_and_targets_are_mutually_exclusive(tools, fake):
    doc = fake.add_doc(fake.add_folder(), "t.dita", content=TOPIC)
    await tools("begin_work", title="t", intent="i")
    scope = await scoped(tools, doc, "e5")
    result = await tools(
        "edit_document",
        document_id=doc,
        scope_id=scope,
        targets=[{"handle": "e5"}],
        operations=[
            {
                "op": "replace_text",
                "target": "e6",
                "find": "three",
                "replace_with": "five",
            }
        ],
        reason="r",
    )
    assert "not both" in result["error"]


async def test_edit_audit_records_each_edit(tools, fake, tmp_path):
    doc = fake.add_doc(fake.add_folder(), "t.dita", content=TOPIC)
    work = await tools("begin_work", title="t", intent="i")
    await tools(
        "edit_document",
        document_id=doc,
        targets=[{"handle": "e7"}],
        operations=[
            {
                "op": "set_attribute",
                "target": "e7",
                "name": "importance",
                "value": "low",
            }
        ],
        reason="confined",
    )
    log = (tmp_path / "work" / f"{work['work_id']}.jsonl").read_text()
    edits = [json.loads(line) for line in log.splitlines() if '"event": "edit"' in line]
    assert [(e["rewrites_document"], e["operations"][0]["target"]) for e in edits] == [
        (False, "e7")
    ]


# Review actions as edit_document operations


async def test_comment_and_resolve_through_edit_document(tools, fake):
    doc = fake.add_doc(fake.add_folder(), "t.dita", content=TOPIC)
    await tools("begin_work", title="t", intent="i")
    added = await tools(
        "edit_document",
        document_id=doc,
        operations=[
            {
                "op": "comment",
                "target": "e6",
                "text": "Is CAL the right label?",
                "after": "Press CAL",
            }
        ],
        reason="Question for the SME",
        targets=[{"handle": "e1"}],
    )
    comment_id = added["operations"][0]["comment_id"]
    assert 'author="user@example.com"'.encode() in fake.docs[doc].content
    listed = await tools("list_reviews", document_id=doc)
    assert listed["draft_comments"][0]["text"] == "Is CAL the right label?"
    resolved = await tools(
        "edit_document",
        document_id=doc,
        operations=[
            {
                "op": "resolve_comment",
                "comment_id": comment_id,
                "disposition": "completed",
            }
        ],
        reason="Confirmed CAL",
        targets=[{"handle": "e1"}],
    )
    assert resolved["status"] == "committed"
    assert b'disposition="completed"' in fake.docs[doc].content


async def test_resolve_comment_by_handle_for_a_comment_with_no_id(tools, fake):
    seeded = TOPIC.replace(
        b"Wait for the display.",
        b'Wait for the display.<draft-comment author="pat@example.com" disposition="open">Check this.</draft-comment>',
    )
    doc = fake.add_doc(fake.add_folder(), "t.dita", content=seeded)
    await tools("begin_work", title="t", intent="i")
    found = await tools("find_in_document", document_id=doc, xpath="//draft-comment")
    handle = found["matches"][0]["handle"]
    result = await tools(
        "edit_document",
        document_id=doc,
        operations=[
            {"op": "resolve_comment", "target": handle, "disposition": "completed"}
        ],
        reason="Addressed Pat's note",
        targets=[{"handle": "e1"}],
    )
    assert result["status"] == "committed"
    assert b'disposition="completed"' in fake.docs[doc].content
    assert b'author="pat@example.com"' in fake.docs[doc].content


async def test_resolve_suggestion_through_edit_document(tools, fake):
    doc = fake.add_doc(fake.add_folder(), "t.dita", content=TOPIC)
    await tools("begin_work", title="t", intent="i")
    suggested = await tools(
        "edit_document",
        document_id=doc,
        operations=[
            {
                "op": "replace_text",
                "target": "e6",
                "find": "three",
                "replace_with": "five",
            }
        ],
        reason="Suggest firmware 2 timing",
        track_changes=True,
        targets=[{"handle": "e1"}],
    )
    sid = suggested["operations"][0]["suggestion_ids"][0]
    accepted = await tools(
        "edit_document",
        document_id=doc,
        operations=[
            {"op": "resolve_suggestion", "suggestion_id": sid, "action": "accept"}
        ],
        reason="Accept the timing change",
        targets=[{"handle": "e1"}],
    )
    assert accepted["status"] == "committed"
    assert fake.docs[doc].content == TOPIC.replace(b"three", b"five")


async def test_a_reviewer_can_suggest_and_comment_in_one_call(tools, fake):
    doc = fake.add_doc(fake.add_folder(), "t.dita", content=TOPIC)
    await tools("begin_work", title="t", intent="i")
    result = await tools(
        "edit_document",
        document_id=doc,
        operations=[
            {
                "op": "replace_text",
                "target": "e6",
                "find": "three",
                "replace_with": "five",
            },
            {
                "op": "comment",
                "target": "e8",
                "text": "[TICKET] Does this step need the display value?",
            },
        ],
        reason="Review round 1",
        track_changes=True,
        targets=[{"handle": "e1"}],
    )
    assert result["status"] == "committed"
    listed = await tools("list_reviews", document_id=doc)
    assert [r["type"] for r in listed["reviews"]] == ["insertion", "deletion"]
    assert listed["draft_comments"][0]["text"].startswith("[TICKET]")
    # The content change is a suggestion (not yet applied): the original text is
    # kept as a tracked deletion, with the new text as a tracked insertion.
    assert (
        b":ct-ins:" in fake.docs[doc].content and b":ct-del:" in fake.docs[doc].content
    )
    assert b"three" in fake.docs[doc].content and b"five" in fake.docs[doc].content


async def test_suspend_list_and_resume_through_the_tools(tools, fake):
    folder = fake.add_folder()
    doc = fake.add_doc(folder, "notes.md", content=b"one", mime_type="text/markdown")
    work = await tools("begin_work", title="Paused work", intent="Test pausing")
    await tools("update_document_content", document_id=doc, content="two", reason="r")
    paused = await tools("suspend_work", note="Next: update b.dita")
    assert paused["suspended"] is True

    listed = await tools("list_work")
    assert listed["active"] is None
    assert listed["suspended"][0]["note"] == "Next: update b.dita"

    resumed = await tools("resume_work", work_id=work["work_id"])
    assert resumed["changed_while_paused"] == []
    assert (await tools("current_work"))["work_id"] == work["work_id"]


async def test_resume_work_checks_the_work_id(tools):
    result = await tools("resume_work", work_id="../x")
    assert "Invalid arguments" in result["error"]


async def test_analyze_impact_through_the_tool(tools, fake):
    folder = fake.add_folder()
    target = fake.add_doc(folder, "t.dita", content=b'<topic id="t"/>')
    source = fake.add_doc(
        folder, "s.dita", content=b'<topic><p conref="t.dita#t"/></topic>'
    )
    fake.link(source, target, "t")
    result = await tools("analyze_impact", document_ids=[target])
    assert result["impacted"][0]["kinds"] == ["reuse"]
    too_deep = await tools("analyze_impact", document_ids=[target], depth=9)
    assert "Invalid arguments" in too_deep["error"]


@pytest.mark.parametrize(
    "operation,tool",
    [
        ({"op": "comment", "target": "e1", "text": "hi"}, "add_draft_comment"),
        (
            {"op": "resolve_comment", "disposition": "completed"},
            "resolve_draft_comment",
        ),
        (
            {
                "op": "resolve_suggestion",
                "suggestion_id": "11111111-1111-4111-8111-111111111111",
                "action": "accept",
            },
            "resolve_suggestion",
        ),
    ],
)
async def test_edit_document_refuses_review_operations_whose_tool_is_off(
    tools, fake, settings, operation, tool
):
    folder = fake.add_folder()
    doc = fake.add_doc(folder, "a.dita", content=b"<topic><title>T</title></topic>")
    settings.heretto_disable_tools = tool
    await tools("begin_work", title="Review", intent="Test switches")
    await tools("read_document", document_id=doc)
    result = await tools(
        "edit_document",
        document_id=doc,
        operations=[operation],
        reason="r",
        targets=[{"handle": "e1"}],
    )
    assert tool in result["error"]
    assert fake.writes() == []


async def test_finish_work_leaves_out_impact_when_its_tool_is_off(tools, settings):
    settings.heretto_disable_tools = "analyze_impact"
    await tools("begin_work", title="Nothing", intent="Test switches")
    report = await tools("finish_work", summary="done")
    assert "impact" not in report


async def test_find_in_document_clips_long_values(tools, fake):
    folder = fake.add_folder()
    body = "".join(f"<p>{'word ' * 40}</p>" for _ in range(400))  # ~80 KB of text
    doc = fake.add_doc(folder, "big.dita", content=f"<topic>{body}</topic>".encode())
    found = await tools("find_in_document", document_id=doc, xpath="string(/)")
    assert len(found["value"]) <= 30_000
    assert found["truncated"] is True


async def test_begin_work_lists_the_configured_work_types(tools, monkeypatch):
    from dataclasses import replace as replaced

    manager = server_module.here.manager
    monkeypatch.setattr(
        manager,
        "settings",
        replaced(
            manager.settings,
            work_types={"bulk-metadata": "Status and audience changes only"},
            work_type_locking={"bulk-metadata": manager.settings.locking},
        ),
    )
    [begin] = [
        t for t in await server_module.handle_list_tools() if t.name == "begin_work"
    ]
    kind = begin.inputSchema["properties"]["kind"]
    assert kind["enum"] == ["bulk-metadata"]
    assert "Status and audience changes only" in kind["description"]
    # The shared definition isn't changed.
    [shared] = [t for t in server_module.TOOLS if t.name == "begin_work"]
    assert "enum" not in shared.inputSchema["properties"]["kind"]


async def test_begin_work_takes_the_branch(tools, fake):
    fake.add_folder()  # dev
    fake.add_folder(parent_path="production/docs/documents")
    refused = await tools("begin_work", title="t", intent="i")
    assert "Choose the branch" in refused["error"]
    work = await tools("begin_work", title="t", intent="i", branch="production")
    assert work["branch"] == "production"
    assert (await tools("current_work"))["branch"] == "production"


async def test_a_removal_shows_what_was_removed(tools, fake):
    """An agent that targets the wrong handle can see it from the result
    (found 2026-11-24: an agent removed the Status screen instead of PUR and
    reported success, because the result only said "removed": true)."""
    doc = fake.add_doc(fake.add_folder(), "t.dita", content=TOPIC)
    await tools("begin_work", title="t", intent="i")
    await tools("read_document", document_id=doc)
    result = await tools(
        "edit_document",
        document_id=doc,
        operations=[{"op": "remove_element", "target": "e7"}],
        reason="Drop the waiting step",
        targets=[{"handle": "e7"}],
    )
    [removed] = [u for u in result["updated"] if u["handle"] == "e7"]
    assert removed["removed"] is True
    assert removed["element"] == "step"
    assert "Wait for the display." in removed["xml"]


# The organization's configuration through the tools


async def test_templates_through_the_tools(tools, fake):
    listed = await tools("list_templates")
    assert listed[0] == {
        "label": "Task",
        "description": "A procedure",
        "content_type": "Task",
        "template_id": "tpl-task",
    }
    template = await tools("get_template", template="troubleshooting")
    assert template["template_id"] == "tpl-trouble"
    assert template["content"].startswith("<!DOCTYPE troubleshooting")
    assert template["filled_by_create_document"] == [
        "[RANDOM]",
        "[REQUESTED_FILE_NAME_WITHOUT_EXTENSION]",
    ]
    assert template["for_you_to_fill"] == [
        "[CURRENT_USER_FIRSTNAME]",
        "[CURRENT_USER_LASTNAME]",
        "[PRODUCT_NAME]",
    ]
    missing = await tools("get_template", template="nope")
    assert "list_templates" in missing["error"]


async def test_create_document_from_a_template_tool(tools, fake):
    folder = fake.add_folder()
    work = await tools("begin_work", title="New task", intent="test")
    assert [s["editing"] for s in work["statuses"]][:3] == [
        "full",
        "full",
        "suggesting",
    ]
    created = await tools(
        "create_document",
        folder_id=folder,
        name="calibrate.dita",
        template="tpl-task",
        reason="New calibration task",
    )
    content = fake.docs[created["document_id"]].content
    assert b"<title>calibrate</title>" in content
    refused = await tools(
        "create_document",
        folder_id=folder,
        name="t.dita",
        template="Troubleshooting",
        reason="r",
    )
    assert "[PRODUCT_NAME]" in refused["error"]
    neither = await tools(
        "create_document", folder_id=folder, name="x.dita", reason="r"
    )
    assert "content, or a template" in neither["error"]


async def test_refusal_by_status_through_the_tools(tools, fake):
    doc = fake.add_doc(
        fake.add_folder(), "a.dita", b"<topic><p>Old</p></topic>", status="in_review"
    )
    await tools("begin_work", title="Edit", intent="test")
    edit = {"op": "replace_text", "target": "e2", "find": "Old", "replace_with": "New"}
    refused = await tools(
        "edit_document",
        document_id=doc,
        operations=[edit],
        reason="r",
        targets=[{"handle": "e1"}],
    )
    assert "In Review" in refused["error"] and "track_changes" in refused["error"]
    tracked = await tools(
        "edit_document",
        document_id=doc,
        operations=[edit],
        reason="r",
        track_changes=True,
        targets=[{"handle": "e1"}],
    )
    assert tracked["status"] == "committed"


# Saying who the agent is connected as (found in the first infodev trial: a
# session with the wrong settings only showed up as a puzzling refusal).


async def test_begin_and_current_work_name_the_connection(tools, settings, monkeypatch):
    monkeypatch.setattr(server_module, "settings_source", lambda: SETTINGS_PATH)
    started = await tools("begin_work", title="t", intent="i")
    connection = started["connection"]
    assert connection["account"] == settings.auth_account
    assert connection["instance"] == settings.base_url
    assert connection["settings"] == SETTINGS_PATH  # the full block, in full
    assert connection["changes"] == "anywhere the account can"
    assert (await tools("current_work"))["connection"] == connection
    assert "api_token" not in json.dumps(connection).lower()


SETTINGS_PATH = "/Users/someone/.heretto-ccms-mcp/.env"


def assert_minimal_connection(message, settings):
    """Security scan 2026-11-30 B8: refusals name the account, where changes
    are allowed and the settings file's name, but not the instance or the
    file's full path (which names the user's home folder)."""
    assert f"Connected as {settings.auth_account}" in message
    assert "settings from .env;" in message
    assert SETTINGS_PATH not in message and "/Users/someone" not in message
    assert settings.base_url not in message
    assert urlparse(settings.base_url).hostname not in message


async def test_policy_refusals_name_the_connection(tools, fake, settings, monkeypatch):
    from heretto_ccms_mcp.policy import Scope

    monkeypatch.setattr(server_module, "settings_source", lambda: SETTINGS_PATH)
    folder = fake.add_folder()
    doc = fake.add_doc(folder, "a.txt", content=b"x", mime_type="text/plain")
    await tools("begin_work", title="t", intent="i")
    server_module.here.client.policy = Policy(
        Access.WRITE,
        Access.READ,
        scopes=(Scope(("dev", "docs", "documents", "elsewhere"), Access.WRITE),),
    )
    refused = await tools(
        "update_document_content", document_id=doc, content="y", reason="r"
    )
    message = refused["error"]
    assert_minimal_connection(message, settings)
    assert "changes allowed only in dev/docs/documents/elsewhere" in message


async def test_a_branch_refusal_names_the_connection(
    tools, fake, settings, monkeypatch
):
    from heretto_ccms_mcp.policy import Scope

    monkeypatch.setattr(server_module, "settings_source", lambda: SETTINGS_PATH)
    fake.add_folder()
    fake.extra_branches = ["other"]
    server_module.here.client.policy = Policy(
        Access.WRITE,
        Access.READ,
        scopes=(Scope(("dev",), Access.WRITE),),
    )
    server_module.here.manager.identity = server_module._identity
    refused = await tools("begin_work", title="t", intent="i", branch="other")
    assert "can't change content in branch 'other'" in refused["error"]
    assert_minimal_connection(refused["error"], settings)
    assert "changes allowed only in dev" in refused["error"]


async def test_current_work_points_to_paused_work(tools):
    work = await tools("begin_work", title="Paused", intent="i")
    await tools("suspend_work", note="later")
    current = await tools("current_work")
    assert current["active"] is False
    assert current["paused"] == [
        {"work_id": work["work_id"], "title": "Paused", "interrupted": False}
    ]


async def test_an_upload_refused_as_busy_is_retried(tools, fake, uploads, monkeypatch):
    # Heretto refuses uploads beyond a few at once with 412 "too many open
    # requests" before doing anything (seen live): retried, briefly.
    from heretto_ccms_mcp import client as client_module

    monkeypatch.setattr(client_module, "UPLOAD_BUSY_WAIT", 0)
    fake.upload_busy = 2
    folder = fake.add_folder()
    (uploads / "panel.png").write_bytes(PNG)
    await tools("begin_work", title="t", intent="i")
    result = await tools(
        "upload_file", folder_id=folder, path=str(uploads / "panel.png"), reason="r"
    )
    assert result["status"] == "committed"
    assert len(_web_uploads(fake)) == 3


async def test_other_upload_failures_are_not_retried(tools, fake, uploads, monkeypatch):
    from heretto_ccms_mcp import client as client_module

    monkeypatch.setattr(client_module, "UPLOAD_BUSY_WAIT", 0)
    fake.upload_error = "Disk quota exceeded"
    folder = fake.add_folder()
    (uploads / "panel.png").write_bytes(PNG)
    await tools("begin_work", title="t", intent="i")
    result = await tools(
        "upload_file", folder_id=folder, path=str(uploads / "panel.png"), reason="r"
    )
    assert "error" in result
    assert len(_web_uploads(fake)) == 1


async def test_uploads_go_one_at_a_time(settings, fake):
    # Several uploads started together are sent one after another.
    import asyncio

    import httpx

    from heretto_ccms_mcp.client import HerettoCCMSClient

    in_flight, most = 0, 0

    async def handler(request):
        nonlocal in_flight, most
        upload = request.url.path == "/ezdnxtgen/database-upload"
        if upload:
            in_flight += 1
            most = max(most, in_flight)
            await asyncio.sleep(0.01)
        try:
            return fake.handler(request)
        finally:
            if upload:
                in_flight -= 1

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ccms = HerettoCCMSClient(
        settings, http_client=http, policy=Policy(Access.WRITE, Access.WRITE)
    )
    folder = fake.add_folder()
    await asyncio.gather(
        *(
            ccms.create_document(folder, f"p{i}.png", PNG + bytes([i]), "image/png")
            for i in range(4)
        )
    )
    assert most == 1


async def test_work_begun_while_saved_settings_load_is_kept(
    tools, fake, settings, tmp_path, monkeypatch
):
    """Settings saved while idle start a reload; if the agent begins work and
    locks a document before the new settings are ready, the reload waits for
    the work instead of replacing it (2026-12-14 security scan)."""
    import asyncio

    from heretto_ccms_mcp.policy import Access, Policy
    from heretto_ccms_mcp.workflow import build_workflow_settings

    from .test_workflow import with_statuses

    folder = fake.add_folder()
    doc = fake.add_doc(folder, "a.dita", content=b"<topic><p>v1</p></topic>")
    running = server_module.here.manager
    ready = asyncio.Event()

    async def slow_build():
        await ready.wait()
        http = httpx.AsyncClient(transport=httpx.MockTransport(fake.handler))
        ccms = HerettoCCMSClient(
            settings, http_client=http, policy=Policy(Access.WRITE, Access.WRITE)
        )
        work = WorkManager(
            ccms, build_workflow_settings(with_statuses()),
            AgentState(tmp_path, "acct"), agent_id="docs-bot",
        )
        return settings, ccms, work, ccms.policy, None

    async def narrowed():
        return "narrowed"

    monkeypatch.setattr(server_module, "_build", slow_build)
    monkeypatch.setattr(server_module, "_narrow_now", narrowed)
    reload = asyncio.create_task(server_module._settings_saved())
    await asyncio.sleep(0.05)
    await tools("begin_work", title="t", intent="i")
    assert (await tools("checkout_document", document_id=doc))["status"] == "checked_out"
    ready.set()
    assert await reload == "narrowed"
    assert server_module.here.manager is running
    assert server_module.here.reload_pending
    assert (await tools("current_work"))["active"]
