"""Commit-scoped writes: open, attach writes, finalize."""

import pytest

from .harness import dita_topic


async def test_commit_groups_content_and_metadata_writes(sandbox):
    client = sandbox.client
    topic_id = await sandbox.create_topic("t.dita", "Draft")
    other_id = await sandbox.create_topic("other.dita", "Other")

    commit_id = await client.open_commit("Integration: update topic and status")
    await client.update_document_content(
        topic_id, dita_topic("t", "Revised", "v2"), commit_id=commit_id
    )
    await client.update_metadata(other_id, {"status": "in_review"}, commit_id=commit_id)
    await client.finalize_commit(commit_id, "Integration: update topic and status")

    assert b"Revised" in await client.get_document_content(topic_id)
    assert (await sandbox.metadata(other_id))["status"] == "in_review"


async def test_create_inside_commit(sandbox):
    commit_id = await sandbox.client.open_commit("Integration: new topic")
    doc_id = await sandbox.create_topic("new.dita", "New", commit_id=commit_id)
    await sandbox.client.finalize_commit(commit_id)

    assert b"New" in await sandbox.client.get_document_content(doc_id)


async def test_finalize_without_message(sandbox):
    commit_id = await sandbox.client.open_commit()
    await sandbox.client.finalize_commit(commit_id)


async def test_invalid_commit_id_is_rejected_locally(sandbox):
    doc_id = await sandbox.create_topic("x.dita", "X")
    with pytest.raises(ValueError, match="commit"):
        await sandbox.client.update_metadata(doc_id, {"a": "b"}, commit_id="nope")
