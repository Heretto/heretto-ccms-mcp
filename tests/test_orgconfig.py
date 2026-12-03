"""Following the organization's own configuration: per-status editing rules,
configured status names, and templates (see docs/internal/heretto-config-api-
2026-11.md). The fake serves the test tenant's configuration."""

import re
from datetime import datetime

import httpx
import pytest

from heretto_ccms_mcp.client import CredentialsRefused, HerettoCCMSClient
from heretto_ccms_mcp.content import ContentError
from heretto_ccms_mcp.orgconfig import (
    OrgConfig,
    Status,
    fill_template,
    fills,
    java_date,
    parse_editor_config,
    placeholders,
)
from heretto_ccms_mcp.policy import Access, Policy, PolicyDenied, Scope

from . import test_workflow
from .test_workflow import ME, begin

ccms = test_workflow.ccms
clock = test_workflow.clock
fake = test_workflow.fake
folder = test_workflow.folder
make_manager = test_workflow.make_manager
manager = test_workflow.manager
state = test_workflow.state

TOPIC = b"<topic><title>T</title><p>Old text here</p></topic>"
RULE = "in Heretto allows"


@pytest.fixture
def doc_with(fake, folder):
    def make(status=None, content=TOPIC, name="a.dita"):
        meta = {"status": status} if status is not None else {}
        return fake.add_doc(folder, name, content, **meta)

    return make


def add_record(fake, doc):
    fake.comments[doc] = [
        {
            "id": "c1",
            "user": "jane@acme.com",
            "text": "Is this right?",
            "quote": "Old",
            "history": ["open"],
            "replies": [],
        }
    ]


# Each write tool, as an agent would use it on a document with TOPIC.
async def run(tool, manager, fake, doc):
    edit = {"op": "replace_text", "target": "e3", "find": "Old", "replace_with": "New"}
    if tool == "edit_untracked":
        return await manager.edit_document(
            doc, [edit], reason="r", targets=[{"handle": "e1"}]
        )
    if tool == "edit_tracked":
        return await manager.edit_document(
            doc, [edit], reason="r", track_changes=True, targets=[{"handle": "e1"}]
        )
    if tool == "edit_comment_op":
        op = {"op": "comment", "target": "e3", "text": "Check"}
        return await manager.edit_document(
            doc, [op], reason="r", targets=[{"handle": "e1"}]
        )
    if tool == "suggest_change":
        return await manager.suggest_change(doc, "Old", "New", reason="r")
    if tool == "update_content":
        return await manager.update_content(doc, b"<topic><p>X</p></topic>", "r")
    if tool == "resolve_suggestion":
        return await manager.resolve_suggestion(doc, "s-missing", True, reason="r")
    if tool == "add_draft_comment":
        return await manager.add_draft_comment(doc, "Old", "Check", reason="r")
    if tool == "resolve_draft_comment":
        return await manager.resolve_draft_comment(doc, "dc-x", "completed", "r")
    if tool == "add_comment":
        return await manager.add_comment(doc, "Old", "Check this", reason="r")
    if tool == "add_topic_comment":
        return await manager.add_topic_comment(doc, "Check this", reason="r")
    if tool == "reply_to_comment":
        add_record(fake, doc)
        return await manager.reply_to_comment(doc, "c1", "Yes", reason="r")
    if tool == "set_comment_status":
        add_record(fake, doc)
        return await manager.set_comment_status(doc, "c1", "resolved", reason="r")
    if tool == "archive_comment":
        add_record(fake, doc)
        return await manager.set_comment_status(doc, "c1", "archived", reason="r")
    if tool == "checkout":
        return await manager.checkout(doc)
    if tool == "declare_scope":
        return await manager.declare_scope(doc, [{"handle": "e3"}], reason="r")
    if tool == "update_metadata":
        return await manager.update_metadata(doc, {"title": "New"}, reason="r")
    raise AssertionError(tool)


