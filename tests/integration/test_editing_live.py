"""Reading by handle, scoped atomic edits and tracked changes against a live
Heretto, which normalizes what it stores and validates the result."""

import re

import pytest

from heretto_ccms_mcp.tracking import change_ids, resolve
from heretto_ccms_mcp.xmltree import parse, serialize

from .harness import ToolError, eventually

TASK = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<!DOCTYPE task PUBLIC "-//OASIS//DTD DITA Task//EN" "task.dtd">\n'
    '<task id="calibrate"><title>Calibrating the meter</title>'
    "<shortdesc>Calibrate the meter after installing it.</shortdesc><taskbody>"
    "<steps><step><cmd>Press <uicontrol>CAL</uicontrol> for three seconds.</cmd>"
    '</step><step importance="optional"><cmd>Wait for the display.</cmd></step>'
    "<step><cmd>Press <uicontrol>CAL</uicontrol> again.</cmd></step></steps>"
    "</taskbody></task>"
).encode()


async def handle(tools, doc_id, xpath):
    found = await tools.call("find_in_document", document_id=doc_id, xpath=xpath)
    (match,) = found["matches"]
    return match["handle"]


async def edit(tools, doc_id, scope_id, operations, track=False, reason="Integration"):
    extra = (
        {"scope_id": scope_id}
        if scope_id is not None
        else {"targets": [{"handle": "e1"}]}
    )
    return await tools.call(
        "edit_document",
        document_id=doc_id,
        operations=operations,
        reason=reason,
        track_changes=track,
        **extra,
    )


async def test_scoped_edits_round_trip(sandbox, tools):
    doc_id = await sandbox.client.create_document(sandbox.folder_id, "cal.dita", TASK)
    await tools.call("begin_work", title="Calibration steps", intent="test")
    whole = await tools.call("read_document", document_id=doc_id)
    assert 'mcp:h="e1"' in whole["content"] and "class=" not in whole["content"]
    steps = await handle(tools, doc_id, "//steps")
    second = await handle(tools, doc_id, "//step[2]")
    scope = await tools.call(
        "declare_scope",
        document_id=doc_id,
        targets=[{"handle": steps}],
        reason="Firmware 2 changed the calibration steps",
    )
    first = await edit(
        tools,
        doc_id,
        scope["scope_id"],
        [
            {
                "op": "replace_text",
                "target": steps,
                "find": "three",
                "replace_with": "five",
            },
            {
                "op": "insert_element",
                "target": second,
                "position": "after",
                "xml": "<step><cmd>Note the reading.</cmd></step>",
            },
            {
                "op": "set_attribute",
                "target": second,
                "name": "importance",
                "value": "required",
            },
        ],
    )
    assert first["status"] == "committed"
    assert first["validation"]["is_valid"] is True, first["validation"]
    new_step = first["operations"][1]["handle"]
    # Heretto normalized the stored content (class attributes); handles still
    # work, including the new element's.
    stored = await sandbox.client.get_document_content(doc_id)
    assert b'class="- topic/li task/step "' in stored
    second_edit = await edit(
        tools,
        doc_id,
        scope["scope_id"],
        [
            {
                "op": "replace_text",
                "target": new_step,
                "find": "Note",
                "replace_with": "Write down",
            }
        ],
    )
    assert second_edit["status"] == "committed"
    part = await tools.call("read_document", document_id=doc_id, handle=new_step)
    assert ">Write down the reading.</cmd></step>" in part["content"]
    report = await tools.call("finish_work", summary="Done")
    assert report["scopes"][0]["reason"] == "Firmware 2 changed the calibration steps"
    after = (await sandbox.client.get_document_content(doc_id)).decode()
    assert "for five seconds" in after and 'importance="required"' in after
    # Untouched parts are as they were (apart from Heretto's own class attributes).
    assert "<shortdesc" in after and "Calibrate the meter after installing it." in after


