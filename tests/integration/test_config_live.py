"""The organization's configuration on a live Heretto: statuses with their
editing rules, and templates, which live outside the run folder."""

import pytest

from .harness import ToolError


async def test_reads_the_configuration(live_client):
    config = await live_client.org_config(refresh=True)
    assert config.unavailable is None
    modes = {s.name: s.editing for s in config.statuses}
    # The test tenant's rules (docs/internal/heretto-config-api-2026-11.md).
    assert modes["draft"] == "full"
    assert modes["in_review"] == "suggesting"
    assert modes["archived"] == "commenting"
    assert modes["obsoleted"] == "viewing"
    assert any(c.creatable for c in config.content_types)
    assert config.templates


async def test_lists_and_reads_a_template(tools):
    listed = await tools.call("list_templates")
    assert listed and all(t["template_id"] for t in listed)
    task = next((t for t in listed if t["label"] == "Task"), listed[0])
    template = await tools.call("get_template", template=task["template_id"])
    assert template["content"].lstrip().startswith("<")
    assert template["placeholders"] == sorted(
        set(template["placeholders"]), key=template["placeholders"].index
    )
    assert set(template["filled_by_create_document"]) | set(
        template["for_you_to_fill"]
    ) == set(template["placeholders"])


async def test_unknown_status_is_refused(sandbox, tools, work_manager):
    doc = await sandbox.create_topic("status.dita", "Status")
    await tools.call("begin_work", title="Status names", intent="test")
    try:
        with pytest.raises(ToolError, match="no such status"):
            await tools.call(
                "update_metadata",
                document_id=doc,
                metadata={"status": "approved"},
                reason="Integration: unknown status",
            )
        await tools.call(
            "update_metadata",
            document_id=doc,
            metadata={"status": "IN_REVIEW"},
            reason="Integration: configured status, other case",
        )
        assert (await sandbox.metadata(doc))["status"] == "in_review"
    finally:
        await work_manager.finish_work("done")


async def test_in_review_takes_tracked_edits_only(sandbox, tools, work_manager):
    doc = await sandbox.create_topic("review.dita", "In review", "<p>Old text</p>")
    await sandbox.client.update_metadata(doc, {"status": "in_review"})
    await tools.call("begin_work", title="Review edits", intent="test")
    try:
        found = await tools.call("find_in_document", document_id=doc, xpath="//p")
        (match,) = found["matches"]
        edit = {
            "op": "replace_text",
            "target": match["handle"],
            "find": "Old",
            "replace_with": "New",
        }
        with pytest.raises(ToolError, match="track_changes"):
            await tools.call(
                "edit_document",
                document_id=doc,
                operations=[edit],
                reason="Integration: untracked edit in review",
                targets=[{"handle": "e1"}],
            )
        tracked = await tools.call(
            "edit_document",
            document_id=doc,
            operations=[edit],
            reason="Integration: tracked edit in review",
            track_changes=True,
            targets=[{"handle": "e1"}],
        )
        assert tracked["status"] == "committed"
    finally:
        await work_manager.finish_work("done")
