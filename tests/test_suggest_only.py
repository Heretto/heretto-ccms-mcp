"""Suggestions-only mode (HERETTO_SUGGEST_ONLY, suggest_only in the policy
file, "Suggestions only" in the Desktop extension): every change is a tracked
change or a comment for a person to accept. It works as if every document had
Heretto's "suggesting" editing rule, and nothing can be created."""

import json

import mcp.types as types
import pytest

from heretto_ccms_mcp import server as server_module
from heretto_ccms_mcp.config import Settings, policy_config
from heretto_ccms_mcp.content import ContentError
from heretto_ccms_mcp.policy import PolicyDenied, config_from_file
from heretto_ccms_mcp.workflow import build_workflow_settings

from . import test_orgconfig, test_workflow
from .test_orgconfig import COMMENT, SUGGESTED, TOPIC, add_record, run
from .test_workflow import begin

ccms = test_workflow.ccms
clock = test_workflow.clock
fake = test_workflow.fake
folder = test_workflow.folder
make_manager = test_workflow.make_manager
state = test_workflow.state
doc_with = test_orgconfig.doc_with

REFUSED = "Suggestions-only mode is on"


@pytest.fixture
def manager(make_manager):
    return make_manager(suggest_only=True)


async def attempt(tool, manager, fake, doc, folder):
    """Each tool as an agent would use it, beyond test_orgconfig.run's."""
    if tool == "edit_tracked_element_replacement":
        op = {"op": "set_attribute", "target": "e3", "name": "audience", "value": "x"}
        return await manager.edit_document(
            doc,
            [op],
            reason="r",
            track_changes=True,
            track_attributes_as="element_replacement",
            targets=[{"handle": "e1"}],
        )
    if tool == "edit_resolve_op":
        op = {"op": "resolve_suggestion", "suggestion_id": "s1", "action": "accept"}
        return await manager.edit_document(
            doc, [op], reason="r", track_changes=True, targets=[{"handle": "e1"}]
        )
    if tool == "replace_file":
        return await manager.update_content(
            doc, b"\x89PNG", "r", file_mime="image/png", rewrite_xml=False
        )
    if tool == "upload_file":
        return await manager.create_document(
            folder, "new.png", b"\x89PNG", "r", mime_type="image/png"
        )
    if tool == "create_document":
        return await manager.create_document(
            folder,
            "new.dita",
            b'<!DOCTYPE topic PUBLIC "-//OASIS//DTD DITA Topic//EN" "topic.dtd">'
            b"<topic/>",
            "r",
        )
    if tool == "create_folder":
        return await manager.create_folder(folder, "new", "r")
    if tool == "update_metadata_status":
        return await manager.update_metadata(doc, {"status": "in_review"}, "r")
    if tool == "create_localization_job":
        return await manager.create_localization_job(doc, ["fr-fr"], "full", "", "r")
    if tool == "card_suggestions":
        return await manager.card_suggestions(doc, reason="r")
    return await run(tool, manager, fake, doc)


ALLOWED = [
    "edit_tracked",
    "edit_tracked_element_replacement",
    "edit_comment_op",
    "suggest_change",
    "add_draft_comment",
    "resolve_draft_comment",
    "add_comment",
    "add_topic_comment",
    "reply_to_comment",
    "set_comment_status",
    "checkout",
    "declare_scope",
    "card_suggestions",
]
REFUSED_TOOLS = [
    "edit_untracked",
    "edit_resolve_op",
    "update_content",
    "replace_file",
    "upload_file",
    "create_document",
    "create_folder",
    "update_metadata",
    "update_metadata_status",
    "resolve_suggestion",
    "create_localization_job",
]


@pytest.mark.parametrize("tool", ALLOWED)
async def test_suggestions_and_comments_are_allowed(
    manager, fake, doc_with, folder, tool
):
    doc = doc_with("draft")  # a status allowing full editing
    await begin(manager)
    try:
        await attempt(tool, manager, fake, doc, folder)
    except PolicyDenied as e:  # pragma: no cover - the failure being tested
        pytest.fail(f"{tool} refused in suggestions-only mode: {e}")
    except ContentError as e:
        # Resolving a draft comment that isn't there: past the check.
        assert tool == "resolve_draft_comment", e


@pytest.mark.parametrize("tool", REFUSED_TOOLS)
async def test_everything_else_is_refused_before_anything_is_sent(
    manager, fake, doc_with, folder, tool
):
    doc = doc_with("draft")
    await begin(manager)
    sent = len(fake.requests)
    with pytest.raises(PolicyDenied, match=REFUSED) as refused:
        await attempt(tool, manager, fake, doc, folder)
    assert "HERETTO_SUGGEST_ONLY" in str(refused.value)
    assert len(fake.requests) == sent  # not even a read
    assert fake.docs[doc].content == TOPIC


async def test_untracked_edit_refusal_says_to_track_changes(manager, fake, doc_with):
    doc = doc_with()
    await begin(manager)
    with pytest.raises(PolicyDenied, match="track_changes to true"):
        await run("edit_untracked", manager, fake, doc)


async def test_tracked_edit_lands_as_a_suggestion(manager, fake, doc_with):
    doc = doc_with()  # no status: only the mode applies
    await begin(manager)
    result = await run("edit_tracked", manager, fake, doc)
    assert result["status"] == "committed"
    assert b"ezd-review" in fake.docs[doc].content


async def test_archiving_our_own_comment_is_allowed(manager, fake, doc_with):
    """Archiving removes the comment's own anchor: a comment-level change."""
    doc = doc_with(content=test_orgconfig.ANCHORED)
    add_record(fake, doc)
    fake.comments[doc][0].update(id=COMMENT, user=test_workflow.ME)
    await begin(manager)
    result = await manager.set_comment_status(doc, COMMENT, "archived", "r")
    assert result["archived"] is True


