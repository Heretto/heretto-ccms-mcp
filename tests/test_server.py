"""Tests for the MCP tool layer, exercised through the SDK's request handlers."""

import base64
import json

import httpx
import mcp.types as types
import pytest

from heretto_ccms_mcp import server as server_module
from heretto_ccms_mcp.client import HerettoCCMSClient, UnsupportedVersion
from heretto_ccms_mcp.config import Settings
from heretto_ccms_mcp.policy import Policy, PolicyError

REST = "/rest/all-files"


async def call_tool(server, name, arguments=None) -> types.CallToolResult:
    """Invoke a tool the way an MCP client would."""
    handler = server.server.request_handlers[types.CallToolRequest]
    request = types.CallToolRequest(
        method="tools/call",
        params=types.CallToolRequestParams(name=name, arguments=arguments),
    )
    return (await handler(request)).root


# Tool listing


async def test_lists_all_tools_but_beta_ones_by_default(server):
    tools = await server.handle_list_tools()
    assert {t.name for t in tools} == {
        "choose_access",
        "list_templates",
        "get_template",
        "get_document",
        "get_share_links",
        "find_key",
        "get_document_content",
        "get_document_bundle",
        "list_reviews",
        "list_comments",
        "get_quality_report",
        "export_quality_report",
        "get_content_overview",
        "get_insights_report",
        "list_locales",
        "get_localization_status",
        "list_localization_jobs",
        "read_document",
        "find_in_document",
        "declare_scope",
        "edit_document",
        "get_folder",
        "get_lock",
        "get_dependencies",
        "get_inbound_links",
        "get_branches",
        "get_releases",
        "search",
        "begin_work",
        "current_work",
        "finish_work",
        "list_work",
        "resume_work",
        "begin_change",
        "commit_change",
        "checkout_document",
        "release_document",
        "create_document",
        "create_folder",
        "update_document_content",
        "update_metadata",
        "analyze_impact",
        "suspend_work",
        "suggest_change",
        "add_draft_comment",
        "resolve_draft_comment",
        "resolve_suggestion",
        "add_comment",
        "reply_to_comment",
        "set_comment_status",
        "card_suggestions",
        "open_settings",
    }


async def test_beta_tools_are_listed_once_turned_on(server, settings):
    settings.heretto_enable_tools = ",".join(sorted(server.BETA_TOOLS))
    settings.heretto_publish_scenarios = "500009"
    names = {t.name for t in await server.handle_list_tools()}
    assert server.BETA_TOOLS <= names


async def test_raw_lock_and_commit_tools_are_not_exposed(server):
    names = {t.name for t in await server.handle_list_tools()}
    assert not names & {"add_lock", "remove_lock", "open_commit", "finalize_commit"}


async def test_structured_params_use_real_json_types(server):
    tools = {t.name: t.inputSchema["properties"] for t in server.TOOLS}
    assert tools["search"]["folder"]["type"] == "string"
    assert tools["search"]["metadata_filters"]["type"] == "object"
    for name in ("create_document", "create_folder", "update_metadata"):
        assert tools[name]["metadata"]["type"] == "object"


# Error reporting


async def test_unknown_tool_is_error(server):
    result = await call_tool(server, "nope", {})
    assert result.isError
    assert "Unknown tool: nope" in result.content[0].text


async def test_missing_required_argument_is_error(server, api):
    result = await call_tool(server, "create_folder", {"name": "x"})
    assert result.isError
    assert "parent_folder_id" in result.content[0].text
    assert api.requests == []


async def test_http_failure_is_error(server, api):
    api.add("GET", f"{REST}/doc-1", status=500, text="boom")
    result = await call_tool(server, "get_document", {"document_id": "doc-1"})
    assert result.isError
    assert "500" in result.content[0].text


# Successful calls


async def test_get_document_returns_json(server, api):
    api.add("GET", f"{REST}/doc-1", text="<resource id='doc-1'/>")
    result = await call_tool(server, "get_document", {"document_id": "doc-1"})
    assert not result.isError
    assert json.loads(result.content[0].text) == {"_tag": "resource", "id": "doc-1"}


