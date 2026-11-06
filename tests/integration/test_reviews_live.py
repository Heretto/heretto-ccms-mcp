"""Review anchors (comments and suggestions in content) survive agent writes."""

import uuid

import pytest

from heretto_ccms_mcp.reviews import reviews

from .harness import ToolError


def reviewed_topic(comment_id: str, change_id: str) -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE topic PUBLIC "-//OASIS//DTD DITA Topic//EN" "topic.dtd">\n'
        '<topic id="reviewed"><title>Reviewed</title><body><p>Press '
        f"<?ezd-review-start {comment_id}:comment:reviewer@example.com:1793808077060?>"
        f"ZERO<?ezd-review-end {comment_id}?> for "
        f"<?ezd-review-start {change_id}:ct-ins:reviewer@example.com:1793808077060?>"
        f"five<?ezd-review-end {change_id}?>"
        f"<?ezd-review-start {change_id}:ct-del:reviewer@example.com:1793808077060?>"
        f"three<?ezd-review-end {change_id}?> seconds.</p></body></topic>"
    ).encode()


async def test_reviews_are_listed_and_kept(sandbox, tools):
    comment, change = str(uuid.uuid4()), str(uuid.uuid4())
    original = reviewed_topic(comment, change)
    doc_id = await sandbox.client.create_document(
        sandbox.folder_id, "reviewed.dita", original
    )
    # Heretto normalizes the XML but keeps the anchors as written.
    stored = await sandbox.client.get_document_content(doc_id)
    assert reviews(stored) == reviews(original)

    listed = await tools.call("list_reviews", document_id=doc_id)
    assert [(r["type"], r["text"]) for r in listed["reviews"]] == [
        ("comment", "ZERO"),
        ("insertion", "five"),
        ("deletion", "three"),
    ]

    await tools.call("begin_work", title="Reword", intent="integration test")
    p = (await tools.call("find_in_document", document_id=doc_id, xpath="//p"))[
        "matches"
    ][0]
    scope = await tools.call(
        "declare_scope",
        document_id=doc_id,
        targets=[{"handle": p["handle"]}],
        reason="Reword the step",
    )
    with pytest.raises(ToolError, match="reviewer@example.com"):
        await tools.call(
            "edit_document",
            document_id=doc_id,
            scope_id=scope["scope_id"],
            operations=[
                {
                    "op": "replace_content",
                    "target": p["handle"],
                    "xml": "Press ZERO for five seconds.",
                }
            ],
            reason="Simplify",
        )
    result = await tools.call(
        "edit_document",
        document_id=doc_id,
        scope_id=scope["scope_id"],
        operations=[
            {
                "op": "replace_text",
                "target": p["handle"],
                "find": "Press ",
                "replace_with": "Hold ",
            }
        ],
        reason="Reword the step, keeping the review",
    )
    await tools.call("finish_work", summary="Reworded")

    assert result["status"] == "committed"
    after = await sandbox.client.get_document_content(doc_id)
    assert b"Hold " in after
    assert reviews(after) == reviews(original)


TASK = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<!DOCTYPE task PUBLIC "-//OASIS//DTD DITA Task//EN" "task.dtd">\n'
    '<task id="calibrate"><title>Calibrating</title><shortdesc>Calibrate the '
    "meter.</shortdesc><taskbody><context><p>Do this after installing.</p>"
    "</context><steps><step><cmd>Press CAL for three seconds.</cmd></step>"
    "</steps></taskbody></task>"
).encode()


async def test_review_round_trip(sandbox, tools):
    doc_id = await sandbox.client.create_document(
        sandbox.folder_id, "calibrate.dita", TASK
    )
    await tools.call("begin_work", title="Review calibration", intent="test")
    suggested = await tools.call(
        "suggest_change",
        document_id=doc_id,
        find="three seconds",
        replace_with="five seconds",
        reason="Calibration takes five seconds on current firmware",
    )
    in_cmd = await tools.call(
        "add_draft_comment",
        document_id=doc_id,
        find="Press CAL",
        comment="Is the button labelled CAL on every model?",
        reason="Question for the SME",
    )
    in_p = await tools.call(
        "add_draft_comment",
        document_id=doc_id,
        find="after installing",
        comment="Link to the install task?",
        reason="Suggest a link",
    )
    resolved = await tools.call(
        "resolve_draft_comment",
        document_id=doc_id,
        comment_id=in_p["comment_id"],
        disposition="rejected",
        reason="The map's reltable links them",
    )
    report = await tools.call("finish_work", summary="Reviewed")

    for result in (suggested, in_cmd, in_p, resolved):
        assert result["status"] == "committed"
        # Heretto's own validation accepts the anchors and draft comments.
        assert result["validation"]["is_valid"] is True, result["validation"]
    assert report["validation_issues"] == []
    listed = await tools.call("list_reviews", document_id=doc_id)
    assert [(r["type"], r["text"]) for r in listed["reviews"]] == [
        ("insertion", "five"),
        ("deletion", "three"),
    ]
    assert [(c["text"], c["disposition"]) for c in listed["draft_comments"]] == [
        ("Link to the install task?", "rejected"),
        ("Is the button labelled CAL on every model?", "open"),
    ]
