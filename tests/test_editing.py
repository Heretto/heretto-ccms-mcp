"""Agent edits: atomic operations on elements named by handle, limited to a
declared scope, applied tracked or untracked."""

import re

import pytest

from heretto_ccms_mcp.content import ContentError
from heretto_ccms_mcp.docmodel import DocSession, StaleHandle
from heretto_ccms_mcp.editing import (
    Scope,
    ScopeError,
    Target,
    apply_operations,
    card_text,
    own_changes,
    relabel_changes,
)
from heretto_ccms_mcp.xmltree import serialize

ME = "agent@example.com"
PAT = "pat@example.com"
OTHER = "b1b133ad-3647-4b1c-a270-35a470e3e65b"

TASK = (
    '<task id="cal"><title>Calibrating</title><shortdesc>Calibrate the meter.'
    "</shortdesc><taskbody><steps>"
    "<step><cmd>Press <uicontrol>CAL</uicontrol> for three seconds.</cmd></step>"
    '<step importance="optional"><cmd>Wait for the display.</cmd></step>'
    "<step><cmd>Press CAL again.</cmd></step>"
    "</steps></taskbody></task>"
).encode()
# task e1, title e2, shortdesc e3, taskbody e4, steps e5, step e6, cmd e7,
# uicontrol e8, step e9, cmd e10, step e11, cmd e12


def scope(*targets, reason="Fix the steps"):
    return Scope(
        id="s1",
        document_id="doc",
        reason=reason,
        targets=[
            Target(t.split("@")[0], t.split("@")[1] if "@" in t else None)
            for t in targets
        ],
    )


def run(ops, *targets, track=False, doc=TASK):
    session = DocSession(doc)
    edited, results = apply_operations(
        session, scope(*targets), ops, track=track, account=ME
    )
    return serialize(edited.doc), results, edited


def short(xml):
    xml = re.sub(r"<\?ezd-review-start [^:]+:ct-([\w-]+):[^?]*\?>", r"<?\1?>", xml)
    return re.sub(r"<\?ezd-review-end [^?]*\?>", "<?end?>", xml)


# Untracked


def test_insert_element_after():
    out, results, edited = run(
        [
            {
                "op": "insert_element",
                "target": "e9",
                "position": "after",
                "xml": "<step><cmd>Read the value.</cmd></step>",
            }
        ],
        "e5",
    )
    assert (
        "</step><step><cmd>Read the value.</cmd></step><step><cmd>Press CAL again"
        in out
    )
    assert results[0]["handle"] == "e13"
    assert edited.element("e13").name == "step"
    # Everything else is untouched.
    assert out.replace("<step><cmd>Read the value.</cmd></step>", "") == TASK.decode()


@pytest.mark.parametrize(
    "position, expected",
    [
        ("before", "<steps><step><cmd>X</cmd></step><step><cmd>Press <ui"),
        ("first_child", "<cmd><x/>Press <ui"),
        ("last_child", "seconds.<x/></cmd>"),
    ],
)
def test_insert_positions(position, expected):
    target = "e6" if position == "before" else "e7"
    xml = "<step><cmd>X</cmd></step>" if position == "before" else "<x/>"
    out, _, _ = run(
        [{"op": "insert_element", "target": target, "position": position, "xml": xml}],
        "e5",
    )
    assert expected in out


def test_replace_remove_rename_and_content():
    out, _, _ = run(
        [
            {
                "op": "replace_element",
                "target": "e2",
                "xml": "<title>Calibrating the meter</title>",
            },
            {"op": "remove_element", "target": "e11"},
            {"op": "rename_element", "target": "e3", "name": "abstract"},
            {"op": "replace_content", "target": "e10", "xml": "Wait for <b>READY</b>."},
        ],
        "e1",
    )
    assert "<title>Calibrating the meter</title>" in out
    assert "Press CAL again" not in out
    assert "<abstract>Calibrate the meter.</abstract>" in out
    assert "<cmd>Wait for <b>READY</b>.</cmd>" in out


def test_text_operations():
    out, _, _ = run(
        [
            {
                "op": "replace_text",
                "target": "e7",
                "find": "three",
                "replace_with": "five",
            },
            {"op": "insert_text", "target": "e10", "text": "Then w", "at": "start"},
            {"op": "remove_text", "target": "e10", "text": "W"},
            {
                "op": "insert_text",
                "target": "e12",
                "text": " firmly",
                "after": "Press CAL",
            },
            {"op": "insert_text", "target": "e3", "text": " (yearly)", "at": "end"},
        ],
        "e1",
    )
    assert "for five seconds." in out
    assert "<cmd>Then wait for the display.</cmd>" in out
    assert "Press CAL firmly again." in out
    assert "Calibrate the meter. (yearly)</shortdesc>" in out


def test_replace_all_occurrences():
    out, results, _ = run(
        [
            {
                "op": "replace_text",
                "target": "e5",
                "find": "Press",
                "replace_with": "Hold",
                "all": True,
            }
        ],
        "e5",
    )
    assert out.count("Hold") == 2 and "Press" not in out
    assert results[0]["replaced"] == 2


def test_attributes_and_move():
    out, _, _ = run(
        [
            {
                "op": "set_attribute",
                "target": "e6",
                "name": "importance",
                "value": "required",
            },
            {"op": "remove_attribute", "target": "e9", "name": "importance"},
            {"op": "move_element", "target": "e11", "to": "e6", "position": "before"},
        ],
        "e5",
    )
    assert (
        '<steps><step><cmd>Press CAL again.</cmd></step><step importance="required">'
        in out
    )
    assert "<step><cmd>Wait" in out


