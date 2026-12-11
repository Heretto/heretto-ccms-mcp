"""The access picker: an MCP App that lets the user narrow where the agent works."""

import json

import pytest

from heretto_ccms_mcp.policy import Access, Policy, Scope
from tests.test_server import call_tool
from tests.test_workflow import with_statuses

SANDBOX = ("dev", "docs", "documents", "sandbox")
BRANCHES_XML = """<branches>
<branch name="dev"><repository name="docs"/><repository name="other"/></branch>
<branch name="main"><repository name="docs"/></branch>
</branches>"""
SEARCH_PATH = "/ezdnxtgen/api/search"
URI = "/db/organizations/test-org/repositories/"


def ceiling_policy():
    """Read only the dev branch; change only the sandbox."""
    return Policy(
        access=Access.WRITE,
        default_access=Access.NONE,
        scopes=(Scope(("dev",), Access.READ), Scope(SANDBOX, Access.WRITE)),
    )


@pytest.fixture
def picker(server, settings, client, monkeypatch, tmp_path, api):
    settings.heretto_state_dir = str(tmp_path / "state")
    client.policy = ceiling_policy()
    monkeypatch.setattr(server.here, "ceiling", client.policy)
    monkeypatch.setattr(server.here, "access_picks", None)
    monkeypatch.setattr(server.here, "picks_seen", None)
    monkeypatch.setattr(server, "_client_shows_apps", lambda: True)
    api.add("GET", "/rest/branches/", text=BRANCHES_XML)
    return server


async def listed(server):
    return {t.name: t for t in await server.handle_list_tools()}


async def test_picker_tools_are_offered_only_to_clients_that_show_apps(
    server, monkeypatch
):
    monkeypatch.setattr(server, "_client_shows_apps", lambda: False)
    tools = await listed(server)
    assert "choose_access" in tools
    assert not set(tools) & server.APP_TOOLS
    monkeypatch.setattr(server, "_client_shows_apps", lambda: True)
    tools = await listed(server)
    assert server.APP_TOOLS <= set(tools)
    for name in server.APP_TOOLS:
        assert tools[name].meta["ui"]["visibility"] == ["app"]
    assert tools["choose_access"].meta["ui"]["resourceUri"] == server.ACCESS_PICKER_URI


@pytest.mark.parametrize("name", ["access_save", "access_find_folders"])
async def test_picker_tools_are_refused_without_apps(picker, monkeypatch, name):
    monkeypatch.setattr(picker, "_client_shows_apps", lambda: False)
    args = {"reset": True} if name == "access_save" else {"within": "dev", "query": "x"}
    result = await call_tool(picker, name, args)
    assert result.isError
    assert "access picker" in result.content[0].text


async def test_choose_access_without_apps_describes_access(picker, monkeypatch):
    monkeypatch.setattr(picker, "_client_shows_apps", lambda: False)
    result = await call_tool(picker, "choose_access", {})
    assert not result.isError
    assert (
        "Read only in dev; change only in dev/docs/documents/sandbox"
        in result.content[0].text
    )
    assert result.structuredContent is None


async def test_choose_access_gives_the_page_what_the_settings_allow(picker):
    result = await call_tool(picker, "choose_access", {})
    data = result.structuredContent
    assert data["branches"] == [
        {
            "name": "dev",
            "can_change": False,
            "max_level": "view",
            "may_create": False,
            "repositories": [
                {
                    "name": "docs",
                    "can_change": False,
                    "max_level": "view",
                    "may_create": False,
                },
                {
                    "name": "other",
                    "can_change": False,
                    "max_level": "view",
                    "may_create": False,
                },
            ],
        }
    ]
    assert data["allowed"]["change"] == {
        "everywhere": False,
        "only": ["dev/docs/documents/sandbox"],
        "except": [],
    }
    assert data["can_change"] is True
    assert data["picks"] is None


async def save(server, **args):
    result = await call_tool(server, "access_save", args)
    return result


async def test_saving_narrows_the_policy_and_persists(picker, client, settings):
    result = await save(
        picker,
        read_everywhere=False,
        locations=[{"path": "dev/docs/documents", "level": "read"}],
    )
    assert not result.isError, result.content[0].text
    assert not client.policy.can_read(("dev", "other", "x.dita"))
    assert client.policy.can_read(SANDBOX + ("a.dita",))
    assert not client.policy.possible("update_document_content")
    saved = list(
        (settings and __import__("pathlib").Path(settings.heretto_state_dir)).glob(
            "*.access.json"
        )
    )
    assert len(saved) == 1
    assert json.loads(saved[0].read_text())["locations"] == [
        {"path": "dev/docs/documents", "level": "read", "create": False}
    ]


async def test_saving_more_than_the_settings_allow_is_refused(picker, client):
    before = client.policy
    result = await save(
        picker,
        read_everywhere=True,
        locations=[{"path": "dev/docs", "level": "change"}],
    )
    assert result.isError
    assert "don't allow changes in dev/docs" in result.content[0].text
    assert client.policy is before


async def test_saved_choice_is_shown_with_what_may_change(picker):
    await save(
        picker,
        read_everywhere=True,
        locations=[{"path": "dev/docs/documents/sandbox", "level": "change"}],
    )
    data = (await call_tool(picker, "choose_access", {})).structuredContent
    assert data["picks"]["locations"] == [
        {
            "path": "dev/docs/documents/sandbox",
            "level": "edit",
            "create": True,
            "can_change": True,
            "max_level": "edit",
            "may_create": True,
        }
    ]


async def test_picker_tools_follow_the_choose_access_switch(picker, settings):
    settings.heretto_disable_tools = "choose_access"
    assert not set(await listed(picker)) & {"access_find_folders", "access_save"}
    result = await save(picker, reset=True)
    assert result.isError