# What each tool may do under each editing mode (status on the test tenant).
ALLOWED = {
    #                         full  suggesting commenting viewing
    "edit_untracked": (True, False, False, False),
    "edit_tracked": (True, True, False, False),
    "edit_comment_op": (True, True, True, False),
    "suggest_change": (True, True, False, False),
    "update_content": (True, False, False, False),
    "resolve_suggestion": (True, False, False, False),
    "add_draft_comment": (True, True, True, False),
    "resolve_draft_comment": (True, True, True, False),
    "add_comment": (True, True, True, False),
    "add_topic_comment": (True, True, True, False),
    "reply_to_comment": (True, True, True, False),
    "set_comment_status": (True, True, True, False),
    "archive_comment": (True, True, True, False),
    "checkout": (True, True, True, False),
    "declare_scope": (True, True, True, False),
    # Not governed by the editing rule: allowed_metadata and protection are.
    "update_metadata": (True, True, True, True),
}
MODES = {
    "draft": 0,
    "in_review": 1,
    "archived": 2,
    "obsoleted": 3,
}


@pytest.mark.parametrize("status", sorted(MODES))
@pytest.mark.parametrize("tool", sorted(ALLOWED))
async def test_editing_rule_per_status_and_tool(manager, fake, doc_with, status, tool):
    doc = doc_with(status)
    await begin(manager)
    allowed = ALLOWED[tool][MODES[status]]
    if allowed:
        try:
            await run(tool, manager, fake, doc)
        except PolicyDenied as e:  # pragma: no cover - the failure being tested
            pytest.fail(f"{tool} refused under {status}: {e}")
        except ContentError:
            pass  # e.g. resolving a suggestion that isn't there: past the rule
    else:
        with pytest.raises(PolicyDenied, match=RULE):
            await run(tool, manager, fake, doc)
        assert fake.writes() == []  # no lock, comment record or content sent
        assert fake.docs[doc].content == TOPIC


OWN = "5d0c2a8e-6c1e-4d8e-9d55-0a4c4f7e2b10"
SUGGESTED = (
    f"<topic><title>T</title><p><?ezd-review-start {OWN}:ct-ins:{ME}:1?>Old"
    f"<?ezd-review-end {OWN}?> text here</p></topic>"
).encode()


@pytest.mark.parametrize("status", sorted(MODES))
async def test_replying_on_a_suggestion_follows_the_editing_rule(
    manager, fake, doc_with, status
):
    """Giving our suggestion a card writes its markers: a comment-level
    change, allowed wherever comments are."""
    doc = doc_with(status, content=SUGGESTED)
    await begin(manager)
    if ALLOWED["reply_to_comment"][MODES[status]]:
        result = await manager.reply_to_comment(doc, OWN, "Why", reason="r")
        assert result["reply_id"]
    else:
        with pytest.raises(PolicyDenied, match=RULE):
            await manager.reply_to_comment(doc, OWN, "Why", reason="r")
        assert fake.writes() == []
        assert fake.docs[doc].content == SUGGESTED


COMMENT = "9b1f3c2e-1d4a-4c7b-8e2f-3a5b6c7d8e9f"
ANCHORED = (
    f"<topic><title>T</title><p><?ezd-review-start {COMMENT}:comment:jane@acme.com:1?>"
    f"Old<?ezd-review-end {COMMENT}?> text here</p></topic>"
).encode()


@pytest.mark.parametrize("status", sorted(MODES))
async def test_archiving_follows_the_editing_rule(manager, fake, doc_with, status):
    """Archiving removes the comment's anchor: a comment-level change,
    allowed wherever comments are."""
    doc = doc_with(status, content=ANCHORED)
    add_record(fake, doc)
    fake.comments[doc][0]["id"] = COMMENT
    await begin(manager)
    if ALLOWED["archive_comment"][MODES[status]]:
        result = await manager.set_comment_status(doc, COMMENT, "archived", "r")
        assert result["archived"] is True
        assert fake.docs[doc].content == TOPIC
    else:
        with pytest.raises(PolicyDenied, match=RULE):
            await manager.set_comment_status(doc, COMMENT, "archived", "r")
        assert fake.writes() == []
        assert fake.docs[doc].content == ANCHORED