def test_escaping_and_special_characters():
    out, _, _ = run(
        [{"op": "insert_text", "target": "e2", "text": " & <tuning>", "at": "end"}],
        "e2",
    )
    assert "<title>Calibrating &amp; &lt;tuning&gt;</title>" in out


def test_handles_in_fragments_are_ignored():
    out, _, _ = run(
        [
            {
                "op": "replace_element",
                "target": "e2",
                "xml": '<title mcp:h="e2">New</title>',
            }
        ],
        "e2",
    )
    assert "<title>New</title>" in out


# Scope


@pytest.mark.parametrize(
    "op, targets",
    [
        ({"op": "remove_element", "target": "e11"}, ["e6"]),
        (
            {
                "op": "insert_element",
                "target": "e6",
                "position": "after",
                "xml": "<step/>",
            },
            ["e7"],
        ),
        (
            {
                "op": "replace_text",
                "target": "e12",
                "find": "again",
                "replace_with": "x",
            },
            ["e7"],
        ),
        (
            {"op": "set_attribute", "target": "e6", "name": "importance", "value": "x"},
            ["e6@id"],
        ),
        (
            {"op": "move_element", "target": "e11", "to": "e2", "position": "after"},
            ["e5"],
        ),
    ],
)
def test_operations_outside_the_scope_are_refused(op, targets):
    with pytest.raises(ScopeError, match="outside the declared scope"):
        run([op], *targets)


def test_attribute_scope_allows_only_that_attribute():
    out, _, _ = run(
        [
            {
                "op": "set_attribute",
                "target": "e6",
                "name": "importance",
                "value": "high",
            }
        ],
        "e6@importance",
    )
    assert 'importance="high"' in out
    with pytest.raises(ScopeError):
        run([{"op": "remove_element", "target": "e6"}], "e6@importance")


def test_a_scope_on_an_element_covers_inserting_next_to_it():
    out, _, _ = run(
        [
            {
                "op": "insert_element",
                "target": "e6",
                "position": "after",
                "xml": "<step/>",
            }
        ],
        "e6",
    )
    assert "</step><step/><step importance" in out


def test_rewriting_the_whole_document_needs_the_root_in_scope():
    new = "<task id='cal'><title>New</title></task>"
    out, _, _ = run([{"op": "replace_element", "target": "e1", "xml": new}], "e1")
    assert out == new
    with pytest.raises(ScopeError):
        run([{"op": "replace_element", "target": "e1", "xml": new}], "e2")


# Problems are reported clearly, and nothing is applied


@pytest.mark.parametrize(
    "op, message",
    [
        ({"op": "frobnicate", "target": "e2"}, "Unknown operation"),
        ({"op": "remove_element"}, "needs target"),
        ({"op": "remove_element", "target": "e2", "extra": 1}, "doesn't take extra"),
        (
            {
                "op": "insert_element",
                "target": "e2",
                "position": "beside",
                "xml": "<x/>",
            },
            "position",
        ),
        (
            {
                "op": "insert_element",
                "target": "e2",
                "position": "after",
                "xml": "<x/><y/>",
            },
            "one element",
        ),
        (
            {"op": "insert_element", "target": "e2", "position": "after", "xml": "<x>"},
            "fragment",
        ),
        (
            {
                "op": "replace_text",
                "target": "e7",
                "find": "Press CAL",
                "replace_with": "x",
            },
            "one piece",
        ),
        (
            {
                "op": "replace_text",
                "target": "e5",
                "find": "Press",
                "replace_with": "x",
            },
            "2 times",
        ),
        ({"op": "remove_text", "target": "e2", "text": "nope"}, "isn't in the text"),
        ({"op": "remove_element", "target": "e1"}, "root"),
        (
            {"op": "move_element", "target": "e5", "to": "e7", "position": "after"},
            "inside itself",
        ),
        (
            {"op": "set_attribute", "target": "e2", "name": "class", "value": "x"},
            "class",
        ),
        (
            {"op": "set_attribute", "target": "e2", "name": "bad name", "value": "x"},
            "name",
        ),
        ({"op": "rename_element", "target": "e2", "name": "1bad"}, "name"),
        (
            {
                "op": "insert_element",
                "target": "e2",
                "position": "after",
                "xml": f"<?ezd-review-start {OTHER}:ct-ins:{ME}:1?><x/>",
            },
            "review markup",
        ),
    ],
)
def test_bad_operations_are_refused(op, message):
    with pytest.raises(ContentError, match=message):
        run([op], "e1")


def test_stale_handles_are_refused():
    session = DocSession(TASK)
    session.sync(TASK.replace(b"Wait for the display.", b"Wait."))
    with pytest.raises(StaleHandle):
        apply_operations(
            session,
            scope("e5"),
            [{"op": "remove_element", "target": "e9"}],
            track=False,
            account=ME,
        )


def test_failed_batches_leave_the_session_unchanged():
    session = DocSession(TASK)
    with pytest.raises(ContentError):
        apply_operations(
            session,
            scope("e1"),
            [
                {"op": "remove_element", "target": "e11"},
                {"op": "remove_text", "target": "e2", "text": "nope"},
            ],
            track=False,
            account=ME,
        )
    assert serialize(session.doc).encode() == TASK


