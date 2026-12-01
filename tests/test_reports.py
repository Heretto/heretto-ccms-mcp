"""Heretto's quality and insights reports: what the UI shows, as data."""

# ruff: noqa: F811  (pytest fixtures shared by import)

import csv
import io
import json
import os
import stat

import httpx
import pytest

from heretto_ccms_mcp.client import SCOPED_REPORTS, HerettoCCMSClient
from heretto_ccms_mcp.policy import Access, Policy, PolicyDenied, Scope

from .fake_heretto import FakeHeretto
from .test_server_workflow import tools  # noqa: F401

FOLDER = "1983b6ad-d48f-11f1-85c4-37fdd6ed771f"
BASE = "/ezdnxtgen/api/turbo/proxy/insights/quality"
ROW = {
    "resourceUuid": "f4eb4f12-d6e6-11f1-85c4-eb4929af896c",
    "fileName": "broken.ditamap",
    "severity": "CRITICAL",
    "category": "LINKING",
    "checkCode": "BROKEN_LINK",
    "checkName": "Broken Link",
    "message": 'Broken link: cannot resolve "x.dita"',
    "sourceLocation": "topicref",
}


class Turbo:
    def __init__(self):
        self.requests = []
        self.expired = 0

    def __call__(self, request):
        self.requests.append(request)
        path = request.url.path
        if path.startswith("/rest/all-files/"):
            return httpx.Response(
                200,
                text=f'<folder id="{FOLDER}"><xmldb-uri>repo/docs/sandbox</xmldb-uri>'
                "<name>sandbox</name></folder>",
            )
        if path == f"{BASE}/session":
            return httpx.Response(
                200,
                json={
                    "sessionId": "s1",
                    "branchName": "main",
                    "totalIssues": 3,
                    "totalResources": 2,
                    "validUntilUtc": "later",
                },
            )
        if self.expired:
            self.expired -= 1
            return httpx.Response(404)
        if path == f"{BASE}/issues":
            return httpx.Response(
                200,
                json={
                    "content": [ROW],
                    "page": {
                        "size": 25,
                        "number": 0,
                        "totalElements": 3,
                        "totalPages": 1,
                    },
                },
            )
        if path == f"{BASE}/export/csv":
            return httpx.Response(200, text="File,Severity\nbroken.ditamap,CRITICAL\n")
        return httpx.Response(404)


@pytest.fixture
def turbo():
    return Turbo()


@pytest.fixture
async def client(settings, turbo):
    http = httpx.AsyncClient(transport=httpx.MockTransport(turbo))
    client = HerettoCCMSClient(
        settings, http_client=http, policy=Policy(Access.WRITE, Access.WRITE)
    )
    yield client
    await client.aclose()


async def test_a_report_is_built_for_a_scope_and_read_as_rows(client, turbo):
    report = await client.quality_report(FOLDER, "FOLDER", page=2, size=10)
    assert report["total_issues"] == 3
    assert report["total_resources"] == 2
    assert report["branch"] == "main"
    assert report["issues"] == [ROW]
    assert report["page"]["totalPages"] == 1
    session, issues = turbo.requests[-2:]
    assert json.loads(session.content) == {"context": {"type": "FOLDER", "id": FOLDER}}
    assert json.loads(issues.content)["sessionId"] == "s1"
    assert dict(issues.url.params) == {"page": "2", "size": "10"}


@pytest.mark.parametrize("scope", ["GLOBAL", "BRANCH", "folder", ""])
async def test_only_a_folder_or_map_can_be_reported_on(client, scope):
    with pytest.raises(ValueError):
        await client.quality_report(FOLDER, scope)


async def test_page_size_is_bounded(client):
    with pytest.raises(ValueError):
        await client.quality_report(FOLDER, "FOLDER", size=1000)


async def test_an_expired_session_is_rebuilt_once(client, turbo):
    turbo.expired = 1
    report = await client.quality_report(FOLDER, "FOLDER")
    assert report["issues"] == [ROW]


async def test_a_session_that_keeps_expiring_fails(client, turbo):
    turbo.expired = 5
    with pytest.raises(httpx.HTTPStatusError):
        await client.quality_report(FOLDER, "FOLDER")


async def test_csv_comes_back_as_text(client, turbo):
    csv = await client.quality_report_csv(FOLDER, "FOLDER")
    assert csv.startswith("File,Severity")
    body = json.loads(turbo.requests[-1].content)
    assert body["sessionId"] == "s1"
    assert {"id": "fileName", "displayName": "File"} in body["columns"]