@pytest.mark.parametrize("status", [None, "", "approved", "Draft", "x"])
async def test_no_rule_without_a_configured_restrictive_status(
    manager, fake, doc_with, status
):
    doc = doc_with(status)
    await begin(manager)
    result = await run("edit_untracked", manager, fake, doc)
    assert result["status"] == "committed"


async def test_statuses_compare_ignoring_case(manager, fake, doc_with):
    doc = doc_with(" IN_Review ")
    await begin(manager)
    with pytest.raises(PolicyDenied, match="In Review"):
        await run("edit_untracked", manager, fake, doc)


async def test_suggesting_refusal_names_the_status_and_track_changes(
    manager, fake, doc_with
):
    doc = doc_with("in_review")
    await begin(manager)
    with pytest.raises(PolicyDenied) as refused:
        await run("edit_untracked", manager, fake, doc)
    message = str(refused.value)
    assert "'In Review' (in_review)" in message
    assert "track_changes" in message
    with pytest.raises(PolicyDenied, match="leave it to a reviewer"):
        await run("resolve_suggestion", manager, fake, doc)


async def test_tracked_edit_lands_as_a_suggestion_in_review(manager, fake, doc_with):
    doc = doc_with("in_review")
    await begin(manager)
    result = await run("edit_tracked", manager, fake, doc)
    assert result["status"] == "committed"
    assert b"ezd-review" in fake.docs[doc].content


async def test_draft_comment_lands_on_an_archived_document(manager, fake, doc_with):
    doc = doc_with("archived")
    await begin(manager)
    result = await run("add_draft_comment", manager, fake, doc)
    assert result["status"] == "committed"
    assert b"draft-comment" in fake.docs[doc].content


async def test_rule_is_rechecked_after_waiting_for_a_lock(
    make_manager, fake, doc_with, clock
):
    doc = doc_with("draft")
    fake.lock(doc, "exclusive", "jane@acme.com")

    async def sleep(seconds):
        clock.now += seconds
        fake.docs[doc].meta["status"] = "in_review"  # sent for review meanwhile
        fake.docs[doc].lock = None

    manager = make_manager(sleep=sleep, locking={"when_locked": "wait"})
    await begin(manager)
    with pytest.raises(PolicyDenied, match="In Review"):
        await run("edit_untracked", manager, fake, doc)
    assert fake.docs[doc].content == TOPIC
    assert fake.docs[doc].lock is None


async def test_edit_document_resolve_operation_needs_full_editing(
    manager, fake, doc_with
):
    doc = doc_with("in_review")
    await begin(manager)
    op = {"op": "resolve_suggestion", "suggestion_id": "s1", "action": "accept"}
    with pytest.raises(PolicyDenied, match="reviewer"):
        await manager.edit_document(
            doc, [op], reason="r", track_changes=True, targets=[{"handle": "e1"}]
        )
    assert fake.writes() == []


# Configured status names


async def test_status_is_stored_as_configured(manager, fake, folder, doc_with):
    doc = doc_with("draft")
    await begin(manager)
    await manager.update_metadata(doc, {"status": "IN_Review"}, reason="Ready")
    assert fake.docs[doc].meta["status"] == "in_review"
    created = await manager.create_document(
        folder,
        "n.dita",
        b'<!DOCTYPE topic PUBLIC "-//OASIS//DTD DITA Topic//EN" "topic.dtd"><topic/>',
        reason="r",
        metadata={"Status": "Draft"},
    )
    assert fake.docs[created["document_id"]].meta["Status"] == "draft"