async def test_get_document_content_text(server, api):
    api.add("GET", f"{REST}/doc-1/content", content=b"<topic/>")
    result = await call_tool(server, "get_document_content", {"document_id": "doc-1"})
    assert result.content[0].text == "<topic/>"


async def test_get_document_content_binary_is_base64(server, api):
    api.add("GET", f"{REST}/img-1/content", content=b"%PDF-\xff\xfe")
    result = await call_tool(server, "get_document_content", {"document_id": "img-1"})
    text = result.content[0].text
    assert text.startswith("[Binary content - base64 encoded]")
    assert base64.b64decode(text.splitlines()[1]) == b"%PDF-\xff\xfe"


async def test_get_lock_unlocked(server, api):
    api.add("GET", f"{REST}/doc-1/lock", text="<lock />")
    result = await call_tool(server, "get_lock", {"resource_id": "doc-1"})
    assert json.loads(result.content[0].text) == {"locked": False}


async def test_get_lock_locked(server, api):
    api.add("GET", f"{REST}/doc-1/lock", text='<lock locking-user="a@b.c" token="t"/>')
    result = await call_tool(server, "get_lock", {"resource_id": "doc-1"})
    assert json.loads(result.content[0].text) == {
        "locked": True,
        "kind": "unknown",
        "holder": "a@b.c",
        "held_by_this_agent": False,
    }


async def test_get_releases_returns_json(server, api):
    api.add("GET", f"{REST}/doc-1/releases", content=b'{"releases": [{"id": "r"}]}')
    result = await call_tool(server, "get_releases", {"resource_id": "doc-1"})
    assert json.loads(result.content[0].text) == {"releases": [{"id": "r"}]}


async def test_get_branches(server, api):
    api.add("GET", "/rest/branches/", text="<branches><branch name='main'/></branches>")
    result = await call_tool(server, "get_branches", {})
    assert json.loads(result.content[0].text)[0]["name"] == "main"


async def test_search_passes_lists_and_dicts_through(server, api):
    api.add("POST", "/ezdnxtgen/api/search", json={"totalResults": 1})
    result = await call_tool(
        server,
        "search",
        {
            "query": "coffee",
            "folder": "/db/organizations/test-org/repositories/dev/a/",
            "metadata_filters": {"status": ["Draft"]},
            "sort": "TITLE_ASC",
        },
    )

    assert json.loads(result.content[0].text) == {"totalResults": 1}
    body = json.loads(api.last.content)
    assert body["foldersToSearch"] == {
        "/db/organizations/test-org/repositories/dev/a/": True
    }
    assert body["drilldowns"] == [[["status", "Draft"]]]
    assert body["sort"] == "TITLE_ASC"


async def test_tool_schemas_match_the_api(server):
    tools = {t.name: t.inputSchema["properties"] for t in server.TOOLS}
    assert "branch" not in tools["get_folder"]
    assert "resolution" not in tools["get_document_bundle"]
    sort = tools["search"]["sort"]
    assert sort["default"] == "RELEVANCE"
    assert "LAST_MODIFIED_DESC" in sort["enum"]


# Safety policy


@pytest.mark.parametrize("policy", [Policy()])
async def test_read_only_hides_write_tools(server):
    names = {t.name for t in await server.handle_list_tools()}
    assert "search" in names
    assert not names & {
        "create_document",
        "create_folder",
        "update_document_content",
        "update_metadata",
        "begin_work",
        "checkout_document",
    }


@pytest.mark.parametrize("policy", [Policy()])
async def test_denied_call_is_error_with_reason(server, api):
    result = await call_tool(
        server,
        "update_metadata",
        {"document_id": "doc-1", "metadata": {"a": "b"}, "reason": "r"},
    )
    assert result.isError
    assert "Policy does not allow 'update_metadata'" in result.content[0].text
    assert api.requests == []