async def test_reports_are_reads_but_only_where_reading_is_allowed(settings, turbo):
    http = httpx.AsyncClient(transport=httpx.MockTransport(turbo))
    client = HerettoCCMSClient(
        settings, http_client=http, policy=Policy(Access.NONE, Access.NONE)
    )
    with pytest.raises(PolicyDenied):
        await client.quality_report(FOLDER, "FOLDER")
    await client.aclose()


async def test_the_overview_counts_a_scopes_content(settings):
    seen = []

    def handler(request):
        seen.append(request)
        if request.url.path.startswith("/rest/all-files/"):
            return httpx.Response(
                200,
                text=f'<folder id="{FOLDER}"><xmldb-uri>repo/docs/sandbox</xmldb-uri>'
                "<name>sandbox</name></folder>",
            )
        return httpx.Response(200, json={"files": 3, "words": 40})

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = HerettoCCMSClient(
        settings, http_client=http, policy=Policy(Access.WRITE, Access.WRITE)
    )
    assert await client.content_overview(FOLDER, "FOLDER") == {"files": 3, "words": 40}
    assert seen[-1].method == "GET"
    assert dict(seen[-1].url.params) == {"type": "FOLDER", "id": FOLDER}
    await client.aclose()


async def test_read_operations_still_cannot_post_elsewhere(client):
    decision = await client._authorize("get_document", FOLDER)
    with pytest.raises(PolicyDenied):
        await client._request(decision, "POST", "https://x/rest/all-files/a")


class Insights:
    def __init__(self):
        self.requests = []

    def __call__(self, request):
        path = request.url.path
        if path.startswith("/rest/all-files/"):
            return httpx.Response(
                200,
                text=f'<folder id="{FOLDER}"><xmldb-uri>repo/docs/sandbox</xmldb-uri>'
                "<name>sandbox</name></folder>",
            )
        self.requests.append(request)
        return httpx.Response(200, json={"content": ["row"]})


@pytest.fixture
def insights():
    return Insights()


@pytest.fixture
async def insights_client(settings, insights):
    http = httpx.AsyncClient(transport=httpx.MockTransport(insights))
    client = HerettoCCMSClient(
        settings, http_client=http, policy=Policy(Access.READ, Access.READ)
    )
    yield client
    await client.aclose()


INSIGHTS = "/ezdnxtgen/api/turbo/proxy/insights"


@pytest.mark.parametrize(
    "report, path",
    [
        ("content_detail", "content/detail"),
        ("reuse_fragments", "reuse/fragments"),
        ("reuse_pairs", "reuse/pairs"),
        ("reuse_rankings", "reuse/rankings"),
        ("reuse_topics", "reuse/topics"),
        ("reuse_scope", "reuse/scope"),
    ],
)
async def test_a_report_reads_one_scope_page_by_page(
    insights_client, insights, report, path
):
    result = await insights_client.insights_report(
        report, FOLDER, "MAP", page=1, size=5
    )
    assert result == {"content": ["row"]}
    request = insights.requests[-1]
    assert request.url.path == f"{INSIGHTS}/{path}"
    assert json.loads(request.content) == {"context": {"type": "MAP", "id": FOLDER}}
    assert dict(request.url.params) == {"page": "1", "size": "5"}


async def test_a_key_report_names_its_kind(insights_client, insights):
    await insights_client.insights_report("reuse_keys", FOLDER, "FOLDER", kind="TEXT")
    assert insights.requests[-1].url.path == f"{INSIGHTS}/reuse/keys/TEXT"


@pytest.mark.parametrize(
    "report, arguments",
    [
        ("everything", {"scope": "FOLDER"}),
        ("content_detail", {"scope": "GLOBAL"}),
        ("content_detail", {}),
        ("reuse_keys", {"scope": "FOLDER", "kind": "SECRET"}),
        ("links", {"scope": "FOLDER", "kind": "USES"}),
        ("relationships", {"scope": "FOLDER"}),
        ("localization_detail", {"scope": "FOLDER"}),
    ],
)
async def test_bad_report_requests_are_refused(insights_client, report, arguments):
    with pytest.raises(ValueError):
        await insights_client.insights_report(report, FOLDER, **arguments)


async def test_report_size_is_bounded(insights_client):
    with pytest.raises(ValueError):
        await insights_client.insights_report(
            "content_detail", FOLDER, "FOLDER", size=1000
        )


async def test_reports_need_read_access(settings, insights):
    http = httpx.AsyncClient(transport=httpx.MockTransport(insights))
    client = HerettoCCMSClient(
        settings, http_client=http, policy=Policy(Access.NONE, Access.NONE)
    )
    with pytest.raises(PolicyDenied):
        await client.insights_report("content_detail", FOLDER, "FOLDER")
    await client.aclose()