async def test_tracked_edits_round_trip(sandbox, tools):
    doc_id = await sandbox.client.create_document(sandbox.folder_id, "track.dita", TASK)
    await tools.call("begin_work", title="Suggest calibration changes", intent="test")
    root = await handle(tools, doc_id, "/task")
    title = await handle(tools, doc_id, "//title")
    first = await handle(tools, doc_id, "//step[1]")
    second = await handle(tools, doc_id, "//step[2]")
    third = await handle(tools, doc_id, "//step[3]")
    scope = await tools.call(
        "declare_scope",
        document_id=doc_id,
        targets=[{"handle": root}],
        reason="Suggestions for the SME",
    )
    result = await edit(
        tools,
        doc_id,
        scope["scope_id"],
        [
            {
                "op": "replace_text",
                "target": first,
                "find": "three",
                "replace_with": "five",
            },
            {"op": "remove_element", "target": third},
            # An attribute change on the first step, and a move of the
            # second in front of it (and of its attribute change).
            {
                "op": "set_attribute",
                "target": first,
                "name": "importance",
                "value": "required",
            },
            {
                "op": "replace_element",
                "target": title,
                "xml": "<title>Calibrate the meter</title>",
            },
            {"op": "move_element", "target": second, "to": first, "position": "before"},
        ],
        track=True,
        reason="Firmware 2 timings, for review",
    )
    assert result["validation"]["is_valid"] is True, result["validation"]
    ids = [i for r in result["operations"] for i in r["suggestion_ids"]]
    assert len(ids) == 5
    listed = await tools.call("list_reviews", document_id=doc_id)
    kinds = {r["type"] for r in listed["reviews"]}
    assert {
        "insertion",
        "deletion",
        "attribute added",
        "moved from",
        "moved to",
    } <= kinds
    stored = (await sandbox.client.get_document_content(doc_id)).decode()

    # Accepting everything gives the untracked result; rejecting restores the
    # original.
    accepted, rejected = parse(stored), parse(stored)
    for id_ in change_ids(accepted.root):
        resolve(accepted.root, id_, accept=True)
    for id_ in change_ids(rejected.root):
        resolve(rejected.root, id_, accept=False)
    assert "Press CAL again" not in serialize(accepted)
    assert serialize(rejected).count("Press <uicontrol") == 2

    # Resolve through the tools: Heretto stores and validates the results.
    for id_ in ids:
        resolved = await tools.call(
            "resolve_suggestion",
            document_id=doc_id,
            suggestion_id=id_,
            action="accept" if id_ != ids[1] else "reject",
            reason="Reviewed",
        )
        assert resolved["validation"]["is_valid"] is True
    await tools.call("finish_work", summary="Resolved")
    final = (await sandbox.client.get_document_content(doc_id)).decode()
    assert "ezd-review" not in final
    assert "Calibrate the meter</title>" in final and "five seconds" in final
    assert "Press <uicontrol" in final and "again." in final  # the removal was rejected
    assert final.index("Wait for the display") < final.index("five seconds")
    assert re.search(r'<step importance="required"[^>]*><cmd[^>]*>Press', final)


async def test_other_peoples_changes_make_handles_stale(sandbox, tools):
    doc_id = await sandbox.client.create_document(sandbox.folder_id, "stale.dita", TASK)
    await tools.call("begin_work", title="Stale handles", intent="test")
    cmd = await handle(tools, doc_id, "//step[1]/cmd")
    other = await handle(tools, doc_id, "//step[2]/cmd")
    scope = await tools.call(
        "declare_scope",
        document_id=doc_id,
        targets=[{"handle": cmd}, {"handle": other}],
        reason="Reword",
    )
    # Someone else changes the first step meanwhile.
    changed = TASK.replace(b"three seconds", b"four seconds")
    await sandbox.client.add_lock(doc_id)
    await sandbox.client.update_document_content(doc_id, changed, "application/xml")
    await sandbox.client.remove_lock(doc_id)
    with pytest.raises(ToolError, match="changed by someone else"):
        await edit(
            tools,
            doc_id,
            scope["scope_id"],
            [
                {
                    "op": "replace_text",
                    "target": cmd,
                    "find": "four",
                    "replace_with": "five",
                }
            ],
        )
    # The untouched step's handle still works.
    result = await edit(
        tools,
        doc_id,
        scope["scope_id"],
        [{"op": "insert_text", "target": other, "text": " It beeps.", "at": "end"}],
    )
    assert result["status"] == "committed"
    await tools.call("finish_work", summary="Done")


async def test_large_documents_are_outlined_and_searchable(sandbox, tools):
    rows = "".join(
        f"<strow><stentry>E{n:02}</stentry><stentry>Error number {n}</stentry></strow>"
        for n in range(400)
    )
    content = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE reference PUBLIC "-//OASIS//DTD DITA Reference//EN" "reference.dtd">\n'
        f'<reference id="codes"><title>Error codes</title><refbody><simpletable>{rows}'
        "</simpletable></refbody></reference>"
    ).encode()
    doc_id = await sandbox.client.create_document(
        sandbox.folder_id, "codes.dita", content
    )
    outline = await tools.call("read_document", document_id=doc_id, max_characters=5000)
    assert len(outline["content"]) <= 5000 and "note" in outline
    found = await tools.call(
        "find_in_document", document_id=doc_id, text="Error number 237"
    )
    (match,) = found["matches"]
    assert match["element"] == "stentry" and match["path"].endswith(
        "strow[238]/stentry[2]"
    )


