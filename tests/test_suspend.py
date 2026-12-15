"""Pausing and resuming units of work, including across a restart."""

import json

import pytest

from heretto_ccms_mcp.content import ContentError
from heretto_ccms_mcp.state import AgentState, StateError
from heretto_ccms_mcp.workflow import MAX_SUSPENDED, WorkError

from . import test_workflow
from .test_workflow import begin

# The governed-editing fixtures, shared with test_workflow.
ccms = test_workflow.ccms
clock = test_workflow.clock
fake = test_workflow.fake
folder = test_workflow.folder
make_manager = test_workflow.make_manager
manager = test_workflow.manager
state = test_workflow.state


async def test_suspend_commits_releases_locks_and_frees_the_slot(
    manager, fake, folder, state
):
    doc = fake.add_doc(folder, "a.dita")
    work = await begin(manager)
    await manager.begin_change("Group")
    await manager.update_content(doc, b"<topic>new</topic>", reason="Edit")

    result = await manager.suspend_work("Done step 1; next update b.dita")
    assert result["work_id"] == work["work_id"]
    assert not any(c.open for c in fake.commits.values())
    assert fake.docs[doc].lock is None
    assert state.work is None and state.locks == {}
    current = await manager.current_work()
    assert current["active"] is False
    assert [w["work_id"] for w in current["paused"]] == [work["work_id"]]
    assert "resume_work" in current["note"]
    await begin(manager, title="Something urgent")  # the slot is free


async def test_suspend_needs_active_work_and_a_note(manager):
    with pytest.raises(WorkError, match="begin_work"):
        await manager.suspend_work("note")
    await begin(manager)
    for note in ["", "   ", None]:
        with pytest.raises(ContentError, match="note"):
            await manager.suspend_work(note)


async def test_begin_work_suggests_suspending(manager):
    await begin(manager)
    with pytest.raises(WorkError, match="suspend_work"):
        await begin(manager)


async def test_list_work_shows_active_and_suspended(manager):
    first = await begin(manager, title="First")
    await manager.suspend_work("Paused for something urgent")
    second = await begin(manager, title="Second")

    listed = await manager.list_work()
    assert listed["active"]["work_id"] == second["work_id"]
    [paused] = listed["suspended"]
    assert paused["work_id"] == first["work_id"]
    assert paused["title"] == "First"
    assert paused["note"] == "Paused for something urgent"
    assert paused["interrupted"] is False
    assert paused["suspended_at"]


async def test_resume_restores_the_work_and_its_history(manager, fake, folder):
    doc = fake.add_doc(folder, "a.dita")
    work = await begin(manager)
    await manager.update_content(doc, b"<topic>one</topic>", reason="First edit")
    await manager.suspend_work("Paused")

    resumed = await manager.resume_work(work["work_id"])
    assert resumed["work_id"] == work["work_id"]
    assert resumed["note"] == "Paused"
    await manager.update_content(doc, b"<topic>two</topic>", reason="Second edit")
    report = await manager.finish_work("Done")
    assert [c["reason"] for c in report["commits"]] == ["First edit", "Second edit"]
    assert (await manager.list_work())["suspended"] == []


async def test_resume_reports_documents_changed_while_paused(manager, fake, folder):
    changed = fake.add_doc(folder, "a.dita")
    untouched = fake.add_doc(folder, "b.dita")
    work = await begin(manager)
    await manager.update_content(changed, b"<topic>mine</topic>", reason="Edit a")
    await manager.update_content(untouched, b"<topic>mine</topic>", reason="Edit b")
    await manager.suspend_work("Paused")
    fake.docs[changed].content = b"<topic>someone else</topic>"
    fake.docs[changed].meta.update(fake._signals(fake.docs[changed].content))

    resumed = await manager.resume_work(work["work_id"])
    assert [d["document_id"] for d in resumed["changed_while_paused"]] == [changed]
    assert resumed["unavailable"] == []