async def test_unknown_status_is_refused_listing_configured_ones(
    make_manager, fake, folder, doc_with
):
    manager = make_manager(metadata={"allowed": {"status": ["*"]}})
    doc = doc_with("draft")
    await begin(manager)
    for value in ("approved", "review"):
        with pytest.raises(ContentError) as refused:
            await manager.update_metadata(doc, {"status": value}, reason="r")
        assert "draft (Draft), in_progress (In Progress), in_review (In Review)" in str(
            refused.value
        )
        assert "name, not the label" in str(refused.value)
    with pytest.raises(ContentError, match="no such status"):
        await manager.create_document(
            folder, "n.txt", b"x", "r", "text/plain", metadata={"status": "approved"}
        )
    assert fake.writes() == []


async def test_unknown_status_refusal_also_says_what_may_be_set(
    manager, fake, doc_with
):
    doc = doc_with("draft")
    await begin(manager)
    with pytest.raises(ContentError, match="allowed values: draft, in_review$"):
        await manager.update_metadata(doc, {"status": "approved"}, reason="r")


async def test_configured_but_not_allowed_status_is_refused(manager, fake, doc_with):
    doc = doc_with("draft")
    await begin(manager)
    with pytest.raises(ContentError, match="allowed values: draft, in_review"):
        await manager.update_metadata(doc, {"status": "Published"}, reason="r")
    assert fake.writes() == []


async def test_protect_status_still_applies(make_manager, fake, doc_with):
    manager = make_manager(protect={"status": ["in_review"]})
    doc = doc_with("in_review")
    await begin(manager)
    with pytest.raises(PolicyDenied, match="protected"):
        await manager.update_metadata(doc, {"status": "draft"}, reason="r")
    with pytest.raises(PolicyDenied, match="protected"):
        await run("edit_tracked", manager, fake, doc)
    assert fake.writes() == []


async def test_metadata_on_a_viewing_only_document_is_not_governed(
    manager, fake, doc_with
):
    doc = doc_with("obsoleted")
    await begin(manager)
    await manager.update_metadata(doc, {"status": "draft"}, reason="Revive")
    assert fake.docs[doc].meta["status"] == "draft"


# When the configuration can't be read


@pytest.mark.parametrize("status", [403, 404])
async def test_degrades_when_configuration_is_unavailable(
    manager, fake, doc_with, status
):
    fake.config_status = status
    doc = doc_with("obsoleted")
    work = await begin(manager)
    assert f"HTTP {status}" in work["configuration"]
    assert "statuses" not in work and "content_types" not in work
    result = await run("edit_untracked", manager, fake, doc)
    assert result["status"] == "committed"
    # Status names aren't checked; the policy's allowed values still are.
    await manager.update_metadata(doc, {"status": "In_Review"}, reason="r")
    with pytest.raises(ContentError, match="allowed values"):
        await manager.update_metadata(doc, {"status": "approved"}, reason="r")


async def test_unavailable_configuration_is_cached(manager, fake, doc_with):
    fake.config_status = 404
    a, b = doc_with("in_review", name="a.dita"), doc_with("in_review", name="b.dita")
    await begin(manager)
    await run("edit_untracked", manager, fake, a)
    await run("edit_untracked", manager, fake, b)
    config_requests = [r for r in fake.requests if "/config/" in r.url.path]
    assert len(config_requests) == 1  # begin_work's; 404 ends the load


async def test_server_error_refuses_the_write_and_is_retried(manager, fake, doc_with):
    doc = doc_with("in_review")
    fake.config_status = 503
    work = await begin(manager)
    assert "couldn't be loaded just now" in work["configuration"]
    with pytest.raises(httpx.HTTPStatusError):
        await run("edit_untracked", manager, fake, doc)
    assert fake.writes() == []
    fake.config_status = 200
    with pytest.raises(PolicyDenied, match="In Review"):
        await run("edit_untracked", manager, fake, doc)


