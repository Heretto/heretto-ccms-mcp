"""The settings page from the server: the panel that opens it, applying saved
settings, and repair mode (only the settings tools while the settings can't be
used)."""

from types import SimpleNamespace

import pytest

from tests.test_server import call_tool


@pytest.fixture
def apps(server, monkeypatch):
    monkeypatch.setattr(server, "_client_shows_apps", lambda: True)
    monkeypatch.setattr(server.here, "repair_problem", None)
    monkeypatch.setattr(server.here, "reload_pending", False)
    monkeypatch.setattr(server.here, "saved_meanwhile", None)
    monkeypatch.setattr(server.here, "settings_seen", server.here.settings_seen)
    return server


async def names(server):
    return {t.name for t in await server.handle_list_tools()}


async def test_without_apps_the_model_is_told_to_use_the_terminal(server, monkeypatch):
    monkeypatch.setattr(server.here, "repair_problem", None)
    result = await call_tool(server, "open_settings", {})
    text = result.content[0].text
    assert "heretto-ccms-mcp configure" in text
    assert "http" not in text
    assert "settings_open" not in await names(server)


async def test_the_terminal_command_edits_the_servers_own_file(
    server, monkeypatch, tmp_path
):
    """Without the panel, the model gets the exact command: this install's
    program, and --env-file when the server reads a named settings file."""
    monkeypatch.setattr(server.here, "repair_problem", None)
    named = tmp_path / "my settings.env"
    monkeypatch.setenv("HERETTO_ENV_FILE", str(named))
    text = (await call_tool(server, "open_settings", {})).content[0].text
    assert "configure --env-file" in text
    assert str(named) in text
    monkeypatch.delenv("HERETTO_ENV_FILE")
    text = (await call_tool(server, "open_settings", {})).content[0].text
    assert "--env-file" not in text


async def test_the_server_opens_the_page_and_no_one_gets_its_address(apps, monkeypatch):
    opened = []
    monkeypatch.setattr(
        apps, "_open_in_browser", lambda url: opened.append(url) or True
    )
    result = await call_tool(apps, "open_settings", {})
    assert "panel is showing" in result.content[0].text
    assert "127.0.0.1" not in result.content[0].text
    assert result.structuredContent == {"problem": None}
    assert "settings_open" in await names(apps)
    page = await call_tool(apps, "settings_open", {})
    try:
        # The address went to the browser only, never into the tool result.
        assert "127.0.0.1" not in page.content[0].text
        assert '"opened": true' in page.content[0].text
        assert opened and opened[0].startswith("http://127.0.0.1:")
        first = apps.here.settings_page
        await call_tool(apps, "settings_open", {})
        assert first.closed  # each opening is a fresh page
    finally:
        await apps.here.settings_page.stop()
        monkeypatch.setattr(apps.here, "settings_page", None)


async def test_without_a_browser_the_page_is_closed_again(apps, monkeypatch):
    monkeypatch.setattr(apps, "_open_in_browser", lambda url: False)
    page = await call_tool(apps, "settings_open", {})
    assert "configure" in page.content[0].text
    assert apps.here.settings_page.closed
    monkeypatch.setattr(apps.here, "settings_page", None)


async def test_settings_tools_work_whatever_the_policy(apps, client, monkeypatch):
    from heretto_ccms_mcp.policy import Access, Policy

    monkeypatch.setattr(client, "policy", Policy(access=Access.NONE))
    assert "open_settings" in await names(apps)


async def test_settings_open_follows_the_open_settings_switch(apps, settings):
    settings.heretto_disable_tools = "open_settings"
    assert not {"open_settings", "settings_open"} & await names(apps)


# Repair mode


async def test_repair_mode_offers_only_the_settings(apps, monkeypatch):
    monkeypatch.setattr(apps.here, "repair_problem", "HERETTO_ORG is missing")
    assert await names(apps) == {"open_settings", "settings_open"}
    result = await call_tool(apps, "search", {"query": "x", "folder": "dev"})
    assert result.isError
    assert "open_settings" in result.content[0].text
    assert "HERETTO_ORG is missing" in result.content[0].text
    shown = await call_tool(apps, "open_settings", {})
    assert shown.structuredContent == {"problem": "HERETTO_ORG is missing"}


# Applying saved settings


