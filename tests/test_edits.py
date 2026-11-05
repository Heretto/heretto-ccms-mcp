"""Precise edits: tracked suggestions and draft comments placed at an exact,
unique piece of text, leaving everything else byte-for-byte unchanged."""

import pytest

from heretto_ccms_mcp.content import ContentError
from heretto_ccms_mcp.edits import add_draft_comment, set_disposition, suggest
from heretto_ccms_mcp.reviews import draft_comments, reviews

ID = "33333333-3333-4333-8333-333333333333"
ME = "agent@example.com"
MS = 1793808077060

DOC = (
    '<task id="t"><title>Calibrating</title><taskbody><steps>'
    "<step><cmd>Press CAL for three seconds.</cmd></step>"
    "<step><cmd>Wait for R&amp;D mode.</cmd></step>"
    "</steps></taskbody></task>"
)


def test_suggest_marks_only_the_changed_words():
    new, summary = suggest(
        DOC, "Press CAL for three seconds", "Press CAL for five seconds", ME, MS, ID
    )
    assert (
        f"Press CAL for <?ezd-review-start {ID}:ct-ins:{ME}:{MS}?>five"
        f"<?ezd-review-end {ID}?><?ezd-review-start {ID}:ct-del:{ME}:{MS}?>three"
        f"<?ezd-review-end {ID}?> seconds." in new
    )
    assert summary == {"id": ID, "deleted": "three", "inserted": "five"}
    # Nothing else changed.
    assert new.replace(new[new.index("<?ezd") : new.index(" seconds.")], "three") == DOC


def test_suggest_deletion_and_insertion_only():
    deleted, summary = suggest(DOC, "for three seconds", "for seconds", ME, MS, ID)
    assert summary == {"id": ID, "deleted": "three ", "inserted": ""}
    assert ":ct-ins:" not in deleted
    inserted, summary = suggest(DOC, "Press CAL", "Press and hold CAL", ME, MS, ID)
    assert summary == {"id": ID, "deleted": "", "inserted": "and hold "}
    assert ":ct-del:" not in inserted
    assert [r["type"] for r in reviews(inserted.encode())] == ["insertion"]


def test_suggest_escapes_text_both_ways():
    new, summary = suggest(DOC, "R&D mode", "R&D <service> mode", ME, MS, ID)
    assert "&lt;service&gt; " in new
    assert summary["inserted"] == "<service> "


def test_suggest_needs_the_text_to_exist():
    with pytest.raises(ContentError, match="isn't in the document"):
        suggest(DOC, "minutes", "x", ME, MS, ID)


def test_suggest_needs_a_unique_match():
    doc = DOC.replace("Wait for", "Press for")
    with pytest.raises(ContentError, match="found 2 times"):
        suggest(doc, "Press", "x", ME, MS, ID)


@pytest.mark.parametrize(
    "find",
    [
        "seconds.</cmd>",  # crosses markup
        "id=",  # inside a tag
        "Calibrating</title><taskbody>",
        "",
    ],
)
def test_suggest_only_matches_plain_text(find):
    with pytest.raises(ContentError):
        suggest(DOC, find, "x", ME, MS, ID)


def test_suggest_refuses_text_inside_an_existing_suggestion():
    once, _ = suggest(DOC, "three", "five", ME, MS, ID)
    with pytest.raises(ContentError, match="review anchor|isn't in the document"):
        suggest(once, "five", "six", ME, MS, "44444444-4444-4444-8444-444444444444")


def test_suggest_refuses_no_change():
    with pytest.raises(ContentError, match="same"):
        suggest(DOC, "three", "three", ME, MS, ID)


def test_draft_comment_is_placed_after_the_text():
    new = add_draft_comment(
        DOC, "three seconds", "Is it 3 or 5?", ME, "2026-11-04T16:01:17Z", "dc1"
    )
    assert (
        'three seconds<draft-comment id="dc1" author="agent@example.com" '
        'time="2026-11-04T16:01:17Z" disposition="open">Is it 3 or 5?</draft-comment>.'
        in new
    )
    assert draft_comments(new.encode()) == [
        {
            "id": "dc1",
            "author": ME,
            "time": "2026-11-04T16:01:17Z",
            "disposition": "open",
            "text": "Is it 3 or 5?",
            "after": "Press CAL for three seconds",
        }
    ]


def test_draft_comment_text_is_escaped():
    new = add_draft_comment(DOC, "three", 'Use <b> & "quotes"', ME, "t", "dc1")
    assert '>Use &lt;b&gt; &amp; "quotes"</draft-comment>' in new
    assert draft_comments(new.encode())[0]["text"] == 'Use <b> & "quotes"'


def test_set_disposition_changes_only_that_attribute():
    new = add_draft_comment(DOC, "three", "Check", "pat@example.com", "t", "dc1")
    done = set_disposition(new, "dc1", "completed")
    assert done == new.replace('disposition="open"', 'disposition="completed"')
    with pytest.raises(ContentError, match="No draft comment"):
        set_disposition(new, "dc9", "completed")
    with pytest.raises(ContentError, match="disposition"):
        set_disposition(new, "dc1", "whatever")


# Accepting and rejecting tracked suggestions

from heretto_ccms_mcp.edits import resolve_suggestion  # noqa: E402


def test_accepting_keeps_insertions_and_drops_deletions():
    suggested, _ = suggest(DOC, "for three seconds", "for five seconds", ME, MS, ID)
    accepted, detail = resolve_suggestion(suggested, ID, accept=True)
    assert accepted == DOC.replace("three", "five")
    assert detail == {"suggestion_id": ID, "action": "accepted", "changes": 2}


def test_rejecting_restores_the_original():
    suggested, _ = suggest(DOC, "for three seconds", "for five seconds", ME, MS, ID)
    rejected, detail = resolve_suggestion(suggested, ID, accept=False)
    assert rejected == DOC
    assert detail["action"] == "rejected"


def test_moves_resolve_both_ends():
    moved = (
        f"<p><?ezd-review-start {ID}:ct-move-from:{ME}:{MS}?>A<?ezd-review-end {ID}?>B"
        f"<?ezd-review-start {ID}:ct-move-to:{ME}:{MS}?>A<?ezd-review-end {ID}?></p>"
    )
    assert resolve_suggestion(moved, ID, accept=True)[0] == "<p>BA</p>"
    assert resolve_suggestion(moved, ID, accept=False)[0] == "<p>AB</p>"


def test_only_suggestions_can_be_resolved():
    comment = (
        f"<p><?ezd-review-start {ID}:comment:{ME}:{MS}?>A<?ezd-review-end {ID}?></p>"
    )
    with pytest.raises(ContentError, match="No tracked change"):
        resolve_suggestion(comment, ID, accept=True)
    with pytest.raises(ContentError, match="No tracked change"):
        resolve_suggestion(DOC, ID, accept=True)
