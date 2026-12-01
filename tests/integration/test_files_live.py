"""Files: uploads keep their bytes and get the right stored type, topics can
reference them, and images come back as images."""

import base64
import os
import struct
import zlib

import mcp.types as types
import pytest

from heretto_ccms_mcp.client import PartialCreateError

from .harness import ToolError, eventually

# Heretto keeps each distinct content once, with the type it was first stored
# with, so test images must be new bytes on every run.
RUN = os.urandom(8).hex().encode()


def png(width: int = 2, height: int = 2, shade: int = 0) -> bytes:
    """A small valid PNG, so Heretto sees a real image; unique to this run."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    rows = b"".join(b"\x00" + bytes([shade, 0, 0]) * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"tEXt", b"Comment\x00" + RUN)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4"><rect width="4" height="4"/></svg>'
PDF = (
    b"%PDF-1.4\n%" + RUN + b"\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
    b"2 0 obj<</Type/Pages/Kids[]/Count 0>>endobj\n"
    b"trailer<</Root 1 0 R>>\n%%EOF\n"
)


@pytest.fixture
def uploads(tmp_path, live_settings, monkeypatch):
    root = (tmp_path / "uploads").resolve()
    root.mkdir()
    monkeypatch.setattr(live_settings, "heretto_upload_dirs", str(root))
    return root


def _stored_mime(info) -> str:
    return (info.get("mime-type") or {}).get("_text")


async def _search_types(client, sandbox, word) -> dict:
    """File name to the type search reports, once the file's type is in."""
    result = await client.search(word, folder=sandbox.search_uri)
    types_by_name = {
        (hit.get("fileEntity") or {})
        .get("name"): (hit.get("fileEntity") or {})
        .get("mimeType")
        for hit in result.get("hits") or []
    }
    assert any(t and t != "application/octet-stream" for t in types_by_name.values())
    return types_by_name


async def _content_result(tool_module, document_id):
    handler = tool_module.server.request_handlers[types.CallToolRequest]
    request = types.CallToolRequest(
        method="tools/call",
        params=types.CallToolRequestParams(
            name="get_document_content", arguments={"document_id": document_id}
        ),
    )
    return (await handler(request)).root


async def test_uploaded_files_keep_bytes_and_type(sandbox, tools, uploads):
    from heretto_ccms_mcp import server as server_module

    image = png()
    (uploads / "panel.png").write_bytes(image)
    (uploads / "datasheet.pdf").write_bytes(PDF)
    await tools.call("begin_work", title="Upload files", intent="integration test")

    uploaded = await tools.call(
        "upload_file",
        folder_id=sandbox.folder_id,
        path=str(uploads / "panel.png"),
        reason="Front panel image",
    )
    pdf = await tools.call(
        "upload_file",
        folder_id=sandbox.folder_id,
        path=str(uploads / "datasheet.pdf"),
        reason="Datasheet",
    )
    svg = await tools.call(
        "create_document",
        folder_id=sandbox.folder_id,
        name="icon.svg",
        content=SVG.decode(),
        reason="Icon",
    )
    report = await tools.call("finish_work", summary="Uploaded three files")

    image_id, pdf_id, svg_id = (
        uploaded["document_id"],
        pdf["document_id"],
        svg["document_id"],
    )
    assert {image_id, pdf_id, svg_id} <= set(report["documents_changed"])
    # Stored with their real types, as files uploaded in Heretto are (the
    # REST create alone would store application/octet-stream).
    client = sandbox.client
    assert uploaded["stored_type"] == "image/png" and "warning" not in uploaded
    assert pdf["stored_type"] == "application/pdf" and "warning" not in pdf
    assert _stored_mime(await client.get_document_info(image_id)) == "image/png"
    assert _stored_mime(await client.get_document_info(pdf_id)) == "application/pdf"
    hits = await eventually(
        lambda: _search_types(client, sandbox, "panel"), what="panel.png indexed"
    )
    assert hits["panel.png"] == "image/png"
    assert _stored_mime(await client.get_document_info(svg_id)) in {
        "application/xml",
        "image/svg+xml",
    }
    assert await client.get_document_content(image_id) == image
    assert await client.get_document_content(pdf_id) == PDF

    result = await _content_result(server_module, image_id)
    assert result.content[0].type == "image"
    assert result.content[0].mimeType == "image/png"
    assert base64.b64decode(result.content[0].data) == image


