"""The review store and quality report through their REST APIs, on a real tenant."""

import csv
import time

import pytest

from heretto_ccms_mcp.policy import PolicyDenied
from heretto_ccms_mcp.reviews import reviews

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


async def test_a_reply_on_our_suggestion_gives_it_a_card(tools, sandbox, live_client):
    """A suggestion written over REST has no Review panel card; replying on it
    makes one, as Heretto's editor does, and moves the markers to its ID."""
    doc = await sandbox.create_topic("c-own-suggestion.dita", "Comments", BODY)
    await tools.call("begin_work", title="Comments", intent="Test comments")
    made = await tools.call(
        "suggest_change",
        document_id=doc,
        find="three seconds",
        replace_with="five seconds",
        reason="The SME says five",
    )
    old = made["suggestion_id"]
    assert await live_client.get_comments(doc) == []

    reply = await tools.call(
        "reply_to_comment",
        document_id=doc,
        comment_id=old,
        text="Per the SME.",
        reason="Explaining the suggestion",
    )
    new = reply["suggestion_id"]
    assert new != old and reply["comment_id"] == new
    assert reply["validation"]["regressed"] is False

    [card] = await live_client.get_comments(doc)
    assert (card["id"], card["type"], card["text"], card["quote"]) == (
        new,
        "tracked_change",
        "Add:",
        "five",
    )
    assert [r["text"] for r in card["replies"]] == ["Per the SME."]
    content = await live_client.get_document_content(doc)
    assert old.encode() not in content
    assert [(a["id"], a["type"], a["text"]) for a in reviews(content)] == [
        (new, "insertion", "five"),
        (new, "deletion", "three"),
    ]
    [thread] = (await tools.call("list_comments", document_id=doc))["comments"]
    assert (thread["kind"], thread["id"], thread["has_card"]) == (
        "suggestion",
        new,
        True,
    )
    assert [r["text"] for r in thread["replies"]] == ["Per the SME."]

    # Accepting it closes the card, as the editor does.
    resolved = await tools.call(
        "resolve_suggestion",
        document_id=doc,
        suggestion_id=new,
        action="accept",
        reason="Accepting the SME's value",
    )
    assert resolved["cards_closed"] == [
        {"id": new, "status": "accepted", "archived": True}
    ]
    [card] = await live_client.get_comments(doc)
    # As the editor sends them: accepted, then closed, which archives the card.
    assert (card["status"], card["archived"]) == ("closed", True)
    assert [h["status"] for h in card["history"]] == ["closed", "accepted", "open"]
    await tools.call("finish_work", summary="Explained a suggestion")


async def test_a_reply_on_a_persons_suggestion(
    tools, sandbox, live_client, reviewer_client
):
    """A person's suggestion made as Heretto's editor makes one: a card in the
    store and markers with the card's ID. The agent sees the person's reply
    and answers on the card; the content isn't touched."""
    doc = await sandbox.create_topic("c-their-suggestion.dita", "Comments", BODY)
    person = reviewer_client.settings.heretto_account
    card = await reviewer_client.add_comment(
        doc, "Add:", "five", record_type="tracked_change"
    )
    change = card["id"]
    millis = int(time.time() * 1000)
    content = (await live_client.get_document_content(doc)).replace(
        b"three seconds",
        (
            f"<?ezd-review-start {change}:ct-ins:{person}:{millis}?>five"
            f"<?ezd-review-end {change}?>"
            f"<?ezd-review-start {change}:ct-del:{person}:{millis}?>three"
            f"<?ezd-review-end {change}?> seconds"
        ).encode(),
    )
    await live_client.update_document_content(doc, content)
    await reviewer_client.add_comment_reply(doc, change, "Is five right?")
    stored = await live_client.get_document_content(doc)

    await tools.call("begin_work", title="Comments", intent="Test comments")
    [thread] = (await tools.call("list_comments", document_id=doc))["comments"]
    assert (thread["kind"], thread["id"], thread["author"]) == (
        "suggestion",
        change,
        person,
    )
    assert (thread["suggested_text"], thread["deleted_text"]) == ("five", "three")
    assert [(r["author"], r["text"]) for r in thread["replies"]] == [
        (person, "Is five right?")
    ]

    with pytest.raises(ToolError, match=f"comment_id {change}"):
        await tools.call(
            "add_comment",
            document_id=doc,
            find="five",
            comment="Why five?",
            reason="Asking",
        )
    reply = await tools.call(
        "reply_to_comment",
        document_id=doc,
        comment_id=change,
        text="Yes, per the spec.",
        reason="Answering the reviewer",
    )
    assert reply["comment_id"] == change and "suggestion_id" not in reply

    [record] = await live_client.get_comments(doc)
    assert record["id"] == change and record["author"] == person
    assert [r["text"] for r in record["replies"]] == [
        "Is five right?",
        "Yes, per the spec.",
    ]
    assert record["replies"][1]["author"] == live_client.settings.heretto_account
    assert await live_client.get_document_content(doc) == stored
    await tools.call("finish_work", summary="Answered a reviewer")


async def _anchor(live_client, doc, comment_id, author, text="three seconds"):
    """Anchor a comment on ``text`` as Heretto's editor does."""
    millis = int(time.time() * 1000)
    content = (await live_client.get_document_content(doc)).replace(
        text.encode(),
        (
            f"<?ezd-review-start {comment_id}:comment:{author}:{millis}?>{text}"
            f"<?ezd-review-end {comment_id}?>"
        ).encode(),
    )
    await live_client.update_document_content(doc, content)


