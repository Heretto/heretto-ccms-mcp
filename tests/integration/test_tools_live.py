"""Every tool through the MCP layer, live: the ones not exercised that way
elsewhere in this folder (docs/internal/launch-test-plan.md, section 4).

Calls go through the server's real handler, so argument checks, the policy,
result shapes and the audit log are all exercised, as an agent would see them.
"""

import json
import re

import pytest
import pytest_asyncio

from heretto_ccms_mcp import server as server_module

from .harness import REPO_ROOT, ToolError, eventually


@pytest_asyncio.fixture(loop_scope="session")
async def guide(sandbox):
    """A map with two topics in this test's folder."""
    folder = sandbox
    a = await folder.create_topic("a.dita", "Topic A", "<p>Alpha calibration text.</p>")
    b = await folder.create_topic("b.dita", "Topic B", "<p>Beta text.</p>")
    map_id = await folder.create_map("guide.ditamap", "Guide", ["a.dita", "b.dita"])
    return {"folder": folder, "a": a, "b": b, "map": map_id}


async def test_reading_tools(tools, guide):
    folder = guide["folder"]
    info = await tools.call("get_document", document_id=guide["a"])
    assert "a.dita" in json.dumps(info)

    branch = folder.path.split("/")[0]
    branches = await tools.call("get_branches")
    assert branch in json.dumps(branches)

    deps = await tools.call("get_dependencies", resource_id=guide["map"])
    assert {guide["a"], guide["b"]} <= set(_ids(deps)), deps

    async def map_links_to_a():
        found = await tools.call("get_inbound_links", resource_id=guide["a"])
        return guide["map"] in json.dumps(found)

    assert await eventually(map_links_to_a)

    releases = await tools.call("get_releases", resource_id=guide["a"])
    assert isinstance(releases, (dict, list))

    bundle = await tools.call("get_document_bundle", document_id=guide["map"])
    assert bundle, "the bundle tool returned nothing"

    async def search_finds_a():
        hits = await tools.call("search", query="alpha calibration", folder=folder.path)
        return guide["a"] in json.dumps(hits)

    assert await eventually(search_finds_a)


async def test_search_needs_a_folder_and_refuses_bad_ones(tools):
    with pytest.raises(ToolError, match="folder"):
        await tools.call("search", query="alpha")
    with pytest.raises(ToolError):
        await tools.call("search", query="alpha", folder="../../etc")


async def test_change_groups_and_current_work(tools, guide):
    await tools.call("begin_work", title="Change group", intent="Integration test")
    assert (await tools.call("current_work"))["open_change"] is None
    await tools.call(
        "begin_change", reason="Integration: two metadata changes together"
    )
    for doc in (guide["a"], guide["b"]):
        await tools.call(
            "update_metadata",
            document_id=doc,
            metadata={"status": "in_review"},
            reason="Integration: ready for review",
        )
    current = await tools.call("current_work")
    assert sorted(current["open_change"]["documents"]) == sorted(
        [guide["a"], guide["b"]]
    )
    committed = await tools.call("commit_change")
    assert committed.get("commit_id")
    report = await tools.call("finish_work", summary="Two documents, one commit")
    assert len(report["commits"]) == 1
    assert sorted(report["commits"][0]["documents"]) == sorted([guide["a"], guide["b"]])


async def test_checkout_and_release(tools, guide):
    await tools.call("begin_work", title="Checkout", intent="Integration test")
    await tools.call("checkout_document", document_id=guide["a"])
    assert (await tools.call("get_lock", resource_id=guide["a"]))["locked"] is True
    await tools.call("release_document", document_id=guide["a"])
    assert (await tools.call("get_lock", resource_id=guide["a"])) == {"locked": False}
    await tools.call("finish_work", summary="Checked out and released")


async def test_style_rules(tools, monkeypatch, live_settings):
    monkeypatch.setattr(
        live_settings,
        "heretto_style_guide",
        str(REPO_ROOT / "examples" / "style-guide.md"),
    )
    rules = await tools.call("get_style_rules", about="task")
    assert "TASK-CMD" in json.dumps(rules)


async def test_the_access_picker(tools, monkeypatch, guide, run_folder):
    """Narrow access to one folder with the picker's own tools, then reset."""
    monkeypatch.setattr(server_module, "_client_shows_apps", lambda: True)
    folder = guide["folder"]
    branch = folder.path.split("/")[0]
    shown = await tools.call("choose_access")
    assert "picker" in json.dumps(shown).lower() or "branches" in json.dumps(shown)

    parent = folder.path.rsplit("/", 1)[0]
    found = await tools.call(
        "access_find_folders", within=parent, query=folder.path.rsplit("/", 1)[1][:12]
    )
    assert folder.path in json.dumps(found)

    try:
        saved = await tools.call(
            "access_save",
            read_everywhere=False,
            locations=[{"path": folder.path, "level": "read"}],
        )
        assert folder.path in json.dumps(saved)
        # Outside the chosen folder: refused. (Searching the branch is allowed,
        # with results filtered to the folder.)
        with pytest.raises(ToolError, match="Policy"):
            await tools.call("get_folder", folder_id=run_folder[0])
        hits = await tools.call("search", query="", folder=branch, end_offset=50)
        assert all(folder.path in hit for hit in _uris(hits)), hits
        assert "a.dita" in json.dumps(
            await tools.call("get_document", document_id=guide["a"])
        )
    finally:
        # The live client is shared by the whole session: always widen again.
        await tools.call("access_save", reset=True)
    await tools.call("get_branches")  # reading outside the folder works again


def _uris(found) -> list[str]:
    """Repository paths of search hits."""
    return [
        (hit.get("fileEntity") or {}).get("URI", "")
        for hit in (found.get("hits") or [] if isinstance(found, dict) else [])
    ]


def _ids(found) -> list[str]:
    """Every id-looking value in a tool result."""
    text = json.dumps(found)
    return re.findall(
        r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", text
    )
