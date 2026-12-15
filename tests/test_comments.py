"""Review panel comments: Heretto's review store, through its REST API."""

# ruff: noqa: F811  (pytest fixtures shared by import)

import re
from xml.etree import ElementTree as ET

import httpx
import pytest

from heretto_ccms_mcp.client import CredentialsRefused, HerettoCCMSClient
from heretto_ccms_mcp.comments import parse_records, threads
from heretto_ccms_mcp.content import ContentError
from heretto_ccms_mcp.policy import Access, Policy, PolicyDenied
from heretto_ccms_mcp.reviews import reviews
from heretto_ccms_mcp.workflow import WorkError
from heretto_ccms_mcp.xmltree import elements

from .test_server_workflow import tools  # noqa: F401
from .test_workflow import (  # noqa: F401
    ME,
    STEP,
    begin,
    ccms,
    clock,
    fake,
    folder,
    make_manager,
    manager,
    state,
)

RECORDS = """<records><record archived="false"
        created-dateTime="2026-11-06T08:05:03.242Z"
        id="e0d30d38-06d5-4097-8ba8-1116078a41eb"
        status="resolved"
        type="comment"
        user="casey@example.com">
   <comment>Is it three or five?</comment>
   <metadata/>
   <history>
      <status-set by-user="sam@example.com" dateTime="2026-11-06T08:05:04.948Z"
                  time="" to="resolved"/>
      <status-set by-user="casey@example.com" dateTime="2026-11-06T08:05:03.242Z"
                  time="" to="open"/>
   </history>
   <inContent>true</inContent>
   <original_text>three seconds</original_text>
   <replies>
      <reply created="" created-dateTime="2026-11-06T08:05:04.740Z"
             id="3e92c522-0516-4a74-9e89-83183240e12b"
             user="sam@example.com">Five, per the SME.</reply>
   </replies>
</record></records>"""


def test_parses_a_real_record():
    record = parse_records(RECORDS)[0]
    assert record["id"] == "e0d30d38-06d5-4097-8ba8-1116078a41eb"
    assert record["type"] == "comment"
    assert record["status"] == "resolved"
    assert record["author"] == "casey@example.com"
    assert record["created"] == "2026-11-06T08:05:03.242Z"
    assert record["text"] == "Is it three or five?"
    assert record["quote"] == "three seconds"
    assert record["in_content"] is True
    assert record["archived"] is False
    assert record["replies"] == [
        {
            "id": "3e92c522-0516-4a74-9e89-83183240e12b",
            "author": "sam@example.com",
            "created": "2026-11-06T08:05:04.740Z",
            "text": "Five, per the SME.",
        }
    ]
    assert record["history"][0] == {
        "status": "resolved",
        "by": "sam@example.com",
        "at": "2026-11-06T08:05:04.948Z",
    }


def test_no_records():
    assert parse_records("<records></records>") == []


@pytest.fixture
def doc(fake, folder):
    return fake.add_doc(folder, "a.dita", content=STEP)


def store_writes(fake):
    return [r for r in fake.writes() if "/ezdnxtgen/api/" in r.url.path]


async def test_a_comment_goes_in_the_store_and_is_anchored_on_its_text(
    manager, fake, doc
):
    await begin(manager)
    added = await manager.add_comment(doc, "three seconds", "Which?", "Question")
    assert added["status"] == "committed"
    assert "validation" in added
    comment = await manager.list_comments(doc)
    assert [c["text"] for c in comment] == ["Which?"]
    assert comment[0]["id"] == added["comment_id"]
    assert comment[0]["quote"] == "three seconds"
    anchors = reviews(fake.docs[doc].content)
    assert [(a["id"], a["type"], a["author"], a["text"]) for a in anchors] == [
        (added["comment_id"], "comment", "user@example.com", "three seconds")
    ]


async def test_the_anchor_is_committed_with_the_reason(manager, fake, doc):
    await begin(manager)
    await manager.add_comment(doc, "three seconds", "Which?", "Asking the SME")
    [commit] = [c for c in fake.commits.values() if not c.open]
    assert "Asking the SME" in commit.final_message
    assert commit.writes == [doc]


async def test_published_text_is_unchanged_by_an_anchor(manager, fake, doc):
    before = fake.docs[doc].content.decode()
    await begin(manager)
    await manager.add_comment(doc, "three seconds", "Which?", "Question")
    after = fake.docs[doc].content.decode()
    assert "Press CAL for " in after and after.count("three seconds") == 1
    assert re.sub(r"<\?ezd-review-[^?]*\?>", "", after) == before


async def test_text_that_cannot_be_found_creates_no_record(manager, fake, doc):
    await begin(manager)
    with pytest.raises(ContentError):
        await manager.add_comment(doc, "not in the text", "Which?", "Question")
    assert store_writes(fake) == []
    assert await manager.list_comments(doc) == []


async def test_a_locked_document_leaves_no_comment(manager, fake, doc):
    fake.lock(doc, "exclusive", "jane@acme.com")
    await begin(manager)
    result = await manager.add_comment(doc, "three seconds", "Which?", "Question")
    assert result["status"] == "blocked"
    assert "comment_id" not in result
    assert await manager.list_comments(doc) == []


async def test_a_failed_anchor_write_withdraws_the_record(
    manager, fake, doc, monkeypatch
):
    async def fail(*args, **kwargs):
        raise RuntimeError("write failed")

    await begin(manager)
    monkeypatch.setattr(manager.client, "update_document_content", fail)
    with pytest.raises(RuntimeError, match="write failed"):
        await manager.add_comment(doc, "three seconds", "Which?", "Question")
    assert await manager.list_comments(doc) == []
    assert reviews(fake.docs[doc].content) == []


async def test_an_anchor_that_landed_keeps_its_record(manager, fake, doc, monkeypatch):
    """If the anchor was written but its commit couldn't be finalized, the
    record stays: an anchor without one would show nothing to people."""

    async def fail(commit_id, reason):
        raise RuntimeError("finalize failed")

    monkeypatch.setattr(manager, "_finalize", fail)
    await begin(manager)
    with pytest.raises(RuntimeError, match="Do not repeat"):
        await manager.add_comment(doc, "three seconds", "Which?", "Question")
    [record] = await manager.list_comments(doc)
    assert record["id"].encode() in fake.docs[doc].content


async def test_replies_appear_on_the_comment(manager, doc):
    await begin(manager)
    added = await manager.add_comment(doc, "three seconds", "Which?", "Question")
    reply = await manager.reply_to_comment(doc, added["comment_id"], "Five.", "Answer")
    assert reply["reply_id"]
    comment = (await manager.list_comments(doc))[0]
    assert [r["text"] for r in comment["replies"]] == ["Five."]


async def test_status_changes_are_recorded(manager, doc):
    await begin(manager)
    added = await manager.add_comment(doc, "three seconds", "Which?", "Question")
    result = await manager.set_comment_status(
        doc, added["comment_id"], "resolved", "Answered"
    )
    assert result["comment_status"] == "resolved"
    assert (await manager.list_comments(doc))[0]["status"] == "resolved"


async def test_an_unknown_status_is_refused(manager, doc):
    await begin(manager)
    added = await manager.add_comment(doc, "three seconds", "Which?", "Question")
    with pytest.raises(ContentError):
        await manager.set_comment_status(doc, added["comment_id"], "done", "r")


@pytest.mark.parametrize("action", ["reply", "status"])
async def test_a_comment_on_another_document_is_refused(
    manager, fake, folder, doc, action
):
    # The API takes only a comment ID, which policy can't check. A comment
    # must prove it belongs to the document that policy approved.
    other = fake.add_doc(folder, "b.dita", content=STEP)
    await begin(manager)
    added = await manager.add_comment(other, "three seconds", "Which?", "Question")
    with pytest.raises(ContentError):
        if action == "reply":
            await manager.reply_to_comment(doc, added["comment_id"], "Hi", "r")
        else:
            await manager.set_comment_status(doc, added["comment_id"], "resolved", "r")


# Units of work


async def test_comment_writes_need_a_unit_of_work(manager, fake, doc):
    fake.comments[doc] = []
    record = await manager.client.add_comment(doc, "Which?", "three seconds")
    for write in (
        manager.add_comment(doc, "three seconds", "Which?", "Question"),
        manager.reply_to_comment(doc, record["id"], "Hi", "Answer"),
        manager.set_comment_status(doc, record["id"], "resolved", "Done"),
    ):
        with pytest.raises(WorkError, match="begin_work"):
            await write
    assert len(store_writes(fake)) == 1  # only the setup's


@pytest.mark.parametrize("reason", ["", "   ", None])
async def test_comment_writes_need_a_reason(manager, fake, doc, reason):
    await begin(manager)
    added = await manager.add_comment(doc, "three seconds", "Which?", "Question")
    before = len(store_writes(fake))
    for write in (
        manager.add_comment(doc, "three", "Again?", reason),
        manager.reply_to_comment(doc, added["comment_id"], "Hi", reason),
        manager.set_comment_status(doc, added["comment_id"], "resolved", reason),
    ):
        with pytest.raises(ValueError, match="reason"):
            await write
    assert len(store_writes(fake)) == before


async def test_comment_actions_are_audited(manager, state, doc):
    work = await begin(manager)
    added = await manager.add_comment(doc, "three seconds", "Which?", "Question")
    await manager.reply_to_comment(doc, added["comment_id"], "Five.", "Answer")
    await manager.set_comment_status(doc, added["comment_id"], "resolved", "Done")
    log = (state.directory / "work" / f"{work['work_id']}.jsonl").read_text()
    assert '"event": "comment"' in log
    assert '"action": "add"' in log
    assert '"action": "reply"' in log and '"action": "status"' in log
    assert '"kind": "comment"' in log  # the anchor's write, for the review gate
    assert "Answer" in log and "Done" in log


async def test_writes_respect_the_policy(make_manager, ccms, fake, doc):
    manager = make_manager()
    await begin(manager)
    added = await manager.add_comment(doc, "three seconds", "Which?", "Question")
    ccms.policy = Policy(Access.READ, Access.READ)
    with pytest.raises(PolicyDenied):
        await ccms.add_comment(doc, "Hi", "x")
    with pytest.raises(PolicyDenied):
        await ccms.add_comment_reply(doc, added["comment_id"], "Hi")
    with pytest.raises(PolicyDenied):
        await ccms.set_comment_status(doc, added["comment_id"], "resolved")
    with pytest.raises(PolicyDenied):
        await ccms.delete_comment(doc, added["comment_id"])
    assert len((await ccms.get_comments(doc))[0]["replies"]) == 0


async def test_reading_comments_needs_reading_the_document(ccms, doc):
    ccms.policy = Policy(Access.NONE, Access.NONE)
    with pytest.raises(PolicyDenied):
        await ccms.get_comments(doc)


