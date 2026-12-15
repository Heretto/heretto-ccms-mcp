"""Turning tools off, and beta tools on, by tool name."""

import pytest

from tests.test_server import call_tool


async def listed(server):
    return {t.name for t in await server.handle_list_tools()}


async def test_disabled_tools_are_not_listed(server, settings):
    settings.heretto_disable_tools = "edit_document, suggest_change"
    names = await listed(server)
    assert not names & {"edit_document", "suggest_change"}
    assert "read_document" in names


async def test_disabled_tools_are_refused(server, settings):
    settings.heretto_disable_tools = "search"
    result = await call_tool(server, "search", {"query": "x"})
    assert result.isError
    assert "turned off" in result.content[0].text


async def test_beta_tools_are_off_by_default(server, monkeypatch):
    monkeypatch.setattr(server, "BETA_TOOLS", {"search"})
    assert "search" not in await listed(server)
    result = await call_tool(server, "search", {"query": "x"})
    assert result.isError
    assert "HERETTO_ENABLE_TOOLS" in result.content[0].text


async def test_enabled_beta_tools_are_listed(server, settings, monkeypatch):
    monkeypatch.setattr(server, "BETA_TOOLS", {"search"})
    settings.heretto_enable_tools = "search"
    assert "search" in await listed(server)


async def test_disable_wins_over_enable(server, settings, monkeypatch):
    monkeypatch.setattr(server, "BETA_TOOLS", {"search"})
    settings.heretto_enable_tools = "search"
    settings.heretto_disable_tools = "search"
    assert "search" not in await listed(server)


async def test_switches_do_not_bypass_the_policy(server, settings, monkeypatch):
    from heretto_ccms_mcp.policy import Policy

    monkeypatch.setattr(server.here.client, "policy", Policy())  # read only
    settings.heretto_enable_tools = "edit_document"
    assert "edit_document" not in await listed(server)


@pytest.mark.parametrize("variable", ["heretto_enable_tools", "heretto_disable_tools"])
async def test_unknown_tool_names_are_refused(server, settings, variable):
    setattr(settings, variable, "serch")
    with pytest.raises(ValueError, match="serch"):
        server.check_tool_switches(settings)


@pytest.mark.parametrize("variable", ["heretto_enable_tools", "heretto_disable_tools"])
def test_set_but_empty_is_refused(settings, variable):
    from heretto_ccms_mcp import server

    setattr(settings, variable, " , ")
    with pytest.raises(ValueError, match="empty"):
        server.check_tool_switches(settings)


# Switched-off tools can't be reached another way


async def test_hidden_tools_answer_before_checking_arguments(server):
    result = await call_tool(server, "publish", {})
    assert result.isError
    assert "HERETTO_ENABLE_TOOLS" in result.content[0].text
    assert "Missing required" not in result.content[0].text


async def test_list_suspend_and_resume_work_are_on_by_default(server):
    names = await listed(server)
    assert {"list_work", "suspend_work", "resume_work"} <= names


# Review tools are part of writing, not beta: on wherever changes are allowed.
REVIEW_TOOLS = {
    "suggest_change",
    "add_comment",
    "reply_to_comment",
    "set_comment_status",
    "card_suggestions",
    "add_draft_comment",
    "resolve_draft_comment",
    "resolve_suggestion",
    "suspend_work",
    "analyze_impact",
}


async def test_review_tools_are_on_without_enable_tools(server, settings):
    assert settings.heretto_enable_tools is None
    assert REVIEW_TOOLS <= await listed(server)


async def test_review_tools_can_still_be_turned_off(server, settings):
    settings.heretto_disable_tools = "resolve_suggestion"
    names = await listed(server)
    assert "resolve_suggestion" not in names
    assert "suggest_change" in names


def test_only_outward_or_experimental_tools_stay_beta(server):
    assert not server.BETA_TOOLS & REVIEW_TOOLS
    assert {
        "add_topic_comment",
        "create_localization_job",
        "publish",
    } <= server.BETA_TOOLS


def test_every_tool_says_whether_it_only_reads():
    """Apps (Claude's connector permissions) treat read-only tools as safe."""
    from heretto_ccms_mcp import server

    hints = {t.name: t.annotations.readOnlyHint for t in server.TOOLS}
    assert None not in hints.values()
    for name in ("search", "read_document", "list_comments", "current_work"):
        assert hints[name] is True, name
    for name in (
        "edit_document",
        "create_document",
        "set_comment_status",
        "begin_work",
        "card_suggestions",
        "access_save",
        "publish",
    ):
        assert hints[name] is False, name


def test_write_tools_say_they_need_a_unit_of_work():
    """Smaller models skip the server instructions: each write tool says it."""
    from heretto_ccms_mcp import server

    own = {"begin_work", "finish_work", "suspend_work", "resume_work"}
    for tool in server.TOOLS:
        needs = "Needs an active unit of work: call begin_work first" in (
            tool.description
        )
        writes = not tool.annotations.readOnlyHint
        expected = writes and tool.name not in own | {"access_save", "publish"}
        assert needs == expected, tool.name
