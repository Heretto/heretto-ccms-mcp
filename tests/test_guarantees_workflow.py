"""Guarantees of the governed editing workflow, end to end: edit_document's
own checks on what it writes, review markup refused through the edit path,
serialized operations, suspend releasing locks, protection matching and
byte-for-byte preservation of untouched content. Each test fails if the guard
it names is removed."""

import asyncio

import pytest

from heretto_ccms_mcp.policy import PolicyDenied

from . import test_server_workflow, test_workflow

# The governed-editing fixtures, shared with test_workflow and
# test_server_workflow.
ccms = test_workflow.ccms
clock = test_workflow.clock
fake = test_workflow.fake
folder = test_workflow.folder
make_manager = test_workflow.make_manager
manager = test_workflow.manager
state = test_workflow.state
tools = test_server_workflow.tools
begin = test_workflow.begin

PAT = "pat@example.com"
ID1 = "11111111-1111-4111-8111-111111111111"
WHEN = "1793808077060"

# task e1, title e2, taskbody e3, steps e4, step e5, cmd e6, step e7, cmd e8
PLAIN = (
    b'<task id="cal"><title>Calibrating</title><taskbody><steps>'
    b"<step><cmd>Press CAL.</cmd></step><step><cmd>Wait.</cmd></step>"
    b"</steps></taskbody></task>"
)

# Pat's draft comment in the first cmd (e6); the second step is e8, its cmd e9.
DRAFT = PLAIN.replace(
    b"Press CAL.</cmd>",
    b'Press CAL.<draft-comment id="dc-1" author="pat@example.com" time="2026-01-01" '
    b'disposition="open">Check this</draft-comment></cmd>',
)

# Pat's comment held whole inside <steps> (e4), in the first cmd (e6).
COMMENTED = (
    '<task id="cal"><title>Calibrating</title><taskbody><steps>'
    f"<step><cmd>Press CAL <?ezd-review-start {ID1}:comment:{PAT}:{WHEN}?>for three"
    f"<?ezd-review-end {ID1}?> seconds.</cmd></step></steps></taskbody></task>"
).encode()


async def edit(tools, fake, content, operations):
    """Run edit_document on a new document; the result and whether the
    stored content is unchanged."""
    doc = fake.add_doc(fake.add_folder(), "t.dita", content=content)
    await tools("begin_work", title="t", intent="i")
    result = await tools(
        "edit_document",
        document_id=doc,
        operations=operations,
        reason="r",
        targets=[{"handle": "e1"}],
    )
    return result, fake.docs[doc].content == content


# 3. edit_document checks draft comments: other people's can't be removed,
# reworded or forged.


@pytest.mark.parametrize(
    "content, op",
    [
        (DRAFT, {"op": "remove_element", "target": "e6"}),
        (
            DRAFT,
            {
                "op": "replace_text",
                "target": "e6",
                "find": "Check this",
                "replace_with": "Fine",
            },
        ),
        (
            PLAIN,
            {
                "op": "insert_element",
                "target": "e5",
                "position": "after",
                "xml": '<step><cmd>y<draft-comment id="dc-9" author="pat@example.com" '
                'time="1" disposition="open">Looks fine</draft-comment></cmd></step>',
            },
        ),
    ],
    ids=["removed", "reworded", "forged"],
)
async def test_edits_cant_touch_a_colleagues_draft_comments(tools, fake, content, op):
    result, unchanged = await edit(tools, fake, content, [op])
    assert "draft comment" in result.get("error", ""), result
    assert unchanged


# 4. edit_document checks the result is well-formed XML.


async def test_edits_that_add_a_control_character_are_refused(tools, fake):
    result, unchanged = await edit(
        tools,
        fake,
        PLAIN,
        [{"op": "insert_text", "target": "e6", "text": "a\x01b", "at": "end"}],
    )
    assert "control character" in result.get("error", ""), result
    assert unchanged


# 6. Through the edit path, edits that would drop a colleague's comment are
# refused (the editor's guard and the anchor check after it).


@pytest.mark.parametrize(
    "op",
    [
        {
            "op": "replace_element",
            "target": "e1",
            "xml": "<task><title>x</title></task>",
        },
        {"op": "replace_content", "target": "e4", "xml": "<step><cmd>x</cmd></step>"},
        {"op": "remove_element", "target": "e4"},
    ],
    ids=["replace_root", "replace_content", "remove_ancestor"],
)
async def test_edits_that_drop_a_colleagues_comment_are_refused(tools, fake, op):
    result, unchanged = await edit(tools, fake, COMMENTED, [op])
    assert "comment" in result.get("error", ""), result
    assert unchanged


