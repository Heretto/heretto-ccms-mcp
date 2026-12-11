"""Localization: what needs retranslating, the jobs, and starting one.

The fake follows the v2 localization API as recorded on a live tenant
(tests/localization_examples.json).
"""

# ruff: noqa: F811  (pytest fixtures shared by import)

import json

import httpx
import pytest

from heretto_ccms_mcp import server as server_module
from heretto_ccms_mcp.client import HerettoCCMSClient
from heretto_ccms_mcp.policy import (
    BRANCH_OPERATIONS,
    OPERATIONS,
    Access,
    Policy,
    PolicyDenied,
    Scope,
)

from .fake_heretto import FakeHeretto
from .test_server_workflow import tools  # noqa: F401

L10N = "/ezdnxtgen/api/v2/localization-jobs"


@pytest.fixture
def fake():
    return FakeHeretto()


class Guide:
    """A map using two topics and an image, translated into French."""

    def __init__(self, fake, parent="dev/docs/documents"):
        self.folder = fake.add_folder("guide", parent_path=parent)
        self.install = fake.add_doc(self.folder, "install.dita", b"<task>v1</task>")
        self.zero = fake.add_doc(self.folder, "zero.dita", b"<task>five</task>")
        self.image = fake.add_doc(self.folder, "panel.png", b"PNG", "image/png")
        self.map = fake.add_doc(self.folder, "guide.ditamap", b"<map/>")
        fake.dependencies[self.map] = [
            "guide.ditamap",
            "install.dita",
            "zero.dita",
            "panel.png",
        ]


@pytest.fixture
def guide(fake):
    return Guide(fake)


def l10n_requests(fake, method=None):
    return [
        r
        for r in fake.requests
        if r.url.path.startswith(L10N) and (method is None or r.method == method)
    ]


def ids(rows):
    return [r["id"] for r in rows]


# Locales


async def test_locales_are_listed_with_their_names(tools, fake):
    locales = await tools("list_locales")
    assert {"locale": "fr-fr", "name": "French"} in locales
    assert all(set(entry) == {"locale", "name"} for entry in locales)


# Status: what needs retranslating


async def test_a_changed_topic_shows_as_out_of_date(tools, fake, guide):
    fake.translate(guide.map, "fr-fr")
    fake.translate(guide.install, "fr-fr")
    fake.translate(guide.zero, "fr-fr")
    status = await tools("get_localization_status", resource_id=guide.map)
    (fr,) = status["locales"]
    assert fr["locale"] == "fr-fr" and fr["name"] == "French"
    assert fr["status"] == "CURRENT"
    assert fr["out_of_date"] == []
    assert ids(fr["current"]) == [guide.install, guide.zero]
    # Never translated: Heretto leaves it out of the locale's list.
    assert ids(fr["untranslated"]) == [guide.image]
    assert fr["untranslated"][0]["path"] == "dev/docs/documents/guide/panel.png"

    fake.docs[guide.zero].meta["normalized-checksum"] = "changed"
    fr = (await tools("get_localization_status", resource_id=guide.map))["locales"][0]
    assert ids(fr["out_of_date"]) == [guide.zero]
    row = fr["out_of_date"][0]
    assert row["path"] == "dev/docs/documents/guide/zero.dita"
    assert row["translation_id"] == f"{guide.zero}-fr-fr"
    assert row["translated"].endswith("+00:00")
    assert fr["counts"] == {
        "out_of_date": 1,
        "untranslated": 1,
        "invalid": 0,
        "current": 1,
    }


async def test_a_topic_reports_its_own_status(tools, fake, guide):
    fake.translate(guide.zero, "fr-fr", "de-de")
    fake.docs[guide.zero].meta["normalized-checksum"] = "changed"
    status = await tools("get_localization_status", resource_id=guide.zero)
    assert {loc["locale"]: loc["status"] for loc in status["locales"]} == {
        "fr-fr": "OUT_OF_DATE",
        "de-de": "OUT_OF_DATE",
    }


