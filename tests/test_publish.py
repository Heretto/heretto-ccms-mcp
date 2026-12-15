"""Publishing: allowlisted scenarios only, runs as a write to the map's
location, and output is unpacked safely for the agent to inspect."""

import gzip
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
    # Asking first (the default) has tests of its own (test_approvals.py).
    settings.heretto_ask = "publish:allow"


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
    api.add("GET", f"{V2}/files/{MAP}/publishes", json=history(JOB))
    return server


def history(*job_ids, page=0, pages=1):
    """A page of a map's publishing history, as Heretto lists it."""
    return {
        "content": [{"jobId": j, "scenarioId": 500009} for j in job_ids],
        "number": page,
        "totalPages": pages,
    }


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


LOCALES = [{"localeName": "de-de", "localeDisplayName": "German"}]


async def test_publish_in_a_language_adds_the_locale(publishing, api):
    # Heretto publishes a translation when the parameters carry "locale" (it
    # isn't a scenario parameter); the map stays the source map.
    api.add("GET", f"{V2}/localization-jobs/system-locales", json=LOCALES)
    api.add("POST", f"{V2}/files/{MAP}/publishes", json={"jobId": JOB})
    result = await call(
        "publish",
        {
            "map_id": MAP,
            "scenario_id": 500009,
            "parameters": {"transtype": "pdf"},
            "locale": "DE-DE",
        },
    )
    assert result["job_id"] == JOB
    body = json.loads(api.last.content)
    assert body["parameters"] == [{"transtype": "pdf", "locale": "de-de"}]


async def test_publish_refuses_an_unknown_locale(publishing, api):
    api.add("GET", f"{V2}/localization-jobs/system-locales", json=LOCALES)
    result = await call(
        "publish", {"map_id": MAP, "scenario_id": 500009, "locale": "xx-xx"}
    )
    assert "Unknown locale" in result["error"]
    assert not [r for r in api.requests if r.method == "POST"]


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
    # The job is checked against the map's history once, not on every poll.
    assert len(history_reads(api)) == 1


# A job is fetched by its ID alone: Heretto answers for any file ID in the
# URL (seen live, 2026-12-01), so the job must be in the map's own history.

OTHER_JOB = "11111111-2222-4333-8444-555555555555"


def history_reads(api):
    return [r for r in api.requests if r.url.path == f"{V2}/files/{MAP}/publishes"]


@pytest.mark.parametrize("tool", ["get_publish_job", "download_publish_output"])
async def test_a_job_of_another_map_is_refused(publishing, api, tool):
    failed_job_with_log(api)
    api.add("GET", f"{V2}/files/{MAP}/publishes", json=history(OTHER_JOB))
    result = await call(tool, {"map_id": MAP, "job_id": JOB})
    assert "isn't a publishing job of map" in result["error"], result
    assert not [r for r in api.requests if JOB in r.url.path]


async def test_the_maps_history_is_read_page_by_page(publishing, api):
    api.add("GET", JOB_URL, json=job("DONE", "SUCCESS"))
    api.add_sequence(
        "GET",
        f"{V2}/files/{MAP}/publishes",
        [history(OTHER_JOB, page=0, pages=2), history(JOB, page=1, pages=2)],
    )
    result = await call("get_publish_job", {"map_id": MAP, "job_id": JOB})
    assert result["result"] == "SUCCESS", result
    pages = [r.url.params["page"] for r in history_reads(api)]
    assert pages == ["0", "1"]


# Why a job failed: error lines from its log