async def test_resume_reports_documents_it_cannot_check(manager, fake, folder):
    doc = fake.add_doc(folder, "a.dita")
    work = await begin(manager)
    await manager.update_content(doc, b"<topic/>", reason="Edit")
    await manager.suspend_work("Paused")
    del fake.docs[doc]

    resumed = await manager.resume_work(work["work_id"])
    assert [d["document_id"] for d in resumed["unavailable"]] == [doc]


async def test_resume_refuses_while_work_is_active_or_unknown(manager):
    work = await begin(manager)
    await manager.suspend_work("Paused")
    await begin(manager, title="Other")
    with pytest.raises(WorkError, match="already active"):
        await manager.resume_work(work["work_id"])
    await manager.finish_work("Other done")
    with pytest.raises(WorkError, match="list_work"):
        await manager.resume_work("00000000-0000-4000-8000-000000000000")


async def test_suspended_work_survives_a_restart(
    manager, make_manager, state, tmp_path
):
    work = await begin(manager)
    await manager.suspend_work("Paused")

    reloaded = AgentState(tmp_path, "acct")
    assert [w["id"] for w in reloaded.suspended] == [work["work_id"]]
    restarted = make_manager()
    assert (await restarted.resume_work(work["work_id"]))["work_id"] == work["work_id"]


async def test_restart_suspends_interrupted_work(manager, make_manager, fake, folder):
    doc = fake.add_doc(folder, "a.dita")
    work = await begin(manager)
    await manager.update_content(doc, b"<topic/>", reason="Edit")

    restarted = make_manager()  # the process died with work active
    recovered = await restarted.recover()
    assert recovered["work"] == work["work_id"]
    [paused] = (await restarted.list_work())["suspended"]
    assert paused["work_id"] == work["work_id"]
    assert paused["interrupted"] is True
    resumed = await restarted.resume_work(work["work_id"])
    assert resumed["changed_while_paused"] == []
    assert [c["reason"] for c in resumed["commits"]] == ["Edit"]


async def test_suspended_work_is_limited(manager):
    for n in range(MAX_SUSPENDED):
        await begin(manager, title=f"Work {n}")
        await manager.suspend_work("Paused")
    await begin(manager, title="One too many")
    with pytest.raises(WorkError, match="finish"):
        await manager.suspend_work("Paused")


async def test_audit_log_records_suspend_and_resume(manager, state):
    work = await begin(manager)
    await manager.suspend_work("Paused")
    await manager.resume_work(work["work_id"])
    log = (state.directory / "work" / f"{work['work_id']}.jsonl").read_text()
    events = [json.loads(line)["event"] for line in log.splitlines()]
    assert events == ["begin_work", "suspend_work", "resume_work"]


def test_a_corrupt_suspended_entry_stops_startup(tmp_path):
    (tmp_path / "acct.json").write_text(
        json.dumps({"suspended": [{"id": "../../etc"}]})
    )
    with pytest.raises(StateError, match="corrupt"):
        AgentState(tmp_path, "acct")


async def test_an_edit_after_our_write_but_before_suspending_is_reported(
    manager, fake, folder
):
    doc = fake.add_doc(folder, "a.dita")
    work = await begin(manager)
    await manager.update_content(doc, b"<topic>mine</topic>", reason="Edit")
    # Our lock is released after the write; someone edits before we pause.
    fake.docs[doc].content = b"<topic>theirs</topic>"
    fake.docs[doc].meta.update(fake._signals(fake.docs[doc].content))
    await manager.suspend_work("Paused")

    resumed = await manager.resume_work(work["work_id"])
    assert [d["document_id"] for d in resumed["changed_while_paused"]] == [doc]


async def test_an_edit_while_the_server_was_down_is_reported(
    manager, make_manager, fake, folder
):
    doc = fake.add_doc(folder, "a.dita")
    work = await begin(manager)
    await manager.update_content(doc, b"<topic>mine</topic>", reason="Edit")
    fake.docs[doc].content = b"<topic>theirs</topic>"  # before the restart
    fake.docs[doc].meta.update(fake._signals(fake.docs[doc].content))

    restarted = make_manager()
    await restarted.recover()
    resumed = await restarted.resume_work(work["work_id"])
    assert [d["document_id"] for d in resumed["changed_while_paused"]] == [doc]