@pytest.mark.parametrize("answer", [408, 429, 400, "html"])
async def test_transient_failures_are_not_cached_as_unavailable(
    manager, fake, doc_with, monkeypatch, answer
):
    """Security scan 2026-11-30 B4: a 429, 408 or a 200 that isn't JSON (a
    proxy or maintenance page) skipped the per-status rules for the whole unit
    of work. Only 403 and 404 mean the account can't have the configuration;
    anything else refuses the write and is tried again next time."""
    doc = doc_with("in_review")
    real = fake._config
    if answer == "html":
        monkeypatch.setattr(
            fake, "_config", lambda rest: httpx.Response(200, text="<html>Down</html>")
        )
    else:
        fake.config_status = answer
    work = await begin(manager)
    assert "couldn't be loaded just now" in work["configuration"]
    with pytest.raises((httpx.HTTPStatusError, ContentError)):
        await run("edit_untracked", manager, fake, doc)
    with pytest.raises((httpx.HTTPStatusError, ContentError)):
        await manager.update_metadata(doc, {"status": "draft"}, reason="r")
    assert fake.writes() == []
    monkeypatch.setattr(fake, "_config", real)
    fake.config_status = 200
    with pytest.raises(PolicyDenied, match="In Review"):
        await run("edit_untracked", manager, fake, doc)


@pytest.mark.parametrize(
    "editor_config", [{"statuses": {"in_review": {}}}, {"states": []}, []]
)
async def test_configuration_in_an_unexpected_form_fails_closed(
    manager, fake, doc_with, monkeypatch, editor_config
):
    """Audit 2026-12-01 #6: an answer that is JSON but not in the expected
    form was cached as "unavailable", skipping the per-status rules for the
    whole unit of work. It now refuses writes to documents with a status, like
    a failed request, and is tried again next time."""
    doc = doc_with("in_review")
    plain = doc_with(name="plain.dita")  # no status: no rule to check
    real = fake._config

    def odd(rest):
        if rest == ["editor-config"]:
            return httpx.Response(200, json=editor_config)
        return real(rest)

    monkeypatch.setattr(fake, "_config", odd)
    work = await begin(manager)
    assert "couldn't be loaded just now" in work["configuration"]
    with pytest.raises(ContentError, match="form this server doesn't expect"):
        await run("edit_untracked", manager, fake, doc)
    with pytest.raises(ContentError, match="form this server doesn't expect"):
        await manager.update_metadata(doc, {"status": "draft"}, reason="r")
    assert fake.writes() == []
    result = await run("edit_untracked", manager, fake, plain)
    assert result["status"] == "committed"
    monkeypatch.setattr(fake, "_config", real)
    with pytest.raises(PolicyDenied, match="In Review"):
        await run("edit_untracked", manager, fake, doc)


async def test_configuration_listing_no_statuses_skips_the_rules(
    manager, fake, doc_with
):
    doc = doc_with("in_review")
    fake.statuses = []
    work = await begin(manager)
    assert "listed no statuses" in work["configuration"]
    result = await run("edit_untracked", manager, fake, doc)
    assert result["status"] == "committed"


async def test_refused_sign_in_stops_everything(manager, fake, doc_with):
    doc = doc_with("in_review")
    fake.config_status = 401
    with pytest.raises(CredentialsRefused):
        await begin(manager)
    sent = len(fake.requests)
    with pytest.raises(CredentialsRefused):
        await manager.client.org_config()
    with pytest.raises(CredentialsRefused):
        await manager.client.get_document_info(doc)
    assert len(fake.requests) == sent


async def test_config_loads_only_when_needed(manager, fake, doc_with):
    doc = doc_with()  # no status: no rule to look up
    manager.client.work_branch = None
    manager._work = {"id": "w"}  # skip begin_work, which loads it
    manager._work.update(
        commits=[], documents_changed=[], validation_issues=[], skipped=[], kind=None
    )
    await run("edit_untracked", manager, fake, doc)
    assert not [r for r in fake.requests if "/config/" in r.url.path]


# begin_work


