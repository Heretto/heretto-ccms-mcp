"""Publishing: allowlisted scenarios only, runs as a write to the map's
location, and output is unpacked safely for the agent to inspect."""

import io
import json
import os
import zipfile

import mcp.types as types
import pytest

from heretto_ccms_mcp import server as server_module
from heretto_ccms_mcp.policy import Access, Policy, Scope


@pytest.fixture(autouse=True)
def publishing_turned_on(settings):
    """The publishing tools are beta: off unless turned on."""
    settings.heretto_enable_tools = ",".join(sorted(server_module.PUBLISH_TOOLS))


V2 = "/ezdnxtgen/api/v2"
MAP = "0f8e2a10-1d2c-11f1-8000-0000000000aa"
JOB = "850c75a3-45f0-4178-8773-b80b8e152e92"
SCENARIOS = {
    "content": [
        {"id": 500009, "name": "DITA-OT 4.3.5"},
        {"id": 8, "name": "Publish to Zendesk"},
    ]
}
PARAMETERS = [
    {
        "name": "transtype",
        "displayName": "Output type",
        "type": "option",
        "value": None,
        "options": [
            {"displayName": None, "value": "html5"},
            {"displayName": None, "value": "pdf"},
        ],
    },
    {
        "name": "args.filter",
        "displayName": "Ditaval",
        "type": "file_uuid_picker",
        "value": None,
        "options": [],
    },
]


async def call(name, arguments):
    handler = server_module.server.request_handlers[types.CallToolRequest]
    request = types.CallToolRequest(
        method="tools/call",
        params=types.CallToolRequestParams(name=name, arguments=arguments),
    )
    result = (await handler(request)).root
    text = result.content[0].text
    return {"error": text} if result.isError else json.loads(text)


@pytest.fixture
def publishing(server, settings, api, tmp_path):
    settings.heretto_publish_scenarios = "500009"
    settings.heretto_state_dir = str(tmp_path / "state")
    api.add("GET", f"{V2}/publishes/scenarios", json=SCENARIOS)
    api.add("GET", f"{V2}/publishes/scenarios/500009/parameters", json=PARAMETERS)
    return server


async def test_publishing_tools_are_listed_only_with_allowed_scenarios(
    server, settings
):
    tools = {
        "list_publishing_scenarios",
        "publish",
        "get_publish_job",
        "download_publish_output",
    }
    assert not tools & {t.name for t in await server.handle_list_tools()}
    settings.heretto_publish_scenarios = "500009"
    assert tools <= {t.name for t in await server.handle_list_tools()}


async def test_only_allowed_scenarios_are_listed(publishing):
    result = await call("list_publishing_scenarios", {})
    assert result == [
        {
            "id": 500009,
            "name": "DITA-OT 4.3.5",
            "parameters": [
                {
                    "name": "transtype",
                    "label": "Output type",
                    "default": None,
                    "options": ["html5", "pdf"],
                },
                {
                    "name": "args.filter",
                    "label": "Ditaval",
                    "default": None,
                    "options": [],
                },
            ],
        }
    ]


async def test_publish_starts_a_job(publishing, api):
    api.add("POST", f"{V2}/files/{MAP}/publishes", json={"jobId": JOB})
    result = await call(
        "publish",
        {
            "map_id": MAP,
            "scenario_id": 500009,
            "parameters": {"transtype": "pdf"},
            "description": "Review build",
        },
    )
    assert result == {"job_id": JOB, "map_id": MAP, "scenario_id": 500009}
    body = json.loads(api.last.content)
    # Heretto needs a list holding one name→value object; {"name","value"} fails.
    assert body == {
        "scenario": 500009,
        "description": "Review build",
        "parameters": [{"transtype": "pdf"}],
    }


@pytest.mark.parametrize(
    "arguments,message",
    [
        ({"scenario_id": 8}, "not allowed"),
        ({"scenario_id": 500009, "parameters": {"transtype": "docx"}}, "pdf"),
        ({"scenario_id": 500009, "parameters": {"args.secret": "x"}}, "transtype"),
        ({"scenario_id": 500009, "map_id": "../x"}, "UUID"),
    ],
)
async def test_publish_refuses_what_isnt_allowed(publishing, api, arguments, message):
    result = await call("publish", {"map_id": MAP, **arguments})
    assert message in result["error"]
    assert not [r for r in api.requests if r.method == "POST"]


@pytest.mark.parametrize("policy", [Policy(Access.READ, Access.READ)])
async def test_publish_needs_write_access_to_the_map(publishing, api):
    result = await call("publish", {"map_id": MAP, "scenario_id": 500009})
    assert "error" in result
    assert not [r for r in api.requests if r.method == "POST"]


