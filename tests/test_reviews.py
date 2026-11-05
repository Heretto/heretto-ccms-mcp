"""Review anchors: comments and tracked changes stored as processing
instructions in the content."""

import pytest

from heretto_ccms_mcp.content import ContentError
from heretto_ccms_mcp.reviews import check_anchors, reviews

A = "11111111-1111-4111-8111-111111111111"
B = "22222222-2222-4222-8222-222222222222"
ME = "agent@example.com"
COLLEAGUE = "pat@example.com"


def start(id_, kind, who=COLLEAGUE, ms=1793808077060):
    return f"<?ezd-review-start {id_}:{kind}:{who}:{ms}?>"


def end(id_):
    return f"<?ezd-review-end {id_}?>"


DOC = (
    f"<task><title>Calibrating</title><taskbody><steps>"
    f"<step><cmd>Press CAL for {start(A, 'ct-ins')}five{end(A)}"
    f"{start(A, 'ct-del')}three{end(A)} seconds.</cmd></step>"
    f"<step><cmd>Wait for {start(B, 'comment')}<b>ZERO</b>{end(B)}.</cmd></step>"
    f"</steps></taskbody></task>"
).encode()


def test_reviews_lists_each_anchor_with_its_text():
    assert reviews(DOC) == [
        {
            "id": A,
            "type": "insertion",
            "author": COLLEAGUE,
            "created": "2026-11-04T16:01:17Z",
            "text": "five",
        },
        {
            "id": A,
            "type": "deletion",
            "author": COLLEAGUE,
            "created": "2026-11-04T16:01:17Z",
            "text": "three",
        },
        {
            "id": B,
            "type": "comment",
            "author": COLLEAGUE,
            "created": "2026-11-04T16:01:17Z",
            "text": "ZERO",
        },
    ]


def test_reviews_names_moves_and_unknown_types():
    doc = (
        f"<p>{start(A, 'ct-move-from')}x{end(A)} {start(A, 'ct-move-to')}x{end(A)}"
        f" {start(B, 'ct-other')}y{end(B)}</p>"
    ).encode()
    assert [r["type"] for r in reviews(doc)] == ["moved from", "moved to", "ct-other"]


def test_reviews_of_plain_content_is_empty():
    assert reviews(b"<topic><title>t</title></topic>") == []


def test_keeping_every_anchor_passes():
    edited = DOC.replace(b"Press CAL", b"Hold CAL")
    check_anchors(DOC, edited, ME)


@pytest.mark.parametrize(
    "edit",
    [
        lambda d: d.replace(start(B, "comment").encode(), b"").replace(
            end(B).encode(), b""
        ),
        lambda d: d.replace(end(B).encode(), b""),
        lambda d: d.replace(start(A, "ct-del").encode(), b""),
        lambda d: d.replace(b":comment:", b":ct-ins:"),
    ],
    ids=["comment removed", "end removed", "deletion removed", "type changed"],
)
def test_dropping_or_changing_an_existing_anchor_is_refused(edit):
    with pytest.raises(ContentError, match="review anchors"):
        check_anchors(DOC, edit(DOC), ME)


def test_error_names_whose_review_would_be_lost():
    gone = DOC.replace(start(B, "comment").encode(), b"").replace(end(B).encode(), b"")
    with pytest.raises(ContentError) as e:
        check_anchors(DOC, gone, ME)
    assert f"comment by {COLLEAGUE} on 'ZERO'" in str(e.value)


def test_new_anchors_by_this_account_are_allowed():
    new = "33333333-3333-4333-8333-333333333333"
    edited = DOC.replace(
        b"seconds.", f"{start(new, 'ct-ins', ME)}full {end(new)}seconds.".encode()
    )
    check_anchors(DOC, edited, ME)
    # Matched ignoring case, like account names.
    check_anchors(DOC, edited, ME.upper())


@pytest.mark.parametrize(
    "anchor",
    [
        f"{start('33333333-3333-4333-8333-333333333333', 'ct-ins', COLLEAGUE)}x"
        f"{end('33333333-3333-4333-8333-333333333333')}",
        f"{start('33333333-3333-4333-8333-333333333333', 'ct-weird', ME)}x"
        f"{end('33333333-3333-4333-8333-333333333333')}",
        f"{start('33333333-3333-4333-8333-333333333333', 'ct-ins', ME)}x",
        "<?ezd-review-start not-a-uuid:ct-ins:agent@example.com:1?>x"
        "<?ezd-review-end not-a-uuid?>",
        f"{start('33333333-3333-4333-8333-333333333333', 'ct-ins', ME, 'soon')}x"
        f"{end('33333333-3333-4333-8333-333333333333')}",
    ],
    ids=["other author", "unknown type", "no end", "bad id", "bad time"],
)
def test_new_anchors_must_be_well_formed_and_this_accounts(anchor):
    edited = DOC.replace(b"seconds.", f"{anchor}seconds.".encode())
    with pytest.raises(ContentError, match="review anchor"):
        check_anchors(DOC, edited, ME)


# Draft comments: other people's survive writes; resolving them is allowed

from heretto_ccms_mcp.reviews import check_draft_comments  # noqa: E402

DRAFT = (
    b'<p>Press CAL<draft-comment id="dc1" author="pat@example.com" '
    b'disposition="open">Is it CAL or ZERO?</draft-comment>.</p>'
)


def test_resolving_someone_elses_draft_comment_is_allowed():
    check_draft_comments(DRAFT, DRAFT.replace(b'"open"', b'"completed"'), ME)


@pytest.mark.parametrize(
    "after",
    [
        b"<p>Press CAL.</p>",
        DRAFT.replace(b"Is it CAL or ZERO?", b"Fine."),
    ],
    ids=["removed", "reworded"],
)
def test_removing_or_rewording_someone_elses_draft_comment_is_refused(after):
    with pytest.raises(ContentError, match="draft comments"):
        check_draft_comments(DRAFT, after, ME)


def test_an_agent_may_remove_its_own_draft_comment():
    mine = DRAFT.replace(b"pat@example.com", ME.encode())
    check_draft_comments(mine, b"<p>Press CAL.</p>", ME)


def test_resolved_anchors_may_go_but_no_others():
    from heretto_ccms_mcp.reviews import check_anchors as check

    without_a = (
        DOC.replace(start(A, "ct-ins").encode(), b"")
        .replace(start(A, "ct-del").encode(), b"")
        .replace(end(A).encode(), b"")
    )
    check(DOC, without_a, ME, removable={A})
    with pytest.raises(ContentError, match="review anchors"):
        check(DOC, without_a, ME, removable={B})