async def test_begin_work_lists_statuses_and_content_types(make_manager):
    manager = make_manager(metadata={"allowed": {"status": ["draft", "Review"]}})
    work = await begin(manager)
    statuses = {s["name"]: s for s in work["statuses"]}
    assert list(statuses) == [
        "draft",
        "in_progress",
        "in_review",
        "ready_publishing",
        "published",
        "needs_reevaluation",
        "archived",
        "obsoleted",
    ]
    assert statuses["in_review"] == {
        "name": "in_review",
        "label": "In Review",
        "editing": "suggesting",
        "agent_may_set": False,
    }
    assert statuses["draft"]["agent_may_set"] is True
    assert statuses["draft"]["editing"] == "full"
    assert statuses["archived"]["editing"] == "commenting"
    assert statuses["obsoleted"]["editing"] == "viewing"
    assert work["warnings"] == [
        "The policy allows status 'review', but Heretto has no such status; "
        "setting it is refused"
    ]
    types = {c["name"]: c for c in work["content_types"]}
    assert "Glossary Group" not in types  # not creatable
    assert types["Task"] == {"name": "Task", "templates": ["Task"]}
    assert types["Concept"] == {"name": "Concept"}
    assert "configuration" not in work


async def test_begin_work_by_default_may_set_draft_and_in_review(manager):
    work = await begin(manager)
    may = [s["name"] for s in work["statuses"] if s["agent_may_set"]]
    assert may == ["draft", "in_review"]
    assert "warnings" not in work


# Templates


@pytest.fixture
async def scoped(settings, fake):
    """Reads only the documents folder; templates are outside it."""
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake.handler))
    client = HerettoCCMSClient(
        settings,
        http_client=http,
        policy=Policy(Access.READ, Access.NONE, scopes=(Scope(("dev", "docs"), 1),)),
    )
    yield client
    await client.aclose()


async def test_templates_are_readable_outside_the_read_scope(scoped, fake):
    with pytest.raises(PolicyDenied):
        await scoped.get_document_content("tpl-task")
    template, content = await scoped.get_template("task")
    assert template.id == "tpl-task" and content.startswith(b"<?xml")
    template, _ = await scoped.get_template("tpl-trouble")
    assert template.label == "Troubleshooting"
    assert [t.label for t in await scoped.list_templates()] == [
        "Task",
        "Troubleshooting",
    ]


async def test_only_listed_templates_are_readable(scoped, fake, folder):
    secret = fake.add_doc(fake.add_folder("private", "dev/other/documents"), "s.dita")
    for wanted in (secret, "../tpl-task", "tpl-task/content", "Nothing"):
        sent = len(fake.requests)
        with pytest.raises(ContentError, match="No template"):
            await scoped.get_template(wanted)
        assert not [r for r in fake.requests[sent:] if "/all-files/" in r.url.path]


async def test_template_reads_follow_the_policy(settings, fake):
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake.handler))
    client = HerettoCCMSClient(
        settings,
        http_client=http,
        policy=Policy(Access.READ, Access.READ, deny=frozenset({"get_template"})),
    )
    try:
        with pytest.raises(PolicyDenied):
            await client.get_template("Task")
        assert [t.id for t in await client.list_templates()] == [
            "tpl-task",
            "tpl-trouble",
        ]
        nothing = HerettoCCMSClient(
            settings, http_client=http, policy=Policy(Access.NONE, Access.NONE)
        )
        with pytest.raises(PolicyDenied):
            await nothing.list_templates()
        with pytest.raises(PolicyDenied):
            await nothing.get_template("Task")
    finally:
        await client.aclose()


async def test_templates_unavailable_say_why(settings, fake):
    fake.config_status = 404
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake.handler))
    client = HerettoCCMSClient(settings, http_client=http)
    try:
        with pytest.raises(ContentError, match="HTTP 404"):
            await client.list_templates()
        with pytest.raises(ContentError, match="HTTP 404"):
            await client.get_template("Task")
    finally:
        await client.aclose()