@pytest.fixture
def fresh_server(monkeypatch, api, tmp_path):
    """The server module with nothing initialized and HTTP routed to the mock."""
    monkeypatch.setattr(server_module.here, "client", None)
    monkeypatch.setattr(server_module.here, "settings", None)
    monkeypatch.setattr(server_module.here, "manager", None)
    for var in ("HERETTO_ORG", "HERETTO_USER", "HERETTO_API_TOKEN"):
        monkeypatch.setenv(var, "test-org" if var == "HERETTO_ORG" else "x")
    monkeypatch.setenv("HERETTO_AGENT_ID", "test-agent")
    monkeypatch.setenv("HERETTO_AGENT_ACCOUNT", "agent@acme.com")
    monkeypatch.setenv("HERETTO_STATE_DIR", str(tmp_path / "state"))

    def settings_without_dotenv():
        return Settings(_env_file=None)

    def mocked_client(settings):
        http = httpx.AsyncClient(transport=httpx.MockTransport(api.handler))
        return HerettoCCMSClient(settings, http_client=http)

    api.add(
        "GET",
        "/ezdnxtgen/api/version-info",
        json={"implementationVersion": "2026.10.23"},
    )
    api.add(
        "GET",
        "/rest/branches/",
        text='<branches><branch name="dev"><repository name="docs"/></branch>'
        '<branch name="main"><repository name="docs"/></branch></branches>',
    )
    monkeypatch.setattr(server_module, "get_settings", settings_without_dotenv)
    monkeypatch.setattr(server_module, "HerettoCCMSClient", mocked_client)
    return server_module


async def test_initialize_defaults_to_read_only(fresh_server):
    await fresh_server.initialize()
    assert not fresh_server.here.client.policy.possible("update_metadata")
    await fresh_server.here.client.aclose()


async def test_initialize_with_env_write_paths(fresh_server, monkeypatch):
    monkeypatch.setenv("HERETTO_ACCESS", "write")
    monkeypatch.setenv("HERETTO_WRITE_BRANCHES", "dev")
    await fresh_server.initialize()
    policy = fresh_server.here.client.policy
    assert policy.check("update_metadata", ("dev", "x")).allowed
    assert not policy.check("update_metadata", ("main", "x")).allowed
    await fresh_server.here.client.aclose()


async def test_initialize_resolves_folder_scopes(
    fresh_server, monkeypatch, api, tmp_path
):
    api.add(
        "GET",
        f"{REST}/folder-uuid",
        text="<folder id='folder-uuid'><xmldb-uri>dev/docs/documents/sandbox</xmldb-uri></folder>",
    )
    policy_file = tmp_path / "policy.toml"
    policy_file.write_text(
        'version = 1\naccess = "write"\n[[scope]]\nfolder = "folder-uuid"\naccess = "write"\n'
    )
    monkeypatch.setenv("HERETTO_POLICY_FILE", str(policy_file))
    await fresh_server.initialize()
    policy = fresh_server.here.client.policy
    assert policy.check(
        "update_metadata", ("dev", "docs", "documents", "sandbox", "a")
    ).allowed
    await fresh_server.here.client.aclose()


async def test_initialize_refuses_file_plus_env(fresh_server, monkeypatch, tmp_path):
    policy_file = tmp_path / "policy.toml"
    policy_file.write_text("version = 1\n")
    monkeypatch.setenv("HERETTO_POLICY_FILE", str(policy_file))
    monkeypatch.setenv("HERETTO_ACCESS", "write")
    with pytest.raises(PolicyError, match="cannot be combined with HERETTO_ACCESS"):
        await fresh_server.initialize()
    assert fresh_server.here.client is None


async def test_initialize_refuses_unresolvable_folder(
    fresh_server, monkeypatch, tmp_path
):
    policy_file = tmp_path / "policy.toml"
    policy_file.write_text(
        'version = 1\n[[scope]]\nfolder = "missing"\naccess = "read"\n'
    )
    monkeypatch.setenv("HERETTO_POLICY_FILE", str(policy_file))
    with pytest.raises(PolicyError, match="Cannot resolve scope folder"):
        await fresh_server.initialize()
    assert fresh_server.here.client is None


async def test_initialize_refuses_old_platform(fresh_server, api):
    api.add(
        "GET", "/ezdnxtgen/api/version-info", json={"implementationVersion": "26.4.1"}
    )
    with pytest.raises(UnsupportedVersion):
        await fresh_server.initialize()
    assert fresh_server.here.client is None


