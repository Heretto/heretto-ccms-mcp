"""Guarantees of the edit operations themselves: each operation stays inside
the declared scope, and untracked operations leave other people's review
markup alone. Each test fails if the guard it names is removed."""

import pytest

from heretto_ccms_mcp.content import ContentError
from heretto_ccms_mcp.editing import ScopeError

from . import test_editing

run = test_editing.run
PAT = test_editing.PAT

ID1 = "11111111-1111-4111-8111-111111111111"
ID2 = "22222222-2222-4222-8222-222222222222"
WHEN = "1793808077060"

# A colleague's tracked insertion of a whole step.
# task e1, title e2, taskbody e3, steps e4, step e5, cmd e6,
# step e7 (inside Pat's insertion), cmd e8
INSERTED_STEP = (
    '<task id="cal"><title>Calibrating</title><taskbody><steps>'
    "<step><cmd>Press CAL.</cmd></step>"
    f"<?ezd-review-start {ID2}:ct-ins:{PAT}:{WHEN}?>"
    "<step><cmd>Wait for the display.</cmd></step>"
    f"<?ezd-review-end {ID2}?></steps></taskbody></task>"
).encode()

# A colleague's tracked insertion of text inside the second cmd.
# step e7, cmd e8 (its text is Pat's insertion)
INSERTED_TEXT = (
    '<task id="cal"><title>Calibrating</title><taskbody><steps>'
    "<step><cmd>Press CAL.</cmd></step>"
    f"<step><cmd><?ezd-review-start {ID2}:ct-ins:{PAT}:{WHEN}?>Wait for the display."
    f"<?ezd-review-end {ID2}?></cmd></step></steps></taskbody></task>"
).encode()

# A colleague's comment held whole inside <steps>.
# task e1, title e2, taskbody e3, steps e4, step e5, cmd e6
COMMENTED = (
    '<task id="cal"><title>Calibrating</title><taskbody><steps>'
    f"<step><cmd>Press CAL <?ezd-review-start {ID1}:comment:{PAT}:{WHEN}?>for three"
    f"<?ezd-review-end {ID1}?> seconds.</cmd></step></steps></taskbody></task>"
).encode()

# A colleague's pending change to @importance on the step (e5).
PENDING_ATTRIBUTE = (
    '<task id="c"><title>T</title><taskbody><steps>'
    f"<?ezd-review-change {ID1}:ct-att-update:{PAT}:{WHEN}:"
    "[att-name='importance',prev-value='optional']?>"
    '<step importance="required"><cmd>Press.</cmd></step></steps></taskbody></task>'
).encode()


# 1. Every operation is checked against the declared scope (TASK handles:
# step e6, cmd e7, step e9 @importance, step e11, cmd e12).


@pytest.mark.parametrize(
    "op, targets",
    [
        ({"op": "replace_content", "target": "e12", "xml": "Z"}, ["e7"]),
        (
            {"op": "move_element", "target": "e11", "to": "e6", "position": "after"},
            ["e6"],
        ),
        ({"op": "rename_element", "target": "e12", "name": "info"}, ["e7"]),
        ({"op": "remove_text", "target": "e12", "text": "again"}, ["e7"]),
        ({"op": "remove_attribute", "target": "e9", "name": "importance"}, ["e6"]),
        ({"op": "comment", "target": "e12", "text": "Check this"}, ["e7"]),
    ],
    ids=[
        "replace_content",
        "move_source",
        "rename_element",
        "remove_text",
        "remove_attribute",
        "comment",
    ],
)
def test_every_operation_is_confined_to_the_scope(op, targets):
    with pytest.raises(ScopeError, match="outside the declared scope"):
        run([op], *targets)


# 2. Untracked operations can't change what's inside a colleague's tracked
# insertion. (Scoped to the root, e1: the whole document.)


@pytest.mark.parametrize(
    "op, doc",
    [
        (
            {
                "op": "insert_element",
                "target": "e8",
                "position": "last_child",
                "xml": "<b/>",
            },
            INSERTED_STEP,
        ),
        (
            {"op": "rename_element", "target": "e7", "name": "stepsection"},
            INSERTED_STEP,
        ),
        (
            {"op": "insert_text", "target": "e8", "text": " now", "after": "Wait"},
            INSERTED_TEXT,
        ),
        ({"op": "remove_text", "target": "e8", "text": "Wait"}, INSERTED_TEXT),
        ({"op": "comment", "target": "e8", "text": "Check this"}, INSERTED_STEP),
    ],
    ids=[
        "insert_element_child",
        "rename_element",
        "insert_text",
        "remove_text",
        "comment_whole_element",
    ],
)
def test_untracked_edits_stay_out_of_a_colleagues_insertion(op, doc):
    with pytest.raises(ContentError, match="inside"):
        run([op], "e1", doc=doc)


# 5. A colleague's pending attribute change can't be removed from under them.


def test_attribute_with_a_colleagues_pending_change_cant_be_removed():
    with pytest.raises(ContentError, match="pending change to @importance"):
        run(
            [{"op": "remove_attribute", "target": "e5", "name": "importance"}],
            "e1",
            doc=PENDING_ATTRIBUTE,
        )


# 6. Edits that would drop a colleague's comment are refused by the editor.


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
def test_edits_that_drop_a_colleagues_comment_are_refused(op):
    with pytest.raises(ContentError, match="comment"):
        run([op], "e1", doc=COMMENTED)
