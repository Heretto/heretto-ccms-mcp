"""Localization on the live tenant: reading the translated fixture, and starting
one job in the run folder.

The fixture is a copy of the FlowMeter corpus at FIXTURE_PATH, with job 1449
(XLIFF package, de-de and fr-fr) translated round trip and completed, then
t-zeroing-the-meter.dita and t-setting-the-units.dita changed, so their
translations are out of date (story s21 keeps the fixture in that state; see
docs/internal/heretto-localization-api-2026-11.md). Its IDs are this tenant's;
the tests skip where the fixture isn't there.
"""

import httpx
import pytest
import pytest_asyncio

from heretto_ccms_mcp.policy import PolicyDenied

from .harness import ToolError

pytestmark = pytest.mark.integration

FIXTURE_PATH = "e2e-working/business/documents/casey/mcp-testing/e2e-seed/l10n-fixture"
MAP = "fce09a1c-e858-11f1-a9ff-57934ccacd6b"  # fm-quick-start.ditamap
CHANGED = "000580fd-e859-11f1-a9ff-4323dc4c06b8"  # t-zeroing-the-meter.dita
UNTRANSLATED = "fbd37076-e858-11f1-a9ff-3f18e25cae2f"  # c-alarms.dita, not in the map
JOB = 1449

TOPIC = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<!DOCTYPE concept PUBLIC "-//OASIS//DTD DITA Concept//EN" "concept.dtd">\n'
    '<concept id="c-about"><title>About the meter</title><shortdesc>The meter '
    "measures flow.</shortdesc><conbody><p>Localization test.</p></conbody>"
    "</concept>"
).encode()
MAP_XML = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<!DOCTYPE map PUBLIC "-//OASIS//DTD DITA Map//EN" "map.dtd">\n'
    '<map><title>Localization test</title><topicref href="c-about.dita"/></map>'
).encode()


@pytest_asyncio.fixture(loop_scope="session")
async def fixture_map(live_client):
    try:
        info = await live_client.get_document_info(MAP)
    except httpx.HTTPStatusError:
        pytest.skip("The localization fixture isn't on this tenant")
    if not (info.get("xmldb-uri") or {}).get("_text", "").startswith(FIXTURE_PATH):
        pytest.skip("The localization fixture isn't on this tenant")
    return MAP


async def test_locales_include_the_fixtures(tools):
    locales = {
        entry["locale"]: entry["name"] for entry in await tools.call("list_locales")
    }
    assert locales["fr-fr"] == "French"
    assert locales["de-de"] == "German"


async def test_the_changed_topic_needs_retranslating(tools, fixture_map):
    status = await tools.call("get_localization_status", resource_id=fixture_map)
    by_locale = {loc["locale"]: loc for loc in status["locales"]}
    assert set(by_locale) == {"de-de", "fr-fr"}
    for locale in by_locale.values():
        assert locale["status"] == "CURRENT"  # the map itself
        stale = sorted(r["path"].rsplit("/", 1)[-1] for r in locale["out_of_date"])
        assert stale == ["t-setting-the-units.dita", "t-zeroing-the-meter.dita"]
        assert CHANGED in [r["id"] for r in locale["out_of_date"]]
        # The images were never in the XLIFF job.
        untranslated = sorted(
            r["path"].rsplit("/", 1)[-1] for r in locale["untranslated"]
        )
        assert untranslated == ["flow-arrow.png", "front-panel.png", "terminals.png"]
        assert locale["counts"]["current"] == 27
        assert locale["counts"]["invalid"] == 0


async def test_a_topic_reports_its_own_status(tools, fixture_map):
    status = await tools.call(
        "get_localization_status", resource_id=CHANGED, locale="fr-fr"
    )
    assert status["locales"][0]["status"] == "OUT_OF_DATE"
    untouched = await tools.call("get_localization_status", resource_id=UNTRANSLATED)
    assert untouched["locales"] == [] and "note" in untouched
    with pytest.raises(ToolError, match="Unknown locale"):
        await tools.call("get_localization_status", resource_id=CHANGED, locale="xx-yy")


async def test_the_fixture_job_is_listed(tools, fixture_map):
    listed = await tools.call("list_localization_jobs", resource_id=fixture_map)
    (job,) = [j for j in listed["jobs"] if j["id"] == JOB]
    assert job["status"] == "completed"
    assert job["type"] == "xliffpackage"
    assert sorted(job["locales"]) == ["de-de", "fr-fr"]
    # A topic in the map finds it too.
    by_topic = await tools.call("list_localization_jobs", resource_id=CHANGED)
    assert JOB in [j["id"] for j in by_topic["jobs"]]


async def test_reads_outside_the_scope_are_refused(scoped_client, fixture_map):
    with pytest.raises(PolicyDenied):
        await scoped_client.localization_status(fixture_map)
    listed = await scoped_client.list_localization_jobs()
    assert JOB not in [j["id"] for j in listed["jobs"]]


async def test_a_job_is_started_in_the_run_folder(sandbox, tools, live_client):
    await sandbox.client.create_document(sandbox.folder_id, "c-about.dita", TOPIC)
    map_id = await sandbox.client.create_document(
        sandbox.folder_id, "test.ditamap", MAP_XML
    )
    await tools.call("begin_work", title="Localization test", intent="Start a job")
    with pytest.raises(ToolError, match="Invalid arguments"):
        await tools.call(
            "create_localization_job",
            map_id=map_id,
            locales=["fr-fr"],
            job_type="xtmpackage",
            reason="r",
        )
    result = await tools.call(
        "create_localization_job",
        map_id=map_id,
        locales=["fr-fr"],
        job_type="xliffpackage",
        notes="MCP integration test",
        reason="Checks that an agent can start a translation job",
    )
    job = result["job"]
    try:
        assert job["locales"] == ["fr-fr"]
        assert job["manager"] == live_client.settings.heretto_account
        listed = await tools.call(
            "list_localization_jobs", resource_id=map_id, status="active"
        )
        assert [j["id"] for j in listed["jobs"]] == [job["id"]]
        report = await tools.call("finish_work", summary="done")
        assert report["localization_jobs"] == [job["id"]]
    finally:
        # Cancel it, so test runs don't leave active jobs. Not an agent tool:
        # the documented REST job resource cancels on DELETE.
        response = await live_client._send(
            "DELETE",
            f"{live_client.settings.api_url}/localization-jobs/{int(job['id'])}",
        )
        assert response.status_code in (200, 204), response.status_code
