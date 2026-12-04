"""Levels for other people's content, per place, and the agent's own content.

Where changes are allowed, each place has a level for other people's content
(view < comment < suggest < edit) and says whether new content may be created.
The agent's own documents (its account owns them, and their status is one of
the own statuses: draft, or none) are edited as the agent likes."""

import pytest

from heretto_ccms_mcp.content import ContentError
from heretto_ccms_mcp.policy import PolicyDenied, build_policy, config_from_env

from . import test_orgconfig, test_suggest_only, test_workflow
from .fake_heretto import ORG
from .test_workflow import ME, begin

ccms = test_workflow.ccms
clock = test_workflow.clock
fake = test_workflow.fake
folder = test_workflow.folder
make_manager = test_workflow.make_manager
state = test_workflow.state
attempt = test_suggest_only.attempt
TOPIC = test_orgconfig.TOPIC

COMMENT_TOOLS = [
    "edit_comment_op",
    "add_draft_comment",
    "add_comment",
    "reply_to_comment",
    "set_comment_status",
]
SUGGEST_TOOLS = ["edit_tracked", "suggest_change"]
EDIT_TOOLS = [
    "edit_untracked",
    "update_content",
    "update_metadata_status",
    "resolve_suggestion",
    # Someone else's Review panel comment: archiving it can't be undone.
    "archive_comment",
]
ALLOWED_AT = {
    "view": [],
    "comment": COMMENT_TOOLS,
    "suggest": COMMENT_TOOLS + SUGGEST_TOOLS,
    "edit": COMMENT_TOOLS + SUGGEST_TOOLS + EDIT_TOOLS,
}
ALL_TOOLS = COMMENT_TOOLS + SUGGEST_TOOLS + EDIT_TOOLS


async def at_level(ccms, level, own_statuses=None):
    config = config_from_env(
        access="write", write_branches=f"dev:{level}", own_statuses=own_statuses
    )

    async def no_folders(uuid):  # pragma: no cover
        raise AssertionError

    ccms.policy = await build_policy(config, ORG, no_folders)
    return config


@pytest.fixture
def manager(make_manager):
    return make_manager()


async def outcome(tool, manager, fake, doc, folder):
    """'allowed' or 'refused', by the place rule."""
    try:
        await attempt(tool, manager, fake, doc, folder)
    except PolicyDenied as e:
        assert "other people's content" in str(e) or "can't be created" in str(e), e
        return "refused"
    except ContentError:
        pass  # past the checks (e.g. a draft comment or suggestion that isn't there)
    return "allowed"


@pytest.mark.parametrize("level", ["view", "comment", "suggest", "edit"])
@pytest.mark.parametrize("tool", ALL_TOOLS)
async def test_others_content_gets_the_places_level(
    ccms, manager, fake, folder, level, tool
):
    await at_level(ccms, level)
    doc = fake.add_doc(folder, "a.dita", TOPIC, status="draft")  # someone else's
    await begin(manager)
    expected = "allowed" if tool in ALLOWED_AT[level] else "refused"
    assert await outcome(tool, manager, fake, doc, folder) == expected


@pytest.mark.parametrize("status", [None, "draft", "Draft"])
@pytest.mark.parametrize("tool", ALL_TOOLS)
async def test_own_drafts_are_edited_whatever_the_level(
    ccms, manager, fake, folder, status, tool
):
    await at_level(ccms, "view+create")
    meta = {"status": status} if status else {}
    doc = fake.add_doc(folder, "mine.dita", TOPIC, owner=ME, **meta)
    await begin(manager)
    # Jane's comment stays hers, also in the agent's own draft.
    expected = "refused" if tool == "archive_comment" else "allowed"
    assert await outcome(tool, manager, fake, doc, folder) == expected


async def test_own_document_handed_on_gets_the_level(ccms, manager, fake, folder):
    await at_level(ccms, "suggest")
    doc = fake.add_doc(folder, "mine.dita", TOPIC, owner=ME, status="in_progress")
    await begin(manager)
    with pytest.raises(
        PolicyDenied, match="no longer in one of Claude's own"
    ) as refused:
        await attempt("edit_untracked", manager, fake, doc, folder)
    assert "track_changes" in str(refused.value)
    assert await outcome("edit_tracked", manager, fake, doc, folder) == "allowed"


async def test_own_statuses_are_configurable(ccms, manager, fake, folder):
    await at_level(ccms, "comment", own_statuses="draft,in_progress")
    config = config_from_env(
        access="write", write_branches="dev:comment", own_statuses="draft,in_progress"
    )
    from heretto_ccms_mcp.workflow import build_workflow_settings

    manager.settings = build_workflow_settings(config)
    doc = fake.add_doc(folder, "mine.dita", TOPIC, owner=ME, status="in_progress")
    await begin(manager)
    assert await outcome("edit_untracked", manager, fake, doc, folder) == "allowed"


async def test_the_refusal_names_the_owner_and_what_to_do(ccms, manager, fake, folder):
    await at_level(ccms, "comment")
    doc = fake.add_doc(folder, "a.dita", TOPIC, owner="jane@acme.com")
    await begin(manager)
    with pytest.raises(PolicyDenied) as refused:
        await attempt("edit_tracked", manager, fake, doc, folder)
    message = str(refused.value)
    assert "owned by jane@acme.com" in message
    assert "only comments" in message
    assert "add_comment" in message