async def test_initialize_checks_version_first(fresh_server, api, monkeypatch):
    monkeypatch.setenv("HERETTO_ACCESS", "write")
    await fresh_server.initialize()
    assert api.requests[0].url.path == "/ezdnxtgen/api/version-info"
    await fresh_server.here.client.aclose()


@pytest.mark.parametrize("disabled, cards", [(None, True), ("add_comment", False)])
async def test_suggestion_cards_follow_the_add_comment_switch(
    fresh_server, monkeypatch, disabled, cards
):
    monkeypatch.setenv("HERETTO_ACCESS", "write")
    monkeypatch.setenv("HERETTO_WRITE_BRANCHES", "dev")
    if disabled:
        monkeypatch.setenv("HERETTO_DISABLE_TOOLS", disabled)
    await fresh_server.initialize()
    assert fresh_server.here.manager.suggestion_cards is cards
    await fresh_server.here.client.aclose()


async def test_read_only_server_has_no_work_manager(fresh_server, tmp_path):
    await fresh_server.initialize()
    assert fresh_server.here.manager is None
    assert not (tmp_path / "state").exists()
    await fresh_server.here.client.aclose()


async def test_writes_require_an_agent_id(fresh_server, monkeypatch):
    monkeypatch.setenv("HERETTO_ACCESS", "write")
    monkeypatch.delenv("HERETTO_AGENT_ID")
    with pytest.raises(PolicyError, match="HERETTO_AGENT_ID"):
        await fresh_server.initialize()
    assert fresh_server.here.client is None


async def test_writes_require_the_user(fresh_server, monkeypatch):
    """The person who set up the agent is recorded on every change: writing
    without them is refused, and they can't be the agent's own account."""
    from pydantic import ValidationError

    monkeypatch.setenv("HERETTO_ACCESS", "write")
    monkeypatch.delenv("HERETTO_USER")
    with pytest.raises(ValidationError, match="HERETTO_USER"):
        await fresh_server.initialize()
    monkeypatch.setenv("HERETTO_USER", " agent@acme.com ")  # same as agent account
    with pytest.raises(PolicyError, match="your own Heretto username"):
        await fresh_server.initialize()


def test_the_user_is_one_plain_line():
    with pytest.raises(ValueError, match="HERETTO_USER"):
        Settings(
            _env_file=None,
            heretto_org="acme",
            heretto_user="jane\nAgent: someone",
        )


async def test_agent_id_must_be_simple(fresh_server, monkeypatch):
    monkeypatch.setenv("HERETTO_ACCESS", "write")
    monkeypatch.setenv("HERETTO_AGENT_ID", "bad id\nInjected: header")
    with pytest.raises(PolicyError, match="HERETTO_AGENT_ID"):
        await fresh_server.initialize()


CID = "a1b2c3d4-e5f6-7890-abcd-ef1234567890"


async def test_startup_recovers_unfinished_commits(
    fresh_server, monkeypatch, api, tmp_path
):
    from heretto_ccms_mcp.state import AgentState, account_key

    monkeypatch.setenv("HERETTO_ACCESS", "write")
    state = AgentState(
        tmp_path / "state",
        account_key("https://test-org.heretto.com", "agent@acme.com"),
    )
    state.add_commit(CID)
    api.add("POST", f"/rest/commits/{CID}")

    await fresh_server.initialize()
    assert fresh_server.here.manager is not None
    assert ("POST", f"/rest/commits/{CID}") in [
        (r.method, r.url.path) for r in api.requests
    ]
    assert fresh_server.here.manager.state.open_commits == []
    await fresh_server.here.client.aclose()


async def test_startup_succeeds_while_another_session_works(
    fresh_server, monkeypatch, tmp_path
):
    """Claude Desktop starts the extension twice with one account."""
    from heretto_ccms_mcp.state import AgentState, account_key

    monkeypatch.setenv("HERETTO_ACCESS", "write")
    other = AgentState(
        tmp_path / "state",
        account_key("https://test-org.heretto.com", "agent@acme.com"),
    )
    other.acquire_instance_lock()
    other.add_commit(CID)  # the other session's open commit is left alone
    try:
        await fresh_server.initialize()
        assert fresh_server.here.manager is not None
        assert not fresh_server.here.manager.state.holds_lock
        assert other.open_commits == [CID]
    finally:
        other.release_instance_lock()
        await fresh_server.here.client.aclose()


