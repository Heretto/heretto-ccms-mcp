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

from heretto_ccms_mcp.reviews import check_draft_comments, draft_comments  # noqa: E402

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


@pytest.mark.parametrize(
    "after",
    [
        # Heretto shows CDATA as part of the comment's text.
        DRAFT.replace(b"ZERO?", b"ZERO?<ph><![CDATA[ -- approved]]></ph>"),
        DRAFT.replace(b'id="dc1"', b'id="dc9"'),
        DRAFT.replace(b"Is it", b"<!-- note -->Is it"),
    ],
    ids=["cdata", "id", "xml-comment"],
)
def test_any_change_to_someone_elses_draft_comment_is_refused(after):
    with pytest.raises(ContentError, match="draft comments"):
        check_draft_comments(DRAFT, after, ME)


@pytest.mark.parametrize(
    "forged",
    [
        b"<draft-comment id='x' author='pat@example.com' "
        b'note=\'" author="' + ME.encode() + b"\"'>I approve</draft-comment>",
        b'<draft-comment author="' + ME.encode() + b'">Mine<draft-comment '
        b'author="pat@example.com">Nested as Pat</draft-comment></draft-comment>',
    ],
    ids=["single-quoted", "nested"],
)
def test_draft_comments_in_someone_elses_name_are_refused(forged):
    before = b"<p>Press CAL.</p>"
    with pytest.raises(ContentError, match="must be by this agent"):
        check_draft_comments(before, b"<p>Press CAL." + forged + b"</p>", ME)


def test_draft_comment_text_includes_cdata():
    content = b'<p><draft-comment author="a">Hi <![CDATA[there]]></draft-comment></p>'
    assert draft_comments(content)[0]["text"] == "Hi there"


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


# Attribute suggestions and splits

C = "44444444-4444-4444-8444-444444444444"


def point(id_, kind, params, who=COLLEAGUE, ms=1793808077060):
    return f"<?ezd-review-change {id_}:{kind}:{who}:{ms}:[{params}]?>"


ATTR_NAME = "att-name='audience'"
UPDATE = "att-name='importance',prev-value='optional'"
ATTRS = (
    f"<ol><li>One</li>{point(C, 'ct-att-update', UPDATE)}"
    f'<li importance="required">Two</li>'
    f"{point(A, 'ct-att-ins', ATTR_NAME)}<li audience=\"admin\">Three</li>"
    f"<li><p>Four{start(B, 'ct-split')}</p><p>{end(B)}five</p></li></ol>"
).encode()


def test_reviews_lists_attribute_changes_and_splits():
    listed = reviews(ATTRS)
    assert [(r["id"], r["type"]) for r in listed] == [
        (C, "attribute changed"),
        (A, "attribute added"),
        (B, "split"),
    ]
    assert listed[0]["attribute"] == "importance"
    assert listed[0]["previous_value"] == "optional"
    assert listed[0]["element"] == "li"
    assert listed[0]["author"] == COLLEAGUE
    assert "previous_value" not in listed[1]


@pytest.mark.parametrize(
    "edit",
    [
        lambda d: d.replace(point(C, "ct-att-update", UPDATE).encode(), b""),
        lambda d: d.replace(b"prev-value='optional'", b"prev-value='required'"),
        lambda d: d.replace(start(B, "ct-split").encode(), b""),
    ],
    ids=[
        "attribute suggestion removed",
        "attribute suggestion changed",
        "split removed",
    ],
)
def test_attribute_suggestions_and_splits_are_protected(edit):
    with pytest.raises(ContentError, match="review anchors"):
        check_anchors(ATTRS, edit(ATTRS), ME)


def test_new_attribute_suggestions_by_this_account_are_allowed():
    mine = point(
        "55555555-5555-4555-8555-555555555555",
        "ct-att-del",
        "att-name='audience',prev-value='admin'",
        ME,
    )
    check_anchors(ATTRS, ATTRS.replace(b"<li>One", f"{mine}<li>One".encode()), ME)