async def test_the_comment_lifecycle_matches_the_editor(tools, sandbox, live_client):
    """Resolve, Re-Open and Archive as the Review panel does them: the first
    two change only the store; archiving removes the anchor, then sets
    closed, which the store marks archived."""
    doc = await sandbox.create_topic("c-lifecycle.dita", "Comments", BODY)
    original = await live_client.get_document_content(doc)
    await tools.call("begin_work", title="Comments", intent="Test comments")
    added = await tools.call(
        "add_comment",
        document_id=doc,
        find="three seconds",
        comment="Is this right?",
        reason="Asking the SME",
    )
    cid = added["comment_id"]
    anchored = await live_client.get_document_content(doc)
    me = live_client.settings.heretto_account

    for status in ("resolved", "open", "resolved"):
        result = await tools.call(
            "set_comment_status",
            document_id=doc,
            comment_id=cid,
            status=status,
            reason=f"Now {status}",
        )
        assert (result["comment_status"], result["archived"]) == (status, False)
        record = await live_client.get_comment(doc, cid)
        assert (record["status"], record["archived"]) == (status, False)
        assert (record["history"][0]["status"], record["history"][0]["by"]) == (
            status,
            me,
        )
        assert await live_client.get_document_content(doc) == anchored

    archived = await tools.call(
        "set_comment_status",
        document_id=doc,
        comment_id=cid,
        status="archived",
        reason="Confirmed and filed",
    )
    assert archived["status"] == "committed" and archived["anchor_removed"] is True
    assert (archived["comment_status"], archived["archived"]) == ("closed", True)
    content = await live_client.get_document_content(doc)
    assert cid.encode() not in content and reviews(content) == []
    assert content == original
    record = await live_client.get_comment(doc, cid)
    assert (record["status"], record["archived"]) == ("closed", True)
    assert [h["status"] for h in record["history"]] == [
        "closed",
        "resolved",
        "open",
        "resolved",
        "open",
    ]
    [listed] = (await tools.call("list_comments", document_id=doc))["comments"]
    assert (listed["id"], listed["archived"]) == (cid, True)

    with pytest.raises(ToolError, match="archived"):
        await tools.call(
            "set_comment_status",
            document_id=doc,
            comment_id=cid,
            status="open",
            reason="Reopening",
        )
    report = await tools.call("finish_work", summary="Filed a comment")
    assert report["open_reviews"] == []


async def test_archiving_a_persons_open_comment(
    tools, sandbox, live_client, reviewer_client
):
    """The panel's Archive all archives open comments too. The person's
    record keeps its author; only the status is the agent's."""
    doc = await sandbox.create_topic("c-their-comment.dita", "Comments", BODY)
    original = await live_client.get_document_content(doc)
    person = reviewer_client.settings.heretto_account
    record = await reviewer_client.add_comment(doc, "Three or five?", "three seconds")
    cid = record["id"]
    await _anchor(live_client, doc, cid, person)

    await tools.call("begin_work", title="Comments", intent="Test comments")
    [listed] = (await tools.call("list_comments", document_id=doc))["comments"]
    assert (listed["author"], listed["archived"], listed["in_content"]) == (
        person,
        False,
        True,
    )
    result = await tools.call(
        "set_comment_status",
        document_id=doc,
        comment_id=cid,
        status="archived",
        reason="Settled in the meeting",
    )
    assert result["archived"] is True and result["anchor_removed"] is True
    assert await live_client.get_document_content(doc) == original
    record = await live_client.get_comment(doc, cid)
    assert (record["author"], record["status"], record["archived"]) == (
        person,
        "closed",
        True,
    )
    assert record["history"][0]["by"] == live_client.settings.heretto_account
    await tools.call("finish_work", summary="Archived a comment")


async def test_a_comment_not_in_content_is_archived_in_the_store(
    tools, sandbox, live_client
):
    """An open comment with no anchor shows as Not in content; archiving it
    changes only the store."""
    doc = await sandbox.create_topic("c-not-in-content.dita", "Comments", BODY)
    record = await live_client.add_comment(doc, "Orphan", "three seconds")
    original = await live_client.get_document_content(doc)
    await tools.call("begin_work", title="Comments", intent="Test comments")
    [listed] = (await tools.call("list_comments", document_id=doc))["comments"]
    assert listed["in_content"] is False
    result = await tools.call(
        "set_comment_status",
        document_id=doc,
        comment_id=record["id"],
        status="archived",
        reason="Its text is gone",
    )
    assert (result["status"], result["anchor_removed"], result["archived"]) == (
        "done",
        False,
        True,
    )
    assert await live_client.get_document_content(doc) == original
    await tools.call("finish_work", summary="Archived an orphan comment")


async def test_a_card_not_in_content_is_closed_by_rejecting_it(
    tools, sandbox, live_client, reviewer_client
):
    """A suggestion's card with no markers ("Not in content"): rejecting it
    archives the card, as the editor does, and changes no content."""
    doc = await sandbox.create_topic("c-orphan-card.dita", "Comments", BODY)
    card = await reviewer_client.add_comment(
        doc, "Add:", "five", record_type="tracked_change"
    )
    original = await live_client.get_document_content(doc)
    await tools.call("begin_work", title="Comments", intent="Test comments")
    with pytest.raises(ToolError, match="resolve_suggestion"):
        await tools.call(
            "set_comment_status",
            document_id=doc,
            comment_id=card["id"],
            status="archived",
            reason="Stale",
        )
    result = await tools.call(
        "resolve_suggestion",
        document_id=doc,
        suggestion_id=card["id"],
        action="reject",
        reason="The suggestion is gone from the content",
    )
    assert result["cards_closed"] == [
        {"id": card["id"], "status": "rejected", "archived": True}
    ]
    record = await live_client.get_comment(doc, card["id"])
    assert [h["status"] for h in record["history"]] == ["closed", "rejected", "open"]
    assert await live_client.get_document_content(doc) == original
    await tools.call("finish_work", summary="Closed a stale card")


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
