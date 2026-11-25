"""A unit of work's branch: changes elsewhere are refused while it's active.

The same document often exists on several branches (a working branch and the
production copy); the branch stops an agent changing the wrong copy.
"""

import json

import pytest

from heretto_ccms_mcp.content import ContentError
from heretto_ccms_mcp.policy import Access, Policy, PolicyDenied, Scope
from heretto_ccms_mcp.workflow import WorkError

from . import test_workflow
from .test_workflow import NEW_TOPIC, begin

ccms = test_workflow.ccms
clock = test_workflow.clock
fake = test_workflow.fake
folder = test_workflow.folder
make_manager = test_workflow.make_manager
manager = test_workflow.manager
state = test_workflow.state

REFUSED = "This unit of work is on branch"


@pytest.fixture
def prod(fake, folder):
    """The production copy: the same folder on another branch (``folder`` is
    the working copy, on dev)."""
    return fake.add_folder(parent_path="production/docs/documents")


async def test_the_only_branch_is_chosen(manager, fake, folder, ccms):
    work = await begin(manager)
    assert work["branch"] == "dev"
    assert ccms.work_branch == "dev"
    doc = fake.add_doc(folder, "a.dita")
    await manager.update_content(doc, b"<topic>new</topic>", reason="Edit")
    report = await manager.finish_work("Done")
    assert report["branch"] == "dev"
    assert ccms.work_branch is None
    [commit] = [c for c in fake.commits.values() if not c.open]
    assert "Branch: dev" in commit.final_message


async def test_with_several_branches_one_must_be_chosen(manager, prod):
    with pytest.raises(WorkError, match="Choose the branch") as e:
        await begin(manager)
    assert "dev" in str(e.value) and "production" in str(e.value)
    assert not manager.state.holds_lock  # refused before claiming the account


async def test_changes_on_other_branches_are_refused(manager, fake, folder, prod):
    mine = fake.add_doc(folder, "a.dita")
    theirs = fake.add_doc(prod, "a.dita")
    await manager.begin_work(title="Fix", intent="x", branch="dev")
    await manager.update_content(mine, b"<topic>new</topic>", reason="Edit")
    with pytest.raises(PolicyDenied, match=REFUSED):
        await manager.update_content(theirs, b"<topic>new</topic>", reason="Edit")
    with pytest.raises(PolicyDenied, match=REFUSED):
        await manager.create_document(prod, "b.dita", NEW_TOPIC, reason="New")
    with pytest.raises(PolicyDenied, match=REFUSED):
        await manager.update_metadata(theirs, {"status": "draft"}, reason="Status")
    assert fake.docs[theirs].content == b"<topic/>"


async def test_checking_out_on_another_branch_is_refused(manager, fake, prod):
    theirs = fake.add_doc(prod, "a.dita")
    await manager.begin_work(title="Fix", intent="x", branch="dev")
    with pytest.raises(PolicyDenied, match=REFUSED):
        await manager.checkout(theirs)
    assert fake.docs[theirs].lock is None


async def test_the_branch_ends_with_the_work(manager, fake, folder, prod):
    theirs = fake.add_doc(prod, "a.dita")
    await manager.begin_work(title="Fix", intent="x", branch="dev")
    await manager.finish_work("Done")
    await manager.begin_work(title="Prod fix", intent="x", branch="production")
    await manager.update_content(theirs, b"<topic>new</topic>", reason="Edit")


async def test_pausing_and_resuming_keeps_the_branch(manager, fake, prod, ccms):
    theirs = fake.add_doc(prod, "a.dita")
    work = await manager.begin_work(title="Fix", intent="x", branch="dev")
    await manager.suspend_work("Paused")
    assert ccms.work_branch is None
    resumed = await manager.resume_work(work["work_id"])
    assert ccms.work_branch == "dev"
    assert (await manager.current_work())["branch"] == "dev"
    with pytest.raises(PolicyDenied, match=REFUSED):
        await manager.update_content(theirs, b"<topic>x</topic>", reason="Edit")
    assert resumed["work_id"] == work["work_id"]


@pytest.mark.parametrize(
    "branch,message",
    [
        ("nope", "no branch 'nope'"),
        ("production", "can't change content in branch 'production'"),
        ("dev/docs", "branch name"),
    ],
)
async def test_branches_that_cant_be_worked_on_are_refused(
    manager, ccms, prod, branch, message
):
    # Changes are allowed only in dev; production can be read.
    ccms.policy = Policy(
        Access.WRITE, Access.READ, scopes=(Scope(("dev",), Access.WRITE),)
    )
    with pytest.raises((WorkError, ContentError), match=message):
        await manager.begin_work(title="Fix", intent="x", branch=branch)
    assert ccms.work_branch is None


async def test_the_only_changeable_branch_is_chosen_among_readable_ones(
    manager, ccms, prod
):
    ccms.policy = Policy(
        Access.WRITE, Access.READ, scopes=(Scope(("dev",), Access.WRITE),)
    )
    assert (await begin(manager))["branch"] == "dev"


async def test_search_looks_in_the_work_branch_by_default(manager, ccms, fake, prod):
    await manager.begin_work(title="Fix", intent="x", branch="production")
    with pytest.raises(Exception):
        await ccms.search("install")  # the fake has no search; the request is enough
    [request] = [r for r in fake.requests if r.url.path.endswith("/search")]
    folders = json.loads(request.content)["foldersToSearch"]
    assert list(folders) == ["/db/organizations/test-org/repositories/production/"]


async def test_cleanup_on_other_branches_still_works(manager, fake, prod, state):
    """Locks a crashed session left elsewhere are released when work begins."""
    theirs = fake.add_doc(prod, "a.dita")
    await manager.begin_work(title="Prod", intent="x", branch="production")
    await manager.checkout(theirs)
    manager.state.release_instance_lock()  # the process dies holding the lock
    manager._work = None
    manager.client.work_branch = None
    await manager.begin_work(title="Fix", intent="x", branch="dev")
    assert fake.docs[theirs].lock is None
