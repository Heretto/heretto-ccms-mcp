"""Impact analysis: what else a change to a document affects."""

import httpx
import pytest

from heretto_ccms_mcp.client import HerettoCCMSClient
from heretto_ccms_mcp.impact import MAX_IMPACTED, analyze_impact
from heretto_ccms_mcp.policy import Access, Policy, Scope

from . import test_workflow
from .test_workflow import begin

# The governed-editing fixtures, shared with test_workflow.
ccms = test_workflow.ccms
clock = test_workflow.clock
fake = test_workflow.fake
folder = test_workflow.folder
make_manager = test_workflow.make_manager
manager = test_workflow.manager
state = test_workflow.state

TOPIC = b'<topic id="install"><title>Install</title><body><p id="req">Java</p></body></topic>'


def ids(entries):
    return [e["document_id"] for e in entries]


async def test_classifies_reuse_maps_and_references(ccms, fake, folder):
    target = fake.add_doc(folder, "install.dita", content=TOPIC)
    reuser = fake.add_doc(
        folder,
        "setup.dita",
        content=b'<topic><p conref="install.dita#install/req"/></topic>',
    )
    mapper = fake.add_doc(
        folder, "guide.ditamap", content=b'<map><topicref href="install.dita"/></map>'
    )
    linker = fake.add_doc(
        folder,
        "faq.dita",
        content=b'<topic><xref href="../sandbox/install.dita"/></topic>',
    )
    fake.link(reuser, target, "install/req")
    fake.link(mapper, target)
    fake.link(linker, target, "install")

    result = await analyze_impact(ccms, [target])
    kinds = {e["document_id"]: e["kinds"] for e in result["impacted"]}
    assert kinds == {reuser: ["reuse"], mapper: ["map"], linker: ["reference"]}
    assert all(e["via"] == target and e["depth"] == 1 for e in result["impacted"])
    assert all(e["writable"] for e in result["impacted"])


async def test_reports_links_to_elements_that_no_longer_exist(ccms, fake, folder):
    target = fake.add_doc(folder, "install.dita", content=TOPIC)
    source = fake.add_doc(
        folder,
        "setup.dita",
        content=b'<topic><p conref="install.dita#install/gone"/></topic>',
    )
    fake.link(source, target, "install/gone")
    fake.link(source, target, "install/req")

    result = await analyze_impact(ccms, [target])
    [entry] = result["impacted"]
    assert entry["targets"] == ["install/gone", "install/req"]
    assert entry["broken_targets"] == ["install/gone"]
    assert result["documents"][0]["missing_targets"] == ["install/gone"]


async def test_depth_follows_links_further(ccms, fake, folder):
    topic = fake.add_doc(folder, "t.dita", content=TOPIC)
    submap = fake.add_doc(
        folder, "sub.ditamap", content=b'<map><topicref href="t.dita"/></map>'
    )
    top = fake.add_doc(
        folder, "top.ditamap", content=b'<map><mapref href="sub.ditamap"/></map>'
    )
    fake.link(submap, topic)
    fake.link(top, submap)

    assert ids((await analyze_impact(ccms, [topic]))["impacted"]) == [submap]
    deeper = await analyze_impact(ccms, [topic], depth=2)
    assert [(e["document_id"], e["depth"], e["via"]) for e in deeper["impacted"]] == [
        (submap, 1, topic),
        (top, 2, submap),
    ]


async def test_documents_being_analyzed_are_not_reported_as_impacted(
    ccms, fake, folder
):
    a = fake.add_doc(folder, "a.dita", content=TOPIC)
    b = fake.add_doc(folder, "b.dita", content=b'<topic><xref href="a.dita"/></topic>')
    fake.link(b, a)
    assert (await analyze_impact(ccms, [a, b]))["impacted"] == []


async def test_impact_is_capped(ccms, fake, folder):
    target = fake.add_doc(folder, "t.dita", content=TOPIC)
    for n in range(MAX_IMPACTED + 5):
        source = fake.add_doc(
            folder, f"s{n}.dita", content=b'<topic><xref href="t.dita"/></topic>'
        )
        fake.link(source, target)
    result = await analyze_impact(ccms, [target])
    assert len(result["impacted"]) == MAX_IMPACTED
    assert result["truncated"] is True


async def test_unreadable_sources_are_reported_as_unknown(ccms, fake, folder):
    target = fake.add_doc(folder, "t.dita", content=TOPIC)
    source = fake.add_doc(folder, "s.dita", content=b"<topic><broken")
    fake.link(source, target)
    [entry] = (await analyze_impact(ccms, [target]))["impacted"]
    assert entry["kinds"] == ["unknown"]


async def test_failures_are_reported_per_document(ccms, fake, folder):
    result = await analyze_impact(ccms, ["doc-missing"])
    assert result["errors"][0]["document_id"] == "doc-missing"
    assert "http" not in result["errors"][0]["error"].lower()


async def test_writable_follows_the_policy(settings, fake):
    sandbox = fake.add_folder("sandbox")
    elsewhere = fake.add_folder("elsewhere")
    target = fake.add_doc(sandbox, "t.dita", content=TOPIC)
    inside = fake.add_doc(
        sandbox, "a.dita", content=b'<topic><xref href="t.dita"/></topic>'
    )
    outside = fake.add_doc(
        elsewhere, "b.dita", content=b'<topic><xref href="t.dita"/></topic>'
    )
    fake.link(inside, target)
    fake.link(outside, target)
    policy = Policy(
        Access.WRITE,
        Access.READ,
        scopes=(Scope(tuple(fake.docs[sandbox].path.split("/")), Access.WRITE),),
    )
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake.handler))
    client = HerettoCCMSClient(settings, http_client=http, policy=policy)
    try:
        result = await analyze_impact(client, [target])
    finally:
        await client.aclose()
    writable = {e["document_id"]: e["writable"] for e in result["impacted"]}
    assert writable == {inside: True, outside: False}


@pytest.mark.parametrize("depth", [0, 4])
async def test_depth_is_limited(ccms, depth):
    with pytest.raises(ValueError, match="depth"):
        await analyze_impact(ccms, ["doc-1"], depth=depth)


# In the finish_work report


async def test_finish_work_reports_what_to_consider_reviewing(manager, fake, folder):
    target = fake.add_doc(folder, "install.dita", content=TOPIC)
    reuser = fake.add_doc(
        folder,
        "setup.dita",
        content=b'<topic><p conref="install.dita#install/req"/></topic>',
    )
    fake.link(reuser, target, "install/req")
    await begin(manager)
    await manager.update_content(
        target, b'<topic id="install"><title>Install</title></topic>', reason="Trim"
    )
    report = await manager.finish_work("Done")
    [entry] = report["impact"]["impacted"]
    assert entry["document_id"] == reuser
    assert entry["broken_targets"] == ["install/req"]


async def test_finish_work_still_finishes_when_impact_fails(
    manager, fake, folder, monkeypatch
):
    doc = fake.add_doc(folder, "a.dita", content=TOPIC)
    await begin(manager)
    await manager.update_content(doc, TOPIC, reason="Touch")

    async def fail(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr("heretto_ccms_mcp.workflow.analyze_impact", fail)
    report = await manager.finish_work("Done")
    assert report["impact"] == {"unchecked": True}
