"""Governed editing against a live instance: commits, locks, rules, recovery."""

import pytest

from heretto_ccms_mcp.content import ContentError
from heretto_ccms_mcp.locks import LockKind, classify
from heretto_ccms_mcp.policy import PolicyDenied

from .harness import dita_map, dita_topic


async def begin(manager, title="Integration"):
    return await manager.begin_work(title=title, intent="Integration test")


async def test_each_write_commits_and_releases_its_lock(work_manager, sandbox):
    doc = await sandbox.create_topic("w.dita", "Before")
    await begin(work_manager)

    result = await work_manager.update_content(
        doc, dita_topic("w", "After"), reason="Integration: retitle"
    )
    assert (result["status"], result["revision_recorded"]) == ("committed", True)
    assert result["lock"] == "released"
    assert classify(await sandbox.client.get_lock(doc)).kind == LockKind.NONE
    assert b"After" in await sandbox.client.get_document_content(doc)
    await work_manager.finish_work("done")


async def test_change_group_holds_locks_until_committed(work_manager, sandbox):
    a = await sandbox.create_topic("a.dita", "A")
    b = await sandbox.create_topic("b.dita", "B")
    await begin(work_manager)

    await work_manager.begin_change("Integration: update A and B together")
    await work_manager.update_content(a, dita_topic("a", "A2"), reason="A")
    await work_manager.update_content(b, dita_topic("b", "B2"), reason="B")
    for doc in (a, b):
        lock = classify(await sandbox.client.get_lock(doc))
        assert (lock.kind, lock.holder) == (
            LockKind.EXCLUSIVE,
            sandbox.client.settings.heretto_account,
        )

    committed = await work_manager.commit_change()
    assert committed["documents"] == [a, b]
    for doc in (a, b):
        assert classify(await sandbox.client.get_lock(doc)).kind == LockKind.NONE
    await work_manager.finish_work("done")


async def test_lock_from_another_session_of_this_account_is_respected(
    work_manager, sandbox
):
    doc = await sandbox.create_topic("shared.dita", "Shared")
    await sandbox.client.add_lock(doc)  # as if another agent on this account
    try:
        await begin(work_manager)
        result = await work_manager.update_content(
            doc, dita_topic("shared", "Overwritten?"), reason="must not happen"
        )
        assert result["status"] == "blocked"
        assert result["reason"] == "locked_by_another_session_of_this_account"
        assert b"Overwritten" not in await sandbox.client.get_document_content(doc)
        report = await work_manager.finish_work("done")
        assert report["skipped"][0]["document_id"] == doc
        # finish_work must not release a lock it never took.
        lock = classify(await sandbox.client.get_lock(doc))
        assert lock.kind == LockKind.EXCLUSIVE
    finally:
        await sandbox.client.remove_lock(doc)


async def test_invalid_metadata_value_is_rejected(work_manager, sandbox):
    doc = await sandbox.create_topic("m.dita", "M")
    await begin(work_manager)
    # Not one of the organization's statuses: refused, listing them.
    with pytest.raises(ValueError, match="Heretto has no such status"):
        await work_manager.update_metadata(
            doc, {"status": "review"}, reason="bad value"
        )
    await work_manager.finish_work("done")


async def test_protected_documents_are_not_written(make_work_manager, sandbox):
    manager = make_work_manager("protected", protect={"status": ["draft"]})
    doc = await sandbox.create_topic("p.dita", "Protected")  # new topics are draft
    await begin(manager)
    with pytest.raises(PolicyDenied, match="protected"):
        await manager.update_content(doc, dita_topic("p", "Changed"), reason="no")
    assert classify(await sandbox.client.get_lock(doc)).kind == LockKind.NONE
    await manager.finish_work("done")


async def test_create_and_folder_in_work(work_manager, sandbox):
    await begin(work_manager)
    folder = await work_manager.create_folder(
        sandbox.folder_id, "chapter", reason="Integration: new chapter"
    )
    created = await work_manager.create_document(
        folder["folder_id"],
        "intro.dita",
        dita_topic("intro", "Intro"),
        reason="Integration: chapter intro",
    )
    report = await work_manager.finish_work("done")
    assert report["folders_created"] == [folder["folder_id"]]
    assert report["documents_changed"] == [created["document_id"]]


async def test_recovery_finishes_an_interrupted_session(make_work_manager, sandbox):
    crashed = make_work_manager("crash")
    doc = await sandbox.create_topic("r.dita", "R")
    await begin(crashed)
    await crashed.checkout(doc)  # lock held, recorded in the journal
    commit_id = await crashed._open_commit("Integration: interrupted change")
    # ...the process dies here. A new process with the same state recovers:
    restarted = make_work_manager("crash")
    recovered = await restarted.recover()
    assert recovered["commits_finalized"] == 1
    assert recovered["locks_released"] == 1
    assert classify(await sandbox.client.get_lock(doc)).kind == LockKind.NONE
    assert commit_id not in restarted.state.open_commits
    assert restarted.state.locks == {} and restarted.state.work is None


# Hardening guards against the real API


async def test_invalid_write_is_reported_as_a_regression(work_manager, sandbox):
    doc = await sandbox.create_topic("v.dita", "Valid")
    await begin(work_manager)
    no_title = (
        b'<?xml version="1.0"?>\n<!DOCTYPE topic PUBLIC "-//OASIS//DTD DITA Topic//EN" '
        b'"topic.dtd">\n<topic id="v"><body><p>no title</p></body></topic>'
    )
    result = await work_manager.update_content(
        doc, no_title, reason="Integration: break it"
    )
    assert result["validation"]["is_valid"] is False
    assert result["validation"]["regressed"] is True
    assert result["validation"]["error"]
    report = await work_manager.finish_work("done")
    assert report["validation_issues"][0]["document_id"] == doc


async def test_broken_link_is_reported(work_manager, sandbox):
    await begin(work_manager)
    result = await work_manager.create_document(
        sandbox.folder_id,
        "broken.ditamap",
        dita_map("Broken", ["does-not-exist.dita"]),
        reason="Integration: map with a missing topic",
    )
    assert result["validation"]["broken_links"] is True
    assert result["validation"]["regressed"] is True
    await work_manager.finish_work("done")


async def test_duplicate_name_is_caught_from_real_listing(work_manager, sandbox):
    await sandbox.create_topic("Taken.dita", "Taken")
    await begin(work_manager)
    with pytest.raises(ContentError, match="already exists"):
        await work_manager.create_document(
            sandbox.folder_id, "taken.dita", dita_topic("t", "T"), reason="dup"
        )
    await work_manager.finish_work("done")


async def test_malformed_content_never_reaches_the_document(work_manager, sandbox):
    doc = await sandbox.create_topic("keep.dita", "Keep me")
    await begin(work_manager)
    with pytest.raises(ContentError):
        await work_manager.update_content(doc, b"<topic><p>oops</topic>", reason="r")
    assert b"Keep me" in await sandbox.client.get_document_content(doc)
    assert classify(await sandbox.client.get_lock(doc)).kind == LockKind.NONE
    await work_manager.finish_work("done")
