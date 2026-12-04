"""Edit results say when other maps and documents use the edited document."""

import httpx
import pytest

from heretto_ccms_mcp.client import HerettoCCMSClient
from heretto_ccms_mcp.policy import Access, Policy, Scope
from heretto_ccms_mcp.state import AgentState
from heretto_ccms_mcp.workflow import WorkManager, build_workflow_settings

from .fake_heretto import FakeHeretto
from .test_workflow import with_statuses

TOPIC = (
    b'<topic id="t"><title>Calibrate</title><body><p>Press CAL for three '
    b"seconds.</p></body></topic>"
)


@pytest.fixture
def fake():
    return FakeHeretto()


@pytest.fixture
def folder(fake):
    return fake.add_folder()


def make_manager(settings, fake, tmp_path, policy=None):
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake.handler))
    client = HerettoCCMSClient(
        settings, http_client=http, policy=policy or Policy(Access.WRITE, Access.WRITE)
    )
    return WorkManager(
        client,
        build_workflow_settings(with_statuses()),
        AgentState(tmp_path, "acct"),
        agent_id="docs-bot",
    )


@pytest.fixture
async def manager(settings, fake, tmp_path):
    manager = make_manager(settings, fake, tmp_path)
    yield manager
    await manager.client.aclose()


async def begin(manager):
    await manager.begin_work(title="Calibration", intent="Fix timing")


def inbound_requests(fake, doc):
    return [
        r
        for r in fake.requests
        if r.method == "GET" and r.url.path.endswith(f"/{doc}/links/inbound")
    ]


EDITS = {
    "edit_document": lambda m, doc: m.edit_document(
        doc,
        [
            {
                "op": "replace_text",
                "target": "e2",
                "find": "Calibrate",
                "replace_with": "Calibrate the meter",
            }
        ],
        reason="Clearer title",
        targets=[{"handle": "e1"}],
    ),
    "update_content": lambda m, doc: m.update_content(
        doc, TOPIC.replace(b"three", b"five"), reason="Five seconds"
    ),
    "suggest_change": lambda m, doc: m.suggest_change(
        doc, "three seconds", "five seconds", reason="Five seconds"
    ),
}


@pytest.mark.parametrize("tool", sorted(EDITS))
async def test_shared_document_edits_say_who_uses_it(manager, fake, folder, tool):
    doc = fake.add_doc(folder, "calibrate.dita", content=TOPIC)
    guide = fake.add_doc(folder, "guide.ditamap", content=b"<map/>")
    quick = fake.add_doc(folder, "quick.ditamap", content=b"<map/>")
    reuser = fake.add_doc(folder, "setup.dita", content=b"<topic/>")
    fake.link(guide, doc)
    fake.link(quick, doc)
    fake.link(reuser, doc, "t")
    fake.link(reuser, doc, "t/p1")  # one document, two links
    fake.link(doc, doc, "t")  # its own links don't count
    await begin(manager)

    result = await EDITS[tool](manager, doc)

    assert result["status"] == "committed"
    assert result["used_by"]["maps"] == 2
    assert result["used_by"]["documents"] == 1
    note = result["used_by"]["note"]
    assert note.startswith("Used by 2 maps and 1 other document")
    assert "get_inbound_links" in note


async def test_unshared_documents_have_no_used_by(manager, fake, folder):
    doc = fake.add_doc(folder, "calibrate.dita", content=TOPIC)
    await begin(manager)
    result = await EDITS["update_content"](manager, doc)
    assert result["status"] == "committed"
    assert "used_by" not in result


async def test_looked_up_once_per_document_per_unit_of_work(manager, fake, folder):
    doc = fake.add_doc(folder, "calibrate.dita", content=TOPIC)
    guide = fake.add_doc(folder, "guide.ditamap", content=b"<map/>")
    fake.link(guide, doc)
    await begin(manager)

    first = await EDITS["suggest_change"](manager, doc)
    second = await EDITS["edit_document"](manager, doc)

    assert first["used_by"] == second["used_by"]
    assert second["used_by"]["note"].startswith("Used by 1 map:")
    assert len(inbound_requests(fake, doc)) == 1

    await manager.finish_work("Done", impact=False)
    await begin(manager)
    await EDITS["update_content"](manager, doc)
    assert len(inbound_requests(fake, doc)) == 2


async def test_metadata_writes_dont_look(manager, fake, folder):
    doc = fake.add_doc(folder, "calibrate.dita", content=TOPIC)
    guide = fake.add_doc(folder, "guide.ditamap", content=b"<map/>")
    fake.link(guide, doc)
    await begin(manager)
    result = await manager.update_metadata(doc, {"status": "draft"}, reason="Draft")
    assert "used_by" not in result
    assert inbound_requests(fake, doc) == []


async def test_a_failed_lookup_is_ignored(manager, fake, folder, monkeypatch):
    doc = fake.add_doc(folder, "calibrate.dita", content=TOPIC)
    calls = []

    async def offline(document_id):
        calls.append(document_id)
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(manager.client, "get_inbound_links", offline)
    await begin(manager)

    first = await EDITS["suggest_change"](manager, doc)
    second = await EDITS["edit_document"](manager, doc)

    assert first["status"] == second["status"] == "committed"
    assert "used_by" not in first and "used_by" not in second
    assert calls == [doc]  # not retried within the unit of work


async def test_hidden_users_are_neither_counted_nor_named(settings, fake, tmp_path):
    sandbox = fake.add_folder("sandbox")
    hidden = fake.add_folder("hidden")
    doc = fake.add_doc(sandbox, "calibrate.dita", content=TOPIC)
    visible_map = fake.add_doc(sandbox, "guide.ditamap", content=b"<map/>")
    secret_map = fake.add_doc(hidden, "secret.ditamap", content=b"<map/>")
    fake.link(visible_map, doc)
    fake.link(secret_map, doc)
    policy = Policy(
        Access.WRITE,
        Access.NONE,
        scopes=(Scope(tuple(fake.docs[sandbox].path.split("/")), Access.WRITE),),
    )
    manager = make_manager(settings, fake, tmp_path, policy)
    try:
        await begin(manager)
        result = await EDITS["update_content"](manager, doc)
    finally:
        await manager.client.aclose()
    assert result["used_by"]["maps"] == 1
    assert result["used_by"]["documents"] == 0
    assert "secret" not in str(result) and "hidden" not in str(result)