@pytest.mark.parametrize(
    "bad",
    [
        point(
            "55555555-5555-4555-8555-555555555555",
            "ct-att-del",
            "att-name='a',prev-value='x'",
            COLLEAGUE,
        ),
        point(
            "55555555-5555-4555-8555-555555555555", "ct-att-nope", "att-name='a'", ME
        ),
        point("55555555-5555-4555-8555-555555555555", "ct-att-ins", "nonsense", ME),
        "<?ezd-review-change bad:ct-att-ins:agent@example.com:1:[att-name='a']?>",
    ],
    ids=["other author", "unknown type", "bad params", "bad id"],
)
def test_new_attribute_suggestions_must_be_well_formed(bad):
    with pytest.raises(ContentError, match="review anchor"):
        check_anchors(ATTRS, ATTRS.replace(b"<li>One", f"{bad}<li>One".encode()), ME)


def test_own_anchors_may_be_withdrawn_or_retimed():
    mine = DOC.replace(f":{COLLEAGUE}:".encode(), f":{ME}:".encode())
    retimed = mine.replace(b":1793808077060?>", b":1793808099999?>")
    check_anchors(mine, retimed, ME)
    withdrawn = (
        mine.replace(start(A, "ct-ins", ME).encode(), b"")
        .replace(start(A, "ct-del", ME).encode(), b"")
        .replace(end(A).encode(), b"")
    )
    check_anchors(mine, withdrawn, ME)


# Fixes from review: markup is read as XML, not by pattern


def test_markup_inside_comments_or_cdata_does_not_count():
    fake_end = DOC.replace(end(B).encode(), b"").replace(
        b"</steps>", f"<step><cmd><!--{end(B)}--></cmd></step></steps>".encode()
    )
    with pytest.raises(ContentError, match="review anchors"):
        check_anchors(DOC, fake_end, ME)
    assert [
        r["id"]
        for r in reviews(
            DOC.replace(b"<title>", f"<title><![CDATA[{start(C, 'ct-ins')}]]>".encode())
        )
    ] == [A, A, B]


def test_another_users_range_must_still_start_before_it_ends():
    doc = f"<body><p>a{start(B, 'comment')}b</p><p>c{end(B)}d</p></body>".encode()
    swapped = f"<body><p>c{end(B)}d</p><p>a{start(B, 'comment')}b</p></body>".encode()
    with pytest.raises(ContentError, match="review anchors"):
        check_anchors(doc, swapped, ME)


def test_attribute_values_with_question_marks_are_seen():
    q = point(C, "ct-att-update", "att-name='title',prev-value='What?'")
    doc = f"<ol>{q}<li title='Now'>x</li></ol>".encode()
    assert reviews(doc)[0]["previous_value"] == "What?"
    with pytest.raises(ContentError, match="review anchors"):
        check_anchors(doc, doc.replace(q.encode(), b""), ME)


def test_draft_comments_cant_be_added_under_someone_elses_name():
    forged = DRAFT.replace(
        b".</p>",
        b'<draft-comment author="sam@example.com">Fine by me</draft-comment>.</p>',
    )
    with pytest.raises(ContentError, match="sam@example.com"):
        check_draft_comments(DRAFT, forged, ME)
    mine = DRAFT.replace(
        b".</p>", f'<draft-comment author="{ME}">Noted</draft-comment>.</p>'.encode()
    )
    check_draft_comments(DRAFT, mine, ME)


def test_draft_comments_inside_xml_comments_dont_count():
    hidden = b'<p>Press CAL.<!--<draft-comment author="pat@example.com" disposition="open">Is it CAL or ZERO?</draft-comment>--></p>'
    assert draft_comments(hidden) == []
    with pytest.raises(ContentError, match="draft comments"):
        check_draft_comments(DRAFT, hidden, ME)


def test_text_from_keys_is_shown_by_key_name():
    """Text that comes from a key has nothing between its tags; without the
    key's name a suggestion reads as if words were missing (IDV-1168 trial)."""
    doc = (
        f"<task><title>T</title><taskbody><steps><step><cmd>"
        f'{start(A, "ct-ins")}Open <ph keyref="product-name"/> and choose '
        f'<uicontrol conkeyref="ui/find-replace"></uicontrol>.{end(A)}'
        f"</cmd></step></steps></taskbody></task>"
    ).encode()
    [found] = reviews(doc)
    assert found["text"] == (
        "Open [key:product-name] and choose [key:ui/find-replace]."
    )