async def test_pausing_twice_keeps_the_baseline(manager, fake, folder):
    doc = fake.add_doc(folder, "a.dita")
    work = await begin(manager)
    await manager.update_content(doc, b"<topic>mine</topic>", reason="Edit")
    await manager.suspend_work("Paused")
    await manager.resume_work(work["work_id"])
    await manager.suspend_work("Paused again")
    resumed = await manager.resume_work(work["work_id"])
    assert resumed["changed_while_paused"] == []


def test_the_journal_is_read_again_once_the_instance_lock_is_held(tmp_path):
    starting = AgentState(tmp_path, "acct")  # read while the old process runs
    old = AgentState(tmp_path, "acct")
    old.suspend({"id": "w-1", "title": "Saved by the old process"})
    starting.acquire_instance_lock()
    assert [w["id"] for w in starting.suspended] == ["w-1"]


async def test_commits_recovery_finalizes_appear_in_the_report(
    manager, make_manager, fake, folder, state
):
    doc = fake.add_doc(folder, "a.dita")
    work = await begin(manager)
    await manager.begin_change("Group")
    await manager.update_content(doc, b"<topic>a</topic>", reason="Edit")
    open_commit = state.open_commits[0]  # the process dies with the group open

    restarted = make_manager()
    await restarted.recover()
    await restarted.resume_work(work["work_id"])
    report = await restarted.finish_work("Done")
    assert open_commit in [c["commit_id"] for c in report["commits"]]


async def test_commits_recovery_abandons_are_reported(
    manager, make_manager, fake, folder, state
):
    doc = fake.add_doc(folder, "a.dita")
    work = await begin(manager)
    await manager.begin_change("Group")
    await manager.update_content(doc, b"<topic>a</topic>", reason="Edit")
    lost = state.open_commits[0]
    del fake.commits[lost]  # Heretto no longer knows it
    state.note_finalize_failure(lost)  # two earlier starts failed too
    state.note_finalize_failure(lost)

    restarted = make_manager()
    await restarted.recover()
    resumed = await restarted.resume_work(work["work_id"])
    assert resumed["commits_abandoned"] == [lost]
    report = await restarted.finish_work("Done")
    assert report["commits_abandoned"] == [lost]


async def test_recovery_keeps_the_suspended_list_within_its_cap(
    manager, make_manager, state
):
    for n in range(MAX_SUSPENDED):
        await begin(manager, title=f"Work {n}")
        await manager.suspend_work("Paused")
    oldest = state.suspended[0]["id"]
    work = await begin(manager, title="Interrupted")

    restarted = make_manager()
    await restarted.recover()
    ids = [w["id"] for w in state.suspended]
    assert len(ids) == MAX_SUSPENDED
    assert oldest not in ids and work["work_id"] in ids


async def test_a_cancelled_resume_lets_the_account_go(manager, fake, folder, ccms, state):
    """A resume cancelled while it reads the documents (a dropped request)
    mustn't keep the account claimed with no work active (2026-12-14 scan)."""
    import anyio

    doc = fake.add_doc(
        folder, "a.dita", content=b"<topic><p>v1</p></topic>", owner="user@example.com"
    )
    work = await begin(manager)
    await manager.update_content(doc, b"<topic><p>v2</p></topic>", reason="r")
    await manager.suspend_work("pause")
    original = ccms.get_document_info
    scope = anyio.CancelScope()

    async def cancelling(document_id):
        scope.cancel()
        await anyio.sleep(0)
        return await original(document_id)

    ccms.get_document_info = cancelling
    with scope:
        await manager.resume_work(work["work_id"])
    assert scope.cancelled_caught
    assert manager._work is None and not state.holds_lock
