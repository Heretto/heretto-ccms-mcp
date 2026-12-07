"""Tests for HerettoCCMSClient against a mocked HTTP transport."""

import base64
import json
from xml.etree import ElementTree as ET

import httpx
import pytest

from heretto_ccms_mcp import __version__
from heretto_ccms_mcp.client import UnsupportedVersion

REST = "/rest/all-files"

RESOURCE_XML = """
<resource id="doc-1" last-modified="1234567890">
    <name>topic.dita</name>
    <mime-type>application/xml</mime-type>
    <metadata>
        <meta name="status">Draft</meta>
        <meta name="owner">alice</meta>
    </metadata>
</resource>
"""


# Request basics


async def test_sends_basic_auth_and_user_agent(client, api):
    api.add("GET", f"{REST}/doc-1", text=RESOURCE_XML)
    await client.get_document_info("doc-1")

    expected = base64.b64encode(b"user@example.com:not-a-real-password").decode()
    assert api.last.headers["Authorization"] == f"Basic {expected}"
    assert api.last.headers["User-Agent"] == f"Heretto-CCMS-MCP/{__version__}"
    assert api.last.url.host == "test-org.heretto.com"


async def test_http_errors_raise(client, api):
    api.add("GET", f"{REST}/doc-1", status=500, text="boom")
    with pytest.raises(httpx.HTTPStatusError):
        await client.get_document_info("doc-1")


async def test_reuses_one_http_client(client, api):
    api.add("GET", f"{REST}/doc-1", text=RESOURCE_XML)
    http = client._http
    await client.get_document_info("doc-1")
    await client.get_document_info("doc-1")
    assert client._http is http
    assert len(api.requests) == 2


# Documents


async def test_get_document_info_parses_xml(client, api):
    api.add("GET", f"{REST}/doc-1", text=RESOURCE_XML)
    info = await client.get_document_info("doc-1")

    assert info["_tag"] == "resource"
    assert info["id"] == "doc-1"
    assert info["name"]["_text"] == "topic.dita"
    # Repeated child tags become a list
    assert [m["name"] for m in info["metadata"]["meta"]] == ["status", "owner"]


async def test_get_document_content_returns_bytes(client, api):
    api.add("GET", f"{REST}/doc-1/content", content=b"<topic/>")
    assert await client.get_document_content("doc-1") == b"<topic/>"


def created(tag: str, new_id: str, name: str) -> str:
    """A create response as returned by Heretto: 201 with the new id in the body."""
    return f'<?xml version="1.0" ?><{tag} id="{new_id}"><name>{name}</name></{tag}>'


async def test_create_document_makes_placeholder_then_puts_content(client, api):
    api.add(
        "POST", f"{REST}/folder-1", status=201, text=created("resource", "new-doc", "a")
    )
    api.add("PUT", f"{REST}/new-doc/metadata")
    api.add("PUT", f"{REST}/new-doc/content")
    doc_id = await client.create_document(
        "folder-1", "new.dita", b"<topic/>", metadata={"status": "Draft"}
    )

    assert doc_id == "new-doc"
    post, meta_put, content_put = api.requests
    body = ET.fromstring(post.content)
    assert body.tag == "resource"
    assert body.findtext("name") == "new.dita"
    assert body.findtext("mime-type") == "application/xml"
    assert body.find("content") is None
    assert body.find("metadata/meta").attrib == {"name": "status"}
    assert post.headers["Content-Type"] == "application/xml"
    # Metadata is set via a separate PUT (the create POST doesn't apply it).
    meta_body = ET.fromstring(meta_put.content)
    assert meta_body.find("meta").attrib == {"name": "status"}
    assert meta_body.find("meta").text == "Draft"
    assert (content_put.method, content_put.content) == ("PUT", b"<topic/>")
    assert content_put.headers["Content-Type"] == "application/xml"


async def test_create_document_without_content_skips_put(client, api):
    api.add(
        "POST", f"{REST}/folder-1", status=201, text=created("resource", "new-doc", "a")
    )
    assert await client.create_document("folder-1", "x.dita", b"") == "new-doc"
    assert [r.method for r in api.requests] == ["POST"]


async def test_create_document_without_id_in_response_fails(client, api):
    api.add("POST", f"{REST}/folder-1", status=201, text="<resource/>")
    with pytest.raises(ValueError, match="no id"):
        await client.create_document("folder-1", "x.dita", b"<topic/>")


async def test_update_document_content_puts_raw_bytes(client, api):
    api.add("PUT", f"{REST}/doc-1/content")
    await client.update_document_content("doc-1", b"<topic/>", "application/xml")

    assert api.last.content == b"<topic/>"
    assert api.last.headers["Content-Type"] == "application/xml"


async def test_update_metadata_puts_xml(client, api):
    api.add("PUT", f"{REST}/doc-1/metadata")
    await client.update_metadata("doc-1", {"status": "Final"})

    meta = ET.fromstring(api.last.content).find("meta")
    assert (meta.attrib["name"], meta.text) == ("status", "Final")


