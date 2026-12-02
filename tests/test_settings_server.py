"""The settings page from the server: the panel that opens it, applying saved
settings, and repair mode (only the settings tools while the settings can't be
used)."""

import hashlib
from types import SimpleNamespace

import pytest

from tests.test_server import call_tool


@pytest.fixture
def apps(server, monkeypatch):
    monkeypatch.setattr(server, "_client_shows_apps", lambda: True)
    monkeypatch.setattr(server, "repair_problem", None)
    monkeypatch.setattr(server, "refused_token", None)
    monkeypatch.setattr(server, "reload_pending", False)
    return server


async def names(server):
    return {t.name for t in await server.handle_list_tools()}


async def test_without_apps_the_model_is_told_to_use_the_terminal(server, monkeypatch):
    monkeypatch.setattr(server, "repair_problem", None)
    result = await call_tool(server, "open_settings", {})
    text = result.content[0].text
    assert "heretto-ccms-mcp configure" in text
    assert "http" not in text
    assert "settings_open" not in await names(server)


async def test_the_panel_gets_the_page_and_the_model_never_does(apps, monkeypatch):
    result = await call_tool(apps, "open_settings", {})
    assert "panel is showing" in result.content[0].text
    assert "127.0.0.1" not in result.content[0].text
    assert result.structuredContent == {"problem": None}
    assert "settings_open" in await names(apps)
    page = await call_tool(apps, "settings_open", {})
    try:
        url = page.structuredContent["url"] if page.structuredContent else None
        url = url or __import__("json").loads(page.content[0].text)["url"]
        assert url.startswith("http://127.0.0.1:") and "?k=" in url
        first = apps.settings_page
        # Each opening is a fresh page: the old address stops working.
        await call_tool(apps, "settings_open", {})
        assert first.closed or first is not apps.settings_page
    finally:
        await apps.settings_page.stop()
        monkeypatch.setattr(apps, "settings_page", None)


async def test_settings_open_follows_the_open_settings_switch(apps, settings):
    settings.heretto_disable_tools = "open_settings"
    assert not {"open_settings", "settings_open"} & await names(apps)


# Repair mode


async def test_repair_mode_offers_only_the_settings(apps, monkeypatch):
    monkeypatch.setattr(apps, "repair_problem", "HERETTO_ORG is missing")
    assert await names(apps) == {"open_settings", "settings_open"}
    result = await call_tool(apps, "search", {"query": "x", "folder": "dev"})
    assert result.isError
    assert "open_settings" in result.content[0].text
    assert "HERETTO_ORG is missing" in result.content[0].text
    shown = await call_tool(apps, "open_settings", {})
    assert shown.structuredContent == {"problem": "HERETTO_ORG is missing"}


# Applying saved settings


async def test_saved_settings_apply_at_once(apps, monkeypatch):
    new_client = SimpleNamespace(aclose=None)
    calls = []

    async def initialize():
        calls.append(1)
        monkeypatch.setattr(apps, "client", new_client)

    monkeypatch.setattr(apps, "initialize", initialize)
    monkeypatch.setattr(apps, "manager", None)
    old = apps.client

    async def closed():
        calls.append("closed")

    monkeypatch.setattr(old, "aclose", closed)
    message = await apps._settings_saved()
    assert message.startswith("Saved and applied")
    assert apps.client is new_client and calls == [1, "closed"]


async def test_unusable_settings_keep_the_old_ones(apps, monkeypatch):
    async def initialize():
        raise ValueError("HERETTO_WRITE_BRANCHES: Invalid place 'x:big'")

    monkeypatch.setattr(apps, "initialize", initialize)
    monkeypatch.setattr(apps, "manager", None)
    old = apps.client
    message = await apps._settings_saved()
    assert "keeps working with the earlier settings" in message
    assert apps.client is old and apps.repair_problem is None


async def test_settings_saved_during_work_apply_after_it(apps, monkeypatch):
    from contextlib import asynccontextmanager

    from heretto_ccms_mcp.workflow import WorkError

    class Busy:
        _work = {"id": "w"}

        @asynccontextmanager
        async def idle(self, refusal):
            raise WorkError(refusal)
            yield

    monkeypatch.setattr(apps, "manager", Busy())
    message = await apps._settings_saved()
    assert "once that work is finished" in message
    assert apps.reload_pending is True


async def test_a_refused_token_is_never_tried_again(apps, monkeypatch):
    token = "same-old-token"
    monkeypatch.setattr(
        apps, "refused_token", hashlib.sha256(token.encode()).hexdigest()
    )
    monkeypatch.setattr(apps, "get_settings", lambda: SimpleNamespace(api_token=token))

    async def initialize():  # pragma: no cover - the failure being tested
        raise AssertionError("signed in again with a refused token")

    monkeypatch.setattr(apps, "initialize", initialize)
    monkeypatch.setattr(apps, "manager", None)
    message = await apps._settings_saved()
    assert "won't try it again" in message
