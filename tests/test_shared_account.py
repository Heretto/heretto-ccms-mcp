"""Two sessions with one account on one machine.

Claude Desktop starts the extension twice: once for chat and once for Cowork
and Code. Both must start; only one may have work open at a time, and whoever
starts work next finishes what an earlier session left behind.
"""

import pytest

from heretto_ccms_mcp.policy import PolicyConfig
from heretto_ccms_mcp.state import AgentState
from heretto_ccms_mcp.workflow import WorkError, WorkManager, build_workflow_settings

from . import test_workflow
from .test_workflow import begin

ccms = test_workflow.ccms
clock = test_workflow.clock
fake = test_workflow.fake
folder = test_workflow.folder


@pytest.fixture
def session(ccms, tmp_path, clock):
    """A server process: its own journal object, as a second process has."""

    def make():
        async def no_sleep(seconds):
            clock.now += seconds

        return WorkManager(
            ccms,
            build_workflow_settings(PolicyConfig(version=1)),
            AgentState(tmp_path, "acct"),
            agent_id="docs-bot",
            sleep=no_sleep,
            clock=clock,
        )

    return make


async def test_one_session_works_at_a_time(session):
    chat, cowork = session(), session()
    await begin(chat)
    with pytest.raises(WorkError, match="Another Claude session"):
        await begin(cowork)
    await chat.finish_work("Done")
    await begin(cowork)
    assert cowork.state.holds_lock and not chat.state.holds_lock


async def test_pausing_lets_the_other_session_work(session):
    chat, cowork = session(), session()
    await begin(chat)
    await chat.suspend_work("Paused")
    await begin(cowork)


async def test_paused_work_can_be_resumed_by_the_other_session(session):
    chat, cowork = session(), session()
    work = await begin(chat)
    await chat.suspend_work("Halfway")
    listed = await cowork.list_work()
    assert [w["work_id"] for w in listed["suspended"]] == [work["work_id"]]
    resumed = await cowork.resume_work(work["work_id"])
    assert resumed["note"] == "Halfway"
    assert (await chat.list_work())["suspended"] == []


async def test_what_a_crashed_session_left_is_finished_by_the_next(
    session, fake, folder
):
    doc = fake.add_doc(folder, "a.dita")
    chat, cowork = session(), session()
    work = await begin(chat)
    await chat.begin_change("Group")
    await chat.update_content(doc, b"<topic>new</topic>", reason="Edit")
    commit = chat.state.open_commits[0]
    chat.state.release_instance_lock()  # the process dies; the OS frees the lock

    await begin(cowork)
    assert cowork.state.open_commits == []
    assert not fake.commits[commit].open
    assert [(w["id"], w["interrupted"]) for w in cowork.state.suspended] == [
        (work["work_id"], True)
    ]


async def test_refused_work_leaves_the_account_free(session):
    chat, cowork = session(), session()
    with pytest.raises(Exception):
        await chat.begin_work(title="", intent="x")
    assert not chat.state.holds_lock
    with pytest.raises(WorkError, match="No suspended work"):
        await chat.resume_work("missing")
    assert not chat.state.holds_lock
    await begin(cowork)


async def test_idle_refuses_while_either_session_has_work(session):
    chat, cowork = session(), session()
    await begin(chat)
    for who in (chat, cowork):
        with pytest.raises(WorkError):
            async with who.idle("busy"):
                pass
    await chat.finish_work("Done")
    async with cowork.idle("busy"):
        assert cowork.state.holds_lock
    assert not cowork.state.holds_lock
    await begin(chat)
