"""Documents: create, read, update content and metadata, bundle."""

import io
import zipfile

from .harness import dita_topic


async def test_create_and_read_document(sandbox):
    doc_id = await sandbox.create_topic("intro.dita", "Introduction", "Hello")

    info = await sandbox.client.get_document_info(doc_id)
    assert info["id"] == doc_id
    assert info["name"]["_text"] == "intro.dita"
    assert info["xmldb-uri"]["_text"] == f"{sandbox.path}/intro.dita"

    content = await sandbox.client.get_document_content(doc_id)
    assert b"<title" in content and b"Introduction" in content
    assert b"Hello" in content


async def test_create_with_metadata(sandbox):
    doc_id = await sandbox.create_topic(
        "tagged.dita", "Tagged", metadata={"status": "in_review"}
    )
    assert (await sandbox.metadata(doc_id))["status"] == "in_review"


async def test_server_detects_content_type(sandbox):
    doc_id = await sandbox.create_topic("typed.dita", "Typed")
    assert (await sandbox.metadata(doc_id))["content-type"] == "Topic"


async def test_create_empty_placeholder(sandbox):
    doc_id = await sandbox.client.create_document(sandbox.folder_id, "empty.dita", b"")
    info = await sandbox.client.get_document_info(doc_id)
    assert info["name"]["_text"] == "empty.dita"


async def test_update_content(sandbox):
    doc_id = await sandbox.create_topic("edit.dita", "Before", "v1")
    await sandbox.client.update_document_content(
        doc_id, dita_topic("edit", "After", "v2")
    )
    content = await sandbox.client.get_document_content(doc_id)
    assert b"After" in content and b"v2" in content
    assert (await sandbox.metadata(doc_id))["title"] == "After"


async def test_update_metadata(sandbox):
    doc_id = await sandbox.create_topic("meta.dita", "Meta")
    await sandbox.client.update_metadata(doc_id, {"status": "approved"})
    assert (await sandbox.metadata(doc_id))["status"] == "approved"


async def test_bundle_contains_map_and_dependencies(sandbox):
    await sandbox.create_topic("child.dita", "Child")
    map_id = await sandbox.create_map("book.ditamap", "Book", ["child.dita"])

    bundle = await sandbox.client.get_document_bundle(map_id)
    names = zipfile.ZipFile(io.BytesIO(bundle)).namelist()
    assert any(n.endswith("book.ditamap") for n in names)
    assert any(n.endswith("child.dita") for n in names)
    assert "__manifest__.xml" in names
