"""Approval dialogs name what a call acts on, not just its UUID.

An app asking the person to approve a call shows the tool and its arguments,
nothing else. Every argument that identifies the item a call acts on comes
with one that names it (its file name, optionally with parent folders),
listed first so the dialog shows it first. The server checks that name
against the ID, so a dialog can't show a wrong name. A missing name is
tolerated: the call works as before, the dialog just shows the UUID."""

import mcp.types as types
import pytest

from heretto_ccms_mcp.policy import Access, Policy, Scope

REST = "/rest/all-files"
PATH = "master/docs/documents/guide/t-hold.dita"


async def call_tool(server, name, arguments):
    handler = server.server.request_handlers[types.CallToolRequest]
    request = types.CallToolRequest(
        method="tools/call",
        params=types.CallToolRequestParams(name=name, arguments=arguments),
    )
    return (await handler(request)).root


def _doc(api, doc_id="doc-1", path=PATH):
    api.add(
        "GET",
        f"{REST}/{doc_id}",
        text=f"<resource id='{doc_id}'><xmldb-uri>{path}</xmldb-uri></resource>",
    )
    api.add("GET", f"{REST}/{doc_id}/content", content=b"<topic/>")


# The schema the app sees


def test_every_named_id_has_its_name_first(server):
    seen = 0
    for tool in server.TOOLS:
        props = list(tool.inputSchema.get("properties", {}))
        for id_arg, name_arg in server.NAMED_IDS.items():
            if id_arg not in props:
                continue
            seen += 1
            assert name_arg in props, f"{tool.name} has {id_arg} but no {name_arg}"
            assert props.index(name_arg) < props.index(id_arg), tool.name
            required = tool.inputSchema.get("required", [])
            if id_arg in required and tool.name not in server.NAME_OPTIONAL:
                assert name_arg in required, f"{tool.name}: {name_arg} not required"
    assert seen >= 40


@pytest.mark.parametrize(
    "tool_name, arg", [("get_document", "document_name"), ("get_folder", "folder_name")]
)
def test_lookups_by_id_do_not_require_a_name(server, tool_name, arg):
    # They are how an agent finds a name when a person gave it only an ID.
    tool = next(t for t in server.TOOLS if t.name == tool_name)
    assert arg in tool.inputSchema["properties"]
    assert arg not in tool.inputSchema.get("required", [])


# What the server accepts


@pytest.mark.parametrize(
    "given",
    [
        "t-hold.dita",
        "guide/t-hold.dita",
        PATH,
        "/master/docs/documents/guide/t-hold.dita",
        " T-Hold.DITA ",
        "guide/t-hold.dita/",
    ],
)
async def test_a_true_name_is_accepted(server, api, given):
    _doc(api)
    result = await call_tool(
        server,
        "get_document_content",
        {"document_name": given, "document_id": "doc-1"},
    )
    assert not result.isError, result.content[0].text
    assert result.content[0].text == "<topic/>"


@pytest.mark.parametrize(
    "given", ["t-other.dita", "other/t-hold.dita", "hold.dita", "", "/"]
)
async def test_a_wrong_name_is_refused_with_the_real_one(server, api, given):
    _doc(api)
    result = await call_tool(
        server,
        "get_document_content",
        {"document_name": given, "document_id": "doc-1"},
    )
    assert result.isError
    text = result.content[0].text
    assert "document_name" in text and "t-hold.dita" in text
    assert "leave document_name out" in text
    assert not any(r.url.path.endswith("/content") for r in api.requests)


async def test_a_missing_name_still_works(server, api):
    api.add("GET", f"{REST}/doc-1/content", content=b"<topic/>")
    result = await call_tool(server, "get_document_content", {"document_id": "doc-1"})
    assert not result.isError
    assert result.content[0].text == "<topic/>"


async def test_folder_names_are_checked_too(server, api):
    api.add(
        "GET",
        f"{REST}/folder-1",
        text="<folder id='folder-1'><xmldb-uri>master/docs/documents/guide</xmldb-uri></folder>",
    )
    result = await call_tool(
        server, "get_folder", {"folder_name": "manuals", "folder_id": "folder-1"}
    )
    assert result.isError
    assert "guide" in result.content[0].text