async def test_comment_writes_are_confined_to_the_work_branch(manager, fake, folder):
    prod = fake.add_folder(parent_path="production/docs/documents")
    theirs = fake.add_doc(prod, "a.dita", content=STEP)
    await manager.begin_work(title="Fix", intent="x", branch="production")
    added = await manager.add_comment(theirs, "three seconds", "Which?", "Question")
    await manager.finish_work("Done")
    await manager.begin_work(title="Fix", intent="x", branch="dev")
    refused = "This unit of work is on branch"
    with pytest.raises(PolicyDenied, match=refused):
        await manager.add_comment(theirs, "three", "Which?", "Question")
    with pytest.raises(PolicyDenied, match=refused):
        await manager.reply_to_comment(theirs, added["comment_id"], "Hi", "r")
    with pytest.raises(PolicyDenied, match=refused):
        await manager.set_comment_status(theirs, added["comment_id"], "resolved", "r")
    [record] = await manager.list_comments(theirs)
    assert record["replies"] == [] and record["status"] == "open"


# Heretto answers a failed write with an empty 200


async def test_a_swallowed_add_is_an_error(manager, fake, doc):
    await begin(manager)
    fake.comment_writes = "swallowed"
    with pytest.raises(ContentError, match="didn't confirm"):
        await manager.add_comment(doc, "three seconds", "Which?", "Question")
    assert reviews(fake.docs[doc].content) == []


async def test_a_swallowed_reply_is_an_error(manager, fake, doc):
    await begin(manager)
    added = await manager.add_comment(doc, "three seconds", "Which?", "Question")
    fake.comment_writes = "swallowed"
    with pytest.raises(ContentError, match="didn't confirm"):
        await manager.reply_to_comment(doc, added["comment_id"], "Five.", "Answer")


async def test_a_swallowed_status_change_is_an_error(manager, fake, doc):
    await begin(manager)
    added = await manager.add_comment(doc, "three seconds", "Which?", "Question")
    fake.comment_writes = "swallowed"
    with pytest.raises(ContentError, match="didn't confirm"):
        await manager.set_comment_status(doc, added["comment_id"], "resolved", "r")


async def test_a_status_change_with_an_empty_answer_is_checked_by_reading(
    manager, fake, doc
):
    await begin(manager)
    added = await manager.add_comment(doc, "three seconds", "Which?", "Question")
    fake.comment_writes = "quiet"
    result = await manager.set_comment_status(
        doc, added["comment_id"], "resolved", "Answered"
    )
    assert result["comment_status"] == "resolved"


async def test_a_swallowed_delete_is_an_error(ccms, fake, doc):
    record = await ccms.add_comment(doc, "Which?", "three seconds")
    fake.comment_writes = "swallowed"
    with pytest.raises(ContentError, match="didn't remove"):
        await ccms.delete_comment(doc, record["id"])
    fake.comment_writes = "normal"
    await ccms.delete_comment(doc, record["id"])
    assert await ccms.get_comments(doc) == []


async def test_a_refused_login_stops_comment_calls(settings, fake, doc):
    """Comment calls go through the same 401 guard as everything else."""
    seen = []

    def handler(request):
        seen.append(request)
        if "/ezdnxtgen/api/file/" in request.url.path:
            return httpx.Response(401)
        return fake.handler(request)

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = HerettoCCMSClient(
        settings, http_client=http, policy=Policy(Access.WRITE, Access.WRITE)
    )
    with pytest.raises(CredentialsRefused):
        await client.get_comments(doc)
    sent = len(seen)
    with pytest.raises(CredentialsRefused):
        await client.add_comment(doc, "Hi", "x")
    with pytest.raises(CredentialsRefused):
        await client.get_comments(doc)
    assert len(seen) == sent
    await client.aclose()


# finish_work


async def test_finish_work_shows_comment_text(manager, doc):
    await begin(manager)
    await manager.add_comment(doc, "three seconds", "Which?", "Question")
    report = await manager.finish_work("done")
    entry = report["open_reviews"][0]
    assert [c["text"] for c in entry["comments"]] == ["Which?"]
    assert entry["reviews"] == []  # the anchor isn't listed twice


async def test_finish_work_leaves_out_resolved_comments(manager, doc):
    await begin(manager)
    added = await manager.add_comment(doc, "three seconds", "Which?", "Question")
    await manager.set_comment_status(doc, added["comment_id"], "resolved", "Answered")
    report = await manager.finish_work("done")
    assert report["open_reviews"] == []


async def test_finish_work_keeps_anchors_the_store_cant_explain(manager, fake, doc):
    """An anchor with no record, or a store that can't be read, still counts."""
    await begin(manager)
    await manager.add_comment(doc, "three seconds", "Which?", "Question")
    fake.comments[doc] = []
    report = await manager.finish_work("done")
    entry = report["open_reviews"][0]
    assert [r["type"] for r in entry["reviews"]] == ["comment"]
    assert entry["comments"] == []


# Through the tools


async def test_comment_tools_round_trip(tools, fake, folder):
    doc = fake.add_doc(folder, "a.dita", content=STEP)
    await tools("begin_work", title="t", intent="i")
    added = await tools(
        "add_comment",
        document_id=doc,
        find="three seconds",
        comment="Which?",
        reason="Question",
    )
    assert added["status"] == "committed"
    reply = await tools(
        "reply_to_comment",
        document_id=doc,
        comment_id=added["comment_id"],
        text="Five.",
        reason="Answer",
    )
    assert reply["status"] == "done"
    status = await tools(
        "set_comment_status",
        document_id=doc,
        comment_id=added["comment_id"],
        status="resolved",
        reason="Done",
    )
    assert status["comment_status"] == "resolved"
    listed = await tools("list_comments", document_id=doc)
    assert listed["comments"][0]["replies"][0]["text"] == "Five."


async def test_comment_writes_can_be_turned_off_and_reading_cannot(
    tools, fake, folder, settings
):
    doc = fake.add_doc(folder, "a.dita", content=STEP)
    settings.heretto_enable_tools = None
    settings.heretto_disable_tools = "add_comment,reply_to_comment,set_comment_status"
    await tools("begin_work", title="t", intent="i")
    assert (await tools("list_comments", document_id=doc))["comments"] == []
    for name, arguments in (
        ("add_comment", {"find": "three", "comment": "c", "reason": "r"}),
        ("reply_to_comment", {"comment_id": "c1", "text": "t", "reason": "r"}),
        ("set_comment_status", {"comment_id": "c1", "status": "open", "reason": "r"}),
    ):
        result = await tools(name, document_id=doc, **arguments)
        assert "HERETTO_DISABLE_TOOLS" in result["error"]
    assert fake.comments[doc] == []


async def test_comment_tools_need_a_reason_argument(tools, fake, folder):
    doc = fake.add_doc(folder, "a.dita", content=STEP)
    result = await tools(
        "reply_to_comment", document_id=doc, comment_id="c1", text="Hi"
    )
    assert "reason" in result["error"]


async def test_set_comment_status_takes_only_known_statuses(tools, fake, folder):
    doc = fake.add_doc(folder, "a.dita", content=STEP)
    result = await tools(
        "set_comment_status",
        document_id=doc,
        comment_id="c1",
        status="deleted",
        reason="r",
    )
    assert "Invalid arguments" in result["error"]


# Suggestions: in Heretto a suggestion is a card in the review store with the
# suggestion's ID, and people comment on it by replying to the card.

THEIRS = "5d0c2a8e-6c1e-4d8e-9d55-0a4c4f7e2b10"
JANE = "jane@acme.com"


def suggested_by(user: str, change_id: str = THEIRS) -> bytes:
    """STEP with "three" replaced by "five" as a suggestion by ``user``."""
    marked = (
        f"<?ezd-review-start {change_id}:ct-ins:{user}:1793808077060?>five"
        f"<?ezd-review-end {change_id}?>"
        f"<?ezd-review-start {change_id}:ct-del:{user}:1793808077060?>three"
        f"<?ezd-review-end {change_id}?> seconds"
    )
    return STEP.replace(b"three seconds", marked.encode())


def card(change_id: str = THEIRS, user: str = JANE, replies=()) -> dict:
    """A suggestion's card, as Heretto's editor makes one."""
    return {
        "id": change_id,
        "type": "tracked_change",
        "user": user,
        "text": "Add:",
        "quote": "five",
        "history": ["open"],
        "replies": list(replies),
    }


def test_threads_join_a_suggestion_to_its_card():
    anchors = reviews(suggested_by(JANE))
    record = {
        **parse_records(RECORDS)[0],
        "id": THEIRS,
        "type": "tracked_change",
        "text": "Add:",
        "quote": "five",
    }
    [thread] = threads([record], anchors)
    assert thread["kind"] == "suggestion"
    assert thread["id"] == THEIRS
    assert thread["change"] == "replacement"
    assert thread["author"] == JANE
    assert (thread["suggested_text"], thread["deleted_text"]) == ("five", "three")
    assert thread["has_card"] is True and thread["in_content"] is True
    assert [r["text"] for r in thread["replies"]] == ["Five, per the SME."]


def test_threads_list_suggestions_without_cards_and_cards_without_content():
    gone = "0b7f3c55-1d2e-4f60-8a9b-c0d1e2f3a4b5"
    record = {
        **parse_records(RECORDS)[0],
        "id": gone,
        "type": "tracked_change",
        "quote": "old words",
    }
    comment = parse_records(RECORDS)[0]
    found = threads([comment, record], reviews(suggested_by(JANE)))
    assert [(t["kind"], t["id"]) for t in found] == [
        ("comment", comment["id"]),
        ("suggestion", THEIRS),
        ("suggestion", gone),
    ]
    assert found[1]["has_card"] is False and found[1]["replies"] == []
    assert found[2]["in_content"] is False
    assert found[2]["suggested_text"] == "old words"
    # Content that couldn't be checked: the store's cards alone.
    assert [t["id"] for t in threads([comment, record], None)] == [
        comment["id"],
        gone,
    ]


async def test_list_comments_shows_suggestions(manager, fake, folder):
    doc = fake.add_doc(folder, "a.dita", content=suggested_by(JANE))
    fake.comments[doc] = [card(replies=[{"id": "r1", "user": JANE, "text": "Why?"}])]
    [thread] = await manager.list_comments(doc)
    assert (thread["kind"], thread["id"], thread["author"]) == (
        "suggestion",
        THEIRS,
        JANE,
    )
    assert [r["text"] for r in thread["replies"]] == ["Why?"]