async def test_nothing_translated_yet_says_so(tools, fake, guide):
    status = await tools("get_localization_status", resource_id=guide.map)
    assert status["locales"] == []
    assert "Pass a locale" in status["note"]
    # Naming a locale shows what a translation would need.
    status = await tools(
        "get_localization_status", resource_id=guide.map, locale="FR-fr"
    )
    (fr,) = status["locales"]
    assert fr["locale"] == "fr-fr"
    assert fr["status"] == "UNAVAILABLE"
    assert set(ids(fr["untranslated"])) == {guide.install, guide.zero, guide.image}


async def test_an_unknown_locale_is_refused(tools, fake, guide):
    # Heretto answers for any locale as if it were merely untranslated.
    result = await tools(
        "get_localization_status", resource_id=guide.map, locale="xx-yy"
    )
    assert "Unknown locale" in result["error"]
    assert not [r for r in l10n_requests(fake) if "/resources/" in r.url.path]
    result = await tools(
        "get_localization_status", resource_id=guide.map, locale="fr fr"
    )
    assert "Invalid arguments" in result["error"]


# Read scoping


def path_of(fake, folder_id):
    return tuple(fake.docs[folder_id].path.split("/"))


@pytest.fixture
async def scoped(settings, fake, guide):
    """The guide readable, a sibling folder not."""
    secret = fake.add_folder("secret")
    guide.hidden = fake.add_doc(secret, "hidden.dita")
    guide.client = HerettoCCMSClient(
        settings,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(fake.handler)),
        policy=Policy(
            Access.READ,
            Access.NONE,
            scopes=(Scope(path_of(fake, guide.folder), Access.READ),),
        ),
    )
    yield guide
    await guide.client.aclose()


async def test_a_map_using_unreadable_content_is_refused(scoped, fake):
    fake.translate(scoped.map, "fr-fr")
    fake.dependencies[scoped.map].append("../secret/hidden.dita")
    with pytest.raises(PolicyDenied, match="uses content outside"):
        await scoped.client.localization_status(scoped.map)
    assert l10n_requests(fake) == []


async def test_a_readable_map_is_reported_and_marked_scoped(scoped, fake):
    fake.translate(scoped.map, "fr-fr")
    fake.translate(scoped.zero, "fr-fr")
    status = await scoped.client.localization_status(scoped.map)
    assert status["resultsScopedByPolicy"] is True
    assert ids(status["locales"][0]["current"]) == [scoped.zero]


async def test_rows_for_unreadable_documents_are_left_out(scoped, fake, monkeypatch):
    """Defence in depth: should Heretto list a translated document the map's
    own dependencies don't show, it is left out unless readable."""
    fake.translate(scoped.map, "fr-fr")
    fake.translate(scoped.hidden, "fr-fr")
    real = fake._dependency_ids

    def with_hidden_translation(doc):
        if doc.id == scoped.map and fake.requests[-1].url.path.startswith(L10N):
            return real(doc) + [("../secret/hidden.dita", scoped.hidden)]
        return real(doc)

    monkeypatch.setattr(fake, "_dependency_ids", with_hidden_translation)
    status = await scoped.client.localization_status(scoped.map)
    rows = [
        row
        for group in ("current", "untranslated")
        for row in status["locales"][0][group]
    ]
    assert scoped.hidden not in ids(rows)


async def test_an_unreadable_document_is_refused(scoped, fake):
    with pytest.raises(PolicyDenied):
        await scoped.client.localization_status(scoped.hidden)
    with pytest.raises(PolicyDenied):
        await scoped.client.list_localization_jobs(scoped.hidden)
    assert l10n_requests(fake) == []


async def test_a_scope_denying_the_operation_counts(settings, fake, guide):
    client = HerettoCCMSClient(
        settings,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(fake.handler)),
        policy=Policy(
            Access.READ,
            Access.READ,
            scopes=(
                Scope(
                    path_of(fake, guide.folder),
                    Access.READ,
                    frozenset({"get_localization_status"}),
                ),
            ),
        ),
    )
    with pytest.raises(PolicyDenied):
        await client.localization_status(guide.map)
    await client.aclose()


# Jobs