def job(status, result=None):
    return {
        "jobId": JOB,
        "scenarioId": 500009,
        "status": {"status": status, "result": result, "positionInQueue": 0},
        "startDateTime": "2026-11-05T00:45Z",
        "finishDateTime": "2026-11-05T00:46Z" if status == "DONE" else None,
    }


async def test_get_publish_job_reports_status(publishing, api):
    api.add("GET", f"{V2}/files/{MAP}/publishes/{JOB}", json=job("DONE", "SUCCESS"))
    result = await call("get_publish_job", {"map_id": MAP, "job_id": JOB})
    assert result == {
        "job_id": JOB,
        "scenario_id": 500009,
        "done": True,
        "status": "DONE",
        "result": "SUCCESS",
        "position_in_queue": 0,
        "started": "2026-11-05T00:45Z",
        "finished": "2026-11-05T00:46Z",
    }


async def test_get_publish_job_can_wait(publishing, api, monkeypatch):
    api.add_sequence(
        "GET",
        f"{V2}/files/{MAP}/publishes/{JOB}",
        [job("RUNNING"), job("RUNNING"), job("DONE", "FAIL")],
    )
    sleeps = []

    async def no_sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(server_module.asyncio, "sleep", no_sleep)
    result = await call(
        "get_publish_job", {"map_id": MAP, "job_id": JOB, "wait_seconds": 120}
    )
    assert (result["done"], result["result"]) == (True, "FAIL")
    assert len(sleeps) == 2


