"""Safety policy enforcement in the client. No request may bypass the policy."""

import json

import httpx
import pytest

from heretto_ccms_mcp.policy import Access, Decision, Policy, PolicyDenied, Scope

REST = "/rest/all-files"
SANDBOX = ("dev", "docs", "documents", "sandbox")
OUTSIDE = ("main", "docs", "documents", "prod")


def info(path: tuple, tag: str = "resource") -> str:
    return f"<{tag} id='x'><xmldb-uri>{'/'.join(path)}</xmldb-uri></{tag}>"


def locate(api, resource_id: str, path: tuple, tag: str = "resource") -> None:
    """Register the lookup the policy layer uses to find a resource's path."""
    api.add("GET", f"{REST}/{resource_id}", text=info(path, tag))


def write_methods(api):
    """(name, call) for every write method, with mocks for each endpoint."""
    for path in ("doc-1/content", "doc-1/metadata", "doc-1/lock"):
        for method in ("POST", "PUT", "DELETE"):
            api.add(method, f"{REST}/{path}")
    api.add("POST", f"{REST}/folder-1", status=201, text='<resource id="new"/>')
    return [
        ("create_document", lambda c: c.create_document("folder-1", "a.dita", b"")),
        ("create_folder", lambda c: c.create_folder("folder-1", "sub")),
        ("update_document_content", lambda c: c.update_document_content("doc-1", b"")),
        ("update_metadata", lambda c: c.update_metadata("doc-1", {"a": "b"})),
        ("add_lock", lambda c: c.add_lock("doc-1")),
        ("remove_lock", lambda c: c.remove_lock("doc-1")),
    ]


def sent_writes(api):
    return [r for r in api.requests if r.method != "GET"]


# Global access


@pytest.mark.parametrize("policy", [Policy()])
async def test_read_only_blocks_every_write_without_a_request(client, api):
    for name, call in write_methods(api):
        with pytest.raises(PolicyDenied, match=name):
            await call(client)
    assert api.requests == []


async def test_default_client_policy_is_read_only(settings, api):
    from heretto_ccms_mcp.client import HerettoCCMSClient

    http = httpx.AsyncClient(transport=httpx.MockTransport(api.handler))
    ccms = HerettoCCMSClient(settings, http_client=http)
    with pytest.raises(PolicyDenied):
        await ccms.update_metadata("doc-1", {"a": "b"})
    await ccms.aclose()


@pytest.mark.parametrize("policy", [Policy(deny=frozenset({"get_document"}))])
async def test_denied_operation(client, api):
    with pytest.raises(PolicyDenied, match="disabled"):
        await client.get_document_info("doc-1")
    assert api.requests == []


# Scoped writes

SCOPED_WRITE = Policy(
    access=Access.WRITE,
    default_access=Access.READ,
    scopes=(Scope(SANDBOX, Access.WRITE),),
)


@pytest.mark.parametrize("policy", [SCOPED_WRITE])
async def test_scoped_write_inside_scope(client, api):
    locate(api, "doc-1", SANDBOX + ("a.dita",))
    locate(api, "folder-1", SANDBOX, "folder")
    for _, call in write_methods(api):
        await call(client)
    assert len(sent_writes(api)) == 6


@pytest.mark.parametrize("policy", [SCOPED_WRITE])
async def test_scoped_write_outside_scope_sends_only_the_lookup(client, api):
    locate(api, "doc-1", OUTSIDE + ("a.dita",))
    locate(api, "folder-1", OUTSIDE, "folder")
    for name, call in write_methods(api):
        with pytest.raises(PolicyDenied, match=name):
            await call(client)
    assert sent_writes(api) == []


@pytest.mark.parametrize("policy", [SCOPED_WRITE])
async def test_scoped_write_checks_the_lookup_fresh_each_time(client, api):
    """A resource moved out of scope must not be judged by its old location."""
    api.add("PUT", f"{REST}/doc-1/metadata")
    locate(api, "doc-1", SANDBOX + ("a.dita",))
    await client.update_metadata("doc-1", {"a": "b"})
    locate(api, "doc-1", OUTSIDE + ("a.dita",))
    with pytest.raises(PolicyDenied):
        await client.update_metadata("doc-1", {"a": "b"})


@pytest.mark.parametrize("policy", [SCOPED_WRITE])
@pytest.mark.parametrize("name", ["../escape", "a/b", "..", ""])
async def test_create_rejects_names_that_change_the_path(client, api, name):
    locate(api, "folder-1", SANDBOX, "folder")
    with pytest.raises(PolicyDenied, match="single path segment"):
        await client.create_folder("folder-1", name)
    assert sent_writes(api) == []