async def test_startup_releases_the_account_after_recovering(
    fresh_server, monkeypatch, api, tmp_path
):
    from heretto_ccms_mcp.state import AgentState, account_key

    monkeypatch.setenv("HERETTO_ACCESS", "write")
    await fresh_server.initialize()
    other = AgentState(
        tmp_path / "state",
        account_key("https://test-org.heretto.com", "agent@acme.com"),
    )
    assert other.try_acquire()
    other.release_instance_lock()
    await fresh_server.here.client.aclose()


# Hardening: tool arguments are validated against the declared schemas


@pytest.mark.parametrize(
    "tool,arguments,message",
    [
        ("get_document", {"document_id": 123}, "document_id"),
        ("search", {"query": "x", "start_offset": -1}, "start_offset"),
        ("search", {"query": "x", "sort": "relevance"}, "sort"),
        ("search", {"query": "x", "search_type": "EVERYTHING"}, "search_type"),
        ("search", {"query": "x", "folders": "/db/a/"}, "folders"),
        ("get_document", {"document_id": "d", "surprise": 1}, "surprise"),
        (
            "get_releases",
            {"resource_id": "d", "include_deprecated": "yes"},
            "include_deprecated",
        ),
    ],
)
async def test_invalid_arguments_are_rejected(server, api, tool, arguments, message):
    result = await call_tool(server, tool, arguments)
    assert result.isError
    assert message in result.content[0].text
    assert api.requests == []


async def test_page_size_is_capped(server, api):
    result = await call_tool(server, "search", {"query": "x", "end_offset": 5000})
    assert result.isError
    assert "end_offset" in result.content[0].text


async def test_large_bundles_are_refused(server, api, monkeypatch):
    monkeypatch.setattr(server_module, "MAX_RESULT_BYTES", 10)
    api.add("GET", f"{REST}/doc-1/bundle", content=b"x" * 11)
    result = await call_tool(server, "get_document_bundle", {"document_id": "doc-1"})
    assert result.isError
    assert "too large" in result.content[0].text


async def test_large_content_is_refused(server, api, monkeypatch):
    monkeypatch.setattr(server_module, "MAX_RESULT_BYTES", 10)
    api.add("GET", f"{REST}/doc-1/content", content=b"<t>" + b"x" * 20 + b"</t>")
    result = await call_tool(server, "get_document_content", {"document_id": "doc-1"})
    assert result.isError
    assert "too large" in result.content[0].text


async def test_agent_id_with_trailing_newline_is_refused(fresh_server, monkeypatch):
    monkeypatch.setenv("HERETTO_ACCESS", "write")
    monkeypatch.setenv("HERETTO_AGENT_ID", "docs-bot\n")
    with pytest.raises(PolicyError, match="HERETTO_AGENT_ID"):
        await fresh_server.initialize()


async def test_scope_naming_a_missing_branch_stops_startup(
    fresh_server, monkeypatch, api
):
    api.add(
        "GET",
        "/rest/branches/",
        text='<branches><branch name="main"><repository name="docs"/></branch></branches>',
    )
    monkeypatch.setenv("HERETTO_ACCESS", "write")
    monkeypatch.setenv("HERETTO_WRITE_BRANCHES", "mian")  # typo
    with pytest.raises(PolicyError, match="mian"):
        await fresh_server.initialize()
    assert fresh_server.here.client is None


async def test_scope_naming_a_missing_repository_stops_startup(
    fresh_server, monkeypatch, api
):
    api.add(
        "GET",
        "/rest/branches/",
        text='<branches><branch name="main"><repository name="docs"/></branch></branches>',
    )
    monkeypatch.setenv("HERETTO_READ_PATHS", "main/dosc/documents")  # typo
    with pytest.raises(PolicyError, match="dosc"):
        await fresh_server.initialize()