# Other people's review markup

REVIEWED = TASK.replace(
    b"for three seconds",
    f"for <?ezd-review-start {OTHER}:ct-ins:{PAT}:1?>five<?ezd-review-end {OTHER}?>"
    f" seconds".encode(),
)


@pytest.mark.parametrize("track", [False, True])
def test_edits_inside_another_users_change_are_refused(track):
    with pytest.raises(ContentError, match=PAT):
        run(
            [
                {
                    "op": "replace_text",
                    "target": "e7",
                    "find": "five",
                    "replace_with": "six",
                }
            ],
            "e7",
            track=track,
            doc=REVIEWED,
        )


@pytest.mark.parametrize("track", [False, True])
def test_removing_an_element_holding_another_users_change_is_refused(track):
    with pytest.raises(ContentError, match=PAT):
        run([{"op": "remove_element", "target": "e6"}], "e5", track=track, doc=REVIEWED)


# Tracked


def test_tracked_replace_text_marks_only_the_changed_words():
    out, results, _ = run(
        [
            {
                "op": "replace_text",
                "target": "e7",
                "find": "for three seconds",
                "replace_with": "for five seconds",
            }
        ],
        "e7",
        track=True,
    )
    assert short(out).count("<?ins?>five<?end?><?del?>three<?end?>") == 1
    assert len(results[0]["suggestion_ids"]) == 1


def test_tracked_operations():
    out, results, _ = run(
        [
            {
                "op": "insert_element",
                "target": "e9",
                "position": "after",
                "xml": "<step><cmd>Read it.</cmd></step>",
            },
            {"op": "remove_element", "target": "e11"},
            {
                "op": "set_attribute",
                "target": "e9",
                "name": "importance",
                "value": "required",
            },
            {
                "op": "replace_element",
                "target": "e2",
                "xml": "<title>Calibrate</title>",
            },
            {
                "op": "replace_content",
                "target": "e3",
                "xml": "Calibrate <b>yearly</b>.",
            },
            {"op": "move_element", "target": "e6", "to": "e9", "position": "after"},
        ],
        "e1",
        track=True,
    )
    s = short(out)
    assert "<?ins?><step><cmd>Read it.</cmd></step><?end?>" in s
    assert "<?del?><step><cmd>Press CAL again.</cmd></step><?end?>" in s
    assert "ct-att-update" in out and "prev-value='optional'" in out
    # Same element: tracked in place, so the task never has two titles.
    assert "<title><?ins?>Calibrate<?end?><?del?>Calibrating<?end?></title>" in s
    assert (
        "<shortdesc><?ins?>Calibrate <b>yearly</b>.<?end?><?del?>Calibrate the meter.<?end?></shortdesc>"
        in s
    )
    assert "<?move-from?><step><cmd>Press <uicontrol>CAL</uicontrol>" in s
    assert "<?move-to?><step><cmd>Press <uicontrol>CAL" in s
    # One suggestion per operation (an attribute change has its own ID).
    ids = [i for r in results for i in r["suggestion_ids"]]
    assert len(ids) == len(set(ids)) == 6


def test_tracked_rename_is_refused():
    with pytest.raises(ContentError, match="replace_element"):
        run(
            [{"op": "rename_element", "target": "e3", "name": "abstract"}],
            "e3",
            track=True,
        )


def test_tracked_replacement_by_a_different_element_inserts_and_deletes():
    out, _, _ = run(
        [
            {
                "op": "replace_element",
                "target": "e3",
                "xml": "<abstract>About it.</abstract>",
            }
        ],
        "e1",
        track=True,
    )
    assert (
        "<?ins?><abstract>About it.</abstract><?end?><?del?><shortdesc>Calibrate the "
        "meter.</shortdesc><?end?>" in short(out)
    )


def test_tracked_replacement_changes_attributes_in_place():
    out, _, _ = run(
        [
            {
                "op": "replace_element",
                "target": "e9",
                "xml": '<step audience="admin"><cmd>Wait for the display.</cmd></step>',
            }
        ],
        "e5",
        track=True,
    )
    assert "ct-att-ins" in out and "att-name='audience'" in out
    assert "ct-att-del" in out and "prev-value='optional'" in out
    assert "Wait for the display." in out and "<?ins?>" not in short(out)


def test_a_stale_scope_target_leaves_the_others_usable():
    session = DocSession(TASK)
    session.sync(TASK.replace(b"Wait for the display.", b"Wait."))
    edited, _ = apply_operations(
        session,
        scope("e10", "e12"),
        [{"op": "insert_text", "target": "e12", "text": "!", "at": "end"}],
        track=False,
        account=ME,
    )
    assert "Press CAL again.!" in serialize(edited.doc)
    with pytest.raises(StaleHandle):
        apply_operations(
            session,
            scope("e10", "e12"),
            [{"op": "insert_text", "target": "e10", "text": "!", "at": "end"}],
            track=False,
            account=ME,
        )
    with pytest.raises(ScopeError, match="can't be used"):
        apply_operations(
            session,
            scope("e10"),
            [{"op": "insert_text", "target": "e12", "text": "!", "at": "end"}],
            track=False,
            account=ME,
        )