@pytest.mark.parametrize("policy", [SCOPED_WRITE])
async def test_unknown_location_is_denied(client, api):
    api.add("GET", f"{REST}/doc-1", text="<resource id='doc-1'/>")
    with pytest.raises(PolicyDenied, match="location"):
        await client.update_metadata("doc-1", {"a": "b"})
    assert sent_writes(api) == []


@pytest.mark.parametrize("policy", [SCOPED_WRITE])
async def test_writes_are_audit_logged(client, api, caplog):
    caplog.set_level("INFO")
    locate(api, "doc-1", OUTSIDE + ("a.dita",))
    with pytest.raises(PolicyDenied):
        await client.add_lock("doc-1")
    assert "policy DENY add_lock main/docs/documents/prod/a.dita" in caplog.text


# Request backstop


async def test_request_without_decision_is_refused(client, api):
    with pytest.raises(PolicyDenied, match="not authorized"):
        await client._request(None, "GET", "https://test-org.heretto.com/rest/x")
    denied = Decision("get_document", False, "no")
    with pytest.raises(PolicyDenied, match="not authorized"):
        await client._request(denied, "GET", "https://test-org.heretto.com/rest/x")
    assert api.requests == []


@pytest.mark.parametrize("method", ["PUT", "POST", "DELETE"])
async def test_read_decision_cannot_send_writes(client, api, method):
    read = Decision("get_document", True, "allowed")
    with pytest.raises(PolicyDenied, match="cannot send"):
        await client._request(read, method, "https://test-org.heretto.com/rest/x")
    assert api.requests == []


# Scoped reads

SCOPED_READ = Policy(
    access=Access.WRITE,
    default_access=Access.NONE,
    scopes=(
        Scope(SANDBOX, Access.WRITE),
        Scope(SANDBOX + ("hidden",), Access.NONE),
    ),
)
pytestmark_scoped = pytest.mark.parametrize("policy", [SCOPED_READ])


@pytestmark_scoped
async def test_read_outside_scope_is_denied(client, api):
    locate(api, "doc-1", OUTSIDE + ("a.dita",))
    api.add("GET", f"{REST}/doc-1/content", content=b"secret")
    with pytest.raises(PolicyDenied):
        await client.get_document_content("doc-1")
    assert [r.url.path for r in api.requests] == [f"{REST}/doc-1"]


@pytestmark_scoped
async def test_read_in_carve_out_is_denied(client, api):
    locate(api, "doc-1", SANDBOX + ("hidden", "a.dita"))
    with pytest.raises(PolicyDenied):
        await client.get_document_info("doc-1")


@pytestmark_scoped
async def test_published_output_needs_unrestricted_reads(client, api):
    with pytest.raises(PolicyDenied):
        await client.get_published_document("out-1")
    assert api.requests == []


@pytestmark_scoped
async def test_folder_children_are_filtered(client, api):
    locate(api, "folder-1", SANDBOX, "folder")
    api.add(
        "GET",
        f"{REST}/folder-1",
        text=f"""<folder id="folder-1"><xmldb-uri>{'/'.join(SANDBOX)}</xmldb-uri>
            <children>
              <folder name="visible" id="f-2"/>
              <folder name="hidden" id="f-3"/>
              <resource name="a.dita" id="d-1"/>
            </children></folder>""",
    )
    folder = await client.get_folder("folder-1")
    names = (
        [c["name"] for c in folder["children"]["folder"]]
        if isinstance(folder["children"]["folder"], list)
        else [folder["children"]["folder"]["name"]]
    )
    assert names == ["visible"]
    assert folder["children"]["resource"]["name"] == "a.dita"


@pytestmark_scoped
async def test_dependencies_are_filtered(client, api):
    locate(api, "map-1", SANDBOX + ("maps", "m.ditamap"))
    api.add(
        "GET",
        f"{REST}/map-1/links/dependencies",
        text="""<dependencies>
            <resource id="1" relative-uri="topic.dita"/>
            <resource id="2" relative-uri="../shared/t.dita"/>
            <resource id="3" relative-uri="../hidden/t.dita"/>
            <resource id="4" relative-uri="../../../../../main/docs/x.dita"/>
            <resource id="5" relative-uri="../../../../../../escape.dita"/>
            <resource id="6"/>
        </dependencies>""",
    )
    deps = await client.get_dependencies("map-1")
    assert [d["id"] for d in deps] == ["1", "2"]


@pytestmark_scoped
async def test_inbound_links_are_filtered(client, api):
    locate(api, "doc-1", SANDBOX + ("a.dita",))
    api.add(
        "GET",
        f"{REST}/doc-1/links/inbound",
        text=f"""<incoming-links>
            <link source-file-id="1" source-file-uri="{'/'.join(SANDBOX)}/b.dita"/>
            <link source-file-id="2" source-file-uri="main/docs/documents/c.dita"/>
            <link source-file-id="3"/>
        </incoming-links>""",
    )
    links = await client.get_inbound_links("doc-1")
    assert [link["source-file-id"] for link in links] == ["1"]