def zipped(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buffer.getvalue()


async def test_download_unpacks_the_output_for_inspection(
    publishing, api, settings, tmp_path
):
    log = "Run started\n[DOTX023E][ERROR] Unable to retrieve navtitle\nBuild finished\n"
    api.add(
        "GET",
        f"{V2}/files/{MAP}/publishes/{JOB}/assets-all",
        content=zipped(
            {"ot-output/pdf/guide.pdf": b"%PDF-1.7", "ot-output/pdf/log.txt": log}
        ),
    )
    result = await call("download_publish_output", {"map_id": MAP, "job_id": JOB})
    folder = tmp_path / "state" / "publish" / JOB
    assert result["folder"] == str(folder)
    assert {f["path"] for f in result["files"]} == {
        str(folder / "ot-output/pdf/guide.pdf"),
        str(folder / "ot-output/pdf/log.txt"),
    }
    assert (folder / "ot-output/pdf/guide.pdf").read_bytes() == b"%PDF-1.7"
    assert result["log_problems"] == ["[DOTX023E][ERROR] Unable to retrieve navtitle"]
    assert api.last.headers["Accept"] == "application/octet-stream"


async def test_download_reports_warnings_apart_from_problems(publishing, api):
    log = (
        "[WARN] The contents of fo:block exceed the available area\n"
        "[DOTX040W][WARN] Unable to find key\n"
        "[DOTX023E][ERROR] Unable to retrieve navtitle\n"
        "Build finished\n"
    )
    api.add(
        "GET",
        f"{V2}/files/{MAP}/publishes/{JOB}/assets-all",
        content=zipped({"ot-output/pdf/log.txt": log}),
    )
    result = await call("download_publish_output", {"map_id": MAP, "job_id": JOB})
    assert result["log_problems"] == ["[DOTX023E][ERROR] Unable to retrieve navtitle"]
    assert result["log_warnings"] == [
        "[WARN] The contents of fo:block exceed the available area",
        "[DOTX040W][WARN] Unable to find key",
    ]
    assert result["log_warning_count"] == 2


async def test_download_counts_warnings_beyond_the_listed_ones(publishing, api):
    api.add(
        "GET",
        f"{V2}/files/{MAP}/publishes/{JOB}/assets-all",
        content=zipped({"ot-output/pdf/log.txt": "[WARN] Overflow\n" * 60}),
    )
    result = await call("download_publish_output", {"map_id": MAP, "job_id": JOB})
    assert len(result["log_warnings"]) == 50
    assert result["log_warning_count"] == 60


@pytest.mark.parametrize("name", ["../escape.txt", "/abs.txt", "a/../../escape.txt"])
async def test_download_refuses_paths_that_leave_the_folder(
    publishing, api, tmp_path, name
):
    api.add(
        "GET",
        f"{V2}/files/{MAP}/publishes/{JOB}/assets-all",
        content=zipped({name: b"x"}),
    )
    result = await call("download_publish_output", {"map_id": MAP, "job_id": JOB})
    assert "outside" in result["error"]
    assert not (tmp_path / "escape.txt").exists()


# Scoped reads: output and file parameters can carry content from anywhere

PUB = ("dev", "docs", "documents", "pub")
SECRET_FILE = "0f8e2a10-1d2c-11f1-8000-0000000000bb"
SCOPED = Policy(Access.WRITE, Access.NONE, scopes=(Scope(PUB, Access.WRITE),))


def locate(api, resource_id, path):
    api.add(
        "GET",
        f"/rest/all-files/{resource_id}",
        text=f"<resource id='x'><xmldb-uri>{'/'.join(path)}</xmldb-uri></resource>",
    )


@pytest.mark.parametrize("policy", [SCOPED])
async def test_download_is_refused_while_reads_are_scoped(publishing, api):
    locate(api, MAP, PUB + ("guide.ditamap",))
    api.add(
        "GET",
        f"{V2}/files/{MAP}/publishes/{JOB}/assets-all",
        content=zipped({"out/secret.html": b"hidden"}),
    )
    result = await call("download_publish_output", {"map_id": MAP, "job_id": JOB})
    assert "scoped" in result["error"] or "limited" in result["error"]
    assert not [r for r in api.requests if "assets-all" in r.url.path]


@pytest.mark.parametrize("policy", [SCOPED])
async def test_download_is_not_listed_while_reads_are_scoped(publishing):
    names = {t.name for t in await server_module.handle_list_tools()}
    assert "download_publish_output" not in names
    assert "publish" in names


@pytest.mark.parametrize("policy", [SCOPED])
async def test_file_parameters_must_be_readable(publishing, api):
    locate(api, MAP, PUB + ("guide.ditamap",))
    locate(api, SECRET_FILE, ("dev", "docs", "documents", "secret", "f.ditaval"))
    api.add("POST", f"{V2}/files/{MAP}/publishes", json={"jobId": JOB})
    result = await call(
        "publish",
        {
            "map_id": MAP,
            "scenario_id": 500009,
            "parameters": {"args.filter": SECRET_FILE},
        },
    )
    assert "error" in result
    assert not [r for r in api.requests if r.method == "POST"]


@pytest.mark.parametrize("policy", [SCOPED])
async def test_readable_file_parameters_are_allowed(publishing, api):
    readable = "0f8e2a10-1d2c-11f1-8000-0000000000cc"
    locate(api, MAP, PUB + ("guide.ditamap",))
    locate(api, readable, PUB + ("f.ditaval",))
    api.add("POST", f"{V2}/files/{MAP}/publishes", json={"jobId": JOB})
    result = await call(
        "publish",
        {"map_id": MAP, "scenario_id": 500009, "parameters": {"args.filter": readable}},
    )
    assert result["job_id"] == JOB


# Unpacking: private, bounded, all or nothing


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes, links and FIFOs")
async def test_output_is_private_even_without_writes(publishing, api, tmp_path):
    api.add(
        "GET",
        f"{V2}/files/{MAP}/publishes/{JOB}/assets-all",
        content=zipped({"a/x.txt": b"x", "log.txt": b"done"}),
    )
    await call("download_publish_output", {"map_id": MAP, "job_id": JOB})
    state = tmp_path / "state"
    for folder in (state, state / "publish", state / "publish" / JOB):
        assert folder.stat().st_mode & 0o777 == 0o700, folder
    assert (state / "publish" / JOB / "log.txt").stat().st_mode & 0o777 == 0o600


async def test_output_with_too_many_files_is_refused(
    publishing, api, tmp_path, monkeypatch
):
    monkeypatch.setattr(server_module, "MAX_OUTPUT_FILES", 3)
    api.add(
        "GET",
        f"{V2}/files/{MAP}/publishes/{JOB}/assets-all",
        content=zipped({f"f{n}.txt": b"x" for n in range(4)}),
    )
    result = await call("download_publish_output", {"map_id": MAP, "job_id": JOB})
    assert "files" in result["error"]
    assert not (tmp_path / "state" / "publish" / JOB).exists()


async def test_a_new_download_replaces_the_old_one(publishing, api, tmp_path):
    url = f"{V2}/files/{MAP}/publishes/{JOB}/assets-all"
    api.add("GET", url, content=zipped({"a": b"file"}))
    await call("download_publish_output", {"map_id": MAP, "job_id": JOB})
    api.add("GET", url, content=zipped({"a/b.txt": b"now a folder"}))
    result = await call("download_publish_output", {"map_id": MAP, "job_id": JOB})
    folder = tmp_path / "state" / "publish" / JOB
    assert [f["path"] for f in result["files"]] == [str(folder / "a" / "b.txt")]


async def test_conflicting_entries_fail_cleanly(publishing, api, tmp_path):
    api.add(
        "GET",
        f"{V2}/files/{MAP}/publishes/{JOB}/assets-all",
        content=zipped({"a": b"file", "a/b.txt": b"x"}),
    )
    result = await call("download_publish_output", {"map_id": MAP, "job_id": JOB})
    assert "couldn't be unpacked" in result["error"]
    assert str(tmp_path) not in result["error"]
    assert not (tmp_path / "state" / "publish" / JOB).exists()
    assert [p.name for p in (tmp_path / "state" / "publish").iterdir()] == []