JOB_URL = f"{V2}/files/{MAP}/publishes/{JOB}"
FAILED_LOG = """\
==> Move metadata entries
DITAOT-WORKER-ERROR: Error: [DOTJ021E] No output generated for 'file:/home/dita-ot/x1/source/0/c-bad.dita' because the resource is not valid DITA.
Warning: file:/home/dita-ot/x1/source/0/probe.ditamap:3:864: [DOTX023W]: Unable to retrieve navtitle
DITAOT-WORKER-ERROR: Error: file:/home/dita-ot/x1/source/0/probe.ditamap:3:864: [DOTX008E] The resource cannot be loaded.
[ERROR] Anttask - Error rendering fo file: /home/dita-ot/x1/ot-temp/topic.fo
DITAOT-WORKER-ERROR: Error: Build failed with an exception: [PDFX013F] The PDF file '/home/dita-ot/x1/ot-output/pdf/probe.pdf' cannot be generated.
DITAOT-WORKER-ERROR: \tat org.dita.dost.ant.DITAOTFailTask.execute(DITAOTFailTask.java:100)
DITAOT-WORKER-ERROR: Caused by: [PDFX013F] again
DITAOT-WORKER-ERROR: \t... 42 more
DITAOT-WORKER-ERROR: Error: [DOTJ021E] No output generated for 'file:/home/dita-ot/x1/source/0/c-bad.dita' because the resource is not valid DITA.
DITAOT-WORKER-ERROR: BUILD FAILED in 9 seconds
"""


def assets(*paths):
    return {"content": [{"filePath": p} for p in paths], "totalElements": len(paths)}


def failed_job_with_log(api, log=FAILED_LOG):
    api.add("GET", JOB_URL, json=job("DONE", "FAIL"))
    api.add(
        "GET",
        f"{JOB_URL}/assets",
        json=assets(
            "ot-output/pdf/install-log.txt",
            "ot-output/pdf/log.txt",
            "ot-output/pdf/ot-runner-log.txt",
        ),
    )
    api.add("GET", f"{JOB_URL}/assets/ot-output/pdf/log.txt", text=log)


async def test_a_failed_job_says_why(publishing, api):
    failed_job_with_log(api)
    result = await call("get_publish_job", {"map_id": MAP, "job_id": JOB})
    assert result["result"] == "FAIL"
    assert result["errors"] == [
        "Error: [DOTJ021E] No output generated for 'c-bad.dita' because the "
        "resource is not valid DITA.",
        "Error: probe.ditamap:3:864: [DOTX008E] The resource cannot be loaded.",
        "[ERROR] Anttask - Error rendering fo file: topic.fo",
        "Error: Build failed with an exception: [PDFX013F] The PDF file "
        "'probe.pdf' cannot be generated.",
        "BUILD FAILED in 9 seconds",
    ]
    assert "errors_note" not in result
    fetched = [r for r in api.requests if "/assets/" in r.url.path]
    assert [r.url.path for r in fetched] == [f"{JOB_URL}/assets/ot-output/pdf/log.txt"]
    assert fetched[0].headers["Accept"] == "application/octet-stream"
    assert not [r for r in api.requests if "assets-all" in r.url.path]


async def test_a_compressed_log_is_read(publishing, api):
    # Heretto gzips logs; the capped read decodes them once, not twice.
    failed_job_with_log(api)
    api.add(
        "GET",
        f"{JOB_URL}/assets/ot-output/pdf/log.txt",
        content=gzip.compress(FAILED_LOG.encode()),
        headers={"Content-Encoding": "gzip"},
    )
    result = await call("get_publish_job", {"map_id": MAP, "job_id": JOB})
    assert len(result["errors"]) == 5


async def test_the_runner_log_is_read_when_there_is_no_build_log(publishing, api):
    api.add("GET", JOB_URL, json=job("DONE", "FAIL"))
    api.add("GET", f"{JOB_URL}/assets", json=assets("out/ot-runner-log.txt"))
    api.add(
        "GET",
        f"{JOB_URL}/assets/out/ot-runner-log.txt",
        text="INFO: DITAOT-WORKER-ERROR: Error: [DOTX008E] Not loaded\n",
    )
    result = await call("get_publish_job", {"map_id": MAP, "job_id": JOB})
    assert result["errors"] == ["Error: [DOTX008E] Not loaded"]


async def test_errors_are_capped(publishing, api):
    log = "".join(f"[DOTX{i:03d}E] {'x' * 400}\n" for i in range(30))
    failed_job_with_log(api, log)
    result = await call("get_publish_job", {"map_id": MAP, "job_id": JOB})
    assert len(result["errors"]) == 20
    assert all(len(line) == 300 for line in result["errors"])