@pytest.mark.parametrize("level", ["view", "comment", "suggest"])
async def test_creating_needs_the_places_permission(ccms, manager, fake, folder, level):
    await at_level(ccms, level)
    await begin(manager)
    assert await outcome("create_document", manager, fake, None, folder) == "refused"
    assert await outcome("create_folder", manager, fake, None, folder) == "refused"
    await at_level(ccms, f"{level}+create")
    assert await outcome("create_document", manager, fake, None, folder) == "allowed"


async def test_what_the_agent_creates_is_its_own(ccms, manager, fake, folder):
    await at_level(ccms, "view+create")
    await begin(manager)
    await attempt("create_document", manager, fake, None, folder)
    created = next(d for d in fake.docs.values() if d.path.endswith("/new.dita"))
    assert created.owner == ME
    assert await outcome("edit_untracked", manager, fake, created.id, folder) == (
        "allowed"
    )


async def test_status_rules_still_apply_to_own_documents(ccms, manager, fake, folder):
    await at_level(ccms, "edit")
    # Own statuses include in_review here, but In Review allows only suggestions.
    from heretto_ccms_mcp.workflow import build_workflow_settings

    manager.settings = build_workflow_settings(
        config_from_env(access="write", own_statuses="draft,in_review")
    )
    # In Review allows only suggestions, so it can't be one of Claude's own
    # statuses (security review 2026-12-04): changes don't start.
    with pytest.raises(
        PolicyDenied, match="in_review, which Heretto doesn't allow edits in"
    ):
        await begin(manager)


# An organization without a "draft" status (a beta tester's: In Progress, In
# Review, Approved...). Heretto still gives new documents the status draft.


def without_draft(fake):
    fake.statuses = [s for s in fake.statuses if s["name"] != "draft"]


def own_in(manager, statuses):
    from heretto_ccms_mcp.workflow import build_workflow_settings

    manager.settings = build_workflow_settings(
        config_from_env(access="write", write_branches="dev", own_statuses=statuses)
    )


DITA = b'<!DOCTYPE topic PUBLIC "-//OASIS//DTD DITA Topic//EN" "topic.dtd"><topic/>'


async def test_new_documents_get_the_first_own_status_heretto_has(
    ccms, manager, fake, folder
):
    without_draft(fake)
    await at_level(
        ccms, "suggest+create", own_statuses="needs_reevaluation,in_progress"
    )
    own_in(manager, "needs_reevaluation,in_progress")
    await begin(manager)
    created = await manager.create_document(folder, "n.dita", DITA, reason="r")
    # Heretto's order: In Progress comes before Needs Reevaluation.
    assert fake.docs[created["document_id"]].meta["status"] == "in_progress"
    # A status the agent gives is kept.
    given = await manager.create_document(
        folder, "g.dita", DITA, reason="r", metadata={"status": "in_review"}
    )
    assert fake.docs[given["document_id"]].meta["status"] == "in_review"


async def test_new_documents_get_claudes_first_own_status(ccms, manager, fake, folder):
    await at_level(ccms, "edit+create")
    await begin(manager)
    created = await manager.create_document(folder, "n.dita", DITA, reason="r")
    assert fake.docs[created["document_id"]].meta["status"] == "draft"


async def test_a_status_heretto_doesnt_have_counts_as_none(ccms, manager, fake, folder):
    """Documents that got Heretto's built-in draft stay the agent's own."""
    without_draft(fake)
    await at_level(ccms, "suggest", own_statuses="in_progress")
    own_in(manager, "in_progress")
    doc = fake.add_doc(folder, "mine.dita", TOPIC, owner=ME, status="draft")
    await begin(manager)
    assert await outcome("edit_untracked", manager, fake, doc, folder) == "allowed"
    # Someone else's is still someone else's.
    theirs = fake.add_doc(folder, "theirs.dita", TOPIC, status="draft")
    assert await outcome("edit_untracked", manager, fake, theirs, folder) == "refused"


async def test_own_statuses_default_to_herettos_first_editable_status(
    ccms, make_manager, fake, folder
):
    """With none chosen, Claude's own status is the first in Heretto's
    workflow that allows edits: In Progress here, where there's no Draft."""
    without_draft(fake)
    await at_level(ccms, "suggest+create")
    manager = make_manager(own_statuses=[], metadata={})
    work = await begin(manager)
    assert work["own_statuses"] == ["in_progress"]
    created = await manager.create_document(folder, "n.dita", DITA, reason="r")
    assert fake.docs[created["document_id"]].meta["status"] == "in_progress"
    mine = fake.add_doc(folder, "mine.dita", TOPIC, owner=ME, status="in_progress")
    assert await outcome("edit_untracked", manager, fake, mine, folder) == "allowed"


async def test_an_unknown_status_on_claudes_document_counts_as_handed_on(
    ccms, manager, fake, folder
):
    """Security review 2026-12-04: only Heretto's own draft counts as no
    status; any other status Heretto doesn't have is handed on."""
    await at_level(ccms, "view")
    doc = fake.add_doc(folder, "mine.dita", TOPIC, owner=ME, status="legacy-final")
    await begin(manager)
    assert await outcome("edit_tracked", manager, fake, doc, folder) == "refused"


def test_settings_saved_mid_work_never_add_own_statuses():
    """Security review 2026-12-04: nothing in common between the running and
    the saved own statuses is none, not Heretto's default."""
    from heretto_ccms_mcp.workflow import (
        NO_OWN_STATUSES,
        build_workflow_settings,
        stricter,
    )

    def rules(own):
        return build_workflow_settings(
            config_from_env(access="write", own_statuses=own)
        )

    both = stricter(rules("in_review"), rules("archived"))
    assert both.own_statuses == NO_OWN_STATUSES
    assert stricter(rules("draft,wip"), rules("wip")).own_statuses == {"wip"}