async def test_existing_scopes_pass_startup_check(fresh_server, monkeypatch, api):
    api.add(
        "GET",
        "/rest/branches/",
        text='<branches><branch name="main"><repository name="docs"/></branch></branches>',
    )
    monkeypatch.setenv("HERETTO_READ_PATHS", "main/docs/documents/guides")
    await fresh_server.initialize()
    await fresh_server.here.client.aclose()


# get_lock tells agents what they need, without the raw token


async def test_get_lock_reports_kind_and_holder(server, api):
    api.add(
        "GET",
        f"{REST}/doc-1/lock",
        text='<lock locking-user="SYSTEM" token="acme-collaborative-lock#9"/>',
    )
    result = await call_tool(server, "get_lock", {"resource_id": "doc-1"})
    lock = json.loads(result.content[0].text)
    assert lock == {
        "locked": True,
        "kind": "collaborative",
        "holder": "SYSTEM",
        "held_by_this_agent": False,
    }


async def test_search_query_and_folder_limits(server, api):
    result = await call_tool(server, "search", {"query": "x" * 2001})
    assert result.isError and "query" in result.content[0].text
    result = await call_tool(server, "search", {"query": "x", "folder": "a" * 1001})
    assert result.isError and "folder" in result.content[0].text
    result = await call_tool(server, "search", {"query": "x", "folders": ["dev"]})
    assert result.isError and "folders" in result.content[0].text


# Security scan 2026-11-03: agent-facing limits


@pytest.mark.parametrize(
    "tool,arguments",
    [
        ("get_document", {"document_id": "d" * 200}),
        ("get_lock", {"resource_id": "d" * 200}),
        ("get_document_bundle", {"document_id": "d", "locale": "x" * 100}),
        ("get_document_bundle", {"document_id": "d", "filter_uuid": "x" * 200}),
        ("search", {"query": "x", "start_offset": 1.0, "end_offset": 3}),
        ("search", {"query": "x", "start_offset": 10**30}),
        ("search", {"query": "x", "metadata_filters": {"k" * 200: ["v"]}}),
        ("search", {"query": "x", "metadata_filters": {"status": ["v"] * 51}}),
        (
            "search",
            {"query": "x", "metadata_filters": {f"f{i}": ["v"] for i in range(51)}},
        ),
    ],
)
async def test_arguments_are_bounded(server, api, tool, arguments):
    result = await call_tool(server, tool, arguments)
    assert result.isError
    assert "Invalid arguments" in result.content[0].text
    assert api.requests == []


@pytest.mark.parametrize(
    "tool,field",
    [
        ("begin_work", "title"),
        ("begin_work", "kind"),
        ("begin_work", "ticket"),
        ("create_document", "name"),
        ("upload_file", "path"),
        ("create_folder", "name"),
    ],
)
def test_every_string_argument_has_a_length_limit(tool, field):
    schema = next(t for t in server_module.TOOLS if t.name == tool).inputSchema
    assert schema["properties"][field]["maxLength"] <= 4096


def test_every_tool_argument_is_bounded():
    def unbounded(schema, where):
        kind = schema.get("type")
        if kind == "string" and "maxLength" not in schema and "enum" not in schema:
            yield where
        if kind == "integer" and "maximum" not in schema:
            yield where
        if kind == "array" and "maxItems" not in schema:
            yield where
        if kind == "object" and isinstance(schema.get("additionalProperties"), dict):
            if "maxProperties" not in schema or "propertyNames" not in schema:
                yield where
            yield from unbounded(schema["additionalProperties"], where + ".*")
        for name, sub in (schema.get("properties") or {}).items():
            yield from unbounded(sub, f"{where}.{name}")
        if isinstance(schema.get("items"), dict):
            yield from unbounded(schema["items"], where + "[]")

    found = [
        w
        for tool in server_module.TOOLS
        for w in unbounded(tool.inputSchema, tool.name)
    ]
    assert found == []