async def test_create_from_template_fills_placeholders(manager, fake, folder):
    await begin(manager)
    result = await manager.create_document(
        folder, "Install the widget.dita", None, reason="New task", template="Task"
    )
    doc = result["document_id"]
    assert result["template"] == "Task"
    content = fake.docs[doc].content.decode()
    assert "[" not in content
    assert re.search(r'<task id="task-\d{1,4}">', content)
    assert "<title>Install the widget</title>" in content
    assert f"<author>{ME}</author>" in content
    assert f'date="{datetime.now():%Y-%m-%d}"' in content
    assert f'appid="{doc}"' in content
    assert re.search(r'value="[0-9a-f-]{36}"', content)
    assert content.startswith('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE task')


async def test_template_with_unfillable_placeholders_is_refused(manager, fake, folder):
    await begin(manager)
    with pytest.raises(ContentError) as refused:
        await manager.create_document(
            folder, "t.dita", None, reason="r", template="troubleshooting"
        )
    message = str(refused.value)
    for tag in (
        "[CURRENT_USER_FIRSTNAME]",
        "[CURRENT_USER_LASTNAME]",
        "[PRODUCT_NAME]",
    ):
        assert tag in message
    assert "template_values" in message
    assert fake.writes() == []


ALL_VALUES = {
    "[CURRENT_USER_FIRSTNAME]": "Sam",
    "[CURRENT_USER_LASTNAME]": "O'Neil & Co",
    "[PRODUCT_NAME]": "FlowMeter",
}


async def test_template_values_fill_the_rest(manager, fake, folder):
    await begin(manager)
    result = await manager.create_document(
        folder,
        "t.dita",
        None,
        reason="r",
        template="troubleshooting",
        template_values=ALL_VALUES,
    )
    content = fake.docs[result["document_id"]].content.decode()
    assert "[CURRENT_USER" not in content and "[PRODUCT_NAME]" not in content
    assert "Sam" in content and "FlowMeter" in content
    assert "O&apos;Neil &amp; Co" in content or "O'Neil &amp; Co" in content


async def test_template_values_must_match_the_open_placeholders(manager, fake, folder):
    await begin(manager)
    with pytest.raises(ContentError, match=r"\[PRODUCT_NAME\]"):
        await manager.create_document(
            folder,
            "t.dita",
            None,
            reason="r",
            template="troubleshooting",
            template_values={
                k: v for k, v in ALL_VALUES.items() if k != "[PRODUCT_NAME]"
            },
        )
    with pytest.raises(ContentError, match=r"doesn't leave.*\[RANDOM\]"):
        await manager.create_document(
            folder,
            "t.dita",
            None,
            reason="r",
            template="troubleshooting",
            template_values={**ALL_VALUES, "[RANDOM]": "7"},
        )
    with pytest.raises(ContentError, match="only go with a template"):
        await manager.create_document(
            folder, "t.dita", b"<t/>", "r", template_values={"[X]": "y"}
        )
    assert fake.writes() == []


async def test_template_or_content_not_both(manager, fake, folder):
    await begin(manager)
    with pytest.raises(ContentError, match="not both"):
        await manager.create_document(folder, "t.dita", b"<t/>", "r", template="Task")
    with pytest.raises(ContentError, match="content, or a template"):
        await manager.create_document(folder, "t.dita", None, "r")
    assert fake.writes() == []


async def test_template_content_still_passes_every_check(manager, fake, folder):
    fake.docs["tpl-task"].content = b"<task><title>&nbsp;[RANDOM]</title></task>"
    await begin(manager)
    with pytest.raises(ContentError, match="well-formed"):
        await manager.create_document(folder, "t.dita", None, "r", template="Task")
    fake.docs["tpl-task"].content = b"<task><title>[RANDOM]</title></task>"
    with pytest.raises(ContentError, match="DOCTYPE"):
        await manager.create_document(folder, "t.dita", None, "r", template="Task")
    assert fake.writes() == []