def test_tracked_rewrite_of_an_element_marks_only_what_changed():
    out, _, _ = run(
        [
            {
                "op": "replace_element",
                "target": "e6",
                "xml": "<step><cmd>Press <uicontrol>CAL</uicontrol> for five seconds.</cmd>"
                "<info>It beeps.</info></step>",
            }
        ],
        "e5",
        track=True,
    )
    # The step gained an <info>, so its content is marked whole: the old cmd
    # deleted and the new cmd and info inserted.
    assert (
        "<step><?ins?><cmd>Press <uicontrol>CAL</uicontrol> for five seconds.</cmd>"
        in short(out)
    )
    assert "<info>It beeps.</info><?end?><?del?><cmd>Press" in short(out)


def test_tracked_rewrite_with_the_same_structure_marks_only_words():
    out, _, _ = run(
        [
            {
                "op": "replace_element",
                "target": "e6",
                "xml": "<step><cmd>Press <uicontrol>CAL</uicontrol> for five seconds.</cmd></step>",
            }
        ],
        "e5",
        track=True,
    )
    assert short(out).count("<?") == 4  # one insertion and one deletion
    assert "for <?ins?>five<?end?><?del?>three<?end?> seconds." in short(out)


def test_tracked_attribute_changes_carry_a_note():
    _, results, _ = run(
        [
            {
                "op": "set_attribute",
                "target": "e9",
                "name": "importance",
                "value": "required",
            },
            {
                "op": "replace_text",
                "target": "e10",
                "find": "Wait",
                "replace_with": "Pause",
            },
        ],
        "e5",
        track=True,
    )
    assert "can't accept or reject" in results[0]["note"]
    assert "note" not in results[1]


# Fixes from review: edits next to and inside existing review markup

ALICE = "alice@example.com"
U1 = "11111111-1111-4111-8111-111111111111"
POINT = (
    f"<?ezd-review-change {U1}:ct-att-update:{ALICE}:5:"
    "[att-name='audience',prev-value='old']?>"
)
POINTED = f"<body><p>a</p>{POINT}<p audience='new'>b</p><p>c</p></body>".encode()
# body e1, p e2, p e3 (with alice's pending attribute change), p e4


def test_correcting_own_new_text_in_the_same_batch():
    out, _, _ = run(
        [
            {
                "op": "insert_text",
                "target": "e2",
                "text": " alpha beta gamma",
                "at": "end",
            },
            {
                "op": "replace_text",
                "target": "e2",
                "find": "beta",
                "replace_with": "BETA",
            },
        ],
        "e2",
        track=True,
    )
    assert "<?ins?> alpha BETA gamma<?end?>" in short(out)


def test_rewriting_an_element_added_in_the_same_batch():
    out, results, _ = run(
        [
            {
                "op": "insert_element",
                "target": "e2",
                "position": "after",
                "xml": "<p>new</p>",
            },
            {"op": "replace_content", "target": "e13", "xml": "newer"},
        ],
        "e1",
        track=True,
    )
    assert "<?ins?><p>newer</p><?end?>" in short(out)


def test_editing_text_already_deleted_is_refused():
    with pytest.raises(ContentError, match="deleted"):
        run(
            [
                {"op": "remove_element", "target": "e6"},
                {
                    "op": "replace_text",
                    "target": "e7",
                    "find": "three",
                    "replace_with": "five",
                },
            ],
            "e5",
            track=True,
        )


def test_collapsed_outline_placeholders_are_refused():
    with pytest.raises(ContentError, match="collapsed"):
        run(
            [
                {
                    "op": "replace_element",
                    "target": "e5",
                    "xml": '<steps><step mcp:h="e6" mcp:collapsed="3 elements, 40 characters of text"/></steps>',
                }
            ],
            "e5",
        )


@pytest.mark.parametrize("track", [False, True])
def test_another_users_attribute_change_stays_with_its_element(track):
    session = DocSession(POINTED)
    for ops in (
        [{"op": "remove_element", "target": "e3"}],
        [{"op": "move_element", "target": "e3", "to": "e4", "position": "after"}],
        [{"op": "set_attribute", "target": "e3", "name": "audience", "value": "x"}],
        [{"op": "replace_element", "target": "e3", "xml": "<note>b</note>"}],
    ):
        with pytest.raises(ContentError, match=ALICE):
            apply_operations(session, scope("e1"), ops, track=track, account=ME)
    # Inserting before the element goes before its pending change.
    edited, _ = apply_operations(
        session,
        scope("e1"),
        [{"op": "insert_element", "target": "e3", "position": "before", "xml": "<q/>"}],
        track=track,
        account=ME,
    )
    out = serialize(edited.doc)
    assert out.index("<q/>") < out.index("ezd-review-change")


def test_own_attribute_change_moves_and_goes_with_its_element():
    mine = POINTED.replace(ALICE.encode(), ME.encode())
    out, _, _ = run(
        [{"op": "move_element", "target": "e3", "to": "e4", "position": "after"}],
        "e1",
        doc=mine,
    )
    assert out.endswith(
        f"<p>c</p>{POINT.replace(ALICE, ME)}<p audience='new'>b</p></body>"
    )
    out, _, _ = run([{"op": "remove_element", "target": "e3"}], "e1", doc=mine)
    assert "ezd-review-change" not in out


SPLIT_COMMENT = (
    f"<body><p>a<?ezd-review-start {U1}:comment:{ALICE}:5?>b</p>"
    f"<p>c<?ezd-review-end {U1}?>d</p></body>"
).encode()


