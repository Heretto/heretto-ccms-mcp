"""Governed editing: units of work, granular commits, locks, recovery."""

import asyncio
import json

import httpx
import pytest

from heretto_ccms_mcp.client import HerettoCCMSClient
from heretto_ccms_mcp.content import ContentError
from heretto_ccms_mcp.policy import Access, Policy, PolicyConfig, PolicyDenied
from heretto_ccms_mcp.reviews import reviews
from heretto_ccms_mcp.state import AgentState
from heretto_ccms_mcp.workflow import WorkError, WorkManager, build_workflow_settings

from .fake_heretto import FakeHeretto

ME = "user@example.com"  # the client's account (see conftest settings)
# New DITA documents need a DOCTYPE.
NEW_TOPIC = (
    b'<!DOCTYPE topic PUBLIC "-//OASIS//DTD DITA Topic//EN" "topic.dtd"><topic/>'
)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def fake():
    return FakeHeretto()


@pytest.fixture
def folder(fake):
    return fake.add_folder()


@pytest.fixture
async def ccms(settings, fake):
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake.handler))
    client = HerettoCCMSClient(
        settings, http_client=http, policy=Policy(Access.WRITE, Access.WRITE)
    )
    yield client
    await client.aclose()


@pytest.fixture
def state(tmp_path):
    return AgentState(tmp_path, "acct")


@pytest.fixture
def clock():
    return Clock()


def with_statuses(**config) -> PolicyConfig:
    """A policy with the test tenant's statuses chosen, as a user would in
    the settings page: none is a default."""
    config.setdefault("own_statuses", ["draft"])
    config.setdefault("metadata", {"allowed": {"status": ["draft", "in_review"]}})
    # Most tests are about what happens once something is allowed; the asks
    # and their strict defaults have tests of their own (test_approvals.py).
    config.setdefault(
        "actions",
        {
            "resolve_suggestion": "allow",
            "archive_comment": "allow",
            "rewrite_document": "allow",
            "publish": "allow",
            "translation": "allow",
        },
    )
    return PolicyConfig(version=1, **config)


@pytest.fixture
def make_manager(ccms, state, clock):
    def make(sleep=None, **config):
        async def no_sleep(seconds):
            clock.now += seconds

        return WorkManager(
            ccms,
            build_workflow_settings(with_statuses(**config)),
            state,
            agent_id="docs-bot",
            accountable_user="jane.smith@acme.com",
            client_info=lambda: "test-client/1.0",
            sleep=sleep or no_sleep,
            clock=clock,
        )

    return make


@pytest.fixture
def manager(make_manager):
    return make_manager()


async def begin(manager, **kw):
    return await manager.begin_work(
        title=kw.get("title", "Fix install docs"),
        intent="Update prerequisites for v4.2",
        kind=kw.get("kind"),
        ticket=kw.get("ticket", "DOC-1432"),
    )


# Unit of work


async def test_writes_require_active_work(manager, fake, folder):
    doc = fake.add_doc(folder, "a.dita")
    with pytest.raises(WorkError, match="begin_work"):
        await manager.update_content(doc, b"<topic/>", reason="x")
    assert fake.writes() == []


async def test_begin_work_reports_rules(make_manager):
    manager = make_manager(protect={"status": ["published"]})
    work = await begin(manager)
    assert work["work_id"]
    assert work["locking"]["when_locked"] == "skip"
    assert work["protected"] == {"status": ["published"]}


async def test_only_one_unit_of_work_at_a_time(manager):
    await begin(manager)
    with pytest.raises(WorkError, match="already active"):
        await begin(manager)


async def test_unknown_work_type(manager):
    with pytest.raises(Exception, match="Unknown work type"):
        await begin(manager, kind="nope")


@pytest.mark.parametrize("reason", ["", "   ", None])
async def test_reason_is_required(manager, fake, folder, reason):
    doc = fake.add_doc(folder, "a.dita")
    await begin(manager)
    with pytest.raises(ValueError, match="reason"):
        await manager.update_content(doc, b"<topic/>", reason=reason)


# Granular commits