async def test_reads_cant_reach_insights_endpoints_that_write(insights_client):
    decision = await insights_client._authorize("get_quality_report", FOLDER)
    for path in ("views/content", "snapshot/now", "localization/jobs"):
        with pytest.raises(PolicyDenied):
            await insights_client._request(
                decision,
                "POST",
                insights_client._store_url("turbo", "proxy", "insights", path),
            )


async def test_reads_cant_post_to_reports_as_another_operation(client):
    decision = await client._authorize("get_document", FOLDER)
    with pytest.raises(PolicyDenied):
        await client._request(decision, "POST", client._insights_url("quality/issues"))


@pytest.mark.parametrize(
    "path",
    [
        "quality/session/x",
        "quality/issues/../../views/content",
        "reuse/keys/SECRET",
        "links/details",
        "relationships/session",
        "localization/detail",
    ],
)
async def test_only_the_exact_report_urls_are_reads(client, path):
    decision = await client._authorize("get_quality_report", FOLDER)
    with pytest.raises(PolicyDenied):
        await client._request(decision, "POST", client._insights_url(path))


# Read scoping: a report must not show what the agent can't read


def path_of(fake, folder_id):
    return tuple(fake.docs[folder_id].path.split("/"))


class Scoped:
    """A sandbox readable in part: secret/ inside it is not."""

    def __init__(self, fake):
        self.fake = fake
        self.sandbox = fake.add_folder("sandbox")
        sandbox = fake.docs[self.sandbox].path
        self.secret = fake.add_folder("secret", parent_path=sandbox)
        self.open = fake.add_folder("open", parent_path=sandbox)
        self.readable = fake.add_doc(self.open, "a.dita")
        self.hidden = fake.add_doc(self.secret, "b.dita")
        self.map = fake.add_doc(self.open, "guide.ditamap")
        self.policy = Policy(
            Access.READ,
            Access.NONE,
            scopes=(
                Scope(path_of(fake, self.sandbox), Access.READ),
                Scope(path_of(fake, self.secret), Access.NONE),
            ),
        )
        fake.quality_issues = [
            {"resourceUuid": self.readable, "fileName": "a.dita", "severity": "LOW"},
            {"resourceUuid": self.hidden, "fileName": "b.dita", "severity": "LOW"},
        ]


@pytest.fixture
def fake():
    return FakeHeretto()


@pytest.fixture
async def scoped(settings, fake):
    setup = Scoped(fake)
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake.handler))
    setup.client = HerettoCCMSClient(settings, http_client=http, policy=setup.policy)
    yield setup
    await setup.client.aclose()


def report_requests(fake):
    return [r for r in fake.requests if "/insights/" in r.url.path]


@pytest.mark.parametrize(
    "call",
    [
        lambda c, f: c.quality_report(f, "FOLDER"),
        lambda c, f: c.quality_report_csv(f, "FOLDER"),
        lambda c, f: c.content_overview(f, "FOLDER"),
        lambda c, f: c.insights_report("content_detail", f, "FOLDER"),
        lambda c, f: c.insights_report("reuse_keys", f, "FOLDER", kind="TEXT"),
    ],
)
async def test_a_folder_not_readable_throughout_is_refused(scoped, fake, call):
    with pytest.raises(PolicyDenied, match="all of this folder"):
        await call(scoped.client, scoped.sandbox)
    with pytest.raises(PolicyDenied):
        await call(scoped.client, scoped.secret)
    assert report_requests(fake) == []


@pytest.mark.parametrize("op", ["get_quality_report", "get_document_content"])
async def test_a_scope_inside_that_denies_reading_counts(settings, fake, op):
    setup = Scoped(fake)
    policy = Policy(
        Access.READ,
        Access.NONE,
        scopes=(
            Scope(path_of(fake, setup.sandbox), Access.READ),
            Scope(path_of(fake, setup.secret), Access.READ, frozenset({op})),
        ),
    )
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake.handler))
    client = HerettoCCMSClient(settings, http_client=http, policy=policy)
    with pytest.raises(PolicyDenied):
        await client.quality_report(setup.sandbox, "FOLDER")
    assert report_requests(fake) == []
    await client.aclose()


async def test_a_folder_readable_throughout_is_reported(scoped, fake):
    report = await scoped.client.quality_report(scoped.open, "FOLDER")
    assert report["resultsScopedByPolicy"] is True
    # Defence in depth: rows for files that can't be read are left out.
    assert [r["resourceUuid"] for r in report["issues"]] == [scoped.readable]