async def test_reset_restores_what_the_settings_allow(picker, client):
    await save(picker, read_everywhere=True, locations=[])
    assert not client.policy.possible("update_document_content")
    result = await save(picker, reset=True)
    assert not result.isError
    assert client.policy is picker.here.ceiling


def _session(client, settings):
    """A work manager over this test's state folder, as a server process has."""
    from heretto_ccms_mcp.state import AgentState, account_key
    from heretto_ccms_mcp.workflow import WorkManager, build_workflow_settings

    state = AgentState(
        settings.heretto_state_dir,
        account_key(settings.base_url, settings.auth_account),
    )
    return WorkManager(
        client, build_workflow_settings(with_statuses()), state, "bot"
    )


@pytest.mark.parametrize("who", ["this", "other"])
async def test_access_cannot_change_while_work_is_open(
    picker, monkeypatch, client, settings, api, who
):
    from tests.fake_heretto import STATUSES

    # begin_work reads the organization's statuses.
    api.add(
        "GET",
        "/ezdnxtgen/api/config/editor-config",
        json={
            "statuses": STATUSES,
            "statusByName": {s["name"]: s for s in STATUSES},
            "contentTypes": [],
            "contentTypesByName": {},
        },
    )
    api.add(
        "GET",
        "/ezdnxtgen/api/config/create-files-config",
        json={"templates": [], "customReplaceableTags": {"tags": []}},
    )
    here, there = _session(client, settings), _session(client, settings)
    monkeypatch.setattr(picker.here, "manager", here)
    await (here if who == "this" else there).begin_work(title="Edit", intent="x")
    result = await save(picker, reset=True)
    assert result.isError
    expected = "finish or pause" if who == "this" else "Another Claude session"
    assert expected in result.content[0].text
    assert not here.state.holds_lock or who == "this"


async def test_a_choice_saved_by_the_other_session_applies_here(
    picker, client, settings
):
    from heretto_ccms_mcp.access import parse_picks, picks_file, save_picks
    from heretto_ccms_mcp.state import account_key

    path = picks_file(
        settings.heretto_state_dir,
        account_key(settings.base_url, settings.auth_account),
    )
    chosen = {
        "read_everywhere": False,
        "locations": [{"path": "dev/docs/documents/sandbox", "level": "read"}],
    }
    save_picks(path, parse_picks(chosen, settings.heretto_org))
    await call_tool(picker, "choose_access", {})
    assert not client.policy.can_read(("dev", "other", "x.dita"))
    assert not client.policy.possible("update_document_content")
    assert picker.here.access_picks is not None

    save_picks(path, None)  # the other session goes back to the settings
    await call_tool(picker, "choose_access", {})
    assert client.policy.can_read(("dev", "other", "x.dita"))
    assert picker.here.access_picks is None


async def test_an_unreadable_choice_from_the_other_session_refuses_calls(
    picker, settings
):
    from heretto_ccms_mcp.access import picks_file
    from heretto_ccms_mcp.state import account_key

    path = picks_file(
        settings.heretto_state_dir,
        account_key(settings.base_url, settings.auth_account),
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json")
    result = await call_tool(picker, "choose_access", {})
    assert result.isError
    assert "Delete the file" in result.content[0].text


async def test_find_folders_returns_only_readable_folders_inside(picker, api):
    api.add(
        "POST",
        SEARCH_PATH,
        json={
            "hits": [
                {"fileEntity": {"URI": URI + "dev/docs/documents/sandbox"}},
                {"fileEntity": {"URI": URI + "main/docs/documents/sandbox"}},
                {"fileEntity": {"URI": "/elsewhere"}},
            ]
        },
    )
    result = await call_tool(
        picker, "access_find_folders", {"within": "dev/docs", "query": "sandbox"}
    )
    assert json.loads(result.content[0].text) == {
        "folders": [
            {
                "path": "dev/docs/documents/sandbox",
                "can_change": True,
                "max_level": "edit",
                "may_create": True,
            }
        ]
    }
    sent = json.loads(api.last.content)
    assert sent["searchResultType"] == "FOLDERS_ONLY"
    assert sent["foldersToSearch"] == {URI + "dev/docs/": True}


async def test_find_folders_refuses_places_outside_the_settings(picker):
    result = await call_tool(
        picker, "access_find_folders", {"within": "main", "query": "x"}
    )
    assert result.isError


async def test_picker_page_is_served_as_an_mcp_app(server):
    resources = await server.handle_list_resources()
    assert {r.mimeType for r in resources} == {"text/html;profile=mcp-app"}
    assert {str(r.uri) for r in resources} == {
        server.ACCESS_PICKER_URI,
        server.SETTINGS_URI,
    }
    for uri in (server.ACCESS_PICKER_URI, server.SETTINGS_URI):
        [page] = await server.handle_read_resource(uri)
        assert page.mime_type == "text/html;profile=mcp-app"
        assert "ui/initialize" in page.content
        # Page text is set with textContent, never parsed as HTML.
        assert "innerHTML" not in page.content


def test_clients_that_show_apps_are_recognised(server, monkeypatch):
    from types import SimpleNamespace

    from mcp import types

    def connected(capabilities):
        session = SimpleNamespace(
            client_params=SimpleNamespace(
                capabilities=types.ClientCapabilities.model_validate(capabilities)
            )
        )
        monkeypatch.setattr(
            type(server.server),
            "request_context",
            property(lambda self: SimpleNamespace(session=session)),
        )

    connected({})
    assert not server._client_shows_apps()
    connected(
        {
            "extensions": {
                "io.modelcontextprotocol/ui": {
                    "mimeTypes": ["text/html;profile=mcp-app"]
                }
            }
        }
    )
    assert server._client_shows_apps()