@pytest.mark.parametrize("track", [False, True])
def test_elements_holding_one_end_of_a_comment_are_not_moved_or_removed(track):
    for op in (
        {"op": "move_element", "target": "e3", "to": "e2", "position": "before"},
        {"op": "remove_element", "target": "e3"},
    ):
        if track and op["op"] == "remove_element":
            continue  # a tracked deletion keeps the markers in place
        with pytest.raises(ContentError, match="comment"):
            run([op], "e1", track=track, doc=SPLIT_COMMENT)


def test_tracked_moves_of_commented_elements_are_refused():
    doc = f"<body><p>a<?ezd-review-start {U1}:comment:{ME}:5?>b<?ezd-review-end {U1}?></p><p>c</p></body>".encode()
    with pytest.raises(ContentError, match="comment"):
        run(
            [{"op": "move_element", "target": "e2", "to": "e3", "position": "after"}],
            "e1",
            track=True,
            doc=doc,
        )
    out, _, _ = run(
        [{"op": "move_element", "target": "e2", "to": "e3", "position": "after"}],
        "e1",
        doc=doc,
    )
    assert out.endswith(
        f"<p>c</p><p>a<?ezd-review-start {U1}:comment:{ME}:5?>b<?ezd-review-end {U1}?></p></body>"
    )


@pytest.mark.parametrize("value", ["it's", "a,b", "x=y", "why?>"])
def test_attribute_values_the_markup_cant_hold_are_refused_when_tracked(value):
    doc = f'<body><p audience="{value.replace(">", "&gt;")}">x</p></body>'.encode()
    with pytest.raises(ContentError, match="can't be tracked"):
        run(
            [
                {
                    "op": "set_attribute",
                    "target": "e2",
                    "name": "audience",
                    "value": "new",
                }
            ],
            "e1",
            track=True,
            doc=doc,
        )


def test_tracked_attribute_changes_on_the_root_are_refused():
    with pytest.raises(ContentError, match="root"):
        run(
            [{"op": "set_attribute", "target": "e1", "name": "audience", "value": "x"}],
            "e1",
            track=True,
        )


def test_namespace_declarations_cant_be_changed_through_replacement():
    with pytest.raises(ContentError, match="xmlns"):
        run(
            [
                {
                    "op": "replace_element",
                    "target": "e2",
                    "xml": '<title xmlns:x="urn:x">Calibrating</title>',
                }
            ],
            "e2",
            track=True,
        )


# Review operations are confined to the scope too

REVIEWED_TASK = (
    '<task id="cal"><title>Calibrating</title><taskbody><steps>'
    '<step><cmd>Wait.<draft-comment id="dc1" author="pat@example.com" '
    'disposition="open">How long?</draft-comment></cmd></step>'
    f"<step><cmd>Press CAL <?ezd-review-start {OTHER}:ct-ins:{PAT}:1717593012098?>"
    f"again<?ezd-review-end {OTHER}?>.</cmd></step>"
    "</steps></taskbody></task>"
).encode()
# task e1, title e2, taskbody e3, steps e4, step e5, cmd e6, draft-comment e7,
# step e8, cmd e9

RESOLVE_SUGGESTION = {
    "op": "resolve_suggestion",
    "suggestion_id": OTHER,
    "action": "accept",
}
RESOLVE_COMMENT = {
    "op": "resolve_comment",
    "comment_id": "dc1",
    "disposition": "completed",
}


@pytest.mark.parametrize(
    "op,inside,outside",
    [(RESOLVE_SUGGESTION, "e9", "e6"), (RESOLVE_COMMENT, "e6", "e9")],
    ids=["suggestion", "comment"],
)
def test_review_operations_must_be_in_scope(op, inside, outside):
    run([op], inside, doc=REVIEWED_TASK)
    with pytest.raises(ScopeError, match="outside the declared scope"):
        run([op], outside, doc=REVIEWED_TASK)


def test_replace_all_is_capped(monkeypatch):
    import heretto_ccms_mcp.editing as editing

    monkeypatch.setattr(editing, "MAX_REPLACEMENTS", 2)
    with pytest.raises(ContentError, match="at most 2"):
        run(
            [
                {
                    "op": "replace_text",
                    "target": "e5",
                    "find": "e",
                    "replace_with": "E",
                    "all": True,
                }
            ],
            "e5",
        )


def test_replace_all_on_a_large_document_is_quick():
    import time

    doc = "<topic>" + "".join(f"<p>foo bar {i}</p>" for i in range(1000)) + "</topic>"
    started = time.monotonic()
    out, results, _ = run(
        [
            {
                "op": "replace_text",
                "target": "e1",
                "find": "foo",
                "replace_with": "baz",
                "all": True,
            }
        ],
        "e1",
        doc=doc.encode(),
    )
    assert results[0]["replaced"] == 1000
    assert time.monotonic() - started < 0.5


def test_edits_cant_nest_the_document_too_deeply():
    doc = ("<topic>" + "<ph>" * 50 + "x" + "</ph>" * 50 + "</topic>").encode()
    deep = "<b>" * 60 + "y" + "</b>" * 60
    insert = {
        "op": "insert_element",
        "target": "e51",
        "position": "last_child",
        "xml": deep,
    }
    with pytest.raises(ContentError, match="nested too deeply"):
        run([insert], "e1", doc=doc)


# Merged suggestions and Review panel card text