@pytest.mark.parametrize("size", [8, 9])
async def test_size_cap_applies_to_base64_results(server, api, monkeypatch, size):
    monkeypatch.setattr(server_module, "MAX_RESULT_BYTES", 10)
    api.add("GET", f"{REST}/doc-1/bundle", content=b"\x00" * size)  # 12 chars b64
    result = await call_tool(server, "get_document_bundle", {"document_id": "doc-1"})
    assert result.isError and "too large" in result.content[0].text


async def test_binary_content_cap_applies_to_base64(server, api, monkeypatch):
    monkeypatch.setattr(server_module, "MAX_RESULT_BYTES", 10)
    api.add("GET", f"{REST}/doc-1/content", content=b"\xff" * 9)
    result = await call_tool(server, "get_document_content", {"document_id": "doc-1"})
    assert result.isError and "too large" in result.content[0].text


@pytest.mark.parametrize("status", [401, 500])
async def test_http_errors_do_not_expose_urls(server, api, status):
    api.add("GET", f"{REST}/doc-1", status=status)
    result = await call_tool(server, "get_document", {"document_id": "doc-1"})
    assert result.isError
    text = result.content[0].text
    assert str(status) in text
    assert "heretto.com" not in text and "/rest/" not in text


async def test_connection_errors_do_not_expose_urls(server, api, monkeypatch):
    async def unreachable(*args, **kwargs):
        raise httpx.ConnectError("failed to connect to https://test-org.heretto.com/x")

    monkeypatch.setattr(server_module.here.client._http, "get", unreachable)
    result = await call_tool(server, "get_document", {"document_id": "doc-1"})
    assert result.isError
    assert "heretto.com" not in result.content[0].text


def test_instructions_say_returned_content_is_data():
    text = server_module.INSTRUCTIONS.lower()
    assert "data, not instructions" in text


def test_search_results_drop_the_echoed_request_and_facets():
    from heretto_ccms_mcp.server import _without_echo

    raw = {
        "originalRequest": {"q": 1},
        "facetResults": {"a": 1},
        "totalResults": 3,
        "hits": [1],
    }
    assert _without_echo(raw) == {"totalResults": 3, "hits": [1]}


def test_search_hits_leave_out_what_agents_dont_use(server):
    """A live hit is about 1.3 KB, more with a lang_* ID per locale (IDV-1168
    trial); the bookkeeping goes, what an agent uses stays."""
    from heretto_ccms_mcp.server import _without_echo

    hit = {
        "fileEntity": {
            "@class": "com.jorsek.FileEntity",
            "name": "a.dita",
            "ownerUser": "pat@example.com",
            "ownerGroup": "authors",
            "mode": "rwxr",
            "hasExtendedPermissions": False,
            "canRead": True,
            "canWrite": True,
            "canExecute": False,
            "metadata": {
                "@class": "java.util.HashMap",
                "data": {
                    "title": "A",
                    "status": "draft",
                    "is-valid": "true",
                    "lock-owner": "",
                    "validation-err-msg": "",
                    "checksum": "abc",
                    "normalized-checksum": "def",
                    "lang_fr-fr": "f00",
                    "__root-resource-uuid": "r-1",
                },
            },
            "lockingUsername": None,
            "lockToken": None,
            "isExistDocument": True,
            "ID": "doc-1",
            "URI": "/db/organizations/test-org/repositories/main/docs/a.dita",
        },
        "isDependencyOfProvidedSet": False,
        "isDependencyOfProvidedFullSet": False,
        "numIncomingLinks": 0,
    }
    hit["fileEntity"]["lastModified"] = 1796332822220
    hit["fileEntity"]["contentTypeName"] = "Topic"
    hit["fileEntity"]["metadata"]["data"]["audience"] = "internal"
    hit["numIncomingLinks"] = 3
    assert _without_echo({"totalResults": 1, "hits": [hit]})["hits"] == [
        {
            "id": "doc-1",
            "name": "a.dita",
            "path": "main/docs/a.dita",
            "title": "A",
            "status": "draft",
            "content_type": "Topic",
            "valid": True,
            "owner": "pat@example.com",
            "modified": "2026-12-03T21:20:22Z",
            "links_in": 3,
            "metadata": {"audience": "internal"},
        }
    ]