async def test_saved_settings_apply_at_once(apps, monkeypatch):
    new_client = SimpleNamespace()
    closed = []

    async def build():
        return ("settings", new_client, None, "top", None)

    applied = []
    monkeypatch.setattr(apps, "_build", build)
    monkeypatch.setattr(apps, "_apply", lambda state: applied.append(state))
    monkeypatch.setattr(apps.here, "manager", None)

    async def close_later(old, delay=60):
        closed.append(old)

    monkeypatch.setattr(apps, "_close_later", close_later)
    old = apps.here.client
    message = await apps._settings_saved()
    assert message.startswith("Saved and applied")
    assert applied and applied[0][1] is new_client
    import asyncio

    await asyncio.sleep(0)
    assert closed == [old]  # the old client is closed after calls finish


async def test_unusable_settings_keep_the_old_ones(apps, monkeypatch):
    async def build():
        raise ValueError("HERETTO_WRITE_BRANCHES: Invalid place 'x:big'")

    monkeypatch.setattr(apps, "_build", build)
    monkeypatch.setattr(apps.here, "manager", None)
    old = apps.here.client
    message = await apps._settings_saved()
    assert "keeps working with the earlier settings" in message
    assert apps.here.client is old and apps.here.repair_problem is None


async def test_settings_saved_during_work_apply_after_it(apps, monkeypatch):
    _busy(monkeypatch, apps)
    monkeypatch.setattr(apps.here, "access_picks", None)
    _limits(apps, monkeypatch, apps.here.ceiling)
    message = await apps._settings_saved()
    assert "waits until that work is finished" in message
    assert apps.here.reload_pending is True


async def test_another_sessions_work_doesnt_delay_the_settings(apps, monkeypatch):
    idle = SimpleNamespace(_work=None, state=SimpleNamespace(locks={}))
    monkeypatch.setattr(apps.here, "manager", idle)

    async def build():
        raise ValueError("stop here")

    monkeypatch.setattr(apps, "_build", build)
    message = await apps._settings_saved()
    assert "can't use these settings yet" in message  # tried now, not deferred


async def test_a_refused_token_is_never_sent_again(settings, api):
    """Heretto locks the account after 5 refusals: once refused, no process
    sends the same address, account and token for 40 minutes."""
    import httpx

    from heretto_ccms_mcp.client import CredentialsRefused, HerettoCCMSClient

    api.add("GET", "/ezdnxtgen/api/version-info", 401)

    def client():
        http = httpx.AsyncClient(transport=httpx.MockTransport(api.handler))
        return HerettoCCMSClient(settings, http_client=http)

    with pytest.raises(CredentialsRefused):
        await client().check_version()
    sent = len(api.requests)
    with pytest.raises(CredentialsRefused, match="less than 40 minutes ago"):
        await client().check_version()  # a new client, as after a reload
    assert len(api.requests) == sent
    settings.heretto_api_token = __import__("pydantic").SecretStr("a-new-token")
    with pytest.raises(CredentialsRefused, match="HTTP 401"):
        await client().check_version()  # a new token is tried
    assert len(api.requests) == sent + 1


def test_state_errors_start_repair_mode(apps):
    """A corrupt journal or an unreadable access choice raises StateError (a
    RuntimeError). It used to count as Heretto being out of reach, so every
    tool listing failed again instead of offering the settings."""
    from heretto_ccms_mcp.state import StateError

    assert apps._is_settings_problem(StateError("Agent journal x is corrupt"))


async def test_a_corrupt_journal_at_startup_starts_repair_mode(apps, monkeypatch):
    import contextlib

    from heretto_ccms_mcp.state import StateError

    async def initialize():
        if apps.here.repair_problem is None:  # as the real one: once in repair mode
            raise StateError("Agent journal x is corrupt (bad JSON)")

    @contextlib.asynccontextmanager
    async def stdio_server():
        yield (None, None)

    async def run(*args, **kwargs):
        pass

    monkeypatch.setattr(apps, "initialize", initialize)
    monkeypatch.setattr(apps.mcp.server.stdio, "stdio_server", stdio_server)
    monkeypatch.setattr(apps.server, "run", run)
    monkeypatch.setattr(apps.here, "client", None)
    await apps.main()
    assert apps.here.repair_problem == "Agent journal x is corrupt (bad JSON)"
    assert await names(apps) == {"open_settings", "settings_open"}