def test_an_edit_merged_into_a_suggestion_reports_its_id():
    out, results, _ = run(
        [
            {"op": "insert_text", "target": "e7", "text": "about ", "after": "for "},
            {
                "op": "insert_text",
                "target": "e7",
                "text": "roughly ",
                "after": "about ",
            },
        ],
        "e7",
        track=True,
    )
    assert "for <?ins?>about roughly <?end?>three" in short(out)
    [first], [second] = (r["suggestion_ids"] for r in results)
    assert first == second


def test_a_deletion_joined_to_ours_reports_its_id():
    out, results, _ = run(
        [
            {"op": "remove_text", "target": "e12", "text": "again"},
            {"op": "remove_text", "target": "e12", "text": "CAL "},
        ],
        "e12",
        track=True,
    )
    assert "Press <?del?>CAL again<?end?>." in short(out)
    assert results[0]["suggestion_ids"] == results[1]["suggestion_ids"] != []


def _card(out: str, change_id: str) -> tuple[str, str]:
    return card_text(DocSession(out.encode()).doc.root, change_id)


def test_card_text_is_what_the_editor_writes():
    out, results, _ = run(
        [
            {
                "op": "replace_text",
                "target": "e7",
                "find": "three",
                "replace_with": "five",
            },
            {"op": "remove_element", "target": "e11"},
            {
                "op": "insert_element",
                "target": "e9",
                "position": "after",
                "xml": "<step><cmd>Press <uicontrol>OK</uicontrol><b/></cmd></step>",
            },
            {
                "op": "set_attribute",
                "target": "e9",
                "name": "importance",
                "value": "required",
            },
        ],
        "e1",
        track=True,
    )
    replaced, removed, inserted, attribute = (r["suggestion_ids"][0] for r in results)
    # A replacement's card is for its insertion.
    assert _card(out, replaced) == ("Add:", "five")
    assert _card(out, removed) == (
        "Delete:",
        "<step><cmd>Press CAL again.</cmd></step>",
    )
    # Elements entered and left are shown as tags; an empty one as <name>.
    assert _card(out, inserted) == (
        "Add:",
        "<step><cmd>Press <uicontrol>OK</uicontrol><b></cmd></step>",
    )
    assert _card(out, attribute) == (
        "Change Attribute:",
        "[att-name='importance',prev-value='optional']",
    )
    out, results, _ = run(
        [{"op": "move_element", "target": "e6", "to": "e5", "position": "last_child"}],
        "e1",
        track=True,
    )
    assert _card(out, results[0]["suggestion_ids"][0]) == (
        "Change Placeholder",
        "<step><cmd>Press <uicontrol>CAL</uicontrol> for three seconds.</cmd></step>",
    )
    with pytest.raises(ContentError, match="No suggestion"):
        _card(out, OTHER)


def test_a_split_card_names_the_element_split():
    split = (
        f"<p>One<?ezd-review-start {OTHER}:ct-split:{PAT}:1?></p>"
        f"<p><?ezd-review-end {OTHER}?>two</p>"
    )
    doc = f"<body>{split}</body>"
    assert _card(doc, OTHER) == ("Split p", "</p><p>")


def test_own_changes_tell_new_and_changed_suggestions():
    session = DocSession(TASK)
    edited, results = apply_operations(
        session,
        scope("e7"),
        [
            {
                "op": "replace_text",
                "target": "e7",
                "find": "three",
                "replace_with": "five",
            }
        ],
        track=True,
        account=ME,
    )
    [change_id] = results[0]["suggestion_ids"]
    assert own_changes(session.doc.root, ME) == {}
    found = own_changes(edited.doc.root, ME)
    assert list(found) == [change_id]
    assert own_changes(edited.doc.root, PAT) == {}
    again, _ = apply_operations(
        edited,
        scope("e7"),
        [{"op": "insert_text", "target": "e7", "text": " or six", "after": "five"}],
        track=True,
        account=ME,
    )
    assert own_changes(again.doc.root, ME)[change_id] != found[change_id]


def test_relabel_changes_renames_each():
    out, results, edited = run(
        [
            {
                "op": "replace_text",
                "target": "e7",
                "find": "three",
                "replace_with": "five",
            },
            {"op": "remove_element", "target": "e11"},
        ],
        "e1",
        track=True,
    )
    a, b = (r["suggestion_ids"][0] for r in results)
    new_a, new_b = "11111111-1111-4111-8111-111111111111", OTHER
    renamed = serialize(relabel_changes(edited, {a: new_a, b: new_b}).doc)
    assert a not in renamed and b not in renamed
    assert renamed == out.replace(a, new_a).replace(b, new_b)


# Several insertions at one place keep their order (as Heretto's editor
# places a batch: EttoActionTxnBuilder.doInsert).


def _insert(target, position, name):
    return {
        "op": "insert_element",
        "target": target,
        "position": position,
        "xml": f"<step><cmd>{name}</cmd></step>",
    }


@pytest.mark.parametrize("track", [False, True])
@pytest.mark.parametrize("position", ["before", "after", "first_child", "last_child"])
def test_insertions_at_one_place_land_in_the_order_given(track, position):
    target = "e9" if position in ("before", "after") else "e5"
    out, results, _ = run(
        [_insert(target, position, n) for n in ("A", "B", "C")], "e5", track=track
    )
    text = short(out)
    assert text.index(">A<") < text.index(">B<") < text.index(">C<")
    if position == "after":
        assert "Wait for the display.</cmd></step><?ins?>" in text or not track
        assert text.index("display.") < text.index(">A<")
        assert text.index(">C<") < text.index("again.")
    if track:
        # One suggestion, as before: adjacent insertions by one person merge.
        assert len({i for r in results for i in r["suggestion_ids"]}) == 1


