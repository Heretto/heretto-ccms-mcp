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

    monkeypatch.setattr(server.client, "policy", Policy())  # read only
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
    result = await call_tool(server, "analyze_impact", {})
    assert result.isError
    assert "HERETTO_ENABLE_TOOLS" in result.content[0].text
    assert "Missing required" not in result.content[0].text


async def test_list_and_resume_work_are_on_by_default(server):
    names = await listed(server)
    assert {"list_work", "resume_work"} <= names
    assert "suspend_work" not in names