async def test_review_actions_as_operations(sandbox, tools):
    doc_id = await sandbox.client.create_document(
        sandbox.folder_id, "review-ops.dita", TASK
    )
    await tools.call("begin_work", title="Review ops", intent="test")
    first = await handle(tools, doc_id, "//step[1]/cmd")
    second = await handle(tools, doc_id, "//step[2]/cmd")
    # One call: a tracked suggestion plus a comment.
    proposed = await edit(
        tools,
        doc_id,
        None,
        [
            {
                "op": "replace_text",
                "target": first,
                "find": "three",
                "replace_with": "five",
            },
            {
                "op": "comment",
                "target": second,
                "text": "[TICKET] Mention the display value?",
                "after": "Wait",
            },
        ],
        track=True,
        reason="Review round 1",
    )
    assert proposed["validation"]["is_valid"] is True, proposed["validation"]
    sid = proposed["operations"][0]["suggestion_ids"][0]
    listed = await tools.call("list_reviews", document_id=doc_id)
    comment_id = listed["draft_comments"][0]["id"]
    assert listed["draft_comments"][0]["text"].startswith("[TICKET]")
    # Accept the suggestion and resolve the comment, in one call.
    done = await edit(
        tools,
        doc_id,
        None,
        [
            {"op": "resolve_suggestion", "suggestion_id": sid, "action": "accept"},
            {
                "op": "resolve_comment",
                "comment_id": comment_id,
                "disposition": "completed",
            },
        ],
        reason="Apply the change and close the comment",
    )
    assert done["validation"]["is_valid"] is True, done["validation"]
    final = (await sandbox.client.get_document_content(doc_id)).decode()
    assert "for five seconds" in final
    assert "ezd-review" not in final  # the suggestion's markup is gone
    assert 'disposition="completed"' in final
    await tools.call("finish_work", summary="done")


async def test_edits_to_shared_topics_say_who_uses_them(sandbox, tools):
    doc_id = await sandbox.client.create_document(sandbox.folder_id, "cal.dita", TASK)
    alone_id = await sandbox.create_topic("alone.dita", "Alone", "Nobody uses this.")
    await sandbox.create_map("guide.ditamap", "Guide", ["cal.dita"])
    await sandbox.create_map("quick.ditamap", "Quick start", ["cal.dita"])

    async def both_maps_link():
        links = await sandbox.client.get_inbound_links(doc_id)
        return len({link.get("source-file-id") for link in links}) >= 2

    await eventually(both_maps_link, what="where-used to list both maps")
    await tools.call("begin_work", title="Calibration", intent="test")
    title = await handle(tools, doc_id, "//title")
    first = await edit(
        tools,
        doc_id,
        None,
        [
            {
                "op": "replace_text",
                "target": title,
                "find": "Calibrating",
                "replace_with": "Calibrate",
            }
        ],
    )
    assert first["status"] == "committed"
    assert (first["used_by"]["maps"], first["used_by"]["documents"]) == (2, 0)
    assert first["used_by"]["note"].startswith("Used by 2 maps")
    alone_title = await handle(tools, alone_id, "//title")
    alone = await edit(
        tools,
        alone_id,
        None,
        [
            {
                "op": "replace_text",
                "target": alone_title,
                "find": "Alone",
                "replace_with": "On its own",
            }
        ],
    )
    assert alone["status"] == "committed" and "used_by" not in alone
    await tools.call("finish_work", summary="Done")


async def test_insertions_after_one_step_land_in_order(sandbox, tools):
    """Several insert_element "after" the same step, untracked then tracked,
    come out in the order given once Heretto has stored them."""
    doc_id = await sandbox.client.create_document(
        sandbox.folder_id, "insert-order.dita", TASK
    )
    await tools.call("begin_work", title="Insert order", intent="test")
    for track, names in ((False, "ABC"), (True, "XYZ")):
        step = await handle(tools, doc_id, "//step[2]")
        result = await edit(
            tools,
            doc_id,
            None,
            [
                {
                    "op": "insert_element",
                    "target": step,
                    "position": "after",
                    "xml": f"<step><cmd>Step {n}.</cmd></step>",
                }
                for n in names
            ],
            track=track,
            reason="Add steps",
        )
        assert result["validation"]["is_valid"] is True, result["validation"]
        content = (await sandbox.client.get_document_content(doc_id)).decode()
        at = [content.index(f"Step {n}.") for n in names]
        assert content.index("Wait for the display.") < at[0] < at[1] < at[2]
        assert at[2] < content.index("again.")
        if track:
            assert (
                len({i for r in result["operations"] for i in r["suggestion_ids"]}) == 1
            )
    await tools.call("finish_work", summary="done")