async def test_archiving_a_colleagues_comment_is_refused(manager, fake, doc_with):
    """Security review M3: archiving removes a colleague's comment for good
    (the Review panel can't reopen it), so it's not a suggestion."""
    doc = doc_with(content=test_orgconfig.ANCHORED)
    add_record(fake, doc)  # Jane's
    fake.comments[doc][0]["id"] = COMMENT
    await begin(manager)
    with pytest.raises(PolicyDenied, match=REFUSED) as refused:
        await manager.set_comment_status(doc, COMMENT, "archived", "r")
    assert "jane@acme.com's comment" in str(refused.value)
    assert "resolved" in str(refused.value)
    assert fake.writes() == []
    # Resolving can be undone, so it stays allowed.
    result = await manager.set_comment_status(doc, COMMENT, "resolved", "r")
    assert result["comment_status"] == "resolved"


async def test_resolving_own_suggestion_is_refused(manager, fake, doc_with):
    doc = doc_with(content=SUGGESTED)
    await begin(manager)
    with pytest.raises(PolicyDenied, match="leave it to a reviewer"):
        await manager.resolve_suggestion(doc, test_orgconfig.OWN, True, reason="r")
    assert fake.writes() == []


async def test_status_rules_still_apply(manager, fake, doc_with):
    doc = doc_with("obsoleted")  # viewing only
    await begin(manager)
    with pytest.raises(PolicyDenied, match="in Heretto allows"):
        await run("edit_tracked", manager, fake, doc)


async def test_begin_and_current_work_say_so(manager, make_manager):
    work = await begin(manager)
    assert work["mode"].startswith(REFUSED)
    assert (await manager.current_work())["mode"].startswith(REFUSED)
    assert make_manager().settings.suggest_only is False


async def test_off_by_default(make_manager, fake, doc_with):
    manager = make_manager()
    doc = doc_with()
    work = await begin(manager)
    assert "mode" not in work
    result = await run("edit_untracked", manager, fake, doc)
    assert result["status"] == "committed"


# Publishing, through the server


async def call(name, arguments):
    handler = server_module.server.request_handlers[types.CallToolRequest]
    request = types.CallToolRequest(
        method="tools/call",
        params=types.CallToolRequestParams(name=name, arguments=arguments),
    )
    result = (await handler(request)).root
    text = result.content[0].text
    return {"error": text} if result.isError else json.loads(text)


async def test_publishing_is_refused(server, settings, api, monkeypatch, manager):
    settings.heretto_enable_tools = ",".join(sorted(server_module.PUBLISH_TOOLS))
    settings.heretto_publish_scenarios = "500009"
    monkeypatch.setattr(server_module.here, "manager", manager)
    result = await call(
        "publish",
        {"map_id": "0f8e2a10-1d2c-11f1-8000-0000000000aa", "scenario_id": 500009},
    )
    assert REFUSED in result["error"]
    assert api.requests == []


async def test_connection_block_shows_the_mode(server, monkeypatch, manager):
    monkeypatch.setattr(server_module.here, "manager", manager)
    assert server_module.connection()["suggest_only"] is True
    monkeypatch.setattr(server_module.here, "manager", None)
    assert server_module.connection()["suggest_only"] is False


# Settings


def _settings(**values):
    return Settings(
        _env_file=None,
        heretto_org="acme",
        heretto_user="a",
        heretto_api_token="t",
        **values,
    )


@pytest.mark.parametrize("value", ["true", "True", "1"])
def test_env_variable_turns_it_on(monkeypatch, value):
    monkeypatch.setenv("HERETTO_SUGGEST_ONLY", value)
    settings = Settings(
        _env_file=None, heretto_org="acme", heretto_user="a", heretto_api_token="t"
    )
    config = policy_config(settings)
    assert config.suggest_only is True
    assert build_workflow_settings(config).suggest_only is True


@pytest.mark.parametrize("value", ["", " ", "maybe"])
def test_env_variable_must_be_true_or_false(monkeypatch, value):
    from heretto_ccms_mcp.config import ConfigError, read_settings

    for name in ("ORG", "ACCOUNT", "API_TOKEN"):
        monkeypatch.setenv(f"HERETTO_{name}", "x")
    monkeypatch.setenv("HERETTO_SUGGEST_ONLY", value)
    monkeypatch.setenv("HERETTO_ENV_FILE", "")
    monkeypatch.setenv("HOME", "/nonexistent")
    with pytest.raises(ConfigError, match="suggest_only"):
        read_settings()


def test_off_unless_set():
    assert policy_config(_settings()).suggest_only is False
    assert policy_config(_settings(heretto_suggest_only=False)).suggest_only is False


def test_policy_file_key(tmp_path):
    path = tmp_path / "policy.toml"
    path.write_text('version = 1\naccess = "write"\nsuggest_only = true\n')
    assert config_from_file(str(path)).suggest_only is True
    config = policy_config(_settings(heretto_policy_file=str(path)))
    assert config.suggest_only is True


def test_env_variable_combines_with_a_policy_file(tmp_path):
    """Either turns it on; false in one can't turn off the other's true."""
    path = tmp_path / "policy.toml"
    path.write_text('version = 1\naccess = "write"\n')
    on = policy_config(
        _settings(heretto_policy_file=str(path), heretto_suggest_only=True)
    )
    assert on.suggest_only is True
    path.write_text('version = 1\naccess = "write"\nsuggest_only = true\n')
    still = policy_config(
        _settings(heretto_policy_file=str(path), heretto_suggest_only=False)
    )
    assert still.suggest_only is True
