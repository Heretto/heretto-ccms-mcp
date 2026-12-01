"""Publishing a map to PDF through the tools: start, wait, download."""

from pathlib import Path

import pytest

from .harness import ToolError

# DITA-OT 4.3.5 on the test tenant; override with HERETTO_TEST_PDF_SCENARIO.
SCENARIO = 500009

TOPIC = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<!DOCTYPE concept PUBLIC "-//OASIS//DTD DITA Concept//EN" "concept.dtd">\n'
    '<concept id="c-about"><title>About the meter</title><shortdesc>The meter '
    "measures flow.</shortdesc><conbody><p>Publishing test.</p></conbody></concept>"
).encode()
MAP = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<!DOCTYPE map PUBLIC "-//OASIS//DTD DITA Map//EN" "map.dtd">\n'
    '<map><title>Publishing test</title><topicref href="c-about.dita"/></map>'
).encode()


@pytest.fixture
def publishing(live_settings, monkeypatch, tmp_path):
    import os

    scenario = int(os.environ.get("HERETTO_TEST_PDF_SCENARIO", SCENARIO))
    monkeypatch.setattr(live_settings, "heretto_publish_scenarios", str(scenario))
    monkeypatch.setattr(live_settings, "heretto_state_dir", str(tmp_path / "state"))
    return scenario


async def test_publish_a_map_to_pdf(sandbox, tools, publishing):
    await sandbox.client.create_document(sandbox.folder_id, "c-about.dita", TOPIC)
    map_id = await sandbox.client.create_document(
        sandbox.folder_id, "test.ditamap", MAP
    )

    scenarios = await tools.call("list_publishing_scenarios")
    assert [s["id"] for s in scenarios] == [publishing]
    with pytest.raises(ToolError, match="not allowed"):
        await tools.call("publish", map_id=map_id, scenario_id=8)

    job = await tools.call(
        "publish",
        map_id=map_id,
        scenario_id=publishing,
        parameters={"transtype": "pdf"},
        description="MCP integration test",
    )
    status = await tools.call(
        "get_publish_job", map_id=map_id, job_id=job["job_id"], wait_seconds=600
    )
    assert status["done"], status
    assert status["result"] == "SUCCESS", status

    output = await tools.call(
        "download_publish_output", map_id=map_id, job_id=job["job_id"]
    )
    pdfs = [Path(f["path"]) for f in output["files"] if f["path"].endswith(".pdf")]
    assert pdfs, output
    assert pdfs[0].read_bytes().startswith(b"%PDF")


# A topic without a DOCTYPE: DITA-OT can't load it, so the PDF build fails. The
# server's create_document refuses this, so the test uses the client directly.
NO_DOCTYPE = (
    b'<?xml version="1.0" encoding="UTF-8"?>\n'
    b'<concept id="c-bad"><title>No doctype</title><conbody><p>x</p></conbody>'
    b"</concept>"
)
BAD_MAP = (
    b'<?xml version="1.0" encoding="UTF-8"?>\n'
    b'<!DOCTYPE map PUBLIC "-//OASIS//DTD DITA Map//EN" "map.dtd">\n'
    b'<map><title>Failing build</title><topicref href="c-bad.dita"/></map>'
)


async def test_a_failed_job_says_why(sandbox, tools, publishing):
    await sandbox.client.create_document(sandbox.folder_id, "c-bad.dita", NO_DOCTYPE)
    map_id = await sandbox.client.create_document(
        sandbox.folder_id, "bad.ditamap", BAD_MAP
    )
    job = await tools.call(
        "publish",
        map_id=map_id,
        scenario_id=publishing,
        parameters={"transtype": "pdf"},
        description="MCP integration test: failing build",
    )
    status = await tools.call(
        "get_publish_job", map_id=map_id, job_id=job["job_id"], wait_seconds=300
    )
    assert status["done"], status
    assert status["result"] == "FAIL", status
    errors = status["errors"]
    assert errors and len(errors) <= 20, status
    assert all(len(e) <= 300 for e in errors)
    assert any("c-bad.dita" in e for e in errors), errors
    assert any("BUILD FAILED" in e for e in errors), errors
    assert not any("/home/" in e or " at org." in e for e in errors), errors

    # Heretto answers for the job under any file ID, so a job is checked
    # against the map's own history: under another map it is refused.
    other = await sandbox.client.create_document(
        sandbox.folder_id, "other.ditamap", BAD_MAP
    )
    for tool in ("get_publish_job", "download_publish_output"):
        with pytest.raises(ToolError, match="isn't a publishing job of map"):
            await tools.call(tool, map_id=other, job_id=job["job_id"])
