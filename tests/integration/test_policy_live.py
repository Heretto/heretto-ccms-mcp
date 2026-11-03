"""The safety policy against real responses.

``scoped_client`` can read and write only inside this run's folder. Nothing
here writes outside it: denied writes target the sandbox root, which is still
test space, so even a policy bug could not touch real content.
"""

import pytest

from heretto_ccms_mcp.policy import PolicyDenied

from .harness import eventually


async def test_scope_folder_resolves_to_real_path(scoped_client, run_folder):
    (scope,) = scoped_client.policy.scopes
    assert "/".join(scope.path) == run_folder[1]


async def test_read_inside_scope(scoped_client, sandbox):
    doc_id = await sandbox.create_topic("visible.dita", "Visible")
    info = await scoped_client.get_document_info(doc_id)
    assert info["id"] == doc_id


async def test_read_outside_scope_is_denied(scoped_client, live_config):
    with pytest.raises(PolicyDenied):
        await scoped_client.get_folder(live_config.sandbox_folder)


async def test_write_outside_scope_is_denied(scoped_client, live_config):
    with pytest.raises(PolicyDenied):
        await scoped_client.create_folder(live_config.sandbox_folder, "must-not-exist")
    listing = await scoped_client._system_get(
        f"{scoped_client.settings.api_url}/all-files/{live_config.sandbox_folder}"
    )
    assert "must-not-exist" not in listing


async def test_branches_are_trimmed_to_scope(scoped_client, run_folder):
    branch, repo = run_folder[1].split("/")[:2]
    branches = await scoped_client.get_branches()
    assert [b["name"] for b in branches] == [branch]
    repos = branches[0]["repository"]
    assert repos["name"] == repo


async def test_search_is_confined_to_scope(scoped_client, sandbox, run_folder):
    await sandbox.create_topic("scoped.dita", "Scoped")

    async def scoped_hits():
        result = await scoped_client.search("")
        assert result["resultsScopedByPolicy"] is True
        return result["hits"]

    hits = await eventually(scoped_hits, what="scoped search hits")
    run_uri = f"/db/organizations/{sandbox.org}/repositories/{run_folder[1]}/"
    assert all(hit["fileEntity"]["URI"].startswith(run_uri) for hit in hits)