async def test_a_reply_on_a_suggestion_goes_on_its_card(manager, fake, folder):
    content = suggested_by(JANE)
    doc = fake.add_doc(folder, "a.dita", content=content)
    fake.comments[doc] = [card()]
    await begin(manager)
    result = await manager.reply_to_comment(doc, THEIRS, "Five is right.", "Agree")
    assert result["status"] == "done"
    assert result["comment_id"] == THEIRS
    [thread] = await manager.list_comments(doc)
    assert [(r["author"], r["text"]) for r in thread["replies"]] == [
        (ME, "Five is right.")
    ]
    assert fake.docs[doc].content == content  # the content isn't touched
    assert not [r for r in fake.writes() if "/lock" in r.url.path]


async def _cardless_suggestion(manager, doc):
    """Our suggestion with no card, as suggestions written before cards were
    made at suggestion time (or with cards turned off) are."""
    manager.suggestion_cards = False
    made = await manager.suggest_change(doc, "three seconds", "five seconds", "Fix")
    manager.suggestion_cards = True
    assert "cards" not in made
    return made


async def test_our_suggestion_without_a_card_gets_one(manager, fake, state, doc):
    work = await begin(manager)
    made = await _cardless_suggestion(manager, doc)
    old = made["suggestion_id"]
    suggested = fake.docs[doc].content
    [before] = await manager.list_comments(doc)
    assert (before["id"], before["has_card"]) == (old, False)

    result = await manager.reply_to_comment(doc, old, "Per the SME.", "Explain")
    new = result["suggestion_id"]
    assert new != old
    assert result["comment_id"] == new
    assert result["previous_suggestion_id"] == old
    assert result["status"] == "committed"
    assert old in result["note"] and new in result["note"]
    # The card is the suggestion's, as the editor writes it, and is ours.
    [record] = fake.comments[doc]
    assert (record["id"], record["type"], record["user"]) == (
        new,
        "tracked_change",
        ME,
    )
    assert (record["text"], record["quote"]) == ("Add:", "five")
    # Every marker of the suggestion now has the card's ID; nothing else moved.
    content = fake.docs[doc].content
    assert old.encode() not in content
    assert [(a["id"], a["type"], a["text"]) for a in reviews(content)] == [
        (new, "insertion", "five"),
        (new, "deletion", "three"),
    ]
    assert content.replace(new.encode(), old.encode()) == suggested
    [thread] = await manager.list_comments(doc)
    assert thread["has_card"] is True
    assert [r["text"] for r in thread["replies"]] == ["Per the SME."]
    # The new ID still resolves the suggestion.
    await manager.resolve_suggestion(doc, new, True, "Accepted")
    assert b"five seconds" in fake.docs[doc].content
    log = (state.directory / "work" / f"{work['work_id']}.jsonl").read_text()
    assert '"action": "card"' in log and '"action": "reply"' in log


async def test_another_persons_suggestion_without_a_card_is_refused(
    manager, fake, folder
):
    content = suggested_by(JANE)
    doc = fake.add_doc(folder, "a.dita", content=content)
    await begin(manager)
    with pytest.raises(ContentError, match="no Review panel card") as refused:
        await manager.reply_to_comment(doc, THEIRS, "Hi", "Asking")
    assert JANE in str(refused.value) and "add_comment" in str(refused.value)
    assert store_writes(fake) == [] and fake.docs[doc].content == content


async def test_an_unknown_id_is_refused(manager, fake, doc):
    await begin(manager)
    with pytest.raises(ContentError, match="list_comments"):
        await manager.reply_to_comment(doc, THEIRS, "Hi", "Asking")
    assert store_writes(fake) == []


async def test_a_failed_marker_write_withdraws_the_card(
    manager, fake, doc, monkeypatch
):
    await begin(manager)
    made = await _cardless_suggestion(manager, doc)
    content = fake.docs[doc].content

    async def fail(*args, **kwargs):
        raise RuntimeError("write failed")

    monkeypatch.setattr(manager.client, "update_document_content", fail)
    with pytest.raises(RuntimeError, match="write failed"):
        await manager.reply_to_comment(doc, made["suggestion_id"], "Hi", "Explain")
    assert fake.comments[doc] == []
    assert fake.docs[doc].content == content


async def test_a_locked_document_gets_no_card(manager, fake, folder):
    content = suggested_by(ME)
    doc = fake.add_doc(folder, "a.dita", content=content)
    fake.lock(doc, "exclusive", JANE)
    await begin(manager)
    result = await manager.reply_to_comment(doc, THEIRS, "Hi", "Why")
    assert result["status"] == "blocked"
    assert "reply_id" not in result
    assert fake.comments[doc] == [] and fake.docs[doc].content == content


async def test_a_card_the_store_doesnt_type_as_a_suggestion_is_withdrawn(
    manager, fake, doc, monkeypatch
):
    await begin(manager)
    made = await _cardless_suggestion(manager, doc)
    add = manager.client.add_comment

    async def as_comment(document_id, text, quote, record_type="comment"):
        return await add(document_id, text, quote)

    monkeypatch.setattr(manager.client, "add_comment", as_comment)
    with pytest.raises(ContentError, match="didn't record the card"):
        await manager.reply_to_comment(doc, made["suggestion_id"], "Hi", "Why")
    assert fake.comments[doc] == []
    assert made["suggestion_id"].encode() in fake.docs[doc].content


async def test_a_reply_on_a_suggestion_needs_write_access(make_manager, ccms, fake):
    manager = make_manager()
    folder_id = fake.add_folder()
    doc = fake.add_doc(folder_id, "a.dita", content=suggested_by(ME))
    await begin(manager)
    ccms.policy = Policy(Access.READ, Access.READ)
    with pytest.raises(PolicyDenied):
        await manager.reply_to_comment(doc, THEIRS, "Hi", "Explain")
    assert store_writes(fake) == []


@pytest.mark.parametrize("tool", ["add_comment", "add_draft_comment"])
async def test_a_comment_inside_a_suggestion_points_to_replying(
    manager, fake, folder, tool
):
    content = suggested_by(JANE)
    doc = fake.add_doc(folder, "a.dita", content=content)
    await begin(manager)
    with pytest.raises(ContentError, match="inside a suggestion") as refused:
        await getattr(manager, tool)(doc, "five", "Why five?", "Asking")
    assert f"reply_to_comment, comment_id {THEIRS}" in str(refused.value)
    assert JANE in str(refused.value)
    assert store_writes(fake) == [] and fake.docs[doc].content == content


async def test_suggestion_threads_through_the_tools(tools, fake, folder):
    doc = fake.add_doc(folder, "a.dita", content=STEP)
    await tools("begin_work", title="t", intent="i")
    made = await tools(
        "suggest_change",
        document_id=doc,
        find="three seconds",
        replace_with="five seconds",
        reason="Fix",
    )
    # The suggestion has its card from the start, so a reply goes straight on.
    assert [c["id"] for c in made["cards"]] == [made["suggestion_id"]]
    content = fake.docs[doc].content
    reply = await tools(
        "reply_to_comment",
        document_id=doc,
        comment_id=made["suggestion_id"],
        text="Per the SME.",
        reason="Explain",
    )
    assert reply["comment_id"] == made["suggestion_id"]
    assert "suggestion_id" not in reply
    assert fake.docs[doc].content == content
    [thread] = (await tools("list_comments", document_id=doc))["comments"]
    assert (thread["kind"], thread["id"]) == ("suggestion", made["suggestion_id"])
    assert [r["text"] for r in thread["replies"]] == ["Per the SME."]


# Resolving a suggestion closes its card, as the editor does (otherwise the
# card stays open in the Review panel as "Not in content").


async def _status_of(manager, doc, change_id):
    for record in await manager.client.get_comments(doc):
        if record.get("id") == change_id:
            return record["status"]
    return None


@pytest.mark.parametrize("accept,status", [(True, "accepted"), (False, "rejected")])
async def test_resolving_a_suggestion_closes_its_card(
    manager, fake, folder, accept, status
):
    doc = fake.add_doc(folder, "a.dita", content=suggested_by(JANE))
    fake.comments[doc] = [card()]
    await begin(manager)
    result = await manager.resolve_suggestion(doc, THEIRS, accept, "Decided")
    assert result["status"] == "committed"
    assert result["cards_closed"] == [
        {"id": THEIRS, "status": status, "archived": True}
    ]
    # As the editor sends them: the decision, then closed, which archives it.
    [record] = await manager.client.get_comments(doc)
    assert [h["status"] for h in record["history"]] == ["closed", status, "open"]
    assert [h["by"] for h in record["history"][:2]] == [ME, ME]
    assert record["archived"] is True


async def test_resolving_through_edit_document_closes_the_card(manager, fake, folder):
    doc = fake.add_doc(folder, "a.dita", content=suggested_by(JANE))
    fake.comments[doc] = [card()]
    await begin(manager)
    result = await manager.edit_document(
        doc,
        [{"op": "resolve_suggestion", "suggestion_id": THEIRS, "action": "reject"}],
        "Decided",
        targets=[{"handle": "e1"}],
    )
    assert result["cards_closed"] == [
        {"id": THEIRS, "status": "rejected", "archived": True}
    ]


async def test_a_suggestion_without_a_card_resolves_quietly(manager, fake, folder):
    doc = fake.add_doc(folder, "a.dita", content=suggested_by(JANE))
    await begin(manager)
    result = await manager.resolve_suggestion(doc, THEIRS, True, "Decided")
    assert result["status"] == "committed"
    assert "cards_closed" not in result and "cards_note" not in result


async def test_a_card_that_cannot_be_closed_is_reported_not_raised(
    manager, fake, folder, monkeypatch
):
    doc = fake.add_doc(folder, "a.dita", content=suggested_by(JANE))
    fake.comments[doc] = [card()]
    await begin(manager)

    async def broken(*args, **kwargs):
        raise httpx.HTTPStatusError(
            "boom",
            request=httpx.Request("POST", "http://x"),
            response=httpx.Response(500),
        )

    monkeypatch.setattr(manager.client, "set_comment_status", broken)
    result = await manager.resolve_suggestion(doc, THEIRS, True, "Decided")
    assert result["status"] == "committed"  # the content change stands
    assert "couldn't be closed" in result["cards_note"]


async def test_a_card_already_archived_is_left_alone(manager, fake, folder):
    doc = fake.add_doc(folder, "a.dita", content=suggested_by(JANE))
    fake.comments[doc] = [{**card(), "history": ["open", "accepted", "closed"]}]
    await begin(manager)
    before = len(store_writes(fake))
    result = await manager.resolve_suggestion(doc, THEIRS, True, "Decided")
    assert result["status"] == "committed" and "cards_closed" not in result
    assert len(store_writes(fake)) == before


async def test_a_card_not_in_content_is_closed_on_its_own(manager, fake, state, doc):
    """The editor's "Not in content" card: accepting or rejecting it archives
    the card and changes no content."""
    fake.comments[doc] = [card()]
    work = await begin(manager)
    result = await manager.resolve_suggestion(doc, THEIRS, False, "Gone already")
    assert result["status"] == "done" and result["in_content"] is False
    assert result["cards_closed"] == [
        {"id": THEIRS, "status": "rejected", "archived": True}
    ]
    assert fake.docs[doc].content == STEP
    assert not [c for c in fake.commits.values()]
    log = (state.directory / "work" / f"{work['work_id']}.jsonl").read_text()
    assert '"action": "close_card"' in log and "Gone already" in log