# 7. WorkManager operations run one at a time: two concurrent edits to one
# document both land.


async def test_concurrent_edits_to_one_document_both_land(manager, fake, folder):
    doc = fake.add_doc(folder, "t.dita", content=PLAIN)
    await begin(manager)
    gate = asyncio.Event()
    original = manager.client.get_document_content
    calls = []

    async def slow_first_read(document_id, *args, **kwargs):
        content = await original(document_id, *args, **kwargs)
        calls.append(document_id)
        if len(calls) == 1:
            await gate.wait()  # holds the content read before the other edit
        return content

    manager.client.get_document_content = slow_first_read

    def edit_text(handle, find, replacement):
        return manager.edit_document(
            doc,
            [
                {
                    "op": "replace_text",
                    "target": handle,
                    "find": find,
                    "replace_with": replacement,
                }
            ],
            reason="r",
            targets=[{"handle": handle}],
        )

    first = asyncio.create_task(edit_text("e6", "Press", "Push"))
    second = asyncio.create_task(edit_text("e8", "Wait", "Hold"))
    for _ in range(50):
        await asyncio.sleep(0)
    gate.set()
    results = await asyncio.gather(first, second)
    assert [r["status"] for r in results] == ["committed", "committed"]
    content = fake.docs[doc].content
    assert b"Push CAL." in content and b"Hold." in content, content


# 8. suspend_work releases every lock held, including a checkout's.


async def test_suspend_releases_a_checked_out_lock(manager, fake, folder, state):
    doc = fake.add_doc(folder, "a.dita")
    await begin(manager)
    await manager.checkout(doc)
    assert fake.docs[doc].lock is not None

    await manager.suspend_work("Paused after checking out a.dita")
    assert fake.docs[doc].lock is None
    assert state.locks == {}


# 10. Protection ignores case and surrounding spaces in the configured values.


@pytest.mark.parametrize("configured", [" Published ", "PUBLISHED", "published "])
async def test_protected_values_are_matched_loosely(
    make_manager, fake, folder, configured
):
    manager = make_manager(protect={"status": [configured]})
    doc = fake.add_doc(folder, "a.dita", status="published")
    await begin(manager)
    with pytest.raises(PolicyDenied, match="protected"):
        await manager.update_content(doc, b"<topic/>", reason="r")
    assert fake.writes() == []


# 11. Content an edit doesn't touch keeps its exact bytes.

QUIRKY = (
    b'<?xml version="1.0" encoding="UTF-8"?>\r\n'
    b'<!DOCTYPE topic PUBLIC "-//OASIS//DTD DITA Topic//EN" "topic.dtd">\r\n'
    b"<topic id='t'  >\r\n"
    b"<title  >Title</title >\r\n"
    b"<body><p a = 'x' >Keep&#160;this &amp; that<![CDATA[ <raw> ]]><!-- note --></p >"
    b"\r\n<?custom   spaced   data ?><p>Edit me</p><b  /></body></topic >\r\n"
)


async def test_untouched_bytes_are_preserved(tools, fake):
    doc = fake.add_doc(fake.add_folder(), "t.dita", content=QUIRKY)
    await tools("begin_work", title="t", intent="i")
    found = await tools("find_in_document", document_id=doc, text="Edit me")
    handle = found["matches"][0]["handle"]
    result = await tools(
        "edit_document",
        document_id=doc,
        reason="r",
        targets=[{"handle": handle}],
        operations=[
            {
                "op": "replace_text",
                "target": handle,
                "find": "Edit me",
                "replace_with": "Edited",
            }
        ],
    )
    assert result.get("status") == "committed", result
    assert fake.docs[doc].content == QUIRKY.replace(b"Edit me", b"Edited")


# 9. Every edit names the parts it may change: targets, or a declared scope.
async def test_an_edit_without_targets_is_refused(tools, fake):
    doc = fake.add_doc(fake.add_folder(), "t.dita", content=PLAIN)
    await tools("begin_work", title="t", intent="i")
    operation = {
        "op": "replace_text",
        "target": "e6",
        "find": "Press",
        "replace_with": "Push",
    }
    result = await tools(
        "edit_document", document_id=doc, operations=[operation], reason="r"
    )
    assert "targets" in str(result) and "declare_scope" in str(result), result
    assert fake.docs[doc].content == PLAIN
    result = await tools(
        "edit_document",
        document_id=doc,
        operations=[operation],
        reason="r",
        targets=[{"handle": "e6"}],
    )
    assert result.get("status") == "committed", result