def test_insertions_after_different_targets_are_independent():
    out, _, _ = run(
        [
            _insert("e6", "after", "A"),
            _insert("e9", "after", "B"),
            _insert("e6", "after", "C"),
        ],
        "e5",
    )
    text = short(out)
    order = [text.index(s) for s in (">A<", ">C<", "display.", ">B<", "again.")]
    assert order == sorted(order)


def test_inserting_after_an_inserted_element_still_goes_right_after_it():
    out, results, _ = run(
        [_insert("e9", "after", "A"), _insert("e9", "after", "B")], "e5"
    )
    a = results[0]["handle"]
    out, _, _ = run(
        [
            _insert("e9", "after", "A"),
            _insert("e13", "after", "A2"),  # e13 is A
            _insert("e9", "after", "B"),
        ],
        "e5",
    )
    assert a == "e13"
    text = short(out)
    order = [text.index(s) for s in (">A<", ">B<", ">A2<")]
    assert order == sorted(order)


# Attribute changes reviewers can resolve in Heretto's editor:
# track_attributes_as="element_replacement" marks the element deleted and its
# changed copy inserted right after it, one change with one ID, as the editor
# records a replacement (EttoActionTxnBuilder.doRemoveInsertReplace).


def run_replacing(ops, *targets, doc=TASK):
    session = DocSession(doc)
    edited, results = apply_operations(
        session,
        scope(*targets),
        ops,
        track=True,
        account=ME,
        attributes="element_replacement",
    )
    return serialize(edited.doc), results, edited


def _ids(xml):
    return re.findall(r"<\?ezd-review-(?:start|end) ([0-9a-f-]{36})", xml)


def test_an_attribute_change_as_an_element_replacement():
    out, results, edited = run_replacing(
        [
            {
                "op": "set_attribute",
                "target": "e9",
                "name": "importance",
                "value": "required",
            }
        ],
        "e9",
    )
    assert (
        '<?del?><step importance="optional"><cmd>Wait for the display.</cmd></step>'
        '<?end?><?ins?><step importance="required"><cmd>Wait for the display.</cmd>'
        "</step><?end?>"
    ) in short(out)
    assert "ezd-review-change" not in out
    [change_id] = results[0]["suggestion_ids"]
    assert set(_ids(out)) == {change_id}
    assert results[0]["handle"] == "e13" and "note" not in results[0]
    # One card, for the insertion, as the editor gives a replacement.
    assert card_text(edited.doc.root, change_id) == (
        "Add:",
        "<step><cmd>Wait for the display.</cmd></step>",
    )


@pytest.mark.parametrize(
    "accept, kept", [(True, 'importance="required"'), (False, 'importance="optional"')]
)
def test_the_editor_can_accept_or_reject_the_replacement(accept, kept):
    from heretto_ccms_mcp.tracking import resolve

    out, results, edited = run_replacing(
        [
            {
                "op": "set_attribute",
                "target": "e9",
                "name": "importance",
                "value": "required",
            }
        ],
        "e9",
    )
    resolve(edited.doc.root, results[0]["suggestion_ids"][0], accept)
    out = serialize(edited.doc)
    assert "ezd-review" not in out
    assert out.count("Wait for the display.") == 1
    assert f"<step {kept}><cmd>Wait for the display." in out


def test_several_attribute_changes_to_one_element_make_one_replacement():
    out, results, _ = run_replacing(
        [
            {
                "op": "set_attribute",
                "target": "e9",
                "name": "importance",
                "value": "required",
            },
            {
                "op": "set_attribute",
                "target": "e9",
                "name": "audience",
                "value": "admin",
            },
            {"op": "remove_attribute", "target": "e9", "name": "importance"},
        ],
        "e9@importance",
        "e9@audience",
    )
    assert out.count("Wait for the display.") == 2
    assert '<?ins?><step audience="admin"><cmd>' in short(out)
    assert len({i for r in results for i in r["suggestion_ids"]}) == 1
    assert {r["handle"] for r in results} == {"e13"}


def test_remove_attribute_as_an_element_replacement():
    out, _, _ = run_replacing(
        [{"op": "remove_attribute", "target": "e9", "name": "importance"}], "e9"
    )
    assert '<?del?><step importance="optional">' in short(out)
    assert "<?end?><?ins?><step><cmd>Wait" in short(out)


def test_a_no_op_attribute_change_changes_nothing():
    out, results, _ = run_replacing(
        [
            {
                "op": "set_attribute",
                "target": "e9",
                "name": "importance",
                "value": "optional",
            }
        ],
        "e9",
    )
    assert out == TASK.decode()
    assert results[0]["suggestion_ids"] == []


def test_replace_element_changing_attributes_replaces_it_whole():
    out, results, _ = run_replacing(
        [
            {
                "op": "replace_element",
                "target": "e9",
                "xml": '<step audience="admin"><cmd>Wait for the beep.</cmd></step>',
            }
        ],
        "e5",
    )
    assert (
        '<?del?><step importance="optional"><cmd>Wait for the display.</cmd></step>'
        '<?end?><?ins?><step audience="admin"><cmd>Wait for the beep.</cmd></step>'
        "<?end?>"
    ) in short(out)
    assert results[0]["handle"] != "e9"