@pytest.mark.parametrize("console", ["lynx", "w3m", "www-browser"])
def test_a_console_browser_is_never_opened(apps, monkeypatch, console):
    """Security review L6: on Linux with TERM and no display, webbrowser picks
    a text browser, which would run on the server's stdin and stdout (the MCP
    connection). The user gets the terminal command instead."""
    import webbrowser

    started = []

    browser = webbrowser.GenericBrowser(console)
    monkeypatch.setattr(browser, "open", lambda url, *a, **k: started.append(url))
    monkeypatch.setattr(webbrowser, "get", lambda *a: browser)
    assert apps._open_in_browser("http://127.0.0.1:1/#k=x") is False
    assert started == []


def test_a_graphical_browser_is_opened(apps, monkeypatch):
    import webbrowser

    started = []
    browser = webbrowser.BackgroundBrowser("xdg-open")  # a GUI launcher
    monkeypatch.setattr(browser, "open", lambda url, *a, **k: started.append(url) or 1)
    monkeypatch.setattr(webbrowser, "get", lambda *a: browser)
    assert apps._open_in_browser("http://127.0.0.1:1/#k=x") is True
    assert started == ["http://127.0.0.1:1/#k=x"]


def test_no_browser_at_all_is_not_opened(apps, monkeypatch):
    import webbrowser

    def none(*a):
        raise webbrowser.Error("could not locate runnable browser")

    monkeypatch.setattr(webbrowser, "get", none)
    assert apps._open_in_browser("http://127.0.0.1:1/#k=x") is False


def test_transient_errors_dont_start_repair_mode(apps):
    import httpx

    assert apps._is_settings_problem(ValueError("bad setting"))
    assert not apps._is_settings_problem(httpx.ConnectError("down"))
    response = httpx.Response(503, request=httpx.Request("GET", "https://x"))
    assert not apps._is_settings_problem(
        httpx.HTTPStatusError("busy", request=response.request, response=response)
    )


# Settings saved while work is open: what they take away applies at once


def _busy(monkeypatch, apps, rules=None):
    from heretto_ccms_mcp.workflow import LockSettings, WorkflowSettings

    lock = LockSettings(
        hold="change", when_locked="ask", when_collaborative="ask", wait_timeout=60
    )
    busy = SimpleNamespace(
        _work={"id": "w"},
        state=SimpleNamespace(locks={}),
        settings=rules
        or WorkflowSettings(
            locking=lock,
            work_type_locking={},
            work_types={},
            allowed_metadata={},
            protected={},
        ),
        own_statuses=frozenset({"draft"}),
        own_statuses_default=frozenset({"draft"}),
    )
    monkeypatch.setattr(apps.here, "manager", busy)
    from heretto_ccms_mcp.policy import Access, Policy

    writable = Policy(access=Access.WRITE, default_access=Access.WRITE)
    monkeypatch.setattr(apps.here, "ceiling", writable)
    monkeypatch.setattr(apps.here.client, "policy", writable)
    return busy


def _limits(apps, monkeypatch, policy, **rules):
    from dataclasses import replace

    async def saved_limits():
        return apps.here.settings, policy, replace(apps.here.manager.settings, **rules)

    monkeypatch.setattr(apps, "_saved_limits", saved_limits)


async def test_narrower_settings_apply_during_work(apps, monkeypatch):
    from heretto_ccms_mcp.policy import Access, Policy

    _busy(monkeypatch, apps)
    monkeypatch.setattr(apps.here, "access_picks", None)
    _limits(apps, monkeypatch, Policy(access=Access.READ, default_access=Access.READ))
    assert apps.here.client.policy.possible("update_metadata")
    message = await apps._settings_saved()
    assert "take away applies now" in message
    assert not apps.here.client.policy.possible("update_metadata")  # read only at once
    assert apps.here.reload_pending is True  # the rest once the work ends


async def test_wider_settings_wait_for_the_work(apps, monkeypatch):
    from heretto_ccms_mcp.policy import Access, Policy

    _busy(monkeypatch, apps)
    monkeypatch.setattr(apps.here, "access_picks", None)
    narrowed = Policy(access=Access.READ, default_access=Access.READ)
    monkeypatch.setattr(apps.here, "ceiling", narrowed)
    apps.here.client.policy = narrowed
    _limits(apps, monkeypatch, Policy(access=Access.WRITE, default_access=Access.WRITE))
    await apps._settings_saved()
    assert not apps.here.client.policy.possible("update_metadata")
    assert apps.here.reload_pending is True


