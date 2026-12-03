"""get_share_links: links that open files in Heretto CCMS, for people."""

import json

import pytest

from heretto_ccms_mcp.policy import Access, Policy, Scope
from tests.test_server import call_tool

REST = "/rest/all-files"
SANDBOX = ("dev", "docs", "documents", "sandbox")


def resource(doc_id: str, path: str, tag: str = "resource") -> str:
    name = path.rsplit("/", 1)[-1]
    return (
        f'<{tag} id="{doc_id}"><name>{name}</name><xmldb-uri>{path}</xmldb-uri></{tag}>'
    )


async def links(server, arguments):
    result = await call_tool(server, "get_share_links", arguments)
    assert not result.isError, result.content[0].text
    return json.loads(result.content[0].text)["links"]


async def test_links_for_several_files(server, api):
    api.add("GET", f"{REST}/doc-1", text=resource("doc-1", "dev/docs/a.dita"))
    api.add("GET", f"{REST}/map-1", text=resource("map-1", "dev/docs/b.ditamap"))
    got = await links(server, {"ids": ["doc-1", "map-1"]})
    assert got == [
        {
            "id": "doc-1",
            "name": "a.dita",
            "path": "dev/docs/a.dita",
            "url": "https://test-org.heretto.com/share/doc-1",
        },
        {
            "id": "map-1",
            "name": "b.ditamap",
            "path": "dev/docs/b.ditamap",
            "url": "https://test-org.heretto.com/share/map-1",
        },
    ]


async def test_editor_links_open_the_file_on_its_own(server, api):
    api.add("GET", f"{REST}/doc-1", text=resource("doc-1", "dev/docs/a.dita"))
    got = await links(server, {"ids": ["doc-1"], "open_in": "editor"})
    assert got[0]["url"] == "https://test-org.heretto.com/share/doc-1?view=lightbox"


async def test_a_folder_gets_a_link_too(server, api):
    api.add("GET", f"{REST}/f-1", text=resource("f-1", "dev/docs", "folder"))
    got = await links(server, {"ids": ["f-1"]})
    assert got[0]["url"] == "https://test-org.heretto.com/share/f-1"


async def test_the_organizations_own_address_is_used(server, api, settings):
    settings.heretto_base_url = "https://docs.example.com"
    api.add("GET", f"{REST}/doc-1", text=resource("doc-1", "dev/docs/a.dita"))
    got = await links(server, {"ids": ["doc-1"]})
    assert got[0]["url"] == "https://docs.example.com/share/doc-1"


async def test_one_missing_file_does_not_lose_the_others(server, api):
    api.add("GET", f"{REST}/doc-1", text=resource("doc-1", "dev/docs/a.dita"))
    api.add("GET", f"{REST}/gone", status=404, text="not found")
    got = await links(server, {"ids": ["gone", "doc-1"]})
    assert got[0]["id"] == "gone" and "url" not in got[0]
    assert "404" in got[0]["error"]
    assert got[1]["url"].endswith("/share/doc-1")


async def test_repeated_ids_are_listed_once(server, api):
    api.add("GET", f"{REST}/doc-1", text=resource("doc-1", "dev/docs/a.dita"))
    got = await links(server, {"ids": ["doc-1", "doc-1"]})
    assert len(got) == 1


@pytest.mark.parametrize(
    "policy",
    [
        Policy(
            access=Access.READ,
            default_access=Access.NONE,
            scopes=(Scope(SANDBOX, Access.READ),),
        )
    ],
)
async def test_no_link_to_a_file_the_agent_may_not_read(server, api):
    """A link is a way to find a file; only files in readable places get one."""
    inside = "/".join(SANDBOX) + "/a.dita"
    api.add("GET", f"{REST}/doc-1", text=resource("doc-1", inside))
    api.add("GET", f"{REST}/doc-2", text=resource("doc-2", "main/docs/secret.dita"))
    got = await links(server, {"ids": ["doc-1", "doc-2"]})
    assert got[0]["url"].endswith("/share/doc-1")
    assert "url" not in got[1] and "name" not in got[1] and "path" not in got[1]
    assert "not allow" in got[1]["error"]


async def test_ids_that_would_change_the_address_are_refused(server, api):
    result = await call_tool(server, "get_share_links", {"ids": ["../x"]})
    got = json.loads(result.content[0].text)["links"]
    assert "url" not in got[0]
    assert api.requests == []


async def test_at_most_fifty_ids(server):
    result = await call_tool(
        server, "get_share_links", {"ids": [f"d-{i}" for i in range(51)]}
    )
    assert result.isError


@pytest.mark.parametrize("policy", [Policy()])
async def test_offered_in_read_only_sessions(server):
    assert "get_share_links" in {t.name for t in await server.handle_list_tools()}