def test_replace_element_changing_only_content_stays_in_place():
    out, _, _ = run_replacing(
        [
            {
                "op": "replace_element",
                "target": "e9",
                "xml": '<step importance="optional"><cmd>Wait for the beep.</cmd></step>',
            }
        ],
        "e5",
    )
    assert out.count("<step importance") == 1
    assert "<?ins?>beep.<?end?><?del?>display.<?end?>" in short(out)


def test_replace_content_replaces_a_child_whose_attributes_change():
    out, _, _ = run_replacing(
        [
            {
                "op": "replace_content",
                "target": "e5",
                "xml": (
                    "<step><cmd>Press <uicontrol>CAL</uicontrol> for three seconds."
                    "</cmd></step>"
                    '<step importance="required"><cmd>Wait for the display.</cmd></step>'
                    "<step><cmd>Press CAL again.</cmd></step>"
                ),
            }
        ],
        "e5",
    )
    assert "ezd-review-change" not in out
    assert '<?end?><?ins?><step importance="required">' in short(out)
    assert out.count("Press CAL again.") == 1


def test_attribute_changes_to_our_own_new_element_are_made_on_it():
    out, results, _ = run_replacing(
        [
            _insert("e9", "after", "New"),
            {
                "op": "set_attribute",
                "target": "e13",
                "name": "importance",
                "value": "optional",
            },
        ],
        "e5",
    )
    assert out.count(">New<") == 1
    assert '<?ins?><step importance="optional"><cmd>New</cmd></step><?end?>' in short(
        out
    )
    assert results[1]["suggestion_ids"] == results[0]["suggestion_ids"]


def test_removing_the_replaced_element_later_in_the_call_leaves_a_deletion():
    out, results, _ = run_replacing(
        [
            {
                "op": "set_attribute",
                "target": "e9",
                "name": "importance",
                "value": "required",
            },
            {"op": "remove_element", "target": "e9"},
        ],
        "e5",
    )
    assert '<?del?><step importance="optional">' in short(out)
    assert "<?ins?>" not in short(out)
    assert out.count("Wait for the display.") == 1


COMMENTED = TASK.replace(
    b"Wait for",
    b"<?ezd-review-start c0ffee00-0000-4000-8000-000000000001:comment:"
    b"pat@example.com:1?>Wait<?ezd-review-end c0ffee00-0000-4000-8000-"
    b"000000000001?> for",
)
SET_REQUIRED = [
    {"op": "set_attribute", "target": "e9", "name": "importance", "value": "required"}
]


def test_element_replacement_leaves_comments_on_the_old_element():
    """As Heretto's editor replaces an element: the old one, marked deleted,
    keeps the Review panel comments; the copy holds none, so no comment is
    duplicated. Rejecting the change keeps them in place."""
    out, results, _ = run_replacing(SET_REQUIRED, "e9", doc=COMMENTED)
    comment = "c0ffee00-0000-4000-8000-000000000001"
    assert _ids(out).count(comment) == 2  # its start and end, once each
    deleted, inserted = short(out).split('<step importance="required">', 1)
    assert comment in deleted and comment not in inserted
    assert "pat@example.com" in results[0]["note"]
    assert "accept" in results[0]["note"]


def test_element_replacement_is_refused_over_other_peoples_suggestions():
    suggested = TASK.replace(
        b"Wait for",
        b"<?ezd-review-start c0ffee00-0000-4000-8000-000000000002:ct-ins:"
        b"pat@example.com:1?>Wait<?ezd-review-end c0ffee00-0000-4000-8000-"
        b"000000000002?> for",
    )
    with pytest.raises(ContentError, match="pat@example.com's insertion"):
        run_replacing(SET_REQUIRED, "e9", doc=suggested)


def test_element_replacement_of_the_root_is_refused():
    with pytest.raises(ContentError, match="root element"):
        run_replacing(
            [{"op": "set_attribute", "target": "e1", "name": "audience", "value": "x"}],
            "e1",
        )


def test_element_replacement_needs_track_changes_and_a_known_mode():
    session = DocSession(TASK)
    op = [{"op": "set_attribute", "target": "e9", "name": "importance", "value": "x"}]
    with pytest.raises(ContentError, match="only with track_changes"):
        apply_operations(
            session, scope("e9"), op, False, ME, attributes="element_replacement"
        )
    with pytest.raises(ContentError, match="track_attributes_as must be one of"):
        apply_operations(session, scope("e9"), op, True, ME, attributes="element")


def test_an_attribute_scope_covers_its_element_replacement():
    out, _, _ = run_replacing(
        [
            {
                "op": "set_attribute",
                "target": "e9",
                "name": "importance",
                "value": "required",
            },
            {
                "op": "set_attribute",
                "target": "e9",
                "name": "importance",
                "value": "high",
            },
        ],
        "e9@importance",
    )
    assert '<?ins?><step importance="high">' in short(out)
    with pytest.raises(ScopeError):
        run_replacing(
            [
                {
                    "op": "set_attribute",
                    "target": "e9",
                    "name": "importance",
                    "value": "x",
                },
                {
                    "op": "set_attribute",
                    "target": "e9",
                    "name": "audience",
                    "value": "y",
                },
            ],
            "e9@importance",
        )


def test_the_attribute_note_points_to_element_replacement():
    _, results, _ = run(
        [
            {
                "op": "set_attribute",
                "target": "e9",
                "name": "importance",
                "value": "required",
            }
        ],
        "e9",
        track=True,
    )
    assert "element_replacement" in results[0]["note"]