async def test_an_id_in_neither_place_is_still_refused(manager, fake, doc):
    await begin(manager)
    with pytest.raises(ContentError, match="No tracked change"):
        await manager.resolve_suggestion(doc, THEIRS, True, "Decided")


# The comment lifecycle, as the Review panel's Resolve, Re-Open and Archive
# buttons do it (docs/internal/heretto-comment-lifecycle-2026-11.md).

COMMENT = "9b1f3c2e-1d4a-4c7b-8e2f-3a5b6c7d8e9f"


def commented_by(user: str, comment_id: str = COMMENT) -> bytes:
    """STEP with "three seconds" anchored to a Review panel comment by ``user``."""
    marked = (
        f"<?ezd-review-start {comment_id}:comment:{user}:1793808077060?>"
        f"three seconds<?ezd-review-end {comment_id}?>"
    )
    return STEP.replace(b"three seconds", marked.encode())


def comment_record(user: str = JANE, history=("open",), comment_id=COMMENT) -> dict:
    return {
        "id": comment_id,
        "type": "comment",
        "user": user,
        "text": "Is it three?",
        "quote": "three seconds",
        "history": list(history),
        "replies": [],
    }


@pytest.fixture
def janes(fake, folder):
    """A document with Jane's open comment, anchored as the editor anchors it."""
    doc = fake.add_doc(folder, "j.dita", content=commented_by(JANE))
    fake.comments[doc] = [comment_record()]
    return doc


async def _record(manager, doc, comment_id=COMMENT):
    return await manager.client.get_comment(doc, comment_id)


@pytest.mark.parametrize("status", ["resolved", "open"])
async def test_resolve_and_reopen_change_only_the_store(manager, fake, janes, status):
    if status == "open":
        fake.comments[janes][0]["history"].append("resolved")
    await begin(manager)
    result = await manager.set_comment_status(janes, COMMENT, status, "Handled")
    assert result == {
        "status": "done",
        "comment_id": COMMENT,
        "comment_status": status,
        "archived": False,
    }
    record = await _record(manager, janes)
    assert (record["status"], record["archived"]) == (status, False)
    assert (record["history"][0]["status"], record["history"][0]["by"]) == (status, ME)
    # The anchor stays: resolved comments keep their place in the content.
    assert fake.docs[janes].content == commented_by(JANE)
    assert not fake.commits


@pytest.mark.parametrize("before", [("open",), ("open", "resolved")])
async def test_archiving_removes_the_anchor_then_archives(manager, fake, janes, before):
    """The Archive button (from resolved) and the panel's Archive all (any
    comment not archived): the anchor goes, then status closed."""
    fake.comments[janes][0]["history"] = list(before)
    await begin(manager)
    result = await manager.set_comment_status(
        janes, COMMENT, "archived", "Settled with the SME"
    )
    assert result["status"] == "committed"
    assert (result["comment_status"], result["archived"]) == ("closed", True)
    assert result["anchor_removed"] is True
    assert fake.docs[janes].content == STEP  # only the anchor went
    [commit] = [c for c in fake.commits.values() if not c.open]
    assert "Settled with the SME" in commit.final_message
    record = await _record(manager, janes)
    assert record["archived"] is True
    assert [h["status"] for h in record["history"]] == ["closed", *reversed(before)]
    # The content write comes before the store's status, as in the editor.
    paths = [r.url.path for r in fake.writes()]
    put = next(i for i, p in enumerate(paths) if p.endswith("/content"))
    status = next(i for i, p in enumerate(paths) if p.endswith("/status"))
    assert put < status


async def test_archiving_our_own_comment(manager, fake, doc):
    await begin(manager)
    added = await manager.add_comment(doc, "three seconds", "Which?", "Question")
    await manager.set_comment_status(doc, added["comment_id"], "resolved", "Done")
    result = await manager.set_comment_status(
        doc, added["comment_id"], "archived", "Filed"
    )
    assert result["archived"] is True
    assert fake.docs[doc].content == STEP
    assert await manager.client.get_comments(doc) != []  # archived, not deleted


async def test_archiving_our_own_comment_needs_only_the_comment_level(
    ccms, manager, fake, doc
):
    from .test_levels import at_level

    await at_level(ccms, "comment")
    fake.docs[doc].content = commented_by(ME)
    fake.comments[doc] = [comment_record(ME)]
    await begin(manager)
    result = await manager.set_comment_status(doc, COMMENT, "archived", "Filed")
    assert result["archived"] is True
    assert fake.docs[doc].content == STEP


@pytest.mark.parametrize("level", ["comment", "suggest"])
async def test_archiving_a_colleagues_comment_needs_the_edit_level(
    ccms, manager, fake, janes, level
):
    """Security review M3: archiving removes Jane's comment from the content
    and the Review panel can't reopen it, so below Edit for other people's
    content it's refused before anything changes. Resolving stays allowed:
    it can be reopened."""
    from .test_levels import at_level

    await at_level(ccms, level)
    await begin(manager)
    before = len(store_writes(fake))
    with pytest.raises(PolicyDenied, match="Edit level") as refused:
        await manager.set_comment_status(janes, COMMENT, "archived", "Filed")
    assert f"{JANE}'s comment" in str(refused.value)
    assert len(store_writes(fake)) == before
    assert fake.docs[janes].content == commented_by(JANE)
    result = await manager.set_comment_status(janes, COMMENT, "resolved", "Done")
    assert result["comment_status"] == "resolved"


async def test_archiving_a_colleagues_comment_at_the_edit_level(
    ccms, manager, fake, janes
):
    from .test_levels import at_level

    await at_level(ccms, "edit")
    await begin(manager)
    result = await manager.set_comment_status(janes, COMMENT, "archived", "Filed")
    assert result["archived"] is True
    assert fake.docs[janes].content == STEP


async def test_a_comment_not_in_content_is_archived_in_the_store(manager, fake, doc):
    fake.comments[doc] = [comment_record()]
    await begin(manager)
    result = await manager.set_comment_status(doc, COMMENT, "archived", "Stale")
    assert result["status"] == "done" and result["anchor_removed"] is False
    assert result["archived"] is True
    assert fake.docs[doc].content == STEP
    assert not fake.commits


async def test_archived_comments_cant_be_changed(manager, fake, janes):
    fake.comments[janes][0]["history"] += ["resolved", "closed"]
    await begin(manager)
    before = len(store_writes(fake))
    for status in ("open", "resolved", "archived"):
        with pytest.raises(ContentError, match="archived"):
            await manager.set_comment_status(janes, COMMENT, status, "r")
    assert len(store_writes(fake)) == before
    assert fake.docs[janes].content == commented_by(JANE)


async def test_the_same_status_again_sends_nothing(manager, fake, janes):
    await begin(manager)
    before = len(store_writes(fake))
    result = await manager.set_comment_status(janes, COMMENT, "open", "r")
    assert result["comment_status"] == "open" and "already" in result["note"]
    assert len(store_writes(fake)) == before


async def test_a_suggestions_card_is_closed_by_resolving_it(manager, fake, folder):
    doc = fake.add_doc(folder, "a.dita", content=suggested_by(JANE))
    fake.comments[doc] = [card()]
    await begin(manager)
    for status in ("resolved", "archived"):
        with pytest.raises(ContentError, match="resolve_suggestion"):
            await manager.set_comment_status(doc, THEIRS, status, "r")
    assert await _status_of(manager, doc, THEIRS) == "open"


async def test_store_statuses_are_not_tool_statuses(manager, janes):
    await begin(manager)
    for status in ("closed", "accepted", "rejected"):
        with pytest.raises(ContentError, match="Unknown status"):
            await manager.set_comment_status(janes, COMMENT, status, "r")


async def test_archiving_a_locked_document_leaves_the_comment(manager, fake, janes):
    fake.docs[janes].lock = ("exclusive", JANE)
    await begin(manager)
    result = await manager.set_comment_status(
        janes, COMMENT, "archived", "Filed", if_locked="skip"
    )
    assert result["status"] == "blocked"
    record = await _record(manager, janes)
    assert (record["status"], record["archived"]) == ("open", False)
    assert fake.docs[janes].content == commented_by(JANE)


async def test_a_failed_archive_after_the_anchor_says_how_to_finish(
    manager, fake, janes, monkeypatch
):
    await begin(manager)
    real = manager.client.set_comment_status

    async def broken(*args, **kwargs):
        raise ContentError("Heretto didn't confirm the status change")

    monkeypatch.setattr(manager.client, "set_comment_status", broken)
    with pytest.raises(ContentError, match="archived again"):
        await manager.set_comment_status(janes, COMMENT, "archived", "Filed")
    assert fake.docs[janes].content == STEP  # the anchor's write stands
    monkeypatch.setattr(manager.client, "set_comment_status", real)
    result = await manager.set_comment_status(janes, COMMENT, "archived", "Filed")
    assert result["archived"] is True and result["anchor_removed"] is False


async def test_archiving_needs_both_permissions_before_anything_changes(
    make_manager, ccms, fake, janes
):
    """The store status is checked before the anchor is removed, and the
    anchor's write is checked like any content write."""
    manager = make_manager()
    await begin(manager)
    real = ccms._authorize

    for denied in ("set_comment_status", "update_document_content"):

        async def authorize(op, *args, denied=denied, **kwargs):
            if op == denied:
                raise PolicyDenied(f"{op} denied")
            return await real(op, *args, **kwargs)

        ccms._authorize = authorize
        with pytest.raises(PolicyDenied, match=denied):
            await manager.set_comment_status(janes, COMMENT, "archived", "Filed")
        ccms._authorize = real
        record = await _record(manager, janes)
        assert (record["status"], record["archived"]) == ("open", False)
        assert fake.docs[janes].content == commented_by(JANE)


async def test_a_protected_document_takes_no_comment_writes(make_manager, fake, janes):
    """Security scan 2026-11-30 B3: replies, resolve and reopen were let
    through on a protected document, while add_comment and archiving were
    refused. A protected document's Review panel takes no writes at all."""
    manager = make_manager(protect={"status": ["published"]})
    await begin(manager)
    fake.docs[janes].meta["status"] = "published"
    before = len(store_writes(fake))
    writes = [
        lambda: manager.add_comment(janes, "three seconds", "Which?", "Question"),
        lambda: manager.reply_to_comment(janes, COMMENT, "Five.", "Answer"),
        lambda: manager.set_comment_status(janes, COMMENT, "resolved", "Done"),
        lambda: manager.set_comment_status(janes, COMMENT, "archived", "Filed"),
    ]
    for write in writes:
        with pytest.raises(PolicyDenied, match="protected"):
            await write()
    fake.comments[janes][0]["history"].append("resolved")
    with pytest.raises(PolicyDenied, match="protected"):
        await manager.set_comment_status(janes, COMMENT, "open", "Again")
    assert len(store_writes(fake)) == before
    record = await _record(manager, janes)
    assert record["replies"] == [] and record["status"] == "resolved"
    assert fake.docs[janes].content == commented_by(JANE)