async def test_get_document_bundle_passes_params(client, api):
    api.add("GET", f"{REST}/doc-1/bundle", content=b"PK\x03\x04")
    bundle = await client.get_document_bundle("doc-1", filter_uuid="f-1", locale="de")

    assert bundle == b"PK\x03\x04"
    assert dict(api.last.url.params) == {"filter": "f-1", "locale": "de"}


async def test_get_published_document(client, api):
    api.add("GET", f"{REST}/out-1/download", content=b"%PDF")
    assert await client.get_published_document("out-1") == b"%PDF"


# Folders


async def test_get_folder(client, api):
    api.add("GET", f"{REST}/folder-1", text="<folder><name>A</name></folder>")
    assert (await client.get_folder("folder-1"))["name"]["_text"] == "A"


async def test_create_folder_returns_id_from_body(client, api):
    api.add(
        "POST",
        f"{REST}/parent-1",
        status=201,
        text=created("folder", "new-folder", "G"),
    )
    assert await client.create_folder("parent-1", "Guides") == "new-folder"
    assert ET.fromstring(api.last.content).findtext("name") == "Guides"
    assert api.last.headers["Content-Type"] == "application/xml"


# Locks


async def test_get_lock_returns_none_when_unlocked(client, api):
    api.add("GET", f"{REST}/doc-1/lock", text="<lock />")
    assert await client.get_lock("doc-1") is None


async def test_get_lock_returns_holder(client, api):
    api.add(
        "GET",
        f"{REST}/doc-1/lock",
        text='<lock locking-user="alice@example.com" token="t-1" />',
    )
    lock = await client.get_lock("doc-1")
    assert lock["locking-user"] == "alice@example.com"


async def test_get_lock_raises_errors(client, api):
    api.add("GET", f"{REST}/doc-1/lock", status=404)
    with pytest.raises(httpx.HTTPStatusError):
        await client.get_lock("doc-1")


async def test_add_lock_sends_locking_user(client, api):
    api.add("POST", f"{REST}/doc-1/lock")
    await client.add_lock("doc-1")

    assert api.last.headers["Content-Type"] == "application/xml"
    lock = ET.fromstring(api.last.content)
    assert lock.tag == "lock"
    assert lock.attrib == {"locking-user": "user@example.com"}


async def test_remove_lock(client, api):
    api.add("DELETE", f"{REST}/doc-1/lock")
    await client.remove_lock("doc-1")
    assert api.last.method == "DELETE"


# Links, branches, releases

LIST_XML = "<list><item id='a'/><item id='b'/></list>"


LIST_XML = "<list><item id='a'/><item id='b'/></list>"


@pytest.mark.parametrize(
    "method,path",
    [
        ("get_dependencies", f"{REST}/doc-1/links/dependencies"),
        ("get_inbound_links", f"{REST}/doc-1/links/inbound"),
    ],
)
async def test_list_endpoints(client, api, method, path):
    api.add("GET", path, text=LIST_XML)
    items = await getattr(client, method)("doc-1")
    assert [i["id"] for i in items] == ["a", "b"]


async def test_get_branches(client, api):
    api.add("GET", "/rest/branches/", text=LIST_XML)
    assert len(await client.get_branches()) == 2


RELEASES = {"releaseByFiles": {}, "releases": [{"id": "r-1", "name": "1.0"}]}


async def test_get_releases_parses_json(client, api):
    # Heretto returns JSON here, without a Content-Type header.
    api.add("GET", f"{REST}/doc-1/releases", content=json.dumps(RELEASES).encode())
    assert await client.get_releases("doc-1") == RELEASES
    assert "withDepreciated" not in api.last.url.params


async def test_get_releases_include_deprecated(client, api):
    api.add("GET", f"{REST}/doc-1/releases", content=b'{"releases": []}')
    await client.get_releases("doc-1", include_deprecated=True)
    # Heretto's API spells this parameter "withDepreciated"
    assert api.last.url.params["withDepreciated"] == "true"


# Version


@pytest.mark.parametrize("version", ["2026.10.23", "2027.01.02"])
async def test_check_version_accepts_new_platform(client, api, version):
    api.add(
        "GET",
        "/ezdnxtgen/api/version-info",
        json={"implementationVersion": version, "organizations": [{"secret": 1}]},
    )
    assert await client.check_version() == version
    assert api.last.headers["Accept"] == "application/json"


@pytest.mark.parametrize("version", ["26.10.1", "2025.12.31", "", None, "banana"])
async def test_check_version_rejects_old_or_unknown(client, api, version):
    api.add(
        "GET", "/ezdnxtgen/api/version-info", json={"implementationVersion": version}
    )
    with pytest.raises(UnsupportedVersion, match="2026"):
        await client.check_version()


# Search

SEARCH_PATH = "/ezdnxtgen/api/search"


