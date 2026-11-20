"""Pausing work and impact analysis against a real instance."""

import pytest

from .harness import eventually

pytestmark = pytest.mark.integration

TARGET = (
    b'<?xml version="1.0" encoding="UTF-8"?>\n'
    b'<!DOCTYPE topic PUBLIC "-//OASIS//DTD DITA Topic//EN" "topic.dtd">\n'
    b'<topic id="target"><title>Target</title>'
    b'<body><p id="req">Java 21</p></body></topic>'
)
REUSER = (
    b'<?xml version="1.0" encoding="UTF-8"?>\n'
    b'<!DOCTYPE topic PUBLIC "-//OASIS//DTD DITA Topic//EN" "topic.dtd">\n'
    b'<topic id="reuser"><title>Reuser</title>'
    b'<body><p conref="target.dita#target/req"/></body></topic>'
)


async def test_analyze_impact_classifies_real_links(sandbox, tools):
    target = await sandbox.client.create_document(
        sandbox.folder_id, "target.dita", TARGET
    )
    reuser = await sandbox.client.create_document(
        sandbox.folder_id, "reuser.dita", REUSER
    )
    guide = await sandbox.create_map("guide.ditamap", "Guide", ["target.dita"])

    async def both_found():
        result = await tools.call("analyze_impact", document_ids=[target])
        kinds = {e["document_id"]: e["kinds"] for e in result["impacted"]}
        return kinds if {reuser, guide} <= kinds.keys() else None

    kinds = await eventually(both_found)
    assert kinds[reuser] == ["reuse"]
    assert kinds[guide] == ["map"]


async def test_resume_reports_a_change_made_while_paused(sandbox, tools):
    doc = await sandbox.create_topic("paused.dita", "Paused", "first")
    work = await tools.call("begin_work", title="Paused work", intent="Live pause test")
    await tools.call(
        "update_metadata",
        document_id=doc,
        metadata={"status": "in_review"},
        reason="Ready for review",
    )
    await tools.call("suspend_work", note="Next: nothing; checking the pause")
    listed = await tools.call("list_work")
    assert work["work_id"] in [w["work_id"] for w in listed["suspended"]]

    # Someone else changes it while the work is paused.
    await sandbox.client.update_document_content(
        doc,
        b'<topic id="paused"><title>Paused</title><body><p>theirs</p></body></topic>',
    )
    resumed = await tools.call("resume_work", work_id=work["work_id"])
    assert [d["document_id"] for d in resumed["changed_while_paused"]] == [doc]
    report = await tools.call("finish_work", summary="Done")
    assert report["documents_changed"] == [doc]
