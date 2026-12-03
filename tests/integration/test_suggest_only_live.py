"""Suggestions-only mode on a live instance, with the built-in reviewer
profile's rules: a tracked edit lands as a suggestion; an untracked edit and a
new document are refused before anything is sent."""

import pytest

from heretto_ccms_mcp.profile import find_profile

from .harness import ToolError


@pytest.fixture
def work_manager(make_work_manager):
    """A WorkManager following the reviewer profile."""
    config = find_profile("reviewer", "/nonexistent").policy_config()
    assert config.suggest_only is True
    return make_work_manager(
        "reviewer", **config.model_dump(exclude={"version", "access", "scope"})
    )


async def test_reviewer_profile_suggests_and_refuses_direct_changes(sandbox, tools):
    doc_id = await sandbox.create_topic("review.dita", "Review", "Old text")
    before = await sandbox.client.get_document_content(doc_id)
    started = await tools.call("begin_work", title="Suggest only", intent="test")
    assert started["connection"]["suggest_only"] is True
    assert started["mode"].startswith("Suggestions-only mode is on")
    found = await tools.call("find_in_document", document_id=doc_id, xpath="//p")
    (match,) = found["matches"]
    edit = {
        "op": "replace_text",
        "target": match["handle"],
        "find": "Old",
        "replace_with": "New",
    }

    with pytest.raises(ToolError, match="Suggestions-only mode is on"):
        await tools.call(
            "edit_document",
            document_id=doc_id,
            operations=[edit],
            reason="Integration: direct edit",
            targets=[{"handle": "e1"}],
        )
    assert await sandbox.client.get_document_content(doc_id) == before
    with pytest.raises(ToolError, match="Suggestions-only mode is on"):
        await tools.call(
            "create_document",
            folder_id=sandbox.folder_id,
            name="new.dita",
            content=(
                '<!DOCTYPE topic PUBLIC "-//OASIS//DTD DITA Topic//EN" '
                '"topic.dtd"><topic id="n"><title>N</title></topic>'
            ),
            reason="Integration: create",
        )
    listing = await sandbox.client.get_folder(sandbox.folder_id)
    assert "new.dita" not in str(listing)

    result = await tools.call(
        "edit_document",
        document_id=doc_id,
        operations=[edit],
        reason="Integration: suggested edit",
        track_changes=True,
        targets=[{"handle": "e1"}],
    )
    assert result["status"] == "committed"
    content = await sandbox.client.get_document_content(doc_id)
    assert b"ezd-review" in content and b"New" in content
    await tools.call("finish_work", summary="done")