@pytestmark_scoped
async def test_branches_are_filtered(client, api):
    api.add(
        "GET",
        "/rest/branches/",
        text="""<branches>
            <branch name="dev"><repository name="docs"/><repository name="other"/></branch>
            <branch name="main"><repository name="docs"/></branch>
        </branches>""",
    )
    branches = await client.get_branches()
    assert [b["name"] for b in branches] == ["dev"]
    assert branches[0]["repository"]["name"] == "docs"


@pytestmark_scoped
async def test_bundle_refused_when_a_dependency_is_outside_scope(client, api):
    locate(api, "map-1", SANDBOX + ("m.ditamap",))
    api.add("GET", f"{REST}/map-1/bundle", content=b"PK")
    api.add(
        "GET",
        f"{REST}/map-1/links/dependencies",
        text='<dependencies><resource id="1" relative-uri="../../x.dita"/></dependencies>',
    )
    with pytest.raises(PolicyDenied, match="outside what this policy allows"):
        await client.get_document_bundle("map-1")
    assert not any(r.url.path.endswith("/bundle") for r in api.requests)


@pytestmark_scoped
async def test_bundle_allowed_when_all_dependencies_in_scope(client, api):
    locate(api, "map-1", SANDBOX + ("m.ditamap",))
    api.add("GET", f"{REST}/map-1/bundle", content=b"PK")
    api.add(
        "GET",
        f"{REST}/map-1/links/dependencies",
        text='<dependencies><resource id="1" relative-uri="t.dita"/></dependencies>',
    )
    assert await client.get_document_bundle("map-1") == b"PK"


SEARCH = "/ezdnxtgen/api/search"
SANDBOX_URI = "/db/organizations/test-org/repositories/dev/docs/documents/sandbox"


@pytestmark_scoped
async def test_search_defaults_to_readable_roots_and_filters_hits(client, api):
    api.add(
        "POST",
        SEARCH,
        json={
            "totalResults": 99,
            "facets": {"status": {"secret": 5}},
            "hits": [
                {"fileEntity": {"URI": f"{SANDBOX_URI}/a.dita"}},
                {"fileEntity": {"URI": f"{SANDBOX_URI}/hidden/b.dita"}},
                {"fileEntity": {"URI": "/db/organizations/other-org/repositories/x"}},
                {"fileEntity": {}},
            ],
        },
    )
    result = await client.search("q", end_offset=4)

    body = json.loads(api.last.content)
    assert body["foldersToSearch"] == {f"{SANDBOX_URI}/": True}
    assert result == {
        "hits": [{"fileEntity": {"URI": f"{SANDBOX_URI}/a.dita"}}],
        "moreResultsMayExist": False,  # 1 visible hit on a page of 4
        "resultsScopedByPolicy": True,
    }


@pytestmark_scoped
async def test_search_in_unreadable_folder_is_denied(client, api):
    with pytest.raises(PolicyDenied, match="searching"):
        await client.search("q", folder="/db/organizations/test-org/repositories/main/")
    assert api.requests == []


@pytestmark_scoped
async def test_search_in_parent_of_readable_scope_is_allowed(client, api):
    api.add("POST", SEARCH, json={"hits": []})
    await client.search("q", folder="/db/organizations/test-org/repositories/dev/")
    assert len(api.requests) == 1


async def test_unrestricted_search_is_untouched(client, api):
    payload = {"totalResults": 1, "hits": [{"fileEntity": {"URI": "anything"}}]}
    api.add("POST", SEARCH, json=payload)
    assert await client.search("q", folder="dev") == payload


TWO_ROOTS = Policy(
    access=Access.READ,
    default_access=Access.NONE,
    scopes=(Scope(SANDBOX, Access.READ), Scope(("main", "docs"), Access.READ)),
)


@pytest.mark.parametrize("policy", [TWO_ROOTS])
async def test_search_with_several_readable_roots_needs_a_folder(client, api):
    # Heretto accepts only one folder per search.
    with pytest.raises(ValueError, match="dev/docs/documents/sandbox.*main/docs"):
        await client.search("q")
    assert api.requests == []
    api.add("POST", SEARCH, json={"hits": []})
    await client.search("q", folder="main/docs")
    assert json.loads(api.last.content)["foldersToSearch"] == {
        "/db/organizations/test-org/repositories/main/docs/": True
    }


# Review findings: deny lists and search totals


DENY_CONTENT = Policy(
    access=Access.WRITE,
    default_access=Access.READ,
    scopes=(
        Scope(SANDBOX + ("secret",), Access.READ, frozenset({"get_document_content"})),
    ),
)