async def test_names_with_encoded_characters_match(server, api):
    _doc(api, path="master/docs/documents/user%20guide/t%20hold.dita")
    result = await call_tool(
        server,
        "get_document_content",
        {"document_name": "user guide/t hold.dita", "document_id": "doc-1"},
    )
    assert not result.isError, result.content[0].text


async def test_a_mismatch_outside_readable_places_does_not_reveal_the_name(
    server, api, monkeypatch
):
    # Reading is allowed only in the guide folder.
    monkeypatch.setattr(
        server.here.client,
        "policy",
        Policy(
            access=Access.READ,
            default_access=Access.NONE,
            scopes=(Scope(("master", "docs", "documents", "guide"), Access.READ),),
        ),
    )
    _doc(api, "doc-2", "master/docs/documents/secret/plans.dita")
    result = await call_tool(
        server,
        "get_document_content",
        {"document_name": "t-hold.dita", "document_id": "doc-2"},
    )
    assert result.isError
    assert "plans" not in result.content[0].text


# --- found by the 2026-12-14 security scan ---------------------------------


def _read_only_guide(server, monkeypatch):
    monkeypatch.setattr(
        server.here.client,
        "policy",
        Policy(
            access=Access.READ,
            default_access=Access.NONE,
            scopes=(Scope(("master", "docs", "documents", "guide"), Access.READ),),
        ),
    )


async def test_names_tell_nothing_about_places_the_agent_cant_read(
    server, api, monkeypatch
):
    """Right and wrong guesses get the same refusal, which names no path."""
    _read_only_guide(server, monkeypatch)
    _doc(api, "doc-2", "master/docs/documents/secret/plans.dita")
    answers = set()
    for given in ("plans.dita", "secret/plans.dita", "other.dita", None):
        arguments = {"document_id": "doc-2"}
        if given:
            arguments["document_name"] = given
        result = await call_tool(server, "get_document_content", arguments)
        assert result.isError
        answers.add(result.content[0].text)
    assert len(answers) == 1
    (text,) = answers
    assert "secret" not in text and "plans" not in text


async def test_a_wrong_name_at_the_top_of_a_branch_is_refused_cleanly(server, api):
    api.add(
        "GET",
        f"{REST}/root-1",
        text="<folder id='root-1'><xmldb-uri>master</xmldb-uri></folder>",
    )
    result = await call_tool(
        server, "get_folder", {"folder_name": "nope", "folder_id": "root-1"}
    )
    assert result.isError
    text = result.content[0].text
    assert "doesn't match" in text and "'master'" in text
    assert "IndexError" not in text and "out of range" not in text


async def test_a_name_without_its_id_is_refused(server, api):
    result = await call_tool(
        server,
        "list_localization_jobs",
        {"resource_name": "user-guide.ditamap"},
    )
    assert result.isError and "resource_id" in result.content[0].text


@pytest.mark.parametrize("given", ["t-hold.dita\n\n\nok", "‮t-hold.dita", "t-hold\x00.dita"])
async def test_names_with_control_or_format_characters_are_refused(
    server, api, given
):
    _doc(api)
    result = await call_tool(
        server,
        "get_document_content",
        {"document_name": given, "document_id": "doc-1"},
    )
    assert result.isError
    assert not any(r.url.path.endswith("/content") for r in api.requests)


async def test_an_id_the_server_cant_place_works_with_a_name_as_without(server, api):
    """The check mustn't replace the call's own answer, e.g. for a
    repository root that has no place in a branch."""
    api.add(
        "GET",
        f"{REST}/repo-1",
        text="<folder id='repo-1'><xmldb-uri>/db/organizations</xmldb-uri></folder>",
    )
    api.add("GET", f"{REST}/repo-1/content", content=b"<topic/>")
    without = await call_tool(server, "get_document_content", {"document_id": "repo-1"})
    named = await call_tool(
        server,
        "get_document_content",
        {"document_name": "x", "document_id": "repo-1"},
    )
    assert named.isError == without.isError
    assert named.content[0].text == without.content[0].text


async def test_case_doesnt_matter_on_either_side(server, api):
    _doc(api, path="master/docs/documents/Guide/T-Hold.DITA")
    result = await call_tool(
        server,
        "get_document_content",
        {"document_name": "guide/t-hold.dita", "document_id": "doc-1"},
    )
    assert not result.isError, result.content[0].text