async def test_each_write_is_its_own_finalized_commit(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita")
    work = await begin(manager)

    result = await manager.update_content(
        a, b"<topic>v2</topic>", reason="Clarify step 3"
    )
    assert result["status"] == "committed"
    assert result["revision_recorded"] is True
    assert fake.docs[a].content == b"<topic>v2</topic>"

    (rev,) = fake.revisions
    assert rev["doc"] == a
    message = rev["message"]
    assert message.startswith("Clarify step 3\n\n")
    for line in (
        f"Work-Id: {work['work_id']}",
        "Work: Fix install docs",
        "Agent: docs-bot",
        "Client: test-client/1.0",
        f"Agent-Account: {ME}",
        "Accountable-User: jane.smith@acme.com",
        "Ticket: DOC-1432",
    ):
        assert line in message
    # Lock released, nothing left open.
    assert fake.docs[a].lock is None
    assert not any(c.open for c in fake.commits.values())


async def test_commit_is_finalized_before_lock_release(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita")
    await begin(manager)
    await manager.update_content(a, b"<topic/>", reason="r")
    paths = [(r.method, r.url.path) for r in fake.writes()]
    finalize = next(
        i
        for i, (method, path) in enumerate(paths)
        if method == "POST"
        and path.startswith("/rest/commits/")
        and path != "/rest/commits/"
    )
    release = paths.index(("DELETE", f"/rest/all-files/{a}/lock"))
    assert finalize < release


async def test_two_writes_two_commits(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita")
    await begin(manager)
    await manager.update_content(a, b"<topic>1</topic>", reason="first")
    await manager.update_metadata(a, {"status": "in_review"}, reason="second")
    assert [r["message"].split("\n")[0] for r in fake.revisions] == ["first", "second"]


async def test_change_group_is_one_commit(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita")
    b = fake.add_doc(folder, "b.ditamap")
    await begin(manager)

    await manager.begin_change("Add topic to map")
    r1 = await manager.update_content(a, b"<topic/>", reason="new topic body")
    r2 = await manager.update_content(b, b"<map/>", reason="reference it")
    assert r1["status"] == r2["status"] == "staged"
    assert fake.revisions == []  # nothing in history until the group commits
    assert fake.docs[a].lock and fake.docs[b].lock  # held for the group

    result = await manager.commit_change()
    assert result["documents"] == [a, b]
    assert len({r["commit"] for r in fake.revisions}) == 1
    assert fake.revisions[0]["message"].startswith("Add topic to map")
    assert fake.docs[a].lock is None and fake.docs[b].lock is None


async def test_one_change_group_at_a_time(manager):
    await begin(manager)
    await manager.begin_change("one")
    with pytest.raises(WorkError, match="already open"):
        await manager.begin_change("two")


async def test_commit_change_without_group(manager):
    await begin(manager)
    with pytest.raises(WorkError, match="No change"):
        await manager.commit_change()


async def test_idle_change_group_is_committed_automatically(
    manager, fake, folder, clock
):
    a = fake.add_doc(folder, "a.dita")
    await begin(manager)
    await manager.begin_change("slow change")
    await manager.update_content(a, b"<topic/>", reason="part 1")
    clock.now += 10 * 60  # past the idle limit
    work = await manager.current_work()
    assert len(fake.revisions) == 1
    assert work["open_change"] is None


async def test_create_document_in_commit(manager, fake, folder):
    await begin(manager)
    result = await manager.create_document(
        folder,
        "new.dita",
        NEW_TOPIC,
        reason="Add v4.2 install topic",
        metadata={"status": "draft"},
    )
    new = result["document_id"]
    assert fake.docs[new].content == NEW_TOPIC
    assert fake.docs[new].meta["status"] == "draft"
    assert fake.revisions[0]["message"].startswith("Add v4.2 install topic")
    assert not [r for r in fake.requests if r.url.path.endswith("/lock")]


# Locks


async def test_locked_by_someone_else_is_skipped(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita")
    fake.lock(a, "exclusive", "jane@acme.com")
    await begin(manager)

    result = await manager.update_content(a, b"<topic/>", reason="r")
    assert result == {
        "status": "blocked",
        "document_id": a,
        "reason": "locked_by_other",
        "holder": "jane@acme.com",
        "action": "skipped",
    }
    assert fake.commits == {}
    assert not [r for r in fake.writes() if r.url.path.endswith("/content")]
    report = await manager.finish_work("done")
    assert report["skipped"][0]["document_id"] == a


async def test_collaborative_session_is_never_written(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita")
    fake.lock(a, "collaborative", "SYSTEM")
    await begin(manager)
    result = await manager.update_content(a, b"<topic/>", reason="r")
    assert (result["status"], result["reason"]) == ("blocked", "being_edited")


async def test_same_account_lock_from_another_session_is_not_ours(
    manager, fake, folder
):
    a = fake.add_doc(folder, "a.dita")
    fake.lock(a, "exclusive", ME)  # e.g. another agent sharing the account
    await begin(manager)
    result = await manager.update_content(a, b"<topic/>", reason="r")
    assert result["reason"] == "locked_by_another_session_of_this_account"
    # Never re-lock: a same-account re-lock silently succeeds on the server.
    assert not [r for r in fake.writes() if r.url.path.endswith("/lock")]


async def test_ask_mode_returns_a_decision_then_follows_it(make_manager, fake, folder):
    manager = make_manager(locking={"when_locked": "ask"})
    a = fake.add_doc(folder, "a.dita")
    fake.lock(a, "exclusive", "jane@acme.com")
    await begin(manager)

    result = await manager.update_content(a, b"<topic/>", reason="r")
    assert result["status"] == "needs_decision"
    assert result["options"] == ["wait", "skip"]

    result = await manager.update_content(a, b"<topic/>", reason="r", if_locked="skip")
    assert (result["status"], result["action"]) == ("blocked", "skipped")


async def test_if_locked_cannot_override_skip_mode(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita")
    fake.lock(a, "exclusive", "jane@acme.com")
    await begin(manager)
    result = await manager.update_content(a, b"<topic/>", reason="r", if_locked="wait")
    assert result["action"] == "skipped"


async def test_wait_mode_proceeds_when_lock_clears(make_manager, fake, folder, clock):
    a = fake.add_doc(folder, "a.dita")
    fake.lock(a, "exclusive", "jane@acme.com")
    polls = []

    async def sleep(seconds):
        polls.append(seconds)
        clock.now += seconds
        if len(polls) == 3:
            fake.docs[a].lock = None

    manager = make_manager(sleep=sleep, locking={"when_locked": "wait"})
    await begin(manager)
    result = await manager.update_content(a, b"<topic>v2</topic>", reason="r")
    assert result["status"] == "committed"
    assert fake.docs[a].content == b"<topic>v2</topic>"


async def test_wait_mode_times_out(make_manager, fake, folder):
    a = fake.add_doc(folder, "a.dita")
    fake.lock(a, "exclusive", "jane@acme.com")
    manager = make_manager(locking={"when_locked": "wait", "wait_timeout": 60})
    await begin(manager)
    result = await manager.update_content(a, b"<topic/>", reason="r")
    assert (result["status"], result["action"]) == ("blocked", "timed_out")


async def test_lock_taken_by_another_user_mid_acquire(manager, fake, folder):
    """Between our check and our lock request, someone else locks it."""
    a = fake.add_doc(folder, "a.dita")
    original = fake._lock

    def racing_lock(request, doc, user):
        if request.method == "POST":
            doc.lock = ("exclusive", "jane@acme.com")
        return original(request, doc, user)

    fake._lock = racing_lock
    await begin(manager)
    result = await manager.update_content(a, b"<topic/>", reason="r")
    assert (result["status"], result["holder"]) == ("blocked", "jane@acme.com")


async def test_write_rejected_by_live_session_finalizes_commit(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita")
    original = fake._files

    def session_starts(request, rest, user):
        if request.method == "PUT":
            fake.docs[a].lock = ("collaborative", "SYSTEM")
        return original(request, rest, user)

    fake._files = session_starts
    await begin(manager)
    result = await manager.update_content(a, b"<topic/>", reason="r")
    assert (result["status"], result["reason"]) == ("blocked", "being_edited")
    assert not any(c.open for c in fake.commits.values())


async def test_checkout_returns_content_and_holds_lock(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita", content=b"<topic>v1</topic>")
    await begin(manager)
    result = await manager.checkout(a)
    assert result["status"] == "checked_out"
    assert result["content"] == "<topic>v1</topic>"
    assert result["path"] == "dev/docs/documents/sandbox/a.dita"
    assert fake.docs[a].lock == ("exclusive", ME)

    lock_posts = lambda: [  # noqa: E731
        r for r in fake.writes() if r.method == "POST" and r.url.path.endswith("/lock")
    ]
    before = len(lock_posts())
    await manager.update_content(a, b"<topic>v2</topic>", reason="r")
    assert len(lock_posts()) == before  # reused our lock
    assert fake.docs[a].lock is None  # released after the change


async def test_release_document(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita")
    await begin(manager)
    await manager.checkout(a)
    await manager.release(a)
    assert fake.docs[a].lock is None


async def test_hold_for_whole_work(make_manager, fake, folder):
    manager = make_manager(locking={"hold": "work"})
    a = fake.add_doc(folder, "a.dita")
    await begin(manager)
    await manager.update_content(a, b"<topic/>", reason="r")
    assert fake.docs[a].lock == ("exclusive", ME)
    await manager.finish_work("done")
    assert fake.docs[a].lock is None


async def test_lost_lock_is_detected(manager, fake, folder):
    """Someone broke our lock and took the document; don't write over them."""
    a = fake.add_doc(folder, "a.dita")
    await begin(manager)
    await manager.checkout(a)
    fake.docs[a].lock = ("exclusive", "admin@acme.com")
    result = await manager.update_content(a, b"<topic/>", reason="r")
    assert (result["status"], result["holder"]) == ("blocked", "admin@acme.com")


# Rules


async def test_protected_status_is_never_written(make_manager, fake, folder):
    manager = make_manager(protect={"status": ["published"]})
    a = fake.add_doc(folder, "a.dita", status="published")
    await begin(manager)
    with pytest.raises(PolicyDenied, match="protected"):
        await manager.update_content(a, b"<topic/>", reason="r")
    assert fake.writes() == []


async def test_metadata_values_are_validated(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita")
    await begin(manager)
    with pytest.raises(ValueError, match="draft.*in_review"):
        await manager.update_metadata(a, {"status": "review"}, reason="r")
    with pytest.raises(ValueError, match="status"):
        await manager.create_document(
            folder, "n.dita", NEW_TOPIC, reason="r", metadata={"status": "Review"}
        )
    assert fake.writes() == []


# Finishing and recovery


async def test_finish_work_report(manager, fake, folder, state):
    a = fake.add_doc(folder, "a.dita")
    b = fake.add_doc(folder, "b.dita")
    fake.lock(b, "exclusive", "jane@acme.com")
    work = await begin(manager)
    await manager.update_content(a, b"<topic/>", reason="Clarify")
    await manager.begin_change("Group")
    await manager.update_metadata(a, {"status": "in_review"}, reason="Ready")
    await manager.update_content(b, b"<topic/>", reason="Blocked one")

    report = await manager.finish_work("Prerequisites updated")
    assert report["work_id"] == work["work_id"]
    assert report["summary"] == "Prerequisites updated"
    assert [c["reason"] for c in report["commits"]] == ["Clarify", "Group"]
    assert report["documents_changed"] == [a]
    assert report["skipped"][0]["holder"] == "jane@acme.com"
    assert not any(c.open for c in fake.commits.values())
    assert state.work is None and state.open_commits == [] and state.locks == {}

    log = (state.directory / "work" / f"{work['work_id']}.jsonl").read_text()
    entries = [json.loads(line) for line in log.splitlines()]
    events = [e["event"] for e in entries]
    assert events[0] == "begin_work" and events[-1] == "finish_work"
    assert entries[0]["agent"] == "docs-bot"
    assert entries[0]["client"] == "test-client/1.0"
    assert entries[0]["accountable_user"] == "jane.smith@acme.com"
    assert entries[0]["agent_account"] == ME
    assert "write" in events and "blocked" in events


async def test_finish_work_requires_work(manager):
    with pytest.raises(WorkError):
        await manager.finish_work("x")


async def test_recover_finalizes_commits_and_releases_our_locks(
    manager, fake, folder, state
):
    a = fake.add_doc(folder, "a.dita")
    b = fake.add_doc(folder, "b.dita")
    cid = await manager.client.open_commit("crashed mid-change")
    state.add_commit(cid)
    fake.lock(a, "exclusive", ME)
    state.add_lock(a, {"path": "x", "work_id": "w-1"})
    fake.lock(b, "exclusive", "jane@acme.com")  # someone took it since; leave it
    state.add_lock(b, {"path": "y", "work_id": "w-1"})
    state.set_work({"id": "w-1", "title": "Crashed"})

    recovered = await manager.recover()
    assert recovered == {
        "commits_finalized": 1,
        "commits_abandoned": [],
        "locks_released": 1,
        "work": "w-1",
        "errors": 0,
    }
    assert not fake.commits[cid].open
    assert fake.docs[a].lock is None
    assert fake.docs[b].lock == ("exclusive", "jane@acme.com")
    assert (state.open_commits, state.locks, state.work) == ([], {}, None)


async def test_commit_is_finalized_even_if_write_fails(manager, fake, folder, state):
    a = fake.add_doc(folder, "a.dita")
    original = fake._files

    def broken(request, rest, user):
        if request.method == "PUT":
            return httpx.Response(500)
        return original(request, rest, user)

    fake._files = broken
    await begin(manager)
    with pytest.raises(httpx.HTTPStatusError):
        await manager.update_content(a, b"<topic/>", reason="r")
    assert not any(c.open for c in fake.commits.values())
    assert state.open_commits == []
    assert fake.docs[a].lock is None


async def test_create_folder_is_recorded_in_work(manager, fake, folder, state):
    with pytest.raises(WorkError):
        await manager.create_folder(folder, "chapter-2", reason="r")
    work = await begin(manager)
    result = await manager.create_folder(folder, "chapter-2", reason="New chapter")
    assert fake.docs[result["folder_id"]].folder
    report = await manager.finish_work("done")
    assert report["folders_created"] == [result["folder_id"]]
    log = (state.directory / "work" / f"{work['work_id']}.jsonl").read_text()
    assert '"create_folder"' in log


# Hardening: content and name checks before anything is sent

MALFORMED = b"<topic><title>x</title><body><p>unclosed</body></topic>"


async def test_malformed_xml_is_refused_before_any_write(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita")
    await begin(manager)
    with pytest.raises(ContentError, match="not well-formed"):
        await manager.update_content(a, MALFORMED, reason="r")
    assert fake.writes() == []
    assert manager.state.locks == {}


async def test_non_xml_payload_into_xml_document_is_refused(manager, fake, folder):
    """Declared as plain text, but the document is a DITA file: still checked."""
    a = fake.add_doc(folder, "a.dita")
    await begin(manager)
    with pytest.raises(ContentError):
        await manager.update_content(a, b"plain text", reason="r")
    assert fake.writes() == []


async def test_binary_documents_are_not_xml_checked(manager, fake, folder):
    img = fake.add_doc(folder, "logo.png", content=b"\x89PNG", mime_type="image/png")
    await begin(manager)
    result = await manager.update_content(
        img, b"\x89PNG new", reason="New logo", file_mime="image/png"
    )
    assert result["status"] == "committed"
    put = [r for r in fake.requests if r.method == "PUT"][0]
    assert put.headers["Content-Type"] == "image/png"


async def test_text_writes_into_binary_documents_are_refused(manager, fake, folder):
    img = fake.add_doc(folder, "logo.png", content=b"\x89PNG", mime_type="image/png")
    await begin(manager)
    with pytest.raises(ContentError, match="replace_file"):
        await manager.update_content(img, b"<svg/>", reason="r")
    assert fake.writes() == []
    assert manager.state.locks == {}


async def test_text_documents_take_text_that_isnt_xml(manager, fake, folder):
    notes = fake.add_doc(folder, "notes.txt", content=b"a", mime_type="text/plain")
    await begin(manager)
    result = await manager.update_content(notes, b"plain text", reason="r")
    assert result["status"] == "committed"


async def test_replacement_files_must_match_the_stored_type(manager, fake, folder):
    img = fake.add_doc(folder, "logo.png", content=b"\x89PNG", mime_type="image/png")
    dita = fake.add_doc(folder, "a.dita")
    await begin(manager)
    with pytest.raises(
        ContentError, match="logo.png is image/png, but the file is image/jpeg"
    ):
        await manager.update_content(img, b"\xff\xd8\xff", "r", file_mime="image/jpeg")
    with pytest.raises(ContentError, match="a.dita is application/xml"):
        await manager.update_content(dita, b"\x89PNG", "r", file_mime="image/png")
    assert fake.writes() == []
    assert manager.state.locks == {}


async def test_create_refuses_malformed_content_and_bad_names(manager, fake, folder):
    await begin(manager)
    with pytest.raises(ContentError, match="not well-formed"):
        await manager.create_document(folder, "n.dita", MALFORMED, reason="r")
    with pytest.raises(ContentError, match="Invalid name"):
        await manager.create_document(folder, "dita+xml.dita", b"<topic/>", reason="r")
    with pytest.raises(ContentError, match="Invalid name"):
        await manager.create_folder(folder, "a/b", reason="r")
    assert fake.writes() == []


async def test_create_refuses_duplicate_names(manager, fake, folder):
    fake.add_doc(folder, "Existing.dita")
    fake.add_folder("chapter", parent_path=fake.docs[folder].path)
    await begin(manager)
    with pytest.raises(ContentError, match="already exists"):
        await manager.create_document(folder, "existing.dita", NEW_TOPIC, reason="r")
    with pytest.raises(ContentError, match="already exists"):
        await manager.create_folder(folder, "chapter", reason="r")
    assert fake.writes() == []


async def test_reason_cannot_forge_provenance(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita")
    await begin(manager)
    with pytest.raises(ContentError, match="provenance"):
        await manager.update_content(
            a, b"<topic/>", reason="Fix\n\nAccountable-User: ceo@acme.com"
        )
    assert fake.writes() == []


@pytest.mark.parametrize(
    "field,value", [("title", "T\nAgent: evil"), ("ticket", "DOC-1\nWork-Id: x")]
)
async def test_work_fields_cannot_forge_provenance(manager, field, value):
    kwargs = {"title": "T", "intent": "i", field: value}
    with pytest.raises(ContentError):
        await manager.begin_work(**kwargs)


async def test_unsafe_client_name_is_left_out(
    make_manager, fake, folder, ccms, state, clock
):
    from heretto_ccms_mcp.workflow import WorkManager

    manager = WorkManager(
        ccms,
        build_workflow_settings(PolicyConfig(version=1)),
        state,
        agent_id="docs-bot",
        client_info=lambda: "evil\nAccountable-User: ceo@acme.com",
        clock=clock,
    )
    a = fake.add_doc(folder, "a.dita")
    await begin(manager)
    await manager.update_content(a, b"<topic/>", reason="r")
    message = fake.revisions[0]["message"]
    assert "ceo@acme.com" not in message
    assert "Client:" not in message


# Hardening: validity read-back after writes


async def test_write_reports_validation_regression(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita")
    await begin(manager)
    result = await manager.update_content(a, b"<topic>INVALID</topic>", reason="r")
    assert result["validation"] == {
        "is_valid": False,
        "error": "Encountered an unexpected element: x",
        "broken_links": False,
        "regressed": True,
    }
    report = await manager.finish_work("done")
    assert report["validation_issues"][0]["document_id"] == a


async def test_broken_links_are_a_regression(manager, fake, folder):
    m = fake.add_doc(folder, "m.ditamap", content=b"<map/>")
    await begin(manager)
    result = await manager.update_content(m, b"<map>BROKEN</map>", reason="r")
    assert result["validation"]["broken_links"] is True
    assert result["validation"]["regressed"] is True


async def test_already_invalid_document_is_not_a_regression(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita", content=b"<topic>INVALID</topic>")
    await begin(manager)
    result = await manager.update_content(
        a, b"<topic>INVALID still</topic>", reason="r"
    )
    assert result["validation"]["is_valid"] is False
    assert result["validation"]["regressed"] is False
    assert (await manager.finish_work("done"))["validation_issues"] == []


async def test_valid_write_is_clean(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita")
    await begin(manager)
    result = await manager.update_content(a, b"<topic>ok</topic>", reason="r")
    assert result["validation"]["regressed"] is False
    assert result["validation"]["is_valid"] is True


async def test_new_invalid_document_is_reported(manager, fake, folder):
    await begin(manager)
    result = await manager.create_document(
        folder,
        "n.dita",
        NEW_TOPIC.replace(b"<topic/>", b"<topic>INVALID</topic>"),
        reason="r",
    )
    assert result["validation"]["regressed"] is True


# Hardening: failures during cleanup never hide the original error


async def test_finalize_failure_keeps_original_error_and_journal(
    manager, fake, folder, state
):
    a = fake.add_doc(folder, "a.dita")
    original_files, original_commits = fake._files, fake._commits

    def broken_put(request, rest, user):
        if request.method == "PUT":
            return httpx.Response(503, text="write failed")
        return original_files(request, rest, user)

    def broken_finalize(request, rest):
        if rest and rest != [""]:
            return httpx.Response(502, text="finalize failed")
        return original_commits(request, rest)

    fake._files, fake._commits = broken_put, broken_finalize
    await begin(manager)
    with pytest.raises(httpx.HTTPStatusError) as e:
        await manager.update_content(a, b"<topic/>", reason="r")
    assert e.value.response.status_code == 503  # the write error, not the cleanup one
    assert len(state.open_commits) == 1  # left for recover()


# Review findings: concurrency, recovery, re-checks after waiting, cleanup


async def test_operations_are_serialized(manager, fake, folder):
    import asyncio

    a = fake.add_doc(folder, "a.dita")
    b = fake.add_doc(folder, "b.dita")
    await begin(manager)
    gate = asyncio.Event()
    original = manager.client.update_document_content
    order = []

    async def slow_first(document_id, *args, **kwargs):
        order.append(("start", document_id))
        if document_id == a:
            await gate.wait()
        await original(document_id, *args, **kwargs)
        order.append(("end", document_id))

    manager.client.update_document_content = slow_first
    first = asyncio.create_task(manager.update_content(a, b"<t/>", reason="a"))
    second = asyncio.create_task(manager.update_content(b, b"<t/>", reason="b"))
    for _ in range(50):
        await asyncio.sleep(0)
    assert order == [("start", a)]  # b waits for a to finish
    gate.set()
    await asyncio.gather(first, second)
    assert order == [("start", a), ("end", a), ("start", b), ("end", b)]


async def test_recover_skips_bad_entries_and_keeps_transient_ones(
    manager, fake, folder, state
):
    good = await manager.client.open_commit("crashed")
    state.add_commit("not-a-uuid")
    unknown = "11111111-1111-1111-1111-111111111111"  # API 500: kept for now
    state.add_commit(unknown)
    state.add_commit(good)
    original = fake._commits
    flaky = "22222222-2222-2222-2222-222222222222"
    state.add_commit(flaky)

    def commits(request, rest):
        if rest and rest[0] == flaky:
            return httpx.Response(503)
        return original(request, rest)

    fake._commits = commits
    recovered = await manager.recover()
    assert recovered["commits_finalized"] == 1
    assert not fake.commits[good].open
    assert state.open_commits == [unknown, flaky]  # retried next start
    assert recovered["commits_abandoned"] == ["not-a-uuid"]
    assert recovered["errors"] == 3


async def test_protection_is_rechecked_after_waiting_for_a_lock(
    make_manager, fake, folder, clock
):
    a = fake.add_doc(folder, "a.dita")
    fake.lock(a, "exclusive", "jane@acme.com")

    async def sleep(seconds):
        clock.now += seconds
        fake.docs[a].meta["status"] = "published"  # approved while we waited
        fake.docs[a].lock = None

    manager = make_manager(
        sleep=sleep, locking={"when_locked": "wait"}, protect={"status": ["published"]}
    )
    await begin(manager)
    with pytest.raises(PolicyDenied, match="protected"):
        await manager.update_content(a, b"<t/>", reason="r")
    assert fake.docs[a].content == b"<topic/>"
    assert fake.docs[a].lock is None  # our lock was released


async def test_failed_finalize_keeps_change_group_for_retry(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita")
    await begin(manager)
    await manager.begin_change("group")
    await manager.update_content(a, b"<t/>", reason="r")
    original = fake._commits
    fake._commits = lambda request, rest: (
        httpx.Response(503) if rest and rest != [""] else original(request, rest)
    )
    with pytest.raises(httpx.HTTPStatusError):
        await manager.commit_change()
    assert (await manager.current_work())["open_change"] is not None
    fake._commits = original
    committed = await manager.commit_change()
    assert committed["documents"] == [a]


async def test_lock_released_if_commit_cannot_be_opened(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita")
    original = fake._commits
    fake._commits = lambda request, rest: httpx.Response(503)
    await begin(manager)
    with pytest.raises(httpx.HTTPStatusError):
        await manager.update_content(a, b"<t/>", reason="r")
    assert fake.docs[a].lock is None
    fake._commits = original


async def test_lock_with_unrecognised_token_we_just_took_is_ours(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita")
    original = fake._lock

    def odd_token_lock(request, doc, user):
        response = original(request, doc, user)
        if request.method == "GET" and doc.lock:
            return httpx.Response(
                200, text=f'<lock locking-user="{doc.lock[1]}" token="new-format#1"/>'
            )
        return response

    fake._lock = odd_token_lock
    await begin(manager)
    result = await manager.update_content(a, b"<t/>", reason="r")
    assert result["status"] == "committed"
    assert fake.docs[a].lock is None  # and it was released afterwards


async def test_lock_that_never_confirms_gives_up(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita")
    original = fake._lock

    def never_shows(request, doc, user):
        response = original(request, doc, user)
        if request.method == "GET":
            return httpx.Response(200, text="<lock />")
        return response

    fake._lock = never_shows
    await begin(manager)
    with pytest.raises(RuntimeError, match="confirm"):
        await manager.update_content(a, b"<t/>", reason="r")


async def test_failed_content_upload_on_create_is_recorded(manager, fake, folder):
    original = fake._files

    def put_fails(request, rest, user):
        if request.method == "PUT":
            return httpx.Response(503)
        return original(request, rest, user)

    fake._files = put_fails
    await begin(manager)
    with pytest.raises(Exception) as e:
        await manager.create_document(folder, "n.dita", NEW_TOPIC, reason="r")
    created = [d for d in fake.docs.values() if d.path.endswith("/n.dita")]
    assert created and created[0].id in str(e.value)
    report = await manager.finish_work("done")
    assert created[0].id in report["documents_changed"]
    assert report["validation_issues"][0]["error"].startswith("Content upload failed")


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


async def test_a_web_upload_stored_under_another_name_is_recorded(
    manager, fake, folder
):
    # The name was taken after the duplicate check (a race): Heretto's web
    # upload then stores the file as panel_1.png (seen live, 2026-12-01).
    taken = fake.add_doc(folder, "panel.png", PNG + b"theirs", "image/png")

    async def no_check(folder_id, name):
        return None

    manager._check_unique = no_check
    await begin(manager)
    with pytest.raises(Exception, match="panel_1.png") as e:
        await manager.create_document(
            folder,
            "panel.png",
            PNG,
            reason="r",
            mime_type="image/png",
            metadata={"audience": "installers"},
        )
    [stored] = [d for d in fake.docs.values() if d.path.endswith("/panel_1.png")]
    assert stored.id in str(e.value)
    # Nothing more is written to it, and the existing file is untouched.
    assert "audience" not in stored.meta
    assert fake.docs[taken].content == PNG + b"theirs"
    report = await manager.finish_work("done")
    assert stored.id in report["documents_changed"]
    assert taken not in report["documents_changed"]


async def test_a_web_upload_that_stores_and_refuses_records_what_was_stored(
    manager, fake, folder
):
    original = fake._web_upload

    def stored_and_refused(request, user):
        body = original(request, user).json()
        body["exceptions"] = {"panel.png": {"exception": "partly refused"}}
        return httpx.Response(200, json=body)

    fake._web_upload = stored_and_refused
    await begin(manager)
    with pytest.raises(Exception, match="partly refused") as e:
        await manager.create_document(
            folder, "panel.png", PNG, reason="r", mime_type="image/png"
        )
    [stored] = [d for d in fake.docs.values() if d.path.endswith("/panel.png")]
    assert stored.id in str(e.value)
    report = await manager.finish_work("done")
    assert stored.id in report["documents_changed"]


@pytest.mark.parametrize("field", ["Status", " status", "status "])
async def test_metadata_field_variants_are_validated(manager, fake, folder, field):
    a = fake.add_doc(folder, "a.dita")
    await begin(manager)
    with pytest.raises(ContentError):
        await manager.update_metadata(a, {field: "review"}, reason="r")


async def test_agents_cannot_approve_or_publish_by_default(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita")
    await begin(manager)
    for status in ("approved", "published"):
        with pytest.raises(ContentError, match="allowed values: draft, in_review"):
            await manager.update_metadata(a, {"status": status}, reason="r")


# Error paths found by coverage


async def test_unconfirmed_lock_is_never_deleted_blindly(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita")
    original = fake._lock

    def never_shows(request, doc, user):
        response = original(request, doc, user)
        return (
            httpx.Response(200, text="<lock />")
            if request.method == "GET"
            else response
        )

    fake._lock = never_shows
    await begin(manager)
    with pytest.raises(RuntimeError, match="confirm"):
        await manager.update_content(a, b"<t/>", reason="r")
    assert not [r for r in fake.requests if r.method == "DELETE"]


async def test_lock_taken_by_someone_else_right_after_ours_is_blocked(
    manager, fake, folder
):
    a = fake.add_doc(folder, "a.dita")
    original = fake._lock

    def stolen(request, doc, user):
        response = original(request, doc, user)
        if request.method == "POST":
            doc.lock = ("exclusive", "jane@acme.com")  # replaced ours at once
        return response

    fake._lock = stolen
    await begin(manager)
    result = await manager.update_content(a, b"<t/>", reason="r")
    assert (result["status"], result["holder"]) == ("blocked", "jane@acme.com")
    assert fake.docs[a].lock == ("exclusive", "jane@acme.com")


async def test_recover_keeps_locks_while_a_commit_is_still_open(
    manager, fake, folder, state
):
    a = fake.add_doc(folder, "a.dita")
    fake.lock(a, "exclusive", ME)
    state.add_lock(a, {"path": "x", "work_id": "w"})
    stuck = "33333333-3333-3333-3333-333333333333"
    state.add_commit(stuck)
    original = fake._commits
    fake._commits = lambda request, rest: (
        httpx.Response(503) if rest and rest[0] == stuck else original(request, rest)
    )
    recovered = await manager.recover()
    assert recovered["locks_released"] == 0
    assert fake.docs[a].lock == ("exclusive", ME)  # still protecting the open change
    assert a in state.locks


async def test_recover_survives_network_errors(manager, state, ccms):
    state.add_commit("44444444-4444-4444-4444-444444444444")

    async def offline(*args, **kwargs):
        raise httpx.ConnectError("offline")

    ccms.finalize_commit = offline
    recovered = await manager.recover()
    assert recovered["errors"] == 1
    assert state.open_commits == ["44444444-4444-4444-4444-444444444444"]


async def test_recover_continues_past_a_lock_it_cannot_check(
    manager, fake, folder, state, ccms
):
    a = fake.add_doc(folder, "a.dita")
    b = fake.add_doc(folder, "b.dita")
    fake.lock(b, "exclusive", ME)
    state.add_lock(a, {"path": "x", "work_id": "w"})
    state.add_lock(b, {"path": "y", "work_id": "w"})
    original = ccms.get_lock

    async def flaky(document_id):
        if document_id == a:
            raise httpx.ConnectError("offline")
        return await original(document_id)

    ccms.get_lock = flaky
    recovered = await manager.recover()
    assert (recovered["locks_released"], recovered["errors"]) == (1, 1)
    assert fake.docs[b].lock is None
    assert a in state.locks  # retried next start


async def test_release_failure_after_successful_write_is_reported(
    manager, fake, folder
):
    a = fake.add_doc(folder, "a.dita")
    original = fake._lock

    def no_delete(request, doc, user):
        if request.method == "DELETE":
            return httpx.Response(503)
        return original(request, doc, user)

    fake._lock = no_delete
    await begin(manager)
    result = await manager.update_content(a, b"<t/>", reason="r")
    # The write was committed: report success, never invite a retry.
    assert result["status"] == "committed"
    assert len(fake.revisions) == 1
    assert result["lock"] == "held"
    assert "release" in result["warning"]
    fake._lock = original
    await manager.finish_work("done")  # retries the release
    assert fake.docs[a].lock is None


async def test_finalize_failure_after_write_says_not_to_retry(
    manager, fake, folder, state
):
    a = fake.add_doc(folder, "a.dita")
    original = fake._commits
    fake._commits = lambda request, rest: (
        httpx.Response(503) if rest and rest != [""] else original(request, rest)
    )
    await begin(manager)
    with pytest.raises(RuntimeError, match="Do not repeat the write"):
        await manager.update_content(a, b"<t/>", reason="r")
    assert fake.docs[a].content == b"<t/>"
    assert len(state.open_commits) == 1
    assert fake.docs[a].lock is not None  # kept until the commit is finalized


# Round 2 review


async def test_write_is_recorded_even_if_validity_read_back_fails(
    manager, fake, folder, ccms
):
    a = fake.add_doc(folder, "a.dita")
    await begin(manager)
    original = ccms.get_document_info
    calls = {"n": 0}

    async def flaky_info(document_id):
        calls["n"] += 1
        if calls["n"] >= 3:  # after the pre-write reads
            raise httpx.ConnectError("offline")
        return await original(document_id)

    ccms.get_document_info = flaky_info
    result = await manager.update_content(a, b"<topic>v2</topic>", reason="r")
    assert result["status"] == "committed"
    assert result["validation"] is None
    assert "validity" in result["warning"]
    ccms.get_document_info = original
    report = await manager.finish_work("done")
    assert report["documents_changed"] == [a]
    assert len(report["commits"]) == 1


async def test_locks_are_kept_while_a_commit_is_unfinalized(
    manager, fake, folder, state
):
    a = fake.add_doc(folder, "a.dita")
    original = fake._commits
    fake._commits = lambda request, rest: (
        httpx.Response(503) if rest and rest != [""] else original(request, rest)
    )
    await begin(manager)
    with pytest.raises(RuntimeError):
        await manager.update_content(a, b"<t/>", reason="r")
    assert (await manager.release(a))["status"] == "kept"
    report = await manager.finish_work("done")  # finalize still failing
    assert fake.docs[a].lock is not None
    assert "still open" in report["warning"]
    # Next session: finalize works again, so finish_work can clean up.
    fake._commits = original
    await begin(manager)
    await manager.finish_work("cleanup")
    assert state.open_commits == []
    assert fake.docs[a].lock is None


@pytest.mark.parametrize(
    "status,dropped",
    [(404, True), (410, True), (500, False), (408, False), (429, False), (503, False)],
)
async def test_recover_drops_only_definitive_failures(
    manager, fake, state, status, dropped
):
    cid = "55555555-5555-5555-5555-555555555555"
    state.add_commit(cid)
    fake._commits = lambda request, rest: httpx.Response(status)
    await manager.recover()
    assert (cid not in state.open_commits) is dropped


async def test_recover_survives_unexpected_errors(manager, state, ccms):
    state.add_commit("66666666-6666-6666-6666-666666666666")

    async def boom(*args, **kwargs):
        raise KeyError("unexpected")

    ccms.finalize_commit = boom
    recovered = await manager.recover()
    assert recovered["errors"] == 1
    assert len(state.open_commits) == 1


async def test_change_group_commit_is_recorded_even_if_release_fails(
    manager, fake, folder
):
    a = fake.add_doc(folder, "a.dita")
    await begin(manager)
    await manager.begin_change("group")
    await manager.update_content(a, b"<t/>", reason="r")
    original = fake._lock
    fake._lock = lambda request, doc, user: (
        httpx.Response(503)
        if request.method == "DELETE"
        else original(request, doc, user)
    )
    result = await manager.commit_change()
    assert result["status"] == "committed"
    assert "warning" in result
    fake._lock = original
    report = await manager.finish_work("done")
    assert [c["reason"] for c in report["commits"]] == ["group"]


async def test_blocked_result_survives_a_failing_empty_commit_finalize(
    manager, fake, folder
):
    a = fake.add_doc(folder, "a.dita")
    original_files, original_commits = fake._files, fake._commits

    def live_session(request, rest, user):
        if request.method == "PUT":
            fake.docs[a].lock = ("collaborative", "SYSTEM")
        return original_files(request, rest, user)

    fake._files = live_session
    fake._commits = lambda request, rest: (
        httpx.Response(503)
        if rest and rest != [""]
        else original_commits(request, rest)
    )
    await begin(manager)
    result = await manager.update_content(a, b"<t/>", reason="r")
    assert (result["status"], result["reason"]) == ("blocked", "being_edited")


async def test_empty_content_is_refused_for_xml_documents(manager, fake, folder):
    await begin(manager)
    with pytest.raises(ContentError, match="empty"):
        await manager.create_document(folder, "n.dita", b"", reason="r")
    assert fake.writes() == []


async def test_writes_keep_the_documents_stored_mime_type(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita", mime_type="application/xml")
    await begin(manager)
    await manager.update_content(a, b"<t/>", reason="r")
    put = [r for r in fake.requests if r.method == "PUT"][0]
    assert put.headers["Content-Type"] == "application/xml"


async def test_checkout_refuses_huge_or_undecodable_content(
    manager, fake, folder, monkeypatch
):
    import heretto_ccms_mcp.workflow as wf

    big = fake.add_doc(folder, "big.dita", content=b"<t>" + b"x" * 100 + b"</t>")
    bad = fake.add_doc(folder, "bad.dita", content=b"<t>\xff\xfe</t>")
    monkeypatch.setattr(wf, "MAX_CONTENT_BYTES", 50)
    await begin(manager)
    with pytest.raises(ContentError, match="too large"):
        await manager.checkout(big)
    assert fake.docs[big].lock is None  # not left locked
    result = await manager.checkout(bad)
    assert "content" not in result and result["content_base64"]


async def test_only_the_stuck_commits_lock_is_kept(manager, fake, folder, state):
    a = fake.add_doc(folder, "a.dita")
    b = fake.add_doc(folder, "b.dita")
    original = fake._commits
    stuck = {}

    def first_finalize_fails(request, rest):
        if rest and rest != [""] and not stuck:
            stuck["id"] = rest[0]
            return httpx.Response(503)
        if rest and rest != [""] and rest[0] == stuck.get("id"):
            return httpx.Response(503)
        return original(request, rest)

    fake._commits = first_finalize_fails
    await begin(manager)
    with pytest.raises(RuntimeError):
        await manager.update_content(a, b"<t/>", reason="a")
    result = await manager.update_content(b, b"<t/>", reason="b")
    assert result["lock"] == "released"  # B's own commit finalized: release it
    assert fake.docs[b].lock is None
    assert fake.docs[a].lock is not None  # A waits for its commit
    assert state.locks[a]["pending_commits"] == [stuck["id"]]


async def test_lock_is_pinned_to_its_commit_during_the_write(
    manager, fake, folder, state
):
    a = fake.add_doc(folder, "a.dita")
    seen = {}
    original = manager.client.update_document_content

    async def spy(document_id, *args, **kwargs):
        seen["pin"] = state.locks[document_id].get("pending_commits")
        await original(document_id, *args, **kwargs)

    manager.client.update_document_content = spy
    await begin(manager)
    result = await manager.update_content(a, b"<t/>", reason="r")
    assert seen["pin"] == [result["commit_id"]]


async def test_recover_releases_unpinned_locks_and_keeps_pinned_ones(
    manager, fake, folder, state
):
    a = fake.add_doc(folder, "a.dita")
    b = fake.add_doc(folder, "b.dita")
    stuck = "77777777-7777-7777-7777-777777777777"
    fake.lock(a, "exclusive", ME)
    fake.lock(b, "exclusive", ME)
    state.add_commit(stuck)
    state.add_lock(a, {"path": "x", "work_id": "w", "pending_commit": stuck})
    state.add_lock(b, {"path": "y", "work_id": "w", "pending_commit": None})
    original = fake._commits
    fake._commits = lambda request, rest: (
        httpx.Response(503) if rest and rest[0] == stuck else original(request, rest)
    )
    await manager.recover()
    assert fake.docs[a].lock == ("exclusive", ME)  # protects the open change
    assert fake.docs[b].lock is None


# Security scan 2026-11-03


async def test_checkout_checks_content_access_before_locking(
    manager, fake, folder, ccms
):
    a = fake.add_doc(folder, "a.dita", content=b"<topic>v1</topic>")
    ccms.policy = Policy(
        Access.WRITE, Access.WRITE, deny=frozenset({"get_document_content"})
    )
    await begin(manager)
    with pytest.raises(PolicyDenied):
        await manager.checkout(a)
    assert not [r for r in fake.writes() if r.url.path.endswith("/lock")]


def stick_first_finalize(fake):
    """Make the first commit finalized fail with 503 until released."""
    original = fake._commits
    stuck = {}

    def commits(request, rest):
        if rest and rest != [""]:
            stuck.setdefault("id", rest[0])
            if rest[0] == stuck["id"] and not stuck.get("free"):
                return httpx.Response(503)
        return original(request, rest)

    fake._commits = commits
    return stuck


async def test_a_second_write_keeps_the_lock_for_an_unfinalized_first(
    manager, fake, folder, state
):
    a = fake.add_doc(folder, "a.dita")
    stuck = stick_first_finalize(fake)
    await begin(manager)
    with pytest.raises(RuntimeError, match="Do not repeat"):
        await manager.update_content(a, b"<t>1</t>", reason="first")
    result = await manager.update_content(a, b"<t>2</t>", reason="second")
    assert result["lock"] == "held"
    assert fake.docs[a].lock == ("exclusive", ME)
    assert state.locks[a]["pending_commits"] == [stuck["id"]]
    stuck["free"] = True
    await manager.finish_work(summary="done")
    assert fake.docs[a].lock is None


async def test_lock_is_journaled_before_it_is_requested(manager, fake, folder, state):
    a = fake.add_doc(folder, "a.dita")
    original = manager.client.add_lock
    seen = {}

    async def interrupted(document_id):
        seen["journaled"] = document_id in state.locks
        await original(document_id)
        raise asyncio.CancelledError()  # e.g. the client cancelled the call

    manager.client.add_lock = interrupted
    await begin(manager)
    with pytest.raises(asyncio.CancelledError):
        await manager.update_content(a, b"<t/>", reason="r")
    assert seen["journaled"]
    manager.client.add_lock = original
    # The lock is still known to be ours: used for the next write, then released.
    result = await manager.update_content(a, b"<t/>", reason="r")
    assert result["status"] == "committed"
    assert fake.docs[a].lock is None


async def test_a_refused_lock_request_leaves_no_journal_entry(
    manager, fake, folder, state
):
    a = fake.add_doc(folder, "a.dita")
    original = manager.client.add_lock

    async def taken(document_id):
        fake.lock(a, "exclusive", "jane@acme.com")
        await original(document_id)

    manager.client.add_lock = taken
    await begin(manager)
    result = await manager.update_content(a, b"<t/>", reason="r")
    assert result["status"] == "blocked"
    assert a not in state.locks


@pytest.mark.parametrize("status", [400, 409, 500])
async def test_recover_keeps_an_uncertain_commit_for_three_starts(
    manager, fake, folder, state, status
):
    a = fake.add_doc(folder, "a.dita")
    cid = "88888888-8888-8888-8888-888888888888"
    fake.lock(a, "exclusive", ME)
    state.add_commit(cid)
    state.add_lock(a, {"path": "x", "work_id": "w", "pending_commits": [cid]})
    fake._commits = lambda request, rest: httpx.Response(status)
    for _ in range(2):
        result = await manager.recover()
        assert cid in state.open_commits
        assert fake.docs[a].lock == ("exclusive", ME)
    result = await manager.recover()
    assert cid not in state.open_commits
    assert result["commits_abandoned"] == [cid]
    assert fake.docs[a].lock is None


@pytest.mark.parametrize("status", [404, 410])
async def test_recover_drops_a_missing_commit_at_once(manager, fake, state, status):
    cid = "99999999-9999-9999-9999-999999999999"
    state.add_commit(cid)
    fake._commits = lambda request, rest: httpx.Response(status)
    result = await manager.recover()
    assert cid not in state.open_commits
    assert result["commits_abandoned"] == [cid]


async def test_old_journal_pins_are_still_honoured(manager, fake, folder, state):
    a = fake.add_doc(folder, "a.dita")
    stuck = "77777777-7777-7777-7777-777777777777"
    fake.lock(a, "exclusive", ME)
    state.add_commit(stuck)
    state.add_lock(a, {"path": "x", "work_id": "w", "pending_commit": stuck})
    fake._commits = lambda request, rest: httpx.Response(503)
    await manager.recover()
    assert fake.docs[a].lock == ("exclusive", ME)


async def test_an_uncertain_write_keeps_the_lock_if_finalize_fails(
    manager, fake, folder, state
):
    a = fake.add_doc(folder, "a.dita")
    stick_first_finalize(fake)
    original = manager.client.update_document_content

    async def timed_out(*args, **kwargs):
        await original(*args, **kwargs)  # applied, but the answer was lost
        raise httpx.ReadTimeout("timed out")

    manager.client.update_document_content = timed_out
    await begin(manager)
    with pytest.raises(httpx.ReadTimeout):
        await manager.update_content(a, b"<t/>", reason="r")
    assert fake.docs[a].lock == ("exclusive", ME)
    assert state.locks[a]["pending_commits"]


async def test_a_rejected_write_in_a_change_releases_its_lock(
    manager, fake, folder, state
):
    a = fake.add_doc(folder, "a.dita")

    async def rejected(*args, **kwargs):
        request = httpx.Request("PUT", "https://x")
        raise httpx.HTTPStatusError(
            "415", request=request, response=httpx.Response(415, request=request)
        )

    manager.client.update_document_content = rejected
    await begin(manager)
    await manager.begin_change(reason="group")
    with pytest.raises(httpx.HTTPStatusError):
        await manager.update_content(a, b"<t/>", reason="r")
    assert fake.docs[a].lock is None
    assert a not in state.locks


async def test_created_document_is_reported_when_finalize_fails(manager, fake, folder):
    stick_first_finalize(fake)
    await begin(manager)
    with pytest.raises(RuntimeError) as e:
        await manager.create_document(folder, "new.dita", NEW_TOPIC, reason="r")
    created = [d for d in fake.docs.values() if d.path.endswith("/new.dita")][0]
    assert created.id in str(e.value)
    report = await manager.current_work()
    assert created.id in report["documents_changed"]
    assert report["commits"][-1]["documents"] == [created.id]


@pytest.mark.parametrize(
    "field,value",
    [("status", "Published"), ("Status", "published"), ("STATUS", " published ")],
)
async def test_protection_ignores_case_and_spacing(
    make_manager, fake, folder, field, value
):
    manager = make_manager(protect={"status": ["published"]})
    a = fake.add_doc(folder, "a.dita", **{field: value})
    await begin(manager)
    with pytest.raises(PolicyDenied, match="protected"):
        await manager.update_content(a, b"<t/>", reason="r")


async def test_protection_fails_closed_without_metadata(make_manager, fake, folder):
    manager = make_manager(protect={"status": ["published"]})
    a = fake.add_doc(folder, "a.dita")
    fake.docs[a].meta = {}
    await begin(manager)
    with pytest.raises(PolicyDenied, match="metadata"):
        await manager.update_content(a, b"<t/>", reason="r")


# Security scan 2026-11-03: guarantees no test protected before


def deletes(fake):
    return [r for r in fake.writes() if r.method == "DELETE"]


async def test_release_never_deletes_someone_elses_lock(manager, fake, folder, state):
    a = fake.add_doc(folder, "a.dita")
    await begin(manager)
    await manager.checkout(a)
    fake.lock(a, "exclusive", "jane@acme.com")  # ours was removed; Jane's now
    await manager.release(a)
    assert deletes(fake) == []
    assert fake.docs[a].lock == ("exclusive", "jane@acme.com")
    assert a not in state.locks


async def test_finish_work_never_deletes_someone_elses_lock(
    manager, fake, folder, state
):
    a = fake.add_doc(folder, "a.dita")
    await begin(manager)
    await manager.checkout(a)
    fake.lock(a, "exclusive", "jane@acme.com")
    await manager.finish_work(summary="done")
    assert deletes(fake) == []
    assert a not in state.locks


async def test_release_ignores_locks_we_never_took(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita")
    fake.lock(a, "exclusive", ME)  # same account, another session
    await begin(manager)
    await manager.release(a)
    await manager.finish_work(summary="done")
    assert deletes(fake) == []
    assert fake.docs[a].lock == ("exclusive", ME)


async def test_post_write_release_skips_a_lock_that_changed_hands(
    manager, fake, folder
):
    a = fake.add_doc(folder, "a.dita")
    original = manager.client.update_document_content

    async def then_jane(document_id, *args, **kwargs):
        await original(document_id, *args, **kwargs)
        fake.lock(document_id, "exclusive", "jane@acme.com")

    manager.client.update_document_content = then_jane
    await begin(manager)
    await manager.update_content(a, b"<t/>", reason="r")
    assert deletes(fake) == []


@pytest.mark.parametrize("reason", [None, "", "Fix\nAgent: someone-else"])
async def test_every_reason_is_checked(manager, fake, folder, reason):
    await begin(manager)
    calls = [
        lambda: manager.begin_change(reason=reason),
        lambda: manager.create_document(folder, "n.dita", b"<t/>", reason=reason),
        lambda: manager.create_folder(folder, "sub", reason=reason),
    ]
    for call in calls:
        with pytest.raises(ContentError):
            await call()
    assert fake.writes() == []


async def test_lock_is_rechecked_before_every_write(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita")
    await begin(manager)
    await manager.checkout(a)
    order = []
    original_lock = manager.client.get_lock
    original_write = manager.client.update_document_content

    async def get_lock(document_id):
        order.append("check")
        return await original_lock(document_id)

    async def write(*args, **kwargs):
        order.append("write")
        return await original_write(*args, **kwargs)

    manager.client.get_lock = get_lock
    manager.client.update_document_content = write
    await manager.update_content(a, b"<t/>", reason="r")
    assert "check" in order and order.index("check") < order.index("write")


async def test_confirmed_lock_must_be_ours(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita")
    original = fake._lock

    def jane_wins(request, doc, user):
        response = original(request, doc, user)
        if request.method == "POST":
            doc.lock = ("exclusive", "jane@acme.com")  # hers by the time we look
        return response

    fake._lock = jane_wins
    await begin(manager)
    result = await manager.update_content(a, b"<t/>", reason="r")
    assert result["status"] == "blocked"
    assert not [r for r in fake.writes() if r.method == "PUT"]


async def test_create_folder_validates_metadata(manager, fake, folder):
    await begin(manager)
    with pytest.raises(ContentError, match="status"):
        await manager.create_folder(
            folder, "sub", reason="r", metadata={"status": "published"}
        )
    assert fake.writes() == []


async def test_collaborative_setting_is_honoured(make_manager, fake, folder):
    manager = make_manager(locking={"when_collaborative": "ask"})
    a = fake.add_doc(folder, "a.dita")
    fake.lock(a, "collaborative", "SYSTEM")
    await begin(manager)
    result = await manager.update_content(a, b"<t/>", reason="r")
    assert result["status"] == "needs_decision"


async def test_large_change_group_is_committed_automatically(
    manager, fake, folder, monkeypatch
):
    import heretto_ccms_mcp.workflow as workflow_module

    monkeypatch.setattr(workflow_module, "CHANGE_MAX_WRITES", 2)
    docs = [fake.add_doc(folder, f"{i}.dita") for i in range(3)]
    await begin(manager)
    first = await manager.begin_change(reason="group")
    for doc in docs[:2]:
        await manager.update_content(doc, b"<t/>", reason="r")
    await manager.update_content(docs[2], b"<t/>", reason="r")
    assert not fake.commits[first["commit_id"]].open


async def test_work_left_in_the_journal_is_paused_before_new_work(manager, state):
    # Another session crashed mid-work; claiming the account recovers it.
    state.set_work({"id": "w-1", "title": "Crashed"})
    await begin(manager)
    assert [(w["id"], w["interrupted"]) for w in state.suspended] == [("w-1", True)]


async def test_begin_work_refuses_while_this_session_has_work(manager):
    await begin(manager)
    with pytest.raises(WorkError, match="already active"):
        await begin(manager)


# Review anchors: other people's comments and suggestions survive writes

REVIEWED = (
    b"<topic><title>t</title><body><p>Press "
    b"<?ezd-review-start 11111111-1111-4111-8111-111111111111:comment:"
    b"pat@example.com:1793808077060?>ZERO"
    b"<?ezd-review-end 11111111-1111-4111-8111-111111111111?> now.</p></body></topic>"
)


async def test_writes_that_drop_review_anchors_are_refused(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita", content=REVIEWED)
    await begin(manager)
    with pytest.raises(ContentError, match="comment by pat@example.com on 'ZERO'"):
        await manager.update_content(
            a,
            b"<topic><title>t</title><body><p>Press ZERO now.</p></body></topic>",
            "r",
        )
    assert fake.writes() == [w for w in fake.writes() if "/lock" in w.url.path]
    assert fake.docs[a].content == REVIEWED
    assert manager.state.locks == {}
    assert fake.docs[a].lock is None


async def test_writes_that_keep_review_anchors_go_through(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita", content=REVIEWED)
    await begin(manager)
    edited = REVIEWED.replace(b"Press", b"Hold")
    result = await manager.update_content(a, edited, "Reword the step")
    assert result["status"] == "committed"
    assert fake.docs[a].content == edited


async def test_anchors_are_checked_against_the_content_after_locking(
    manager, fake, folder
):
    """A comment added while the agent waited for the lock is still protected."""
    a = fake.add_doc(folder, "a.dita", content=b"<topic><title>t</title></topic>")
    await begin(manager)
    original = manager.client.add_lock

    async def lock_then_comment(*args, **kwargs):
        result = await original(*args, **kwargs)
        fake.docs[a].content = REVIEWED
        return result

    manager.client.add_lock = lock_then_comment
    with pytest.raises(ContentError, match="review anchors"):
        await manager.update_content(a, b"<topic><title>new</title></topic>", "r")
    assert fake.docs[a].content == REVIEWED


# Precise edits: suggestions and draft comments

STEP = b"<task><title>t</title><taskbody><steps><step><cmd>Press CAL for three seconds.</cmd></step></steps></taskbody></task>"


async def test_suggest_change_writes_a_tracked_change(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita", content=STEP)
    await begin(manager)
    result = await manager.suggest_change(
        a, "for three seconds", "for five seconds", "Calibration takes five seconds"
    )
    assert result["status"] == "committed"
    assert (result["deleted"], result["inserted"]) == ("three", "five")
    stored = fake.docs[a].content
    assert b":ct-ins:user@example.com:" in stored and b":ct-del:" in stored
    assert stored.count(b"Press CAL for ") == 1
    assert manager.state.locks == {}


async def test_suggest_change_that_cannot_be_placed_writes_nothing(
    manager, fake, folder
):
    a = fake.add_doc(folder, "a.dita", content=STEP)
    await begin(manager)
    with pytest.raises(ContentError, match="isn't in the document"):
        await manager.suggest_change(a, "five minutes", "x", "r")
    assert fake.docs[a].content == STEP
    assert not [w for w in fake.writes() if "/content" in w.url.path]
    assert manager.state.locks == {}
    assert fake.docs[a].lock is None


async def test_finish_work_lists_open_reviews(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita", content=STEP)
    b = fake.add_doc(folder, "b.dita", content=STEP)
    await begin(manager)
    await manager.suggest_change(a, "for three seconds", "for five seconds", "Why")
    added = await manager.add_draft_comment(b, "three seconds", "Which?", "Question")

    report = await manager.finish_work("done")

    by_doc = {r["document_id"]: r for r in report["open_reviews"]}
    assert set(by_doc) == {a, b}
    assert {r["type"] for r in by_doc[a]["reviews"]} == {"insertion", "deletion"}
    assert by_doc[a]["draft_comments"] == []
    assert [c["id"] for c in by_doc[b]["draft_comments"]] == [added["comment_id"]]
    assert report["open_reviews_unchecked"] == []


async def test_finish_work_leaves_out_resolved_reviews(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita", content=STEP)
    await begin(manager)
    await manager.suggest_change(a, "for three seconds", "for five seconds", "Why")
    added = await manager.add_draft_comment(a, "Press CAL", "Which?", "Question")
    suggestion = next(iter(reviews(fake.docs[a].content)))["id"]
    await manager.resolve_suggestion(a, suggestion, "accept", "Agreed")
    await manager.resolve_draft_comment(
        a, added["comment_id"], "rejected", "Not needed"
    )

    report = await manager.finish_work("done")

    assert report["open_reviews"] == []


async def test_finish_work_keeps_deferred_draft_comments_open(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita", content=STEP)
    await begin(manager)
    added = await manager.add_draft_comment(a, "three seconds", "Which?", "Question")
    await manager.resolve_draft_comment(a, added["comment_id"], "deferred", "Later")

    report = await manager.finish_work("done")

    assert [r["document_id"] for r in report["open_reviews"]] == [a]


async def test_finish_work_still_finishes_when_a_review_check_fails(
    manager, fake, folder, state, monkeypatch
):
    a = fake.add_doc(folder, "a.dita", content=STEP)
    await begin(manager)
    await manager.suggest_change(a, "for three seconds", "for five seconds", "Why")

    async def unreadable(document_id):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(manager.client, "get_document_content", unreadable)
    report = await manager.finish_work("done")

    assert report["open_reviews"] == []
    assert report["open_reviews_unchecked"] == [a]
    assert state.work is None and state.locks == {}


async def test_draft_comments_are_added_and_resolved(manager, fake, folder):
    a = fake.add_doc(folder, "a.dita", content=STEP)
    await begin(manager)
    added = await manager.add_draft_comment(
        a, "three seconds", "Is it three or five?", "Question for the SME"
    )
    comment_id = added["comment_id"]
    assert f'id="{comment_id}"'.encode() in fake.docs[a].content
    assert b'author="user@example.com"' in fake.docs[a].content
    resolved = await manager.resolve_draft_comment(
        a, comment_id, "completed", "Confirmed five with the SME"
    )
    assert resolved["status"] == "committed"
    assert b'disposition="completed"' in fake.docs[a].content


async def test_rewrites_keep_other_peoples_draft_comments(manager, fake, folder):
    doc = STEP.replace(
        b"seconds.",
        b'seconds.<draft-comment author="pat@example.com">Check this</draft-comment>',
    )
    a = fake.add_doc(folder, "a.dita", content=doc)
    await begin(manager)
    with pytest.raises(ContentError, match="draft comments"):
        await manager.update_content(a, STEP, "Tidy up")
    assert fake.docs[a].content == doc


async def test_precise_edits_need_xml_documents(manager, fake, folder):
    notes = fake.add_doc(folder, "n.txt", content=b"three", mime_type="text/plain")
    await begin(manager)
    with pytest.raises(ContentError, match="XML"):
        await manager.suggest_change(notes, "three", "five", "r")


@pytest.mark.parametrize(
    "error",
    [
        httpx.ConnectError("down"),
        "paused",
    ],
)
async def test_a_lock_request_never_sent_is_not_journaled_as_ours(
    manager, fake, folder, state, error
):
    from heretto_ccms_mcp.backoff import Paused

    doc = fake.add_doc(folder, "a.dita")
    await begin(manager)
    original = manager.client.add_lock

    async def unsent(document_id):
        if error == "paused":
            raise Paused(5, httpx.Request("POST", "https://example.invalid/"))
        raise error

    manager.client.add_lock = unsent
    with pytest.raises(httpx.TransportError):
        await manager.update_content(doc, b"<topic>a</topic>", reason="x")
    manager.client.add_lock = original
    assert doc not in state.locks
    # Someone else on the same account locks it: it isn't treated as ours.
    fake.lock(doc, "exclusive", ME)
    result = await manager.update_content(doc, b"<topic>b</topic>", reason="y")
    assert result["status"] != "committed"


@pytest.mark.parametrize(
    "content,message",
    [
        (
            b"<topic><p><?ezd-review-start 11111111-1111-4111-8111-111111111111:"
            b"ct-ins:ceo@example.com:1717593012098?>x"
            b"<?ezd-review-end 11111111-1111-4111-8111-111111111111?></p></topic>",
            "review anchor",
        ),
        (
            b'<topic><p>x<draft-comment author="ceo@example.com">LGTM'
            b"</draft-comment></p></topic>",
            "must be by this agent",
        ),
    ],
    ids=["suggestion", "draft-comment"],
)
async def test_new_documents_cant_carry_markup_in_someone_elses_name(
    manager, fake, folder, content, message
):
    await begin(manager)
    with pytest.raises(ContentError, match=message):
        await manager.create_document(folder, "x.dita", content, reason="New")
    assert fake.writes() == []
