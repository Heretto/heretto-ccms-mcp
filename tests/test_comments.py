"""Review panel comments: Heretto's review store, through its REST API."""

# ruff: noqa: F811  (pytest fixtures shared by import)

import re

import httpx
import pytest

from heretto_ccms_mcp.client import CredentialsRefused, HerettoCCMSClient
from heretto_ccms_mcp.comments import parse_records
from heretto_ccms_mcp.content import ContentError
from heretto_ccms_mcp.policy import Access, Policy, PolicyDenied
from heretto_ccms_mcp.reviews import reviews
from heretto_ccms_mcp.workflow import WorkError

from .test_server_workflow import tools  # noqa: F401
from .test_workflow import (  # noqa: F401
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


async def test_comment_writes_are_beta_and_reading_is_not(
    tools, fake, folder, settings
):
    doc = fake.add_doc(folder, "a.dita", content=STEP)
    settings.heretto_enable_tools = None
    await tools("begin_work", title="t", intent="i")
    assert (await tools("list_comments", document_id=doc))["comments"] == []
    for name, arguments in (
        ("add_comment", {"find": "three", "comment": "c", "reason": "r"}),
        ("reply_to_comment", {"comment_id": "c1", "text": "t", "reason": "r"}),
        ("set_comment_status", {"comment_id": "c1", "status": "open", "reason": "r"}),
    ):
        result = await tools(name, document_id=doc, **arguments)
        assert "HERETTO_ENABLE_TOOLS" in result["error"]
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
