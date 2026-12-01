"""Guarantees of the publishing tools: off unless scenarios are allowed,
checked against the map's location, and IDs that can't redirect a request.
Each test fails if the guard it names is removed."""

import pytest

from heretto_ccms_mcp.policy import Access, Policy, Scope

from . import test_publish

# Publishing is beta; test_publish turns it on for every test.
publishing_turned_on = test_publish.publishing_turned_on
publishing = test_publish.publishing
call = test_publish.call
job = test_publish.job
locate = test_publish.locate
zipped = test_publish.zipped
V2, MAP, JOB = test_publish.V2, test_publish.MAP, test_publish.JOB

PUB = ("dev", "docs", "documents", "pub")
SECRET = ("dev", "docs", "documents", "secret")
JOB_READS = ["get_publish_job", "download_publish_output"]


def job_responses(api):
    api.add("GET", f"{V2}/files/{MAP}/publishes", json=test_publish.history(JOB))
    api.add("GET", f"{V2}/files/{MAP}/publishes/{JOB}", json=job("DONE", "SUCCESS"))
    api.add(
        "GET",
        f"{V2}/files/{MAP}/publishes/{JOB}/assets-all",
        content=zipped({"log.txt": b"Build finished\n"}),
    )


def publish_requests(api):
    return [str(r.url) for r in api.requests if "/publishes/" in r.url.path]


@pytest.mark.parametrize("tool", JOB_READS)
async def test_job_reads_are_refused_without_allowed_scenarios(
    server, settings, api, tmp_path, tool
):
    settings.heretto_state_dir = str(tmp_path / "state")
    job_responses(api)
    result = await call(tool, {"map_id": MAP, "job_id": JOB})
    assert "HERETTO_PUBLISH_SCENARIOS" in result.get("error", ""), result
    assert not api.requests


# Reading a job is checked against the map's location. Content reads aren't
# path-sensitive here (only these operations are denied under secret/), so
# download_publish_output reaches its own check.
DENIED_UNDER_SECRET = Policy(
    Access.READ,
    Access.READ,
    scopes=(Scope(SECRET, Access.READ, deny=frozenset(JOB_READS)),),
)


@pytest.mark.parametrize("policy", [DENIED_UNDER_SECRET])
@pytest.mark.parametrize("tool", JOB_READS)
async def test_job_reads_are_checked_against_the_maps_location(
    publishing, api, client, tool
):
    assert not client.policy.path_sensitive("get_document_content")
    job_responses(api)
    locate(api, MAP, PUB + ("guide.ditamap",))
    allowed = await call(tool, {"map_id": MAP, "job_id": JOB})
    assert "error" not in allowed, allowed  # the same call is fine elsewhere

    api.requests.clear()
    locate(api, MAP, SECRET + ("guide.ditamap",))
    result = await call(tool, {"map_id": MAP, "job_id": JOB})
    assert "error" in result, result
    assert not publish_requests(api)


@pytest.mark.parametrize(
    "policy", [Policy(Access.READ, Access.NONE, scopes=(Scope(PUB, Access.READ),))]
)
async def test_get_publish_job_is_refused_outside_the_read_scope(publishing, api):
    job_responses(api)
    locate(api, MAP, PUB + ("guide.ditamap",))
    allowed = await call("get_publish_job", {"map_id": MAP, "job_id": JOB})
    assert allowed["done"] is True

    api.requests.clear()
    locate(api, MAP, SECRET + ("guide.ditamap",))
    result = await call("get_publish_job", {"map_id": MAP, "job_id": JOB})
    assert "error" in result, result
    assert not publish_requests(api)


BAD_ID = "../../x?y=1#"


@pytest.mark.parametrize("field", ["map_id", "job_id"])
@pytest.mark.parametrize("tool", JOB_READS)
async def test_job_reads_take_only_plain_ids(publishing, api, tool, field):
    api.requests.clear()  # the publishing fixture's own setup
    job_responses(api)
    result = await call(tool, {"map_id": MAP, "job_id": JOB, field: BAD_ID})
    assert "Invalid" in result.get("error", ""), result
    assert not api.requests, [str(r.url) for r in api.requests]


async def test_publish_takes_only_a_plain_map_id(publishing, api):
    api.add("POST", f"{V2}/files/{MAP}/publishes", json={"jobId": JOB})
    result = await call("publish", {"map_id": BAD_ID, "scenario_id": 500009})
    assert "Invalid" in result.get("error", ""), result
    assert not [r for r in api.requests if r.method != "GET"]
    assert all(r.url.path.startswith(f"{V2}/publishes/scenarios") for r in api.requests)