async def test_suggestions_only_applies_during_work(apps, monkeypatch):
    busy = _busy(monkeypatch, apps)
    monkeypatch.setattr(apps.here, "access_picks", None)
    _limits(
        apps,
        monkeypatch,
        apps.here.ceiling,
        suggest_only=True,
        protected={"status": frozenset({"approved"})},
    )
    await apps._settings_saved()
    assert busy.settings.suggest_only is True
    assert busy.settings.protected == {"status": frozenset({"approved"})}


async def test_settings_that_cant_be_used_during_work_change_nothing(apps, monkeypatch):
    _busy(monkeypatch, apps)
    before = apps.here.client.policy

    async def saved_limits():
        raise ValueError("HERETTO_ACCESS: Invalid access level 'lots'")

    monkeypatch.setattr(apps, "_saved_limits", saved_limits)
    message = await apps._settings_saved()
    assert "can't use these settings yet" in message
    assert apps.here.client.policy is before


def test_stricter_workflow_rules():
    from heretto_ccms_mcp.workflow import LockSettings, WorkflowSettings, stricter

    lock = LockSettings(
        hold="change", when_locked="ask", when_collaborative="ask", wait_timeout=60
    )

    def rules(**kw):
        return WorkflowSettings(
            locking=lock,
            work_type_locking={},
            work_types={},
            **{"allowed_metadata": {}, "protected": {}, **kw},
        )

    a = rules(
        allowed_metadata={"status": frozenset({"draft", "in review"})},
        protected={"status": frozenset({"approved"})},
        own_statuses=frozenset({"draft", "wip"}),
    )
    b = rules(
        allowed_metadata={"status": frozenset({"draft"}), "audience": frozenset({"x"})},
        protected={"status": frozenset({"published"})},
        suggest_only=True,
        own_statuses=frozenset({"draft"}),
    )
    both = stricter(a, b)
    assert both.allowed_metadata == {
        "status": frozenset({"draft"}),
        "audience": frozenset({"x"}),
    }
    assert both.protected == {"status": frozenset({"approved", "published"})}
    assert both.suggest_only is True
    assert both.own_statuses == frozenset({"draft"})


async def test_other_sessions_pick_up_saved_settings(apps, monkeypatch):
    """Claude Desktop runs a session for chat and others for Cowork and Code;
    the settings page saves in one of them. The others notice at their next
    call."""
    saved = []

    async def settings_saved():
        saved.append(True)
        apps.here.settings_seen = ("new",)
        return "Saved and applied"

    monkeypatch.setattr(apps, "_settings_saved", settings_saved)
    monkeypatch.setattr(apps.here, "settings_seen", ("old",))
    monkeypatch.setattr(apps, "_settings_signature", lambda: ("new",))
    await call_tool(apps, "list_work", {})
    await call_tool(apps, "list_work", {})
    assert saved == [True]  # once, not at every call


async def test_a_session_in_repair_mode_picks_up_fixed_settings(apps, monkeypatch):
    monkeypatch.setattr(apps.here, "repair_problem", "HERETTO_ORG is missing")
    monkeypatch.setattr(apps.here, "settings_seen", ("old",))
    monkeypatch.setattr(apps, "_settings_signature", lambda: ("new",))

    async def settings_saved():
        apps.here.repair_problem = None
        apps.here.settings_seen = ("new",)
        return "Saved and applied"

    monkeypatch.setattr(apps, "_settings_saved", settings_saved)
    result = await call_tool(apps, "list_work", {})
    assert "open_settings" not in result.content[0].text  # out of repair mode


async def test_without_apps_choose_access_points_to_the_settings_page(
    server, monkeypatch
):
    """In Claude Code there's no picker: the model gets the command that
    opens the settings page instead (IDV-1168 trial)."""
    monkeypatch.setattr(server.here, "repair_problem", None)
    monkeypatch.setattr(server, "_client_shows_apps", lambda: False)
    text = (await call_tool(server, "choose_access", {})).content[0].text
    assert "heretto-ccms-mcp configure" in text
