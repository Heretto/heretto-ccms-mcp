"""Precise edits named by text: tracked suggestions and draft comments placed
at an exact, unique piece of text, leaving everything else as it was."""

import re

import pytest

from heretto_ccms_mcp.content import ContentError
from heretto_ccms_mcp.docmodel import DocSession
from heretto_ccms_mcp.editing import add_draft_comment, set_disposition, suggest
from heretto_ccms_mcp.reviews import draft_comments, reviews
from heretto_ccms_mcp.tracking import resolve
from heretto_ccms_mcp.xmltree import serialize

ME = "agent@example.com"
MS = 1793808077060

DOC = (
    '<task id="t"><title>Calibrating</title><taskbody><steps>'
    "<step><cmd>Press CAL for three seconds.</cmd></step>"
    "<step><cmd>Wait for R&amp;D mode.</cmd></step>"
    "</steps></taskbody></task>"
)


def run_suggest(doc, find, replace_with):
    edited, summary = suggest(
        DocSession(doc.encode()), find, replace_with, ME, lambda: MS
    )
    return serialize(edited.doc), summary


def test_suggest_marks_only_the_changed_words():
    new, summary = run_suggest(
        DOC, "Press CAL for three seconds", "Press CAL for five seconds"
    )
    id_ = summary["suggestion_id"]
    assert (
        f"Press CAL for <?ezd-review-start {id_}:ct-ins:{ME}:{MS}?>five"
        f"<?ezd-review-end {id_}?><?ezd-review-start {id_}:ct-del:{ME}:{MS}?>three"
        f"<?ezd-review-end {id_}?> seconds." in new
    )
    assert (summary["deleted"], summary["inserted"]) == ("three", "five")
    # Nothing else changed.
    assert re.sub(r"<\?ezd-review-[^?]*\?>|five", "", new) == DOC


def test_suggest_deletion_and_insertion_only():
    deleted, summary = run_suggest(DOC, "for three seconds", "for seconds")
    assert (summary["deleted"], summary["inserted"]) == ("three ", "")
    assert ":ct-ins:" not in deleted
    inserted, summary = run_suggest(DOC, "Press CAL", "Press and hold CAL")
    assert (summary["deleted"], summary["inserted"]) == ("", "and hold ")
    assert ":ct-del:" not in inserted
    assert [r["type"] for r in reviews(inserted.encode())] == ["insertion"]


def test_suggest_escapes_text_both_ways():
    new, summary = run_suggest(DOC, "R&D mode", "R&D <service> mode")
    assert "&lt;service&gt; " in new
    assert "R&amp;D " in new
    assert summary["inserted"] == "<service> "


@pytest.mark.parametrize(
    "find, message",
    [
        ("minutes", "isn't in the document"),
        ("seconds.</cmd>", "isn't in the document"),
        ("Calibrating</title><taskbody>", "isn't in the document"),
        ("", "empty"),
        ("Press", "found 2 times"),
    ],
)
def test_suggest_needs_one_plain_text_match(find, message):
    doc = DOC.replace("Wait for", "Press for")
    with pytest.raises(ContentError, match=message):
        run_suggest(doc, find, "x")


def test_suggest_refuses_text_inside_an_existing_suggestion():
    once, _ = run_suggest(DOC, "three", "five")
    with pytest.raises(ContentError, match="existing tracked change"):
        run_suggest(once, "five", "six")


def test_suggest_refuses_no_change():
    with pytest.raises(ContentError, match="same"):
        run_suggest(DOC, "three", "three")


def test_suggestions_resolve_both_ways():
    suggested, summary = run_suggest(DOC, "for three seconds", "for five seconds")
    for accept, expected in ((True, DOC.replace("three", "five")), (False, DOC)):
        session = DocSession(suggested.encode())
        detail = resolve(session.doc.root, summary["suggestion_id"], accept)
        assert serialize(session.doc) == expected
        assert detail["changes"] == 2


def comment(doc, find, text, author=ME, when="2026-11-04T16:01:17Z", id_="dc1"):
    session = add_draft_comment(DocSession(doc.encode()), find, text, author, when, id_)
    return serialize(session.doc)


def test_draft_comment_is_placed_after_the_text():
    new = comment(DOC, "three seconds", "Is it 3 or 5?")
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
    new = comment(DOC, "three", 'Use <b> & "quotes"')
    assert '>Use &lt;b&gt; &amp; "quotes"</draft-comment>' in new
    assert draft_comments(new.encode())[0]["text"] == 'Use <b> & "quotes"'


def test_set_disposition_changes_only_that_attribute():
    new = comment(DOC, "three", "Check", author="pat@example.com")
    done = serialize(set_disposition(DocSession(new.encode()), "dc1", "completed").doc)
    assert done == new.replace('disposition="open"', 'disposition="completed"')
    with pytest.raises(ContentError, match="No draft comment"):
        set_disposition(DocSession(new.encode()), "dc9", "completed")
    with pytest.raises(ContentError, match="disposition"):
        set_disposition(DocSession(new.encode()), "dc1", "whatever")