async def test_jobs_are_listed_newest_first_with_their_status(tools, fake, guide):
    await tools("begin_work", title="t", intent="i")
    for locale in ("fr-fr", "de-de"):
        await tools(
            "create_localization_job",
            map_id=guide.map,
            locales=[locale],
            job_type="xliffpackage",
            reason="French and German for the release",
        )
    fake.l10n_jobs[0]["_status"] = "COMPLETED"
    listed = await tools("list_localization_jobs")
    assert [(j["locales"], j["status"]) for j in listed["jobs"]] == [
        (["de-de"], "active"),
        (["fr-fr"], "completed"),
    ]
    job = listed["jobs"][0]
    assert job["type"] == "xliffpackage"
    assert job["resource_id"] == guide.map
    assert job["path"] == "dev/docs/documents/guide/guide.ditamap"
    # Heretto lists nothing without a status, so each is asked for in turn.
    statuses = [
        r.url.params.get("status")
        for r in l10n_requests(fake, "GET")
        if r.url.path == L10N
    ]
    assert statuses == ["ACTIVE", "OVERDUE", "COMPLETED", "CANCELLED"]

    done = await tools("list_localization_jobs", status="completed")
    assert [j["locales"] for j in done["jobs"]] == [["fr-fr"]]
    # A topic in the map finds the job too.
    by_topic = await tools("list_localization_jobs", resource_id=guide.zero, limit=1)
    assert by_topic["total"] == 2 and len(by_topic["jobs"]) == 1
    other = fake.add_doc(guide.folder, "other.dita")
    assert (await tools("list_localization_jobs", resource_id=other))["jobs"] == []


async def test_jobs_on_unreadable_documents_are_left_out(scoped, fake):
    readable = {"_status": "ACTIVE", "_resources": [scoped.map]}
    fake.l10n_jobs = [
        {
            **readable,
            "id": 1,
            "content": f"/db/organizations/test-org/repositories/"
            f"{fake.docs[scoped.map].path}",
        },
        {
            **readable,
            "id": 2,
            "content": f"/db/organizations/test-org/repositories/"
            f"{fake.docs[scoped.hidden].path}",
        },
    ]
    listed = await scoped.client.list_localization_jobs()
    assert [j["id"] for j in listed["jobs"]] == [1]
    assert listed["resultsScopedByPolicy"] is True


# Starting a job


async def test_a_job_is_started_on_the_map_by_this_account(
    tools, fake, guide, tmp_path
):
    work = await tools("begin_work", title="t", intent="i")
    result = await tools(
        "create_localization_job",
        map_id=guide.map,
        locales=["FR-FR", "de-de", "fr-fr"],
        job_type="sourcepackage",
        notes="Translate the 2.4 changes",
        reason="Release 2.4 goes to translation",
    )
    assert result["status"] == "created"
    body = fake.l10n_jobs[0]["_body"]
    assert body == {
        "jobType": "sourcepackage",
        "contextUri": "/db/organizations/test-org/repositories/"
        "dev/docs/documents/guide/guide.ditamap",
        "manager": "user@example.com",
        "locales": ["fr-fr", "de-de"],
        "notes": "Translate the 2.4 changes",
        "localeJobFilesIncluded": "all",
        "xliffIncludeMatches": "false",
    }
    assert result["job"]["status"] == "active"
    log = (tmp_path / "work" / f"{work['work_id']}.jsonl").read_text()
    events = [json.loads(line) for line in log.splitlines()]
    (created,) = [e for e in events if e["event"] == "create_localization_job"]
    assert created["job_id"] == result["job"]["id"]
    assert created["reason"] == "Release 2.4 goes to translation"
    report = await tools("finish_work", summary="sent for translation")
    assert report["localization_jobs"] == [result["job"]["id"]]


async def test_starting_a_job_needs_work_and_a_reason(tools, fake, guide):
    args = dict(map_id=guide.map, locales=["fr-fr"], job_type="xliffpackage")
    result = await tools("create_localization_job", reason="r", **args)
    assert "begin_work" in result["error"]
    await tools("begin_work", title="t", intent="i")
    result = await tools("create_localization_job", **args)
    assert "reason" in result["error"]
    result = await tools("create_localization_job", reason="  ", **args)
    assert "error" in result
    assert l10n_requests(fake, "POST") == []