async def test_search_in_a_branch(client, api):
    api.add("POST", SEARCH_PATH, json={"totalResults": 0, "hits": []})
    result = await client.search("coffee", folder="dev")

    assert result == {"totalResults": 0, "hits": []}
    body = json.loads(api.last.content)
    assert body["queryString"] == "coffee"
    assert body["foldersToSearch"] == {
        "/db/organizations/test-org/repositories/dev/": True
    }
    assert body["searchResultType"] == "FILES_ONLY"
    assert body["sort"] == "RELEVANCE"
    assert "drilldowns" not in body
    assert "queryFilters" not in body


async def test_search_needs_a_folder(client, api):
    # Heretto can't search the whole organization: that returns no results.
    with pytest.raises(ValueError, match="needs a folder"):
        await client.search("coffee")
    assert api.requests == []


async def test_search_with_folder_and_filters(client, api):
    api.add("POST", SEARCH_PATH, json={})
    await client.search(
        "coffee",
        folder="/db/organizations/test-org/repositories/dev/a/",
        metadata_filters={"status": ["Draft", "Final"], "content-type": ["map"]},
        start_offset=20,
        end_offset=40,
        sort="LAST_MODIFIED_DESC",
    )

    body = json.loads(api.last.content)
    assert body["foldersToSearch"] == {
        "/db/organizations/test-org/repositories/dev/a/": True,
    }
    # Fields are AND-ed; values within a field are OR-ed.
    assert body["drilldowns"] == [
        [["status", "Draft"], ["status", "Final"]],
        [["content-type", "map"]],
    ]
    assert (body["startOffset"], body["endOffset"]) == (20, 40)
    assert body["sort"] == "LAST_MODIFIED_DESC"


async def test_search_rejects_unknown_sort(client, api):
    with pytest.raises(ValueError, match="sort"):
        await client.search("q", folder="dev", sort="relevance")
    assert api.requests == []


async def test_search_date_filters(client, api):
    api.add("POST", SEARCH_PATH, json={})
    await client.search(
        "",
        folder="dev",
        modified_after="2026-01-01",
        created_before="2026-02-01T12:00:00Z",
    )
    assert json.loads(api.last.content)["queryFilters"] == [
        "last_modified>=1767225600000",
        "created<1769947200000",
    ]


@pytest.mark.parametrize("value", ["yesterday", "2026-13-01", "1767225600000"])
async def test_search_refuses_unreadable_dates(client, api, value):
    with pytest.raises(ValueError, match="modified_after"):
        await client.search("", folder="dev", modified_after=value)
    assert api.requests == []


@pytest.mark.parametrize(
    "query", ["install OR setup", "install -beta", "title:Install", "NOT beta", "+java"]
)
async def test_search_refuses_query_syntax_heretto_ignores(client, api, query):
    # Heretto ignores these, and -term even becomes a required term.
    with pytest.raises(ValueError, match="plain keywords"):
        await client.search(query, folder="dev")
    assert api.requests == []


@pytest.mark.parametrize(
    "query",
    ["", "install guide", "Zero*", '"Press CAL"', "v4.2", "12:30", "re-install"],
)
async def test_search_accepts_plain_keywords(client, api, query):
    api.add("POST", SEARCH_PATH, json={})
    await client.search(query, folder="dev")
    assert json.loads(api.last.content)["queryString"] == query


# Hardening: ids are interpolated into URL paths, so only plain ids are allowed

BAD_IDS = [
    "../commits/x",
    "a/b",
    "x?commit=1",
    "x#y",
    "",
    "a b",
    "%2e%2e",
    "x\n",
    "-leading-dash",
    "x" * 200,
]


@pytest.mark.parametrize("bad", BAD_IDS)
@pytest.mark.parametrize(
    "call",
    [
        lambda c, i: c.get_document_info(i),
        lambda c, i: c.get_document_content(i),
        lambda c, i: c.update_document_content(i, b"<t/>"),
        lambda c, i: c.update_metadata(i, {"a": "b"}),
        lambda c, i: c.create_document(i, "a.dita", b"<t/>"),
        lambda c, i: c.create_folder(i, "x"),
        lambda c, i: c.get_document_bundle(i),
        lambda c, i: c.get_document_bundle("doc-1", filter_uuid=i),
        lambda c, i: c.get_folder(i),
        lambda c, i: c.get_lock(i),
        lambda c, i: c.add_lock(i),
        lambda c, i: c.remove_lock(i),
        lambda c, i: c.get_dependencies(i),
        lambda c, i: c.get_inbound_links(i),
        lambda c, i: c.get_releases(i),
        lambda c, i: c.get_published_document(i),
        lambda c, i: c.resolve_folder_uri(i),
    ],
)
async def test_unsafe_ids_are_refused_before_any_request(client, api, call, bad):
    with pytest.raises(ValueError, match="Invalid"):
        await call(client, bad)
    assert api.requests == []


@pytest.mark.parametrize(
    "good", ["0f8e2a10-1d2c-11f1-8000-000000000001", "doc-1", "ABC123"]
)
async def test_plain_ids_are_accepted(client, api, good):
    api.add("GET", f"{REST}/{good}", text=RESOURCE_XML)
    await client.get_document_info(good)
