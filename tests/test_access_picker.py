"""The access picker: an MCP App that lets the user narrow where the agent works."""

import json

import pytest

from heretto_ccms_mcp.policy import Access, Policy, Scope
from tests.test_server import call_tool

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
    monkeypatch.setattr(server, "ceiling", client.policy)
    monkeypatch.setattr(server, "access_picks", None)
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
            "repositories": [
                {"name": "docs", "can_change": False},
                {"name": "other", "can_change": False},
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
        {"path": "dev/docs/documents", "level": "read"}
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
        {"path": "dev/docs/documents/sandbox", "level": "change", "can_change": True}
    ]


async def test_picker_tools_follow_the_choose_access_switch(picker, settings):
    settings.heretto_disable_tools = "choose_access"
    assert not set(await listed(picker)) & picker.APP_TOOLS
    result = await save(picker, reset=True)
    assert result.isError


async def test_reset_restores_what_the_settings_allow(picker, client):
    await save(picker, read_everywhere=True, locations=[])
    assert not client.policy.possible("update_document_content")
    result = await save(picker, reset=True)
    assert not result.isError
    assert client.policy is picker.ceiling


async def test_access_cannot_change_while_work_is_open(picker, monkeypatch):
    class State:
        work = {"id": "w1"}
        locks = {}

    class Manager:
        state = State()

    monkeypatch.setattr(picker, "manager", Manager())
    result = await save(picker, reset=True)
    assert result.isError
    assert "finish or pause" in result.content[0].text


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
        "folders": [{"path": "dev/docs/documents/sandbox", "can_change": True}]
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
    [resource] = await server.handle_list_resources()
    assert resource.mimeType == "text/html;profile=mcp-app"
    [page] = await server.handle_read_resource(server.ACCESS_PICKER_URI)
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