async def test_xtm_jobs_are_never_started(tools, fake, guide):
    await tools("begin_work", title="t", intent="i")
    result = await tools(
        "create_localization_job",
        map_id=guide.map,
        locales=["fr-fr"],
        job_type="xtmpackage",
        reason="r",
    )
    assert "Invalid arguments" in result["error"]
    with pytest.raises(PolicyDenied, match="isn't allowed"):
        await server_module.here.client.create_localization_job(
            guide.map, ["fr-fr"], "xtmpackage"
        )
    assert l10n_requests(fake, "POST") == []


async def test_action_routes_cannot_be_reached(settings):
    client = HerettoCCMSClient(settings)
    for part in ("1449:startXtmProject", "x:rebuild-cache-from-tm", "..", "a/b"):
        with pytest.raises(ValueError):
            client._l10n_url("resources", part)
    await client.aclose()


async def test_unknown_locales_start_nothing(tools, fake, guide):
    await tools("begin_work", title="t", intent="i")
    result = await tools(
        "create_localization_job",
        map_id=guide.map,
        locales=["fr-fr", "kl-gl"],
        job_type="xliffpackage",
        reason="r",
    )
    assert "Unknown locale" in result["error"] and "kl-gl" in result["error"]
    assert l10n_requests(fake, "POST") == []


async def test_a_job_is_confined_to_the_works_branch(tools, fake, guide):
    prod = Guide(fake, parent="production/docs/documents")
    await tools("begin_work", title="t", intent="i", branch="dev")
    result = await tools(
        "create_localization_job",
        map_id=prod.map,
        locales=["fr-fr"],
        job_type="xliffpackage",
        reason="r",
    )
    assert "This unit of work is on branch" in result["error"]
    assert l10n_requests(fake, "POST") == []


async def test_a_job_needs_write_access_where_the_map_is(tools, fake, guide):
    await tools("begin_work", title="t", intent="i")
    server_module.here.client.policy = Policy(
        Access.WRITE,
        Access.READ,
        scopes=(Scope(("dev", "docs", "documents", "elsewhere"), Access.WRITE),),
    )
    result = await tools(
        "create_localization_job",
        map_id=guide.map,
        locales=["fr-fr"],
        job_type="xliffpackage",
        reason="r",
    )
    assert "Policy does not allow 'create_localization_job'" in result["error"]
    assert l10n_requests(fake, "POST") == []


async def test_starting_a_job_is_a_beta_tool(tools, fake, guide, settings):
    settings.heretto_enable_tools = None
    names = {t.name for t in await server_module.handle_list_tools()}
    assert "create_localization_job" not in names
    assert {"list_locales", "get_localization_status", "list_localization_jobs"} <= (
        names
    )
    result = await tools(
        "create_localization_job",
        map_id=guide.map,
        locales=["fr-fr"],
        job_type="xliffpackage",
        reason="r",
    )
    assert "beta tool" in result["error"]


def test_operations_and_branch_confinement():
    assert OPERATIONS["create_localization_job"].level == Access.WRITE
    assert "create_localization_job" in BRANCH_OPERATIONS
    for op in ("list_locales", "get_localization_status", "list_localization_jobs"):
        assert OPERATIONS[op].level == Access.READ
        assert op not in BRANCH_OPERATIONS


async def test_reads_only_send_gets(tools, fake, guide):
    fake.translate(guide.map, "fr-fr")
    await tools("list_locales")
    await tools("get_localization_status", resource_id=guide.map)
    await tools("list_localization_jobs")
    assert {r.method for r in fake.requests} == {"GET"}


async def test_a_read_only_policy_hides_the_write_tool(tools, fake):
    server_module.here.client.policy = Policy(Access.READ, Access.READ)
    names = {t.name for t in await server_module.handle_list_tools()}
    assert "create_localization_job" not in names
    assert "get_localization_status" in names