@pytest.mark.parametrize("policy", [DENY_CONTENT])
async def test_bundle_respects_content_denials_on_dependencies(client, api):
    locate(api, "map-1", SANDBOX + ("m.ditamap",))
    api.add("GET", f"{REST}/map-1/bundle", content=b"PK")
    api.add(
        "GET",
        f"{REST}/map-1/links/dependencies",
        text='<dependencies><resource id="1" relative-uri="secret/t.dita"/></dependencies>',
    )
    with pytest.raises(PolicyDenied):
        await client.get_document_bundle("map-1")
    assert not any(r.url.path.endswith("/bundle") for r in api.requests)


@pytest.mark.parametrize("policy", [SCOPED_READ])
async def test_more_results_flag_counts_only_visible_hits(client, api):
    api.add(
        "POST",
        SEARCH,
        json={"hits": [{"fileEntity": {"URI": f"{SANDBOX_URI}/hidden/x.dita"}}]},
    )
    result = await client.search("q", end_offset=1)
    assert result["hits"] == []
    assert result["moreResultsMayExist"] is False


async def test_search_page_size_is_capped(client, api):
    with pytest.raises(ValueError, match="end_offset"):
        await client.search("q", start_offset=0, end_offset=5000)
    with pytest.raises(ValueError, match="offset"):
        await client.search("q", start_offset=10, end_offset=5)
    assert api.requests == []


# Security scan 2026-11-03: reads


@pytestmark_scoped
async def test_get_document_on_a_folder_filters_its_children(client, api):
    api.add(
        "GET",
        f"{REST}/folder-1",
        text=f"""<folder id="folder-1"><xmldb-uri>{'/'.join(SANDBOX)}</xmldb-uri>
            <children>
              <folder name="visible" id="f-2"/>
              <folder name="hidden" id="f-3"/>
            </children></folder>""",
    )
    folder = await client.get_document_info("folder-1")
    assert folder["children"]["folder"]["name"] == "visible"
    assert "f-3" not in json.dumps(folder)


@pytest.mark.parametrize("policy", [DENY_CONTENT])
async def test_bundle_of_a_document_whose_content_is_denied_is_refused(client, api):
    locate(api, "doc-1", SANDBOX + ("secret", "t.dita"))
    api.add("GET", f"{REST}/doc-1/bundle", content=b"PK")
    api.add("GET", f"{REST}/doc-1/links/dependencies", text="<dependencies/>")
    with pytest.raises(PolicyDenied):
        await client.get_document_bundle("doc-1")
    assert not any(r.url.path.endswith("/bundle") for r in api.requests)


@pytest.mark.parametrize("policy", [DENY_CONTENT])
async def test_published_output_needs_unrestricted_content_reads(client, api):
    with pytest.raises(PolicyDenied):
        await client.get_published_document("out-1")
    assert api.requests == []


@pytestmark_scoped
@pytest.mark.parametrize(
    "uri",
    [
        "%68idden/t.dita",  # percent-encoded "hidden"
        "hidden/t.dita#topic",
        "hidden/t.dita?x=1",
        "hidd%65n/sub/t.dita",
    ],
)
async def test_dependency_uris_are_decoded_before_matching(client, api, uri):
    locate(api, "map-1", SANDBOX + ("m.ditamap",))
    api.add(
        "GET",
        f"{REST}/map-1/links/dependencies",
        text=f'<dependencies><resource id="1" relative-uri="{uri}"/></dependencies>',
    )
    assert await client.get_dependencies("map-1") == []


@pytestmark_scoped
async def test_encoded_spaces_in_dependency_uris_match_real_names(client, api):
    locate(api, "map-1", SANDBOX + ("m.ditamap",))
    api.add(
        "GET",
        f"{REST}/map-1/links/dependencies",
        text='<dependencies><resource id="1" relative-uri="my%20topic.dita#t"/>'
        "</dependencies>",
    )
    assert [d["id"] for d in await client.get_dependencies("map-1")] == ["1"]


@pytestmark_scoped
@pytest.mark.parametrize(
    "folder",
    [
        f" {SANDBOX_URI} ",
        f"{SANDBOX_URI}//",
        "dev/docs/documents/sandbox",
    ],
)
async def test_search_folders_are_sent_in_canonical_form(client, api, folder):
    api.add("POST", SEARCH, json={"hits": []})
    await client.search("q", folder=folder)
    assert json.loads(api.last.content)["foldersToSearch"] == {f"{SANDBOX_URI}/": True}


@pytest.mark.parametrize(
    "folder",
    [
        f"{SANDBOX_URI}/%2e%2e/%2e%2e",
        f"{SANDBOX_URI}\\..",
        "/db/organizations/other-org/repositories/dev/",
        "not a path at all/..",
    ],
)
async def test_suspicious_search_folders_are_refused_even_unscoped(client, api, folder):
    with pytest.raises(PolicyDenied):
        await client.search("q", folder=folder)
    assert api.requests == []
