"""Commit-scoped writes: open a commit, attach writes to it, finalize."""

import json
import xml.etree.ElementTree as ET

import pytest

from heretto_ccms_mcp.policy import Access, Policy, PolicyDenied, Scope

REST = "/rest/all-files"
COMMITS = "/rest/commits/"
CID = "a1b2c3d4-e5f6-7890-abcd-ef1234567890"


async def test_open_commit_returns_uuid(client, api):
    api.add("POST", COMMITS, status=201, json={"uuid": CID})
    assert await client.open_commit("Update topic and status") == CID

    req = api.last
    assert req.headers["Content-Type"] == "application/json"
    # No "revisions" array: that is what makes this an open, not a legacy commit.
    assert json.loads(req.content) == {"message": "Update topic and status"}


async def test_open_commit_without_message(client, api):
    api.add("POST", COMMITS, status=201, json={"uuid": CID})
    await client.open_commit()
    assert json.loads(api.last.content) == {}


async def test_open_commit_without_uuid_in_response_fails(client, api):
    api.add("POST", COMMITS, status=201, json={})
    with pytest.raises(ValueError, match="uuid"):
        await client.open_commit()


async def test_finalize_commit(client, api):
    api.add("POST", f"{COMMITS}{CID}")
    await client.finalize_commit(CID, "Final message")
    assert json.loads(api.last.content) == {"message": "Final message"}

    await client.finalize_commit(CID)
    assert json.loads(api.last.content) == {}


async def test_writes_attach_to_commit(client, api):
    api.add("PUT", f"{REST}/doc-1/content")
    api.add("PUT", f"{REST}/doc-1/metadata")
    await client.update_document_content("doc-1", b"<topic/>", commit_id=CID)
    assert api.last.url.params["commit"] == CID
    await client.update_metadata("doc-1", {"status": "review"}, commit_id=CID)
    assert api.last.url.params["commit"] == CID


async def test_writes_without_commit_send_no_param(client, api):
    api.add("PUT", f"{REST}/doc-1/content")
    api.add("PUT", f"{REST}/doc-1/metadata")
    await client.update_document_content("doc-1", b"<topic/>")
    assert "commit" not in api.last.url.params
    await client.update_metadata("doc-1", {"a": "b"})
    assert "commit" not in api.last.url.params


async def test_create_attaches_only_the_content_upload(client, api):
    api.add("POST", f"{REST}/folder-1", status=201, text='<resource id="new"/>')
    api.add("PUT", f"{REST}/new/content")
    await client.create_document("folder-1", "a.dita", b"<topic/>", commit_id=CID)

    post, put = api.requests
    assert "commit" not in post.url.params
    assert put.url.params["commit"] == CID


@pytest.mark.parametrize("bad", ["not-a-uuid", "", "a1b2c3d4", f"{CID}&x=1"])
async def test_invalid_commit_id_is_rejected_before_sending(client, api, bad):
    with pytest.raises(ValueError, match="commit"):
        await client.update_metadata("doc-1", {"a": "b"}, commit_id=bad)
    with pytest.raises(ValueError, match="commit"):
        await client.finalize_commit(bad)
    assert api.requests == []


@pytest.mark.parametrize("policy", [Policy()])
async def test_read_only_policy_blocks_commits(client, api):
    with pytest.raises(PolicyDenied):
        await client.open_commit()
    with pytest.raises(PolicyDenied):
        await client.finalize_commit(CID)
    assert api.requests == []


SANDBOX = ("dev", "docs", "documents", "sandbox")


@pytest.mark.parametrize(
    "policy",
    [
        Policy(
            access=Access.WRITE,
            default_access=Access.READ,
            scopes=(Scope(SANDBOX, Access.WRITE),),
        )
    ],
)
async def test_writes_in_commit_are_still_checked_per_path(client, api):
    api.add("POST", COMMITS, status=201, json={"uuid": CID})
    api.add(
        "GET",
        f"{REST}/doc-out",
        text="<resource><xmldb-uri>main/docs/documents/x.dita</xmldb-uri></resource>",
    )
    cid = await client.open_commit()
    with pytest.raises(PolicyDenied):
        await client.update_metadata("doc-out", {"a": "b"}, commit_id=cid)
    assert [r.method for r in api.requests] == ["POST", "GET"]


def test_metadata_body_root_is_metadata():
    # Per the V1 spec; the commit-scoped writes doc's <resource> example is loose.
    root = ET.fromstring('<metadata><meta name="status">review</meta></metadata>')
    assert root.tag == "metadata"
