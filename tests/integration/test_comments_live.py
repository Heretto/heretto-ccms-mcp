"""The review store and quality report through their REST APIs, on a real tenant."""

import csv

import pytest

from heretto_ccms_mcp.policy import PolicyDenied

from .harness import ToolError

pytestmark = pytest.mark.integration

BODY = "<p>Press CAL for three seconds.</p>"


async def test_a_comment_round_trip(tools, sandbox):
    doc = await sandbox.create_topic("c-comments.dita", "Comments", BODY)
    await tools.call("begin_work", title="Comments", intent="Test comments")

    added = await tools.call(
        "add_comment",
        document_id=doc,
        find="three seconds",
        comment="Is this right?",
        reason="Asking the SME",
    )
    comment_id = added["comment_id"]
    assert added["status"] == "committed"
    # The anchor is our own markup: the topic stays valid.
    assert added["validation"]["is_valid"] is True
    assert added["validation"]["regressed"] is False

    await tools.call(
        "reply_to_comment",
        document_id=doc,
        comment_id=comment_id,
        text="Yes.",
        reason="Answering",
    )
    listed = (await tools.call("list_comments", document_id=doc))["comments"]
    assert [(c["id"], c["text"], c["status"]) for c in listed] == [
        (comment_id, "Is this right?", "open")
    ]
    assert listed[0]["quote"] == "three seconds"
    assert [r["text"] for r in listed[0]["replies"]] == ["Yes."]

    reviews = await tools.call("list_reviews", document_id=doc)
    assert [(r["id"], r["type"]) for r in reviews["reviews"]] == [
        (comment_id, "comment")
    ]

    report = await tools.call("finish_work", summary="Left a comment open")
    assert report["open_reviews"][0]["comments"][0]["id"] == comment_id
    assert report["open_reviews"][0]["reviews"] == []


async def test_resolved_comments_leave_the_report(tools, sandbox):
    doc = await sandbox.create_topic("c-resolved.dita", "Comments", BODY)
    await tools.call("begin_work", title="Comments", intent="Test comments")
    added = await tools.call(
        "add_comment",
        document_id=doc,
        find="three seconds",
        comment="Is this right?",
        reason="Asking",
    )
    status = await tools.call(
        "set_comment_status",
        document_id=doc,
        comment_id=added["comment_id"],
        status="resolved",
        reason="Confirmed",
    )
    assert status["comment_status"] == "resolved"
    report = await tools.call("finish_work", summary="Done")
    assert report["open_reviews"] == []


async def test_text_that_isnt_there_leaves_nothing_behind(tools, sandbox):
    doc = await sandbox.create_topic("c-absent.dita", "Comments", BODY)
    await tools.call("begin_work", title="Comments", intent="Test comments")
    with pytest.raises(ToolError, match="isn't in the document"):
        await tools.call(
            "add_comment",
            document_id=doc,
            find="not in the document",
            comment="Lost",
            reason="Testing",
        )
    assert (await tools.call("list_comments", document_id=doc))["comments"] == []
    await tools.call("finish_work", summary="Done")


async def test_a_withdrawn_comment_is_gone(live_client, sandbox):
    """The cleanup add_comment relies on, with its read-back check."""
    doc = await sandbox.create_topic("c-withdrawn.dita", "Comments", BODY)
    record = await live_client.add_comment(doc, "Withdraw me", "three seconds")
    await live_client.delete_comment(doc, record["id"])
    assert await live_client.get_comments(doc) == []


async def test_the_quality_report_lists_real_issues(tools, sandbox, live_config):
    await sandbox.create_map("m-broken.ditamap", "Broken", ["does-not-exist.dita"])
    report = await tools.call(
        "get_quality_report",
        resource_id=live_config.sandbox_folder,
        scope="FOLDER",
        size=5,
    )
    assert report["total_issues"] > 0
    assert report["issues"][0]["severity"]
    assert report["issues"][0]["checkCode"]


async def test_the_quality_report_exports_as_csv(tools, live_config, live_settings):
    saved = await tools.call(
        "export_quality_report",
        resource_id=live_config.sandbox_folder,
        scope="FOLDER",
    )
    assert saved["path"].startswith(live_settings.heretto_state_dir)
    with open(saved["path"], newline="") as f:
        rows = list(csv.reader(f))
    assert "Severity" in rows[0] and "Document ID" in rows[0]
    assert len(rows) > 1


async def test_reports_stay_inside_what_can_be_read(
    scoped_client, run_folder, live_config
):
    """Reads limited to the run folder: a report on it is fine, one on the
    sandbox around it would show content outside."""
    report = await scoped_client.quality_report(run_folder[0], "FOLDER", size=5)
    assert report["resultsScopedByPolicy"] is True
    overview = await scoped_client.content_overview(run_folder[0], "FOLDER")
    assert isinstance(overview, dict)
    with pytest.raises(PolicyDenied):
        await scoped_client.quality_report(live_config.sandbox_folder, "FOLDER")
