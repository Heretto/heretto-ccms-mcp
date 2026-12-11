"""find_key: which map defines a key, through a map and its submaps."""

import json

import pytest

from heretto_ccms_mcp.documents import Documents
from tests.test_server import call_tool


@pytest.fixture(autouse=True)
def reading(server, monkeypatch):
    monkeypatch.setattr(server.here, "documents", Documents(server.here.client))


REST = "/rest/all-files"
MAPS = "main/docs/maps"

ROOT = b"""<map><title>Guide</title>
<mapref href="keys.ditamap"/><topicref href="a.dita"/>
<keydef keys="other" href="o.dita"/></map>"""
KEYS = b"""<map><title>Keys</title>
<keydef keys="product-name"><topicmeta><keywords><keyword>Acme Studio</keyword></keywords></topicmeta></keydef>
<keydef keys="find-replace other-name" href="../topics/find.dita"/></map>"""


def maps(api, root=ROOT):
    for doc_id, name, content in (
        ("map-1", "guide.ditamap", root),
        ("map-2", "keys.ditamap", KEYS),
    ):
        api.add(
            "GET",
            f"{REST}/{doc_id}",
            text=f'<resource id="{doc_id}"><name>{name}</name>'
            f"<xmldb-uri>{MAPS}/{name}</xmldb-uri></resource>",
        )
        api.add("GET", f"{REST}/{doc_id}/content", content=content)
    api.add(
        "GET",
        f"{REST}/map-1/links/dependencies",
        text='<dependencies><resource id="map-2" relative-uri="keys.ditamap"/>'
        '<resource id="t-1" relative-uri="a.dita"/></dependencies>',
    )
    api.add("GET", f"{REST}/map-2/links/dependencies", text="<dependencies/>")


async def find(server, **arguments):
    result = await call_tool(server, "find_key", arguments)
    assert not result.isError, result.content[0].text
    return json.loads(result.content[0].text)


async def test_a_key_defined_in_a_submap(server, api):
    maps(api)
    found = await find(server, map_id="map-1", key="find-replace")
    [definition] = found["definitions"]
    assert definition["map_id"] == "map-2"
    assert definition["element"] == "keydef"
    assert definition["keys"] == "find-replace other-name"
    assert definition["href"] == "../topics/find.dita"
    assert definition["handle"].startswith("e")
    assert found["maps_searched"] == 2
    assert not any(r.url.path.endswith("t-1/content") for r in api.requests)


async def test_a_key_with_its_text(server, api):
    maps(api)
    found = await find(server, map_id="map-1", key="product-name")
    assert found["definitions"][0]["text"] == "Acme Studio"


async def test_every_definition_in_map_order(server, api):
    maps(api)
    found = await find(server, map_id="map-1", key="other")
    assert [d["map_id"] for d in found["definitions"]] == ["map-1"]
    assert "first" in found["note"]


async def test_a_key_nowhere(server, api):
    maps(api)
    found = await find(server, map_id="map-1", key="nope")
    assert found["definitions"] == []


async def test_a_map_that_refers_to_itself_is_read_once(server, api):
    maps(api)
    api.add(
        "GET",
        f"{REST}/map-2/links/dependencies",
        text='<dependencies><resource id="map-1" relative-uri="guide.ditamap"/></dependencies>',
    )
    found = await find(server, map_id="map-1", key="nope")
    assert found["maps_searched"] == 2
