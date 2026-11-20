"""Guarantees of the server's handling of calls: errors shown to the agent
carry no URLs, and reads during a unit of work are audited. Each test fails
if the guard it names is removed."""

import json

import pytest

from heretto_ccms_mcp import server as server_module

from . import test_server_workflow

fake = test_server_workflow.fake
tools = test_server_workflow.tools

TOPIC = b"<topic id='t'><title>Install</title><p>Press CAL.</p></topic>"


def test_errors_for_the_agent_carry_no_urls():
    error = server_module._for_agent(
        ValueError("failed at https://x.example/y?token=1 while saving")
    )
    assert "x.example" not in str(error)
    assert "<Heretto URL>" in str(error)


@pytest.mark.parametrize(
    "tool, arguments",
    [
        ("read_document", {}),
        ("find_in_document", {"text": "Press"}),
        ("analyze_impact", None),
        ("list_reviews", {}),
    ],
    ids=["read_document", "find_in_document", "analyze_impact", "list_reviews"],
)
async def test_reads_during_work_are_audited(tools, fake, tmp_path, tool, arguments):
    doc = fake.add_doc(fake.add_folder(), "t.dita", content=TOPIC)
    work = await tools("begin_work", title="t", intent="i")
    if arguments is None:
        arguments = {"document_ids": [doc]}
    else:
        arguments = {"document_id": doc, **arguments}

    result = await tools(tool, **arguments)
    assert "error" not in result, result
    log = tmp_path / "work" / f"{work['work_id']}.jsonl"
    events = [json.loads(line) for line in log.read_text().splitlines()]
    assert {"event": "read", "tool": tool} in [
        {"event": e.get("event"), "tool": e.get("tool")} for e in events
    ], events