# Parsing and placeholders


def test_unknown_editing_mode_is_strictest():
    statuses, _ = parse_editor_config(
        {
            "statuses": [
                {"name": "a", "settingsMap": {"editing.max-editing-mode": "reading"}},
                {"name": "b", "displayName": "B", "settingsMap": None},
            ]
        }
    )
    assert statuses == (Status("a", "a", "viewing"), Status("b", "B", "full"))


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"statuses": None},
        {"statuses": {"draft": {}}},
        {"statuses": [{"displayName": "no name"}]},
        {"statuses": ["draft"]},
    ],
)
def test_statuses_in_an_unexpected_form_are_an_error(data):
    """Never read as "no statuses", which would skip the editing rules."""
    with pytest.raises(ValueError):
        parse_editor_config(data)


def test_no_statuses_listed_is_fine():
    assert parse_editor_config({"statuses": []}) == ((), ())


def test_template_lookup():
    config = OrgConfig(templates=())
    with pytest.raises(ContentError, match="no templates"):
        config.template("x")


def test_placeholders_and_what_the_server_fills():
    text = (
        '<t id="x-[RANDOM]" a="[FILE_UUID]">[DATE_FORMATTED_BY_MM/dd/yyyy] '
        "[CURRENT_DATETIME_FORMATTED_BY_yyyy-MM-dd HH:mm] [CUSTOM] [RANDOM] "
        "[DATE_FORMATTED_BY_QQQ]</t>"
    )
    tags = placeholders(text)
    assert tags == [
        "[RANDOM]",
        "[FILE_UUID]",
        "[DATE_FORMATTED_BY_MM/dd/yyyy]",
        "[CURRENT_DATETIME_FORMATTED_BY_yyyy-MM-dd HH:mm]",
        "[CUSTOM]",
        "[DATE_FORMATTED_BY_QQQ]",
    ]
    assert [t for t in tags if not fills(t)] == ["[CUSTOM]", "[DATE_FORMATTED_BY_QQQ]"]


def test_fill_escapes_and_keeps_file_uuid():
    when = datetime(2026, 3, 4, 15, 7, 9)
    filled, unfilled = fill_template(
        '<t a="[REQUESTED_FILE_NAME_WITHOUT_EXTENSION]">'
        "[REQUESTED_FILE_NAME_ESCAPED_WITHOUT_EXTENSION] [FILE_UUID] "
        "[DATE_FORMATTED_BY_dd.MM.yy]</t>",
        'R&D "notes" v1.2.dita',
        "me@x.com",
        when,
    )
    assert filled == (
        '<t a="R&amp;D &quot;notes&quot; v1.2">R&amp;D_&quot;notes&quot;_v1.2 '
        "[FILE_UUID] 04.03.26</t>"
    )
    assert unfilled == []


@pytest.mark.parametrize(
    "pattern,expected",
    [
        ("MM/dd/yyyy", "03/04/2026"),
        ("yyyy-MM-dd HH:mm:ss", "2026-03-04 15:07:09"),
        ("d MMM yy", "4 Mar 26"),
        ("EEEE, MMMM d", "Wednesday, March 4"),
        ("h:mm a", "3:07 PM"),
        ("yyyy'T'HH", "2026T15"),
        ("'o''clock'", "o'clock"),
        ("Q", None),
        ("", None),
    ],
)
def test_java_date(pattern, expected):
    assert java_date(pattern, datetime(2026, 3, 4, 15, 7, 9)) == expected


async def test_begin_work_warns_of_a_protected_status_heretto_doesnt_have(
    make_manager,
):
    """The built-in setups protect "published"; an organization whose
    statuses are named differently would otherwise get no protection and no
    sign of it."""
    manager = make_manager(protect={"status": ["published", "Released"]})
    work = await begin(manager)
    assert work["warnings"] == [
        "Documents with status 'Released' are protected, but Heretto has no "
        "such status, so this protects nothing; check the protected status names"
    ]