async def test_archiving_is_audited_with_its_content_side(manager, state, janes):
    work = await begin(manager)
    await manager.set_comment_status(janes, COMMENT, "archived", "Filed away")
    log = (state.directory / "work" / f"{work['work_id']}.jsonl").read_text()
    assert '"to": "archived"' in log and '"anchor_removed": true' in log
    assert '"kind": "comment"' in log  # the anchor's write, for the review gate
    assert "Filed away" in log


async def test_unanchoring_keeps_everything_else(fake, folder):
    from heretto_ccms_mcp.docmodel import DocSession
    from heretto_ccms_mcp.editing import unanchor_comment
    from heretto_ccms_mcp.xmltree import serialize

    other = "0c8a7b6d-5e4f-4a3b-9c2d-1e0f9a8b7c6d"
    content = (
        commented_by(JANE)
        .replace(
            b"Press", f"<?ezd-review-start {other}:comment:{JANE}:1?>Press".encode()
        )
        .replace(b" CAL", f"<?ezd-review-end {other}?> CAL".encode())
    )
    session = DocSession(content)
    edited = unanchor_comment(session, COMMENT)
    assert [a["id"] for a in reviews(serialize(edited.doc).encode())] == [other]
    assert serialize(edited.doc).encode() == content.replace(
        f"<?ezd-review-start {COMMENT}:comment:{JANE}:1793808077060?>".encode(), b""
    ).replace(f"<?ezd-review-end {COMMENT}?>".encode(), b"")
    with pytest.raises(ContentError, match="No comment anchor"):
        unanchor_comment(session, THEIRS)


# What the Review panel shows: its Open list (not archived) and its Archived
# list, and "Not in content" for an open comment whose anchor is gone.


async def test_list_comments_reports_archived_and_not_in_content(manager, fake, janes):
    fake.comments[janes].append(
        comment_record(comment_id=THEIRS, history=("open", "resolved", "closed"))
    )
    fake.comments[janes].append(
        comment_record(comment_id="1a2b3c4d-1111-4222-8333-944455556666")
    )
    listed = {c["id"]: c for c in await manager.list_comments(janes)}
    assert (listed[COMMENT]["archived"], listed[COMMENT]["in_content"]) == (
        False,
        True,
    )
    assert listed[THEIRS]["archived"] is True
    assert listed[THEIRS]["status"] == "closed"
    not_in = listed["1a2b3c4d-1111-4222-8333-944455556666"]
    assert (not_in["archived"], not_in["in_content"]) == (False, False)


async def test_finish_work_lists_only_unresolved_unarchived_comments(
    manager, fake, janes
):
    fake.comments[janes] += [
        comment_record(comment_id=THEIRS, history=("open", "closed")),
        comment_record(
            comment_id="1a2b3c4d-1111-4222-8333-944455556666",
            history=("open", "resolved"),
        ),
    ]
    await begin(manager)
    await manager.set_comment_status(janes, COMMENT, "resolved", "Answered")
    await manager.set_comment_status(janes, COMMENT, "open", "Not yet")
    ours = await manager.add_comment(janes, "Press CAL", "Which key?", "Asking")
    report = await manager.finish_work("done")
    [entry] = report["open_reviews"]
    assert {c["id"] for c in entry["comments"]} == {COMMENT, ours["comment_id"]}


async def test_archive_through_the_tool(tools, fake, folder):
    doc = fake.add_doc(folder, "j.dita", content=commented_by(JANE))
    fake.comments[doc] = [comment_record(history=("open", "resolved"))]
    await tools("begin_work", title="t", intent="i")
    result = await tools(
        "set_comment_status",
        document_id=doc,
        comment_id=COMMENT,
        status="archived",
        reason="Filed",
    )
    assert (result["status"], result["archived"]) == ("committed", True)
    for status in ("closed", "accepted"):
        refused = await tools(
            "set_comment_status",
            document_id=doc,
            comment_id=COMMENT,
            status=status,
            reason="r",
        )
        assert "Invalid arguments" in refused["error"]


# Cards at suggestion time: every suggestion the agent writes gets its Review
# panel card, as Heretto's editor gives one, with the card's ID as its ID.


def _cards(fake, doc):
    return [r for r in fake.comments.get(doc, []) if r["type"] == "tracked_change"]


def _ids_in_content(fake, doc):
    return list(dict.fromkeys(a["id"] for a in reviews(fake.docs[doc].content)))


async def test_a_suggestion_gets_its_card_with_the_same_id(manager, fake, state, doc):
    work = await begin(manager)
    made = await manager.suggest_change(doc, "three seconds", "five seconds", "Fix")
    assert made["status"] == "committed"
    [record] = _cards(fake, doc)
    assert (record["id"], record["user"]) == (made["suggestion_id"], ME)
    assert (record["text"], record["quote"]) == ("Add:", "five")
    assert made["cards"] == [{"id": record["id"], "label": "Add:", "text": "five"}]
    # The content was written once, with the card's ID on every marker.
    assert _ids_in_content(fake, doc) == [record["id"]]
    assert len([c for c in fake.commits.values() if c.writes == [doc]]) == 1
    [thread] = await manager.list_comments(doc)
    assert (thread["id"], thread["has_card"], thread["in_content"]) == (
        record["id"],
        True,
        True,
    )
    log = (state.directory / "work" / f"{work['work_id']}.jsonl").read_text()
    assert record["id"] in log


async def test_tracked_edits_get_a_card_each(manager, fake, folder):
    doc = fake.add_doc(folder, "a.dita", content=STEP)
    await begin(manager)
    session = await manager.documents.session(doc)
    cmd = next(e for e in elements(session.doc.root) if e.name == "cmd").handle
    result = await manager.edit_document(
        doc,
        [
            {
                "op": "replace_text",
                "target": cmd,
                "find": "three",
                "replace_with": "five",
            },
            {"op": "insert_text", "target": cmd, "text": " Then wait.", "at": "end"},
            {
                "op": "set_attribute",
                "target": cmd,
                "name": "audience",
                "value": "admin",
            },
        ],
        "Firmware 2",
        track_changes=True,
        targets=[{"handle": "e1"}],
    )
    ids = [r["suggestion_ids"] for r in result["operations"]]
    assert all(len(i) == 1 for i in ids)
    ids = [i[0] for i in ids]
    cards = {r["id"]: (r["text"], r["quote"]) for r in _cards(fake, doc)}
    assert cards == {
        ids[0]: ("Add:", "five"),
        ids[1]: ("Add:", " Then wait."),
        ids[2]: ("Add Attribute", "[att-name='audience']"),
    }
    assert sorted(_ids_in_content(fake, doc)) == sorted(ids)
    assert sorted(c["id"] for c in result["cards"]) == sorted(ids)


async def test_merged_insertions_get_one_card_and_report_its_id(manager, fake, folder):
    doc = fake.add_doc(folder, "a.dita", content=STEP)
    await begin(manager)
    session = await manager.documents.session(doc)
    cmd = next(e for e in elements(session.doc.root) if e.name == "cmd").handle
    result = await manager.edit_document(
        doc,
        [
            {"op": "insert_text", "target": cmd, "text": "about ", "after": "for "},
            {"op": "insert_text", "target": cmd, "text": "roughly ", "after": "about "},
        ],
        "Hedge",
        track_changes=True,
        targets=[{"handle": "e1"}],
    )
    [record] = _cards(fake, doc)
    assert [r["suggestion_ids"] for r in result["operations"]] == [
        [record["id"]],
        [record["id"]],
    ]
    assert record["quote"] == "about roughly "
    assert _ids_in_content(fake, doc) == [record["id"]]


async def test_an_edit_joining_our_cardless_suggestion_gives_it_a_card(
    manager, fake, doc
):
    await begin(manager)
    made = await _cardless_suggestion(manager, doc)
    old = made["suggestion_id"]
    session = await manager.documents.session(doc)
    cmd = next(e for e in elements(session.doc.root) if e.name == "cmd").handle
    result = await manager.edit_document(
        doc,
        [{"op": "insert_text", "target": cmd, "text": " or six", "after": "five"}],
        "Range",
        track_changes=True,
        targets=[{"handle": "e1"}],
    )
    [record] = _cards(fake, doc)
    assert record["quote"] == "five or six"
    assert result["cards"] == [
        {
            "id": record["id"],
            "label": "Add:",
            "text": "five or six",
            "previous_suggestion_id": old,
        }
    ]
    assert result["operations"][0]["suggestion_ids"] == [record["id"]]
    assert _ids_in_content(fake, doc) == [record["id"]]


async def test_an_edit_joining_a_carded_suggestion_makes_no_new_card(
    manager, fake, doc
):
    await begin(manager)
    made = await manager.suggest_change(doc, "three seconds", "five seconds", "Fix")
    session = await manager.documents.session(doc)
    cmd = next(e for e in elements(session.doc.root) if e.name == "cmd").handle
    result = await manager.edit_document(
        doc,
        [{"op": "insert_text", "target": cmd, "text": " or six", "after": "five"}],
        "Range",
        track_changes=True,
        targets=[{"handle": "e1"}],
    )
    assert [r["id"] for r in _cards(fake, doc)] == [made["suggestion_id"]]
    assert result["operations"][0]["suggestion_ids"] == [made["suggestion_id"]]
    assert "cards" not in result and "cards_note" not in result
    # Its card's excerpt follows it (see test_growing_our_carded_suggestion_...).
    assert [c["text"] for c in result["cards_updated"]] == ["five or six"]


async def test_untracked_edits_and_comments_make_no_cards(manager, fake, doc):
    await begin(manager)
    session = await manager.documents.session(doc)
    cmd = next(e for e in elements(session.doc.root) if e.name == "cmd").handle
    await manager.edit_document(
        doc,
        [{"op": "insert_text", "target": cmd, "text": "!", "at": "end"}],
        "Bang",
        targets=[{"handle": "e1"}],
    )
    await manager.add_draft_comment(doc, "three seconds", "Check", "Note")
    assert store_writes(fake) == []


async def test_cards_turned_off_make_none(manager, fake, doc):
    await begin(manager)
    manager.suggestion_cards = False
    made = await manager.suggest_change(doc, "three seconds", "five seconds", "Fix")
    assert made["status"] == "committed"
    assert "cards" not in made and "cards_note" not in made
    assert store_writes(fake) == []