async def test_an_attribute_change_reviewers_can_resolve(sandbox, tools, live_client):
    """track_attributes_as element_replacement: the step is marked deleted and
    its changed copy inserted after it, one suggestion with one Add: card, the
    markup Heretto's editor writes for a replacement; accepting it leaves the
    new attribute and no review markup."""
    doc_id = await sandbox.client.create_document(
        sandbox.folder_id, "attr-replace.dita", TASK
    )
    await tools.call("begin_work", title="Attribute replacement", intent="test")
    step = await handle(tools, doc_id, "//step[2]")
    result = await tools.call(
        "edit_document",
        document_id=doc_id,
        operations=[
            {
                "op": "set_attribute",
                "target": step,
                "name": "importance",
                "value": "required",
            }
        ],
        reason="This step is required",
        track_changes=True,
        track_attributes_as="element_replacement",
        targets=[{"handle": "e1"}],
    )
    assert result["validation"]["is_valid"] is True, result["validation"]
    [sid] = result["operations"][0]["suggestion_ids"]
    content = (await sandbox.client.get_document_content(doc_id)).decode()
    assert "ezd-review-change" not in content
    deleted = content.index(f"<?ezd-review-start {sid}:ct-del:")
    inserted = content.index(f"<?ezd-review-start {sid}:ct-ins:")
    assert deleted < content.index('importance="optional"') < inserted
    assert inserted < content.index('importance="required"')
    assert content.count("Wait for the display.") == 2
    [card] = [c for c in await live_client.get_comments(doc_id) if c["id"] == sid]
    assert (card["type"], card["text"], card["quote"]) == (
        "tracked_change",
        "Add:",
        "<step><cmd>Wait for the display.</cmd></step>",
    )
    resolved = await tools.call(
        "resolve_suggestion",
        document_id=doc_id,
        suggestion_id=sid,
        action="accept",
        reason="Agreed",
    )
    assert resolved["validation"]["is_valid"] is True
    final = (await sandbox.client.get_document_content(doc_id)).decode()
    assert "ezd-review" not in final
    assert final.count("Wait for the display.") == 1
    assert 'importance="required"' in final and 'importance="optional"' not in final
    await tools.call("finish_work", summary="done")


async def test_a_replacement_of_a_step_a_person_commented_on(
    sandbox, tools, live_client, reviewer_client
):
    """The person's Review panel comment stays on the old step, marked
    deleted, and isn't duplicated in the copy; rejecting the replacement
    leaves the comment where it was."""
    doc_id = await sandbox.client.create_document(
        sandbox.folder_id, "attr-replace-commented.dita", TASK
    )
    person = reviewer_client.settings.heretto_account
    card = await reviewer_client.add_comment(doc_id, "Is this right?", "Wait")
    comment = card["id"]
    millis = int(__import__("time").time() * 1000)
    content = (await live_client.get_document_content(doc_id)).replace(
        b"Wait for",
        f"<?ezd-review-start {comment}:comment:{person}:{millis}?>Wait"
        f"<?ezd-review-end {comment}?> for".encode(),
    )
    await live_client.update_document_content(doc_id, content)
    await tools.call("begin_work", title="Replace commented", intent="test")
    step = await handle(tools, doc_id, "//step[2]")
    result = await tools.call(
        "edit_document",
        document_id=doc_id,
        operations=[
            {
                "op": "set_attribute",
                "target": step,
                "name": "importance",
                "value": "required",
            }
        ],
        reason="This step is required",
        track_changes=True,
        track_attributes_as="element_replacement",
        targets=[{"handle": "e1"}],
    )
    assert result["validation"]["is_valid"] is True, result["validation"]
    assert person in result["operations"][0]["note"]
    [sid] = result["operations"][0]["suggestion_ids"]
    content = (await sandbox.client.get_document_content(doc_id)).decode()
    assert content.count(f"<?ezd-review-start {comment}:comment:") == 1
    assert (
        content.index(f"{sid}:ct-del:")
        < content.index(comment)
        < content.index(f"{sid}:ct-ins:")
    )
    assert comment in {c["id"] for c in await live_client.get_comments(doc_id)}
    resolved = await tools.call(
        "resolve_suggestion",
        document_id=doc_id,
        suggestion_id=sid,
        action="reject",
        reason="Keep it optional",
    )
    assert resolved["validation"]["is_valid"] is True
    final = (await sandbox.client.get_document_content(doc_id)).decode()
    assert final.count(f"<?ezd-review-start {comment}:comment:") == 1
    assert "ct-del" not in final and "ct-ins" not in final
    assert 'importance="optional"' in final and 'importance="required"' not in final
    await tools.call("finish_work", summary="done")