async def test_content_rows_are_filtered_too(scoped, fake):
    fake.content_detail = [
        {"resourceUuid": scoped.readable, "fileName": "a.dita"},
        {"resourceUuid": scoped.hidden, "fileName": "b.dita"},
        {"fileName": "no-id.dita"},
    ]
    report = await scoped.client.insights_report(
        "content_detail", scoped.open, "FOLDER"
    )
    assert report["resultsScopedByPolicy"] is True
    assert [r["fileName"] for r in report["content"]] == ["a.dita"]


# Reuse reports compare a scope's content with content wherever it is
# reused, and their rows' shape isn't known (empty on the test account), so
# they can't be checked row by row: refused while reads are scoped.
@pytest.mark.parametrize(
    "report, kind",
    [
        (r, "TEXT" if r == "reuse_keys" else None)
        for r in sorted(SCOPED_REPORTS)
        if r != "content_detail"
    ]
    + [("reuse_keys", "LINK"), ("reuse_keys", "UNUSED")],
)
@pytest.mark.parametrize("scope", ["FOLDER", "MAP"])
async def test_reuse_reports_are_refused_while_reads_are_scoped(
    scoped, fake, report, kind, scope
):
    target = scoped.open if scope == "FOLDER" else scoped.map
    fake.dependencies[scoped.map] = ["a.dita"]
    with pytest.raises(PolicyDenied, match="reuse reports"):
        await scoped.client.insights_report(report, target, scope, kind=kind)
    assert report_requests(fake) == []


async def test_exported_rows_are_filtered_too(scoped, fake):
    text = await scoped.client.quality_report_csv(scoped.open, "FOLDER")
    rows = list(csv.DictReader(io.StringIO(text)))
    assert [r["Document ID"] for r in rows] == [scoped.readable]


async def test_a_map_is_reported_only_if_what_it_uses_is_readable(scoped, fake):
    fake.dependencies[scoped.map] = ["a.dita"]
    assert await scoped.client.content_overview(scoped.map, "MAP")
    fake.dependencies[scoped.map] = ["a.dita", "../secret/b.dita"]
    with pytest.raises(PolicyDenied, match="map uses content"):
        await scoped.client.content_overview(scoped.map, "MAP")


async def test_the_scope_must_match_what_the_resource_is(scoped):
    with pytest.raises(ValueError, match="isn't a folder"):
        await scoped.client.quality_report(scoped.map, "FOLDER")
    with pytest.raises(ValueError, match="isn't a map"):
        await scoped.client.quality_report(scoped.open, "MAP")


async def test_unscoped_reads_need_no_lookups(settings, fake):
    folder = fake.add_folder()
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake.handler))
    client = HerettoCCMSClient(settings, http_client=http, policy=Policy())
    report = await client.quality_report(folder, "FOLDER")
    assert "resultsScopedByPolicy" not in report
    assert [r for r in fake.requests if "/all-files/" in r.url.path] == []
    await client.aclose()


# Through the tools


async def test_export_saves_a_private_file_in_the_state_folder(
    tools, fake, settings, tmp_path
):
    settings.heretto_state_dir = str(tmp_path / "state")
    folder = fake.add_folder()
    fake.quality_issues = [{"resourceUuid": "doc-9", "severity": "HIGH"}]
    saved = await tools("export_quality_report", resource_id=folder, scope="FOLDER")
    path = saved["path"]
    assert os.path.dirname(path) == os.path.join(settings.heretto_state_dir, "reports")
    assert os.path.basename(path) == f"quality-{folder}.csv"
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(os.path.dirname(path)).st_mode) == 0o700
    assert "doc-9" in open(path).read()
    assert saved["bytes"] == os.path.getsize(path)
    # Again: the file is replaced.
    fake.quality_issues = []
    await tools("export_quality_report", resource_id=folder, scope="FOLDER")
    assert "doc-9" not in open(path).read()


async def test_report_tools_are_on_by_default(tools, fake, settings):
    settings.heretto_enable_tools = None
    folder = fake.add_folder()
    report = await tools("get_quality_report", resource_id=folder, scope="FOLDER")
    assert report["total_issues"] == 0
    assert await tools("get_content_overview", resource_id=folder, scope="FOLDER")
    result = await tools(
        "get_insights_report", report="content_detail", resource_id=folder, scope="MAP"
    )
    assert "error" not in result


async def test_report_tools_check_their_arguments(tools, fake):
    folder = fake.add_folder()
    result = await tools(
        "get_insights_report", report="everything", resource_id=folder, scope="MAP"
    )
    assert "Invalid arguments" in result["error"]
    result = await tools(
        "get_quality_report", resource_id=folder, scope="FOLDER", size=1000
    )
    assert "Invalid arguments" in result["error"]