async def test_a_suggestion_without_permission_for_cards_has_a_note(
    manager, fake, doc, monkeypatch
):
    async def denied(*args, **kwargs):
        raise PolicyDenied("add_comment is not allowed here")

    monkeypatch.setattr(manager.client, "add_comment", denied)
    await begin(manager)
    made = await manager.suggest_change(doc, "three seconds", "five seconds", "Fix")
    assert made["status"] == "committed"
    assert "cards" not in made
    assert "No Review panel card" in made["cards_note"]
    assert "isn't allowed" in made["cards_note"]
    assert _ids_in_content(fake, doc) == [made["suggestion_id"]]
    assert _cards(fake, doc) == []


async def test_a_failed_card_withdraws_the_others_and_still_suggests(
    manager, fake, folder, monkeypatch
):
    doc = fake.add_doc(folder, "a.dita", content=STEP)
    await begin(manager)
    session = await manager.documents.session(doc)
    cmd = next(e for e in elements(session.doc.root) if e.name == "cmd").handle
    add, calls = manager.client.add_comment, []

    async def second_fails(*args, **kwargs):
        calls.append(args)
        if len(calls) == 2:
            raise RuntimeError("store down")
        return await add(*args, **kwargs)

    monkeypatch.setattr(manager.client, "add_comment", second_fails)
    result = await manager.edit_document(
        doc,
        [
            {
                "op": "replace_text",
                "target": cmd,
                "find": "three",
                "replace_with": "five",
            },
            {"op": "insert_text", "target": cmd, "text": " Then wait.", "at": "end"},
        ],
        "Firmware 2",
        track_changes=True,
        targets=[{"handle": "e1"}],
    )
    assert result["status"] == "committed"
    assert _cards(fake, doc) == []  # all or nothing
    assert "store down" in result["cards_note"]
    assert "card_suggestions" in result["cards_note"]
    ids = [r["suggestion_ids"][0] for r in result["operations"]]
    assert sorted(_ids_in_content(fake, doc)) == sorted(ids)


async def test_a_failed_write_withdraws_the_new_cards(manager, fake, doc, monkeypatch):
    async def fail(*args, **kwargs):
        raise RuntimeError("write failed")

    await begin(manager)
    content = fake.docs[doc].content
    monkeypatch.setattr(manager.client, "update_document_content", fail)
    with pytest.raises(RuntimeError, match="write failed"):
        await manager.suggest_change(doc, "three seconds", "five seconds", "Fix")
    assert fake.comments[doc] == []
    assert fake.docs[doc].content == content


async def test_a_locked_document_gets_no_suggestion_or_card(manager, fake, doc):
    fake.lock(doc, "exclusive", JANE)
    await begin(manager)
    result = await manager.suggest_change(doc, "three seconds", "five seconds", "Fix")
    assert result["status"] == "blocked"
    assert store_writes(fake) == []


async def test_a_lock_lost_at_the_write_withdraws_the_cards(
    manager, fake, doc, monkeypatch
):
    """Someone takes the document between our cards and our write."""
    write = manager.client.update_document_content

    async def taken(document_id, *args, **kwargs):
        fake.lock(document_id, "exclusive", JANE)
        request = httpx.Request("PUT", "https://x")
        raise httpx.HTTPStatusError(
            "locked", request=request, response=httpx.Response(409, request=request)
        )

    await begin(manager)
    monkeypatch.setattr(manager.client, "update_document_content", taken)
    result = await manager.suggest_change(doc, "three seconds", "five seconds", "Fix")
    assert result["status"] == "blocked"
    assert fake.comments[doc] == []
    monkeypatch.setattr(manager.client, "update_document_content", write)


# Backfill: card_suggestions gives this agent's older suggestions cards.

MINE = "6e1d3b9f-2a4c-4d5e-8f60-718293a4b5c6"


def two_suggestions() -> bytes:
    """STEP with Jane's replacement (three -> five) and our deletion of
    "Press "."""
    return suggested_by(JANE).replace(
        b"Press ",
        f"<?ezd-review-start {MINE}:ct-del:{ME}:1793808077060?>Press "
        f"<?ezd-review-end {MINE}?>".encode(),
    )


async def test_card_suggestions_cards_only_ours(manager, fake, state, folder):
    content = two_suggestions()
    doc = fake.add_doc(folder, "a.dita", content=content)
    work = await begin(manager)
    result = await manager.card_suggestions(doc, "Give our suggestions cards")
    assert result["status"] == "committed"
    [record] = _cards(fake, doc)
    assert (record["user"], record["text"], record["quote"]) == (
        ME,
        "Delete:",
        "Press ",
    )
    assert result["cards"] == [
        {
            "id": record["id"],
            "label": "Delete:",
            "text": "Press ",
            "previous_suggestion_id": MINE,
        }
    ]
    # Jane's is skipped, and reported; only our markers changed.
    assert result["others_without_cards"] == 1
    assert result["other_authors"] == [JANE]
    assert fake.docs[doc].content == content.replace(
        MINE.encode(), record["id"].encode()
    )
    [commit] = [c for c in fake.commits.values() if not c.open]
    assert "Give our suggestions cards" in commit.final_message
    log = (state.directory / "work" / f"{work['work_id']}.jsonl").read_text()
    assert '"action": "card_suggestions"' in log
    # Again: nothing left to do, nothing written.
    writes = len(fake.writes())
    again = await manager.card_suggestions(doc, "Again")
    assert (again["status"], again["cards"]) == ("done", [])
    assert len(fake.writes()) == writes


async def test_card_suggestions_skips_ours_with_cards(manager, fake, folder):
    doc = fake.add_doc(folder, "a.dita", content=suggested_by(ME))
    fake.comments[doc] = [card(user=ME)]
    await begin(manager)
    result = await manager.card_suggestions(doc, "Cards")
    assert (result["status"], result["cards"], result["others_without_cards"]) == (
        "done",
        [],
        0,
    )
    assert store_writes(fake) == []


async def test_card_suggestions_on_a_locked_document_leaves_nothing(
    manager, fake, folder
):
    content = two_suggestions()
    doc = fake.add_doc(folder, "a.dita", content=content)
    fake.lock(doc, "exclusive", JANE)
    await begin(manager)
    result = await manager.card_suggestions(doc, "Cards")
    assert result["status"] == "blocked"
    assert store_writes(fake) == [] and fake.docs[doc].content == content


async def test_card_suggestions_that_fail_leave_nothing(
    manager, fake, folder, monkeypatch
):
    content = two_suggestions().replace(JANE.encode(), ME.encode())
    doc = fake.add_doc(folder, "a.dita", content=content)
    add, calls = manager.client.add_comment, []

    async def second_fails(*args, **kwargs):
        calls.append(args)
        if len(calls) == 2:
            raise RuntimeError("store down")
        return await add(*args, **kwargs)

    monkeypatch.setattr(manager.client, "add_comment", second_fails)
    await begin(manager)
    with pytest.raises(RuntimeError, match="store down"):
        await manager.card_suggestions(doc, "Cards")
    assert fake.comments[doc] == [] and fake.docs[doc].content == content


async def test_card_suggestions_through_the_tool(tools, fake, folder):
    doc = fake.add_doc(folder, "a.dita", content=suggested_by(ME))
    await tools("begin_work", title="t", intent="i")
    result = await tools("card_suggestions", document_id=doc, reason="Cards")
    [made] = result["cards"]
    assert made["previous_suggestion_id"] == THEIRS
    assert _ids_in_content(fake, doc) == [made["id"]]


# Our cards follow our suggestions, as the editor keeps them: a carded
# suggestion an edit removes entirely is archived (status closed alone), and
# one an edit grows or shrinks has its card's label and excerpt updated
# (PUT /comments/update, only on this account's own cards).


def _cmd(session):
    return next(e for e in elements(session.doc.root) if e.name == "cmd").handle


async def _carded_insert(manager, doc):
    """Our tracked insertion of a new step, with its card."""
    session = await manager.documents.session(doc)
    step = next(e for e in elements(session.doc.root) if e.name == "step").handle
    made = await manager.edit_document(
        doc,
        [
            {
                "op": "insert_element",
                "target": step,
                "position": "after",
                "xml": "<step><cmd>Wait.</cmd></step>",
            }
        ],
        "Add a step",
        track_changes=True,
        targets=[{"handle": "e1"}],
    )
    [change_id] = made["operations"][0]["suggestion_ids"]
    return change_id, made["operations"][0]["handle"]


def _record_of(fake, doc, record_id):
    return next(r for r in fake.comments[doc] if r["id"] == record_id)


async def test_removing_our_carded_insertion_archives_its_card(
    manager, fake, state, doc
):
    work = await begin(manager)
    change_id, handle = await _carded_insert(manager, doc)
    result = await manager.edit_document(
        doc,
        [{"op": "remove_element", "target": handle}],
        "Not needed after all",
        track_changes=True,
        targets=[{"handle": "e1"}],
    )
    assert change_id.encode() not in fake.docs[doc].content
    assert result["cards_archived"] == [{"id": change_id, "archived": True}]
    record = _record_of(fake, doc, change_id)
    # As the editor: closed alone, by us, after open (twice: the second is
    # the update that shows a new card in open editors).
    assert [h if isinstance(h, str) else h[0] for h in record["history"]] == [
        "open",
        "open",
        "closed",
    ]
    [thread] = [t for t in await manager.list_comments(doc) if t["id"] == change_id]
    assert thread["archived"] is True
    log = (state.directory / "work" / f"{work['work_id']}.jsonl").read_text()
    assert '"action": "sync_cards"' in log


async def test_an_untracked_edit_dropping_our_suggestion_archives_its_card(
    manager, fake, doc
):
    await begin(manager)
    made = await manager.suggest_change(doc, "three seconds", "five seconds", "Fix")
    session = await manager.documents.session(doc)
    result = await manager.edit_document(
        doc,
        [
            {
                "op": "replace_element",
                "target": _cmd(session),
                "xml": "<cmd>Press CAL for five seconds.</cmd>",
            }
        ],
        "Settle it",
        targets=[{"handle": "e1"}],
    )
    assert result["cards_archived"] == [{"id": made["suggestion_id"], "archived": True}]
    assert _record_of(fake, doc, made["suggestion_id"])["history"][-1][0] == "closed"


async def test_resolving_closes_the_card_with_its_decision_not_twice(
    manager, fake, doc
):
    await begin(manager)
    made = await manager.suggest_change(doc, "three seconds", "five seconds", "Fix")
    result = await manager.edit_document(
        doc,
        [
            {
                "op": "resolve_suggestion",
                "suggestion_id": made["suggestion_id"],
                "action": "reject",
            }
        ],
        "Keep three",
        targets=[{"handle": "e1"}],
    )
    assert "cards_archived" not in result
    history = _record_of(fake, doc, made["suggestion_id"])["history"]
    assert [h if isinstance(h, str) else h[0] for h in history] == [
        "open",
        "open",  # shown in open editors
        "rejected",
        "closed",
    ]


