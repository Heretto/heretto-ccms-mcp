"""Files: uploads keep their bytes and get the right stored type, topics can
reference them, and images come back as images."""

import base64
import struct
import zlib

import mcp.types as types
import pytest

from .harness import ToolError


def png(width: int = 2, height: int = 2, shade: int = 0) -> bytes:
    """A small valid PNG, so Heretto sees a real image."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    rows = b"".join(b"\x00" + bytes([shade, 0, 0]) * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4"><rect width="4" height="4"/></svg>'
PDF = (
    b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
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
    # Heretto stores only XML or binary as the type; the name carries the rest.
    client = sandbox.client
    binary = {"application/octet-stream"}
    assert _stored_mime(await client.get_document_info(image_id)) in binary | {
        "image/png"
    }
    assert _stored_mime(await client.get_document_info(pdf_id)) in binary | {
        "application/pdf"
    }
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
    assert (await client.get_document_info(doc_id))["name"]["_text"] == "logo.png"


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