async def test_replace_file_keeps_the_type(sandbox, tools, uploads):
    (uploads / "logo.png").write_bytes(png(shade=0))
    (uploads / "logo-v2.png").write_bytes(png(shade=200))
    (uploads / "logo.pdf").write_bytes(PDF)
    await tools.call("begin_work", title="Replace logo", intent="integration test")
    created = await tools.call(
        "upload_file",
        folder_id=sandbox.folder_id,
        path=str(uploads / "logo.png"),
        reason="Logo",
    )
    doc_id = created["document_id"]
    replaced = await tools.call(
        "replace_file",
        document_id=doc_id,
        path=str(uploads / "logo-v2.png"),
        reason="New logo colour",
    )
    assert replaced["status"] == "committed"
    assert replaced["stored_type"] == "image/png" and "warning" not in replaced
    with pytest.raises(
        ToolError, match="is image/png, but the file is application/pdf"
    ):
        await tools.call(
            "replace_file",
            document_id=doc_id,
            path=str(uploads / "logo.pdf"),
            reason="Wrong type",
        )
    await tools.call("finish_work", summary="Replaced the logo")

    client = sandbox.client
    assert await client.get_document_content(doc_id) == png(shade=200)
    info = await client.get_document_info(doc_id)
    assert info["name"]["_text"] == "logo.png"
    assert _stored_mime(info) == "image/png"


async def test_replace_file_corrects_an_octet_stream_image(sandbox, tools, uploads):
    # How upload_file stored images before 2026-11-29: the REST create alone.
    client = sandbox.client
    old = png(3, 3, 17)  # bytes no other test stores
    doc_id = await client.create_document(
        sandbox.folder_id, "old-upload.png", old, "application/octet-stream"
    )
    assert _stored_mime(await client.get_document_info(doc_id)) == (
        "application/octet-stream"
    )
    (uploads / "old-upload.png").write_bytes(png(shade=90))
    (uploads / "same-bytes.png").write_bytes(old)
    await tools.call("begin_work", title="Fix image type", intent="integration test")
    # The same bytes keep the type they were first stored with, and say so.
    same = await tools.call(
        "upload_file",
        folder_id=sandbox.folder_id,
        path=str(uploads / "same-bytes.png"),
        reason="A copy of the old upload",
    )
    assert same["stored_type"] == "application/octet-stream"
    assert "exact bytes" in same["warning"]
    replaced = await tools.call(
        "replace_file",
        document_id=doc_id,
        path=str(uploads / "old-upload.png"),
        reason="Store the image with its real type",
    )
    report = await tools.call("finish_work", summary="Corrected the type")

    assert replaced["status"] == "committed"
    assert replaced["stored_type"] == "image/png" and "warning" not in replaced
    assert doc_id in report["documents_changed"]
    info = await client.get_document_info(doc_id)  # the same document, in place
    assert (info["name"]["_text"], _stored_mime(info)) == (
        "old-upload.png",
        "image/png",
    )
    assert await client.get_document_content(doc_id) == png(shade=90)
    folder = await client.get_folder(sandbox.folder_id)
    # Replaced in place: no second old-upload file was made.
    assert str(folder).count("old-upload") == 1
    hits = await eventually(
        lambda: _search_types(client, sandbox, "old-upload"),
        what="old-upload.png re-indexed",
    )
    assert hits["old-upload.png"] == "image/png"


async def test_an_upload_to_a_taken_name_is_left_as_heretto_stored_it(sandbox):
    # As after a race with the duplicate check: Heretto's web upload stores
    # the file as dup_1.png. Nothing more is written to it, the caller gets
    # its ID to record, and the existing file is untouched.
    client = sandbox.client
    first = await client.create_document(
        sandbox.folder_id, "dup.png", png(shade=10), "image/png"
    )
    with pytest.raises(PartialCreateError, match="dup_1.png") as e:
        await client.create_document(
            sandbox.folder_id, "dup.png", png(shade=99), "image/png"
        )
    info = await client.get_document_info(e.value.document_id)
    assert info["name"]["_text"] == "dup_1.png"
    assert await client.get_document_content(first) == png(shade=10)


async def test_topics_can_reference_uploaded_images(sandbox, tools, uploads):
    (uploads / "diagram.png").write_bytes(png())
    await tools.call("begin_work", title="Topic with image", intent="integration test")
    image = await tools.call(
        "upload_file",
        folder_id=sandbox.folder_id,
        path=str(uploads / "diagram.png"),
        reason="Diagram",
    )
    topic = await tools.call(
        "create_document",
        folder_id=sandbox.folder_id,
        name="with-image.dita",
        content=(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE topic PUBLIC "-//OASIS//DTD DITA Topic//EN" "topic.dtd">\n'
            '<topic id="with-image"><title>With image</title><body>'
            '<fig><image href="diagram.png"/></fig></body></topic>'
        ),
        reason="Topic showing the diagram",
    )
    await tools.call("finish_work", summary="Topic and image")

    assert topic["validation"]["broken_links"] is False
    dependencies = await sandbox.client.get_dependencies(topic["document_id"])
    assert image["document_id"] in str(dependencies)