async def test_another_persons_card_on_our_suggestion_is_left_alone(
    manager, fake, folder
):
    # Jane made the card (in her name) for our card-less suggestion.
    mine = "0f0e0d0c-0b0a-4909-8807-060504030201"
    doc = fake.add_doc(folder, "a.dita", content=suggested_by(ME, mine))
    fake.comments[doc] = [card(mine, user=JANE)]
    await begin(manager)
    session = await manager.documents.session(doc)
    result = await manager.edit_document(
        doc,
        [
            {
                "op": "insert_text",
                "target": _cmd(session),
                "text": "ish",
                "after": "five",
            },
        ],
        "Hedge",
        track_changes=True,
        targets=[{"handle": "e1"}],
    )
    assert "cards_updated" not in result and "cards_archived" not in result
    assert fake.comment_updates == []
    result = await manager.edit_document(
        doc,
        [
            {
                "op": "replace_element",
                "target": _cmd(session),
                "xml": "<cmd>Press CAL.</cmd>",
            }
        ],
        "Drop it",
        targets=[{"handle": "e1"}],
    )
    assert "cards_archived" not in result
    assert _record_of(fake, doc, mine)["history"] == ["open"]


async def test_a_card_already_resolved_or_archived_is_not_archived_again(
    manager, fake, doc
):
    await begin(manager)
    change_id, handle = await _carded_insert(manager, doc)
    _record_of(fake, doc, change_id)["history"].append(("closed", ME))
    result = await manager.edit_document(
        doc,
        [{"op": "remove_element", "target": handle}],
        "Drop",
        track_changes=True,
        targets=[{"handle": "e1"}],
    )
    assert "cards_archived" not in result
    # Made, shown in open editors, closed by hand: not closed again.
    assert len(_record_of(fake, doc, change_id)["history"]) == 3


async def test_a_card_that_cannot_be_archived_is_a_note(
    manager, fake, doc, monkeypatch
):
    await begin(manager)
    change_id, handle = await _carded_insert(manager, doc)

    async def fails(*args, **kwargs):
        raise ContentError("store unavailable")

    monkeypatch.setattr(manager.client, "set_comment_status", fails)
    result = await manager.edit_document(
        doc,
        [{"op": "remove_element", "target": handle}],
        "Drop",
        track_changes=True,
        targets=[{"handle": "e1"}],
    )
    assert result["status"] == "committed"
    assert change_id in result["cards_note"]
    assert "store unavailable" in result["cards_note"]


async def test_growing_our_carded_suggestion_updates_its_card(manager, fake, doc):
    await begin(manager)
    made = await manager.suggest_change(doc, "three seconds", "five seconds", "Fix")
    change_id = made["suggestion_id"]
    history = list(_record_of(fake, doc, change_id)["history"])
    session = await manager.documents.session(doc)
    result = await manager.edit_document(
        doc,
        [
            {
                "op": "insert_text",
                "target": _cmd(session),
                "text": " or six",
                "after": "five",
            }
        ],
        "Range",
        track_changes=True,
        targets=[{"handle": "e1"}],
    )
    assert result["cards_updated"] == [
        {"id": change_id, "label": "Add:", "text": "five or six"}
    ]
    record = _record_of(fake, doc, change_id)
    assert (record["text"], record["quote"]) == ("Add:", "five or six")
    assert (record["type"], record["user"]) == ("tracked_change", ME)
    assert record["history"] == history  # no status change
    # Only the fields the editor's update sends, with id, type, user and
    # archived as the store had them.
    [body] = fake.comment_updates
    sent = ET.fromstring(body)
    assert dict(sent.attrib) == {
        "id": change_id,
        "type": "tracked_change",
        "user": ME,
        "archived": "false",
    }
    assert [c.tag for c in sent] == ["comment", "original_text"]


async def test_shrinking_our_carded_insertion_updates_its_card(manager, fake, doc):
    await begin(manager)
    session = await manager.documents.session(doc)
    made = await manager.edit_document(
        doc,
        [
            {
                "op": "insert_text",
                "target": _cmd(session),
                "text": " Then wait.",
                "at": "end",
            }
        ],
        "Wait",
        track_changes=True,
        targets=[{"handle": "e1"}],
    )
    [change_id] = made["operations"][0]["suggestion_ids"]
    result = await manager.edit_document(
        doc,
        [{"op": "remove_text", "target": _cmd(session), "text": " Then"}],
        "Shorter",
        track_changes=True,
        targets=[{"handle": "e1"}],
    )
    assert result["cards_updated"] == [
        {"id": change_id, "label": "Add:", "text": " wait."}
    ]


async def test_an_unchanged_card_text_is_not_sent(manager, fake, doc):
    await begin(manager)
    change_id, handle = await _carded_insert(manager, doc)
    # An attribute on our own new step changes the suggestion's coverage but
    # not its card text (the excerpt shows no attributes).
    await manager.edit_document(
        doc,
        [
            {
                "op": "set_attribute",
                "target": handle,
                "name": "importance",
                "value": "optional",
            }
        ],
        "Optional",
        track_changes=True,
        targets=[{"handle": "e1"}],
    )
    assert fake.comment_updates == []


async def test_cards_turned_off_are_not_updated(manager, fake, doc):
    await begin(manager)
    await manager.suggest_change(doc, "three seconds", "five seconds", "Fix")
    manager.suggestion_cards = False
    session = await manager.documents.session(doc)
    await manager.edit_document(
        doc,
        [
            {
                "op": "insert_text",
                "target": _cmd(session),
                "text": " or six",
                "after": "five",
            }
        ],
        "Range",
        track_changes=True,
        targets=[{"handle": "e1"}],
    )
    assert fake.comment_updates == []


async def test_a_card_update_that_changes_more_is_reported_loudly(
    manager, fake, state, doc, monkeypatch
):
    work = await begin(manager)
    made = await manager.suggest_change(doc, "three seconds", "five seconds", "Fix")
    handle = fake._comments

    def rewrites_the_author(request, rest, user):
        response = handle(request, rest, user)
        if rest == ["comments", "update"]:
            fake.comments[doc][0]["user"] = "someone@else.com"
        return response

    monkeypatch.setattr(fake, "_comments", rewrites_the_author)
    session = await manager.documents.session(doc)
    result = await manager.edit_document(
        doc,
        [
            {
                "op": "insert_text",
                "target": _cmd(session),
                "text": " or six",
                "after": "five",
            }
        ],
        "Range",
        track_changes=True,
        targets=[{"handle": "e1"}],
    )
    assert result["status"] == "committed"
    assert "cards_updated" not in result
    assert "Tell the user" in result["cards_warning"]
    assert "author" in result["cards_warning"]
    assert made["suggestion_id"] in result["cards_warning"]
    log = (state.directory / "work" / f"{work['work_id']}.jsonl").read_text()
    assert '"warnings"' in log


async def test_a_swallowed_card_update_is_a_note(manager, fake, doc):
    await begin(manager)
    await manager.suggest_change(doc, "three seconds", "five seconds", "Fix")
    fake.comment_writes = "swallowed"
    session = await manager.documents.session(doc)
    result = await manager.edit_document(
        doc,
        [
            {
                "op": "insert_text",
                "target": _cmd(session),
                "text": " or six",
                "after": "five",
            }
        ],
        "Range",
        track_changes=True,
        targets=[{"handle": "e1"}],
    )
    assert result["status"] == "committed"
    assert "didn't confirm" in result["cards_note"]


async def test_update_card_touches_only_our_own_cards(ccms, fake, folder):
    doc = fake.add_doc(folder, "a.dita", content=suggested_by(JANE))
    fake.comments[doc] = [
        card(THEIRS, user=JANE),
        {**card(OTHER_CARD, user=ME), "type": "comment"},
    ]
    for record_id in (THEIRS, OTHER_CARD):
        with pytest.raises(ContentError, match="only this account's own cards"):
            await ccms.update_card(doc, record_id, "Add:", "x", ME)
    with pytest.raises(ContentError, match="isn't on"):
        await ccms.update_card(doc, MISSING_CARD, "Add:", "x", ME)
    assert fake.comment_updates == []


async def test_update_card_needs_add_comment(ccms, fake, folder, monkeypatch):
    doc = fake.add_doc(folder, "a.dita", content=suggested_by(ME, OTHER_CARD))
    fake.comments[doc] = [card(OTHER_CARD, user=ME)]
    asked = []
    authorize = ccms._authorize

    async def recording(operation, *args, **kwargs):
        asked.append(operation)
        return await authorize(operation, *args, **kwargs)

    monkeypatch.setattr(ccms, "_authorize", recording)
    await ccms.update_card(doc, OTHER_CARD, "Add:", "fives", ME)
    assert asked[0] == "add_comment"
    ccms.policy = Policy(Access.READ, Access.READ)
    with pytest.raises(PolicyDenied):
        await ccms.update_card(doc, OTHER_CARD, "Add:", "six", ME)
    assert len(fake.comment_updates) == 1


async def test_update_card_sends_back_the_stored_suggestion_text(ccms, fake, folder):
    doc = fake.add_doc(folder, "a.dita", content=suggested_by(ME, OTHER_CARD))
    fake.comments[doc] = [{**card(OTHER_CARD, user=ME), "suggestion": "kept"}]
    record = await ccms.update_card(doc, OTHER_CARD, "Add:", "fives", ME)
    assert record["quote"] == "fives"
    assert ET.fromstring(fake.comment_updates[0]).findtext("suggestion") == "kept"
    assert fake.comments[doc][0]["suggestion"] == "kept"


OTHER_CARD = "7a7b7c7d-1111-4222-8333-944455556666"
MISSING_CARD = "00000000-1111-4222-8333-944455556666"


async def test_an_attribute_change_as_a_replacement_gets_one_card(tools, fake, folder):
    doc = fake.add_doc(folder, "a.dita", content=STEP)
    await tools("begin_work", title="t", intent="i")
    session = await tools("read_document", document_id=doc)
    step = re.search(r'<step mcp:h="(e\d+)"', session["content"]).group(1)
    result = await tools(
        "edit_document",
        document_id=doc,
        operations=[
            {
                "op": "set_attribute",
                "target": step,
                "name": "importance",
                "value": "optional",
            }
        ],
        reason="Optional step",
        track_changes=True,
        track_attributes_as="element_replacement",
        targets=[{"handle": "e1"}],
    )
    assert result["track_attributes_as"] == "element_replacement"
    [change_id] = result["operations"][0]["suggestion_ids"]
    [record] = _cards(fake, doc)
    assert record["id"] == change_id
    assert (record["text"], record["quote"]) == (
        "Add:",
        "<step><cmd>Press CAL for three seconds.</cmd></step>",
    )
    content = fake.docs[doc].content.decode()
    assert f"{change_id}:ct-del:" in content and f"{change_id}:ct-ins:" in content
    assert content.index(":ct-del:") < content.index(":ct-ins:")
    assert "ezd-review-change" not in content