@pytest.mark.parametrize("listing", [assets(), None])
async def test_a_job_that_failed_before_dita_ot_ran(publishing, api, listing):
    api.add("GET", JOB_URL, json=job("DONE", "FAIL"))
    if listing is not None:
        api.add("GET", f"{JOB_URL}/assets", json=listing)  # else 404
    result = await call("get_publish_job", {"map_id": MAP, "job_id": JOB})
    assert result["result"] == "FAIL"
    assert result["errors"] == []
    assert "before DITA-OT ran" in result["errors_note"]


async def test_a_log_without_error_lines(publishing, api):
    failed_job_with_log(api, "==> Build FO\nWarning: [DOTX023W] navtitle\n")
    result = await call("get_publish_job", {"map_id": MAP, "job_id": JOB})
    assert result["errors"] == []
    assert "no error lines" in result["errors_note"]


async def test_an_oversized_log_isnt_read(publishing, api, monkeypatch):
    from heretto_ccms_mcp import client as client_module

    monkeypatch.setattr(client_module, "MAX_LOG_BYTES", 100)
    failed_job_with_log(api)
    result = await call("get_publish_job", {"map_id": MAP, "job_id": JOB})
    assert (result["done"], result["result"]) == (True, "FAIL")
    assert result["errors"] == []
    assert "too large" in result["errors_note"]


async def test_a_failed_log_read_doesnt_fail_the_check(publishing, api):
    api.add("GET", JOB_URL, json=job("DONE", "FAIL"))
    api.add("GET", f"{JOB_URL}/assets", status=500)
    result = await call("get_publish_job", {"map_id": MAP, "job_id": JOB})
    assert (result["done"], result["result"]) == (True, "FAIL")
    assert result["errors"] == []
    assert "couldn't be read" in result["errors_note"]
    assert "http" not in result["errors_note"].lower()


async def test_logs_are_read_only_for_failed_jobs(publishing, api):
    api.add("GET", JOB_URL, json=job("DONE", "SUCCESS"))
    result = await call("get_publish_job", {"map_id": MAP, "job_id": JOB})
    assert "errors" not in result
    assert not [r for r in api.requests if "/assets" in r.url.path]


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
async def test_failed_jobs_say_why_while_reads_are_scoped(publishing, api):
    # Only error lines, capped and cut to file names, while the output itself
    # stays out of reach (see docs/SECURITY.md).
    locate(api, MAP, PUB + ("guide.ditamap",))
    failed_job_with_log(api)
    result = await call("get_publish_job", {"map_id": MAP, "job_id": JOB})
    assert len(result["errors"]) == 5
    assert not [e for e in result["errors"] if "/home/" in e]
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


async def test_the_publish_question_names_the_language(
    publishing, api, monkeypatch, tmp_path
):
    """Approving the source mustn't approve a translation, and the person sees
    which one (2026-12-14 review)."""
    asked = []

    from heretto_ccms_mcp.state import AgentState
    from heretto_ccms_mcp.workflow import WorkManager

    here = server_module.here
    manager = WorkManager(
        here.client,
        server_module.build_workflow_settings(server_module.policy_config(here.settings)),
        AgentState(tmp_path, "acct"),
        agent_id="docs-bot",
        client_info=lambda: "test",
    )

    async def ask(action, key, question):
        asked.append((action, key, question))

    monkeypatch.setattr(manager, "ask", ask)
    monkeypatch.setattr(here, "manager", manager)
    api.add("GET", f"{V2}/localization-jobs/system-locales", json=LOCALES)
    api.add("POST", f"{V2}/files/{MAP}/publishes", json={"jobId": JOB})
    for extra in ({}, {"locale": "de-de"}):
        result = await call("publish", {"map_id": MAP, "scenario_id": 500009, **extra})
        assert "error" not in result, result
    (_, source_key, source_q), (_, german_key, german_q) = asked
    assert source_key != german_key
    assert "de-de" in german_q and "de-de" not in source_q