# Whole-topic comments (experimental): a Review panel comment with no anchor,
# which Heretto's panel shows as "Not in content".


async def test_a_topic_comment_is_a_store_record_and_nothing_else(
    manager, fake, state, doc
):
    work = await begin(manager)
    result = await manager.add_topic_comment(doc, "Does this need a task?", "Asking")
    assert result["status"] == "done" and result["whole_topic"] is True
    assert result["text"] == "[Whole topic] Does this need a task?"
    assert "Not in content" in result["note"]
    [record] = await manager.client.get_comments(doc)
    assert record["id"] == result["comment_id"]
    assert (record["type"], record["status"], record["quote"]) == (
        "comment",
        "open",
        "",
    )
    assert record["text"] == "[Whole topic] Does this need a task?"
    # No lock, no commit, no content write: one store write.
    assert fake.docs[doc].content == STEP and fake.docs[doc].lock is None
    assert not fake.commits
    assert [r.url.path for r in fake.writes()] == [
        f"/ezdnxtgen/api/file/{doc}/comments"
    ]
    log = (state.directory / "work" / f"{work['work_id']}.jsonl").read_text()
    assert '"action": "topic_comment"' in log and "Asking" in log
    assert '"kind":' not in log.split('"topic_comment"')[1]  # no write event


async def test_the_prefix_is_added_once(manager, doc):
    await begin(manager)
    result = await manager.add_topic_comment(doc, "  [Whole topic] Split it.  ", "r")
    assert result["text"] == "[Whole topic] Split it."


async def test_a_topic_comment_on_a_document_locked_by_someone_else(manager, fake, doc):
    fake.lock(doc, "exclusive", JANE)
    await begin(manager)
    result = await manager.add_topic_comment(doc, "Outdated?", "Asking")
    assert result["status"] == "done"
    assert fake.docs[doc].lock == ("exclusive", JANE)
    assert fake.docs[doc].content == STEP
    assert [c["id"] for c in await manager.list_comments(doc)] == [result["comment_id"]]


async def test_topic_comment_checks_come_before_anything_is_sent(
    make_manager, manager, fake, folder, doc
):
    with pytest.raises(WorkError, match="begin_work"):
        await manager.add_topic_comment(doc, "Hi", "r")
    await begin(manager)
    for reason in ("", "  ", None):
        with pytest.raises(ValueError, match="reason"):
            await manager.add_topic_comment(doc, "Hi", reason)
    with pytest.raises(ContentError, match="empty"):
        await manager.add_topic_comment(doc, "   ", "r")
    with pytest.raises(ContentError, match="empty"):
        await manager.add_topic_comment(doc, " [Whole topic] ", "r")
    image = fake.add_doc(folder, "a.png", b"\x89PNG", mime_type="image/png")
    with pytest.raises(ContentError, match="isn't an XML document"):
        await manager.add_topic_comment(image, "Blurry", "r")
    assert store_writes(fake) == []


async def test_a_protected_document_takes_no_topic_comment(make_manager, fake, doc):
    manager = make_manager(protect={"status": ["published"]})
    await begin(manager)
    fake.docs[doc].meta["status"] = "published"
    with pytest.raises(PolicyDenied, match="protected"):
        await manager.add_topic_comment(doc, "Outdated?", "Asking")
    assert store_writes(fake) == []


async def test_topic_comments_follow_the_policy_and_branch(
    make_manager, ccms, fake, folder
):
    prod = fake.add_folder(parent_path="production/docs/documents")
    theirs = fake.add_doc(prod, "a.dita", content=STEP)
    manager = make_manager()
    await manager.begin_work(title="Fix", intent="x", branch="dev")
    with pytest.raises(PolicyDenied, match="This unit of work is on branch"):
        await manager.add_topic_comment(theirs, "Outdated?", "Asking")
    mine = fake.add_doc(folder, "b.dita", content=STEP)
    ccms.policy = Policy(Access.READ, Access.READ)
    with pytest.raises(PolicyDenied):
        await manager.add_topic_comment(mine, "Outdated?", "Asking")
    assert store_writes(fake) == []


async def test_a_topic_comment_the_store_doesnt_keep_is_an_error(manager, fake, doc):
    await begin(manager)
    fake.comment_writes = "swallowed"
    with pytest.raises(ContentError):
        await manager.add_topic_comment(doc, "Outdated?", "Asking")


async def test_list_comments_tells_topic_comments_from_lost_anchors(
    manager, fake, janes
):
    await begin(manager)
    topic = await manager.add_topic_comment(janes, "Outdated?", "Asking")
    lost = comment_record(comment_id=THEIRS)  # its anchor was deleted
    plain = comment_record(comment_id="1a2b3c4d-1111-4222-8333-944455556666")
    plain["quote"] = ""  # no anchor and no prefix: not deliberate
    fake.comments[janes] += [lost, plain]
    listed = {c["id"]: c for c in await manager.list_comments(janes)}
    flags = {i: (c["in_content"], c["whole_topic"]) for i, c in listed.items()}
    assert flags == {
        COMMENT: (True, False),
        topic["comment_id"]: (False, True),
        THEIRS: (False, False),
        plain["id"]: (False, False),
    }


async def test_topic_comments_can_be_replied_to_resolved_and_archived(
    manager, fake, doc
):
    await begin(manager)
    topic = (await manager.add_topic_comment(doc, "Outdated?", "Asking"))["comment_id"]
    reply = await manager.reply_to_comment(doc, topic, "Yes, see 4.2.", "Answer")
    assert reply["reply_id"]
    resolved = await manager.set_comment_status(doc, topic, "resolved", "Answered")
    assert resolved["comment_status"] == "resolved"
    reopened = await manager.set_comment_status(doc, topic, "open", "Not yet")
    assert reopened["comment_status"] == "open"
    archived = await manager.set_comment_status(doc, topic, "archived", "Filed")
    assert archived["status"] == "done" and archived["anchor_removed"] is False
    assert archived["archived"] is True
    [record] = await manager.list_comments(doc)
    assert record["archived"] is True and record["whole_topic"] is True
    assert [r["text"] for r in record["replies"]] == ["Yes, see 4.2."]
    assert fake.docs[doc].content == STEP and not fake.commits


async def test_finish_work_lists_open_topic_comments(manager, fake, folder, doc):
    """Even on a document the work didn't change."""
    other = fake.add_doc(folder, "b.dita", content=STEP)
    await begin(manager)
    await manager.add_comment(doc, "three seconds", "Which?", "Question")
    topic = await manager.add_topic_comment(other, "Outdated?", "Asking")
    done = await manager.add_topic_comment(other, "Typo in title", "Asking")
    await manager.set_comment_status(other, done["comment_id"], "resolved", "Fixed")
    report = await manager.finish_work("done")
    assert report["documents_changed"] == [doc]
    assert report["documents_commented"] == [other]
    entries = {e["document_id"]: e for e in report["open_reviews"]}
    [anchored] = entries[doc]["comments"]
    assert anchored["whole_topic"] is False
    [whole] = entries[other]["comments"]
    assert (whole["id"], whole["whole_topic"]) == (topic["comment_id"], True)


async def test_topic_comments_through_the_tools(tools, fake, folder, settings):
    doc = fake.add_doc(folder, "a.dita", content=STEP)
    await tools("begin_work", title="t", intent="i")
    added = await tools(
        "add_topic_comment", document_id=doc, text="Outdated?", reason="Asking"
    )
    assert added["status"] == "done"
    listed = await tools("list_comments", document_id=doc)
    assert listed["comments"][0]["whole_topic"] is True
    missing = await tools("add_topic_comment", document_id=doc, text="Hi")
    assert "reason" in missing["error"]
    too_long = await tools(
        "add_topic_comment", document_id=doc, text="x" * 4001, reason="r"
    )
    assert "Invalid arguments" in too_long["error"]
    settings.heretto_enable_tools = None
    off = await tools(
        "add_topic_comment", document_id=doc, text="Outdated?", reason="Asking"
    )
    assert "HERETTO_ENABLE_TOOLS" in off["error"]
    assert len(fake.comments[doc]) == 1


async def test_the_branch_refusal_says_where_the_copy_is(make_manager, fake):
    """The same document on another branch has another ID; the refusal says
    where to look for the copy on the work's branch (IDV-1168 trial)."""
    prod = fake.add_folder(parent_path="production/docs/documents")
    theirs = fake.add_doc(prod, "a.dita", content=STEP)
    manager = make_manager()
    await manager.begin_work(title="Fix", intent="x", branch="dev")
    with pytest.raises(PolicyDenied) as refused:
        await manager.add_topic_comment(theirs, "Outdated?", "Asking")
    assert "own ID" in str(refused.value)
    assert "dev/docs/documents/" in str(refused.value)


TWICE = (
    b"<task><title>t</title><taskbody><steps>"
    b"<step><cmd>Press OK.</cmd></step><step><cmd>Press OK.</cmd></step>"
    b"</steps></taskbody></task>"
)


async def test_within_an_element_text_that_repeats_can_be_commented(
    manager, fake, folder
):
    """The same words in two steps: naming the element picks one (IDV-1168
    trial, where the only way was to quote more text than the question)."""
    doc = fake.add_doc(folder, "twice.dita", content=TWICE)
    await begin(manager)
    with pytest.raises(ContentError, match="found 2 times"):
        await manager.add_comment(doc, "Press OK", "Which?", "Question")
    session = await manager.documents.session(doc)
    second = [e for e in elements(session.doc.root) if e.name == "cmd"][1]
    added = await manager.add_comment(
        doc, "Press OK", "Which?", "Question", within=second.handle
    )
    assert added["status"] == "committed"
    content = fake.docs[doc].content.decode()
    assert content.index("ezd-review-start") > content.index("</step>")


async def test_within_must_hold_the_text(manager, fake, folder):
    doc = fake.add_doc(folder, "twice2.dita", content=TWICE)
    await begin(manager)
    with pytest.raises(ContentError, match="isn't in <title> e2's text"):
        await manager.add_comment(doc, "Press OK", "Which?", "Question", within="e2")
    assert store_writes(fake) == []


async def test_new_cards_are_shown_in_open_editors(manager, fake, doc):
    """Heretto's editor shows a REST-made card only after a refresh, but shows
    a status update at once: each new card gets one, after its anchor is saved."""
    await begin(manager)
    change_id, _ = await _carded_insert(manager, doc)
    history = _record_of(fake, doc, change_id)["history"]
    assert [h if isinstance(h, str) else h[0] for h in history] == ["open", "open"]
