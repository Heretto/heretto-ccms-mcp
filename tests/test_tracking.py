"""Tracked changes, matching Heretto's editor.

Most cases are ported from the editor's own tests (ChangeTrackingMutatorTest,
TrackChangesMutatorTest, AttMutatorTest, MoveElementTest, ElementReviewTest,
AttReviewTest and ReviewMarkupFiltersIT). As there, results are compared with
review markup shortened to <?INS?>, <?DEL?>, <?MOVE-TO?>, <?MOVE-FROM?>,
<?SPLIT?> and <?END?>, and every tracked edit must also satisfy: accepting
everything gives the untracked result, and rejecting everything gives back
the original.

Where Heretto's behaviour is a known bug, the edit is refused or done the
safe way instead; those tests say so.
"""

import re

import pytest

from heretto_ccms_mcp.content import ContentError
from heretto_ccms_mcp.tracking import (
    PlainMutator,
    TrackingMutator,
    change_ids,
    resolve,
)
from heretto_ccms_mcp.xmltree import Element, Text, elements, parse, serialize

ME = "agent@example.com"
PAT = "pat@example.com"
OTHER_ID = "b1b133ad-3647-4b1c-a270-35a470e3e65b"
SHORT = {
    "ct-ins": "INS",
    "ct-del": "DEL",
    "ct-move-to": "MOVE-TO",
    "ct-move-from": "MOVE-FROM",
    "ct-split": "SPLIT",
}


def short(xml: str) -> str:
    xml = re.sub(
        r"<\?ezd-review-start [^:]+:([\w-]+):[^?]*\?>",
        lambda m: f"<?{SHORT.get(m.group(1), m.group(1))}?>",
        xml,
    )
    xml = re.sub(r"<\?ezd-review-end [^?]*\?>", "<?END?>", xml)
    return re.sub(
        r"<\?ezd-review-change [^:]+:([\w-]+):[^:]+:\d+:(\[.*?\])\?>", r"<?\1 \2?>", xml
    )


def body(doc) -> str:
    out = serialize(doc.root)
    return out[len("<body>") : -len("</body>")]


def xp(doc, path):
    """A tiny path helper: 'name[n]' steps, or 'name/text()[n]'."""
    node = doc.root
    for step in path.strip("/").split("/"):
        m = re.fullmatch(r"([\w-]+|text\(\))(?:\[(\d+)\])?", step)
        name, n = m.group(1), int(m.group(2) or 1)
        if name == "text()":
            matches = [c for c in node.children if isinstance(c, Text) and c.value]
        else:
            matches = [e for e in elements(node) if e is not node and e.name == name]
        node = matches[n - 1]
    return node


class Clock:
    def __init__(self):
        self.now = 1700000000000

    def __call__(self):
        self.now += 1
        return self.now


def check(xml, edit, expected_plain, expected_tracked, user=ME):
    """Run ``edit(mutator, doc)`` untracked and tracked (one transaction per
    call to ``mutator.new_transaction``) and check both results, then that
    accept-all and reject-all round-trip."""
    plain = parse(f"<body>{xml}</body>")
    edit(PlainMutator(), plain, lambda: None)
    assert body(plain) == expected_plain

    tracked = parse(f"<body>{xml}</body>")
    mutator = TrackingMutator(user, clock=Clock())
    edit(mutator, tracked, mutator.new_transaction)
    assert short(body(tracked)) == expected_tracked

    accepted = parse(serialize(tracked))
    for id_ in change_ids(accepted.root):
        resolve(accepted.root, id_, accept=True)
    assert body(accepted) == expected_plain

    rejected = parse(serialize(tracked))
    for id_ in change_ids(rejected.root):
        resolve(rejected.root, id_, accept=False)
    assert body(rejected) == xml


P = "<p>paragraph3 <ul> <li>a</li> <li>b</li></ul><i>te</i>xt </p>"


# ChangeTrackingMutatorTest


def test_delete_node():
    check(
        P,
        lambda m, d, txn: m.remove_node(xp(d, "ul/li[2]")),
        "<p>paragraph3 <ul> <li>a</li> </ul><i>te</i>xt </p>",
        "<p>paragraph3 <ul> <li>a</li> <?DEL?><li>b</li><?END?></ul><i>te</i>xt </p>",
    )


HEAD = "<p>paragraph3 "
REST = P[len(HEAD) :]


@pytest.mark.parametrize(
    "calls, plain, tracked",
    [
        ([(0, 5)], "<p>raph3 ", "<p><?DEL?>parag<?END?>raph3 "),
        ([(5, 6)], "<p>parag", "<p>parag<?DEL?>raph3 <?END?>"),
        ([(5, 3)], "<p>paragh3 ", "<p>parag<?DEL?>rap<?END?>h3 "),
        ([(5, 3), (0, 3)], "<p>agh3 ", "<p><?DEL?>par<?END?>ag<?DEL?>rap<?END?>h3 "),
        (
            [(5, 3), (3, 1), (0, 3)],
            "<p>gh3 ",
            "<p><?DEL?>para<?END?>g<?DEL?>rap<?END?>h3 ",
        ),
    ],
)
def test_delete_text(calls, plain, tracked):
    def edit(m, d, txn):
        for offset, length in calls:
            txn()
            m.remove_text(xp(d, "p/text()[1]"), offset, length)

    check(P, edit, plain + REST, tracked + REST)


def test_insert_node():
    check(
        P,
        lambda m, d, txn: m.insert_node(
            xp(d, "ul/li[2]"), Element("li", children=[Text("c")])
        ),
        "<p>paragraph3 <ul> <li>a</li> <li>b<li>c</li></li></ul><i>te</i>xt </p>",
        "<p>paragraph3 <ul> <li>a</li> <li>b<?INS?><li>c</li><?END?></li></ul><i>te</i>xt </p>",
    )


@pytest.mark.parametrize(
    "path, offset, text, tracked",
    [
        ("ul/li[1]/text()", 0, "t", P.replace("<li>a<", "<li><?INS?>t<?END?>a<")),
        ("i/text()", 0, "t", P.replace("<i>te", "<i><?INS?>t<?END?>te")),
        ("p/text()[1]", 0, "toy", P.replace("<p>par", "<p><?INS?>toy<?END?>par")),
        ("p/text()[1]", 4, "XX", P.replace("paragraph3", "para<?INS?>XX<?END?>graph3")),
        ("p/text()[2]", 3, "!", P.replace("xt </p>", "xt <?INS?>!<?END?></p>")),
    ],
)
def test_insert_text(path, offset, text, tracked):
    plain = re.sub(r"<\?INS\?>|<\?END\?>", "", tracked)
    check(P, lambda m, d, txn: m.insert_text(xp(d, path), offset, text), plain, tracked)


# TrackChangesMutatorTest (editor selections replayed as their atomic edits)


def test_character_selection_delete():
    check(
        "<p>paragraph?</p>",
        lambda m, d, txn: m.remove_text(xp(d, "p/text()"), 3, 6),
        "<p>par?</p>",
        "<p>par<?DEL?>agraph<?END?>?</p>",
    )


Q = "<p>paragraph3 <ul><li>a</li><li>b</li></ul><i>te</i>xt </p>"


def test_delete_across_all_boundaries_merges_into_one_range():
    def edit(m, d, txn):
        first, last = xp(d, "p/text()[1]"), xp(d, "p/text()[2]")
        m.remove_text(first, 4, len(first.value) - 4)
        m.remove_node(xp(d, "ul"))
        m.remove_node(xp(d, "i"))
        m.remove_text(last, 0, 1)

    check(
        Q,
        edit,
        "<p>parat </p>",
        "<p>para<?DEL?>graph3 <ul><li>a</li><li>b</li></ul><i>te</i>x<?END?>t </p>",
    )


def test_delete_across_start_boundary():
    def edit(m, d, txn):
        first = xp(d, "p/text()[1]")
        m.remove_text(first, 5, len(first.value) - 5)
        m.remove_node(xp(d, "ul/li[1]"))

    check(
        Q,
        edit,
        "<p>parag<ul><li>b</li></ul><i>te</i>xt </p>",
        "<p>parag<?DEL?>raph3 <?END?><ul><?DEL?><li>a</li><?END?><li>b</li></ul><i>te</i>xt </p>",
    )


def test_delete_across_end_boundary():
    def edit(m, d, txn):
        m.remove_node(xp(d, "ul/li[2]"))
        m.remove_node(xp(d, "i"))
        m.remove_text(xp(d, "p/text()[2]"), 0, 1)

    check(
        Q,
        edit,
        "<p>paragraph3 <ul><li>a</li></ul>t </p>",
        "<p>paragraph3 <ul><li>a</li><?DEL?><li>b</li><?END?></ul><?DEL?><i>te</i>x<?END?>t </p>",
    )


def test_deleting_an_element_absorbs_own_deletions_inside_it():
    def edit(m, d, txn):
        txn()
        m.remove_text(xp(d, "i/text()"), 1, 1)
        txn()
        m.remove_text(xp(d, "i/text()"), 0, 1)
        txn()
        m.remove_node(xp(d, "i"))

    check(
        Q,
        edit,
        "<p>paragraph3 <ul><li>a</li><li>b</li></ul>xt </p>",
        "<p>paragraph3 <ul><li>a</li><li>b</li></ul><?DEL?><i>te</i><?END?>xt </p>",
    )


def test_character_deletion():
    check(
        Q,
        lambda m, d, txn: m.remove_text(xp(d, "p/text()[2]"), 1, 1),
        "<p>paragraph3 <ul><li>a</li><li>b</li></ul><i>te</i>x </p>",
        "<p>paragraph3 <ul><li>a</li><li>b</li></ul><i>te</i>x<?DEL?>t<?END?> </p>",
    )


def test_typing_inside_own_insertion_extends_it():
    own = (
        "<ul><li>architecture<?ezd-review-start "
        f"{OTHER_ID}:ct-ins:{ME}:1558020189742?>pgyjloj<?ezd-review-end {OTHER_ID}?>"
        "</li></ul>"
    )
    doc = parse(f"<body>{own}</body>")
    m = TrackingMutator(ME, clock=Clock())
    inserted = [t for t in elements(doc.root) if t.name == "li"][0].children[2]
    m.insert_text(inserted, len(inserted.value), "a")
    assert short(body(doc)) == "<ul><li>architecture<?INS?>pgyjloja<?END?></li></ul>"
    # The timestamp is refreshed.
    assert ":1700000000001?>" in body(doc)


@pytest.mark.parametrize("kind", ["ct-del", "ct-ins"])
def test_editing_inside_another_users_change_is_refused(kind):
    doc = parse(
        "<body><ul><li>architecture<?ezd-review-start "
        f"{OTHER_ID}:{kind}:{PAT}:1558020189742?>pgyjloj<?ezd-review-end {OTHER_ID}?>"
        "</li></ul></body>"
    )
    text = [t for t in elements(doc.root) if t.name == "li"][0].children[2]
    m = TrackingMutator(ME, clock=Clock())
    with pytest.raises(ContentError, match=PAT):
        m.insert_text(text, 2, "a")
    with pytest.raises(ContentError, match=PAT):
        m.remove_text(text, 2, 1)


def test_inserting_inside_a_deletion_is_refused():
    doc = parse(
        "<body><ul><?ezd-review-start "
        f"{OTHER_ID}:ct-del:{ME}:1558020189742?><li><p>list item 1</p></li>"
        f"<?ezd-review-end {OTHER_ID}?><li>The DITA markup</li></ul></body>"
    )
    text = xp(doc, "ul/li[1]/p/text()")
    with pytest.raises(ContentError, match="deleted"):
        TrackingMutator(ME, clock=Clock()).insert_text(text, 0, "a")


def test_removing_an_element_holding_another_users_change_is_refused():
    doc = parse(
        f"<body><p>a<?ezd-review-start {OTHER_ID}:ct-ins:{PAT}:1?>b"
        f"<?ezd-review-end {OTHER_ID}?></p></body>"
    )
    with pytest.raises(ContentError, match=PAT):
        TrackingMutator(ME, clock=Clock()).remove_node(xp(doc, "p"))


def test_deleting_next_to_another_users_deletion_does_not_join_it():
    # Heretto pulls the text into the other user's deletion; kept separate here.
    doc = parse(
        f"<body><p>abc<?ezd-review-start {OTHER_ID}:ct-del:{PAT}:1?>def"
        f"<?ezd-review-end {OTHER_ID}?></p></body>"
    )
    TrackingMutator(ME, clock=Clock()).remove_text(xp(doc, "p/text()[1]"), 1, 2)
    assert short(body(doc)) == "<p>a<?DEL?>bc<?END?><?DEL?>def<?END?></p>"
    assert f":{PAT}:1?>def" in body(doc)


# Replacing text: an insertion and a deletion in one transaction


def test_replace_text_is_insertion_then_deletion_with_one_id():
    def edit(m, d, txn):
        m.insert_text(xp(d, "p/text()"), 4, "five")
        node = next(
            t for t in xp(d, "p").children if "three" in getattr(t, "value", "")
        )
        m.remove_text(node, node.value.index("three"), 5)

    check(
        "<p>for three seconds</p>",
        edit,
        "<p>for five seconds</p>",
        "<p>for <?INS?>five<?END?><?DEL?>three<?END?> seconds</p>",
    )
    doc = parse("<body><p>for three seconds</p></body>")
    m = TrackingMutator(ME, clock=Clock())
    edit(m, doc, None)
    assert len(change_ids(doc.root)) == 1


# AttMutatorTest


@pytest.mark.parametrize(
    "xml, edits, plain, tracked",
    [
        (
            "<p>a paragraph</p>",
            [("set", "audience", "France")],
            '<p audience="France">a paragraph</p>',
            "<?ct-att-ins [att-name='audience']?><p audience=\"France\">a paragraph</p>",
        ),
        (
            '<p audience="France">a paragraph</p>',
            [("set", "audience", "Germany")],
            '<p audience="Germany">a paragraph</p>',
            "<?ct-att-update [att-name='audience',prev-value='France']?>"
            '<p audience="Germany">a paragraph</p>',
        ),
        (
            '<p audience="France">a paragraph</p>',
            [("remove", "audience", None)],
            "<p>a paragraph</p>",
            "<?ct-att-del [att-name='audience',prev-value='France']?><p>a paragraph</p>",
        ),
        (
            '<p audience="France">a paragraph</p>',
            [("set", "audience", "Germany"), ("set", "audience", "Spain")],
            '<p audience="Spain">a paragraph</p>',
            "<?ct-att-update [att-name='audience',prev-value='France']?>"
            '<p audience="Spain">a paragraph</p>',
        ),
        (
            "<p>a paragraph</p>",
            [("set", "audience", "France"), ("set", "audience", "Spain")],
            '<p audience="Spain">a paragraph</p>',
            "<?ct-att-ins [att-name='audience']?><p audience=\"Spain\">a paragraph</p>",
        ),
        (
            # Adding then removing an attribute leaves nothing to review.
            "<p>a paragraph</p>",
            [("set", "audience", "France"), ("remove", "audience", None)],
            "<p>a paragraph</p>",
            "<p>a paragraph</p>",
        ),
    ],
)
def test_attributes(xml, edits, plain, tracked):
    def edit(m, d, txn):
        for action, name, value in edits:
            txn()
            p = xp(d, "p")
            if action == "set":
                m.set_attribute(p, name, value)
            else:
                m.remove_attribute(p, name)

    check(xml, edit, plain, tracked)


def test_attribute_values_heretto_cannot_store_are_refused():
    doc = parse('<body><p audience="a,b">x</p></body>')
    with pytest.raises(ContentError, match="can't be tracked"):
        TrackingMutator(ME, clock=Clock()).set_attribute(xp(doc, "p"), "audience", "c")


def test_another_users_pending_attribute_change_is_kept():
    doc = parse(
        "<body><?ezd-review-change "
        f"{OTHER_ID}:ct-att-update:{PAT}:1:[att-name='audience',prev-value='x']?>"
        '<p audience="y">x</p></body>'
    )
    with pytest.raises(ContentError, match=PAT):
        TrackingMutator(ME, clock=Clock()).set_attribute(xp(doc, "p"), "audience", "z")


def test_renaming_is_not_tracked_by_heretto_so_it_is_refused():
    doc = parse("<body><p>x</p></body>")
    with pytest.raises(ContentError, match="replace"):
        TrackingMutator(ME, clock=Clock()).rename_element(xp(doc, "p"), "note")


# MoveElementTest


@pytest.mark.parametrize(
    "xml, move, plain, tracked",
    [
        (
            "<p>abc</p><p>def</p><p>ghi</p>",
            ("p[2]", "p[1]"),
            "<p>def</p><p>abc</p><p>ghi</p>",
            "<?MOVE-TO?><p>def</p><?END?><p>abc</p><?MOVE-FROM?><p>def</p><?END?><p>ghi</p>",
        ),
        (
            "<p>abc</p><p>def</p><p>ghi</p>",
            ("p[1]", "p[3]"),
            "<p>def</p><p>abc</p><p>ghi</p>",
            "<?MOVE-FROM?><p>abc</p><?END?><p>def</p><?MOVE-TO?><p>abc</p><?END?><p>ghi</p>",
        ),
        (
            "<p><ul><li>one</li><li>two</li><li>three</li></ul></p>",
            ("ul/li[2]", "ul/li[1]"),
            "<p><ul><li>two</li><li>one</li><li>three</li></ul></p>",
            "<p><ul><?MOVE-TO?><li>two</li><?END?><li>one</li><?MOVE-FROM?><li>two</li>"
            "<?END?><li>three</li></ul></p>",
        ),
        (
            "<p><ul><li>one</li><li>two</li><li>three</li></ul></p>",
            ("ul/li[1]", "ul/li[3]"),
            "<p><ul><li>two</li><li>one</li><li>three</li></ul></p>",
            "<p><ul><?MOVE-FROM?><li>one</li><?END?><li>two</li><?MOVE-TO?><li>one</li>"
            "<?END?><li>three</li></ul></p>",
        ),
    ],
)
def test_moves(xml, move, plain, tracked):
    def edit(m, d, txn):
        node, before = xp(d, move[0]), xp(d, move[1])
        m.move_node(node, before.parent, before)

    check(xml, edit, plain, tracked)


def test_moving_an_element_holding_tracked_changes_is_refused():
    doc = parse(
        f"<body><p>a<?ezd-review-start {OTHER_ID}:ct-ins:{ME}:1?>b"
        f"<?ezd-review-end {OTHER_ID}?></p><p>c</p></body>"
    )
    with pytest.raises(ContentError, match="accept or reject"):
        TrackingMutator(ME, clock=Clock()).move_node(xp(doc, "p[1]"), doc.root, None)


# ElementReviewTest and AttReviewTest: accepting and rejecting

ID = "053096ad-9bd5-46db-a488-654725a90a6e"


def start(kind, ms=1766169568218, who=ME, id_=ID):
    return f"<?ezd-review-start {id_}:{kind}:{who}:{ms}?>"


END = f"<?ezd-review-end {ID}?>"


@pytest.mark.parametrize(
    "xml, accept, expected",
    [
        (
            f"<topic>{start('ct-move-to')}<prolog/>{END}<title>Test Title</title><body/>"
            f"{start('ct-move-from', 1766169568219)}<prolog/>{END}</topic>",
            True,
            "<topic><prolog/><title>Test Title</title><body/></topic>",
        ),
        (
            f"<topic>{start('ct-ins')}<prolog/>{END}<title>Test Title</title><body/></topic>",
            True,
            "<topic><prolog/><title>Test Title</title><body/></topic>",
        ),
        (
            f"<topic>{start('ct-move-to')}<prolog/>{END}<title>Test Title</title><body/>"
            f"{start('ct-move-from', 1766169568219)}<prolog/>{END}</topic>",
            False,
            "<topic><title>Test Title</title><body/><prolog/></topic>",
        ),
        (
            f"<topic>{start('ct-move-from')}<prolog/>{END}<title>General issues"
            f"<uicontrol>Hey</uicontrol></title>{start('ct-move-to', 1766169568219)}"
            f"<prolog/>{END}<body/></topic>",
            True,
            "<topic><title>General issues<uicontrol>Hey</uicontrol></title><prolog/>"
            "<body/></topic>",
        ),
        (
            f"<topic>{start('ct-del')}<prolog/>{END}<title>Test Title</title><body/></topic>",
            True,
            "<topic><title>Test Title</title><body/></topic>",
        ),
    ],
)
def test_resolving_element_changes(xml, accept, expected):
    doc = parse(xml)
    resolve(doc.root, ID, accept=accept)
    assert serialize(doc) == expected


def point(kind, params, ms=1, id_=ID):
    return f"<?ezd-review-change {id_}:{kind}:{ME}:{ms}:[{params}]?>"


@pytest.mark.parametrize(
    "pi, element, accepted, rejected",
    [
        (
            point("ct-att-ins", "att-name='audience'"),
            "<p audience='novice'>changed</p>",
            "<p audience='novice'>changed</p>",
            "<p>changed</p>",
        ),
        (
            point("ct-att-del", "att-name='audience',prev-value='novice'"),
            "<p>changed</p>",
            "<p>changed</p>",
            '<p audience="novice">changed</p>',
        ),
        (
            point("ct-att-update", "att-name='audience',prev-value='developer'"),
            "<p audience='novice'>changed</p>",
            "<p audience='novice'>changed</p>",
            '<p audience="developer">changed</p>',
        ),
    ],
)
def test_resolving_attribute_changes(pi, element, accepted, rejected):
    for accept, expected in ((True, accepted), (False, rejected)):
        doc = parse(f"<body><p>First</p>{pi}{element}</body>")
        resolve(doc.root, ID, accept=accept)
        assert body(doc) == f"<p>First</p>{expected}"


def test_rejecting_stacked_attribute_changes_restores_all():
    ids = [f"0000000{n}-0000-4000-8000-000000000000" for n in range(3)]
    doc = parse(
        "<body>"
        + point(
            "ct-att-update", "att-name='audience',prev-value='developer'", 1, ids[0]
        )
        + point("ct-att-del", "att-name='platform',prev-value='MacOS'", 2, ids[1])
        + point("ct-att-ins", "att-name='base'", 3, ids[2])
        + "<p audience='novice' base='green'>changed</p></body>"
    )
    for id_ in reversed(ids):
        resolve(doc.root, id_, accept=False)
    assert body(doc) == '<p audience="developer" platform="MacOS">changed</p>'


# ReviewMarkupFiltersIT

WRAP = "e2843f9c-1195-4e47-b84b-a7e4abf95a8a"
WRAPPED = (
    f"<p>here is some <?ezd-review-start {WRAP}:ct-ins:admin:1702266106345?><u>"
    f"<?ezd-review-end {WRAP}?>underlined</u> text</p>"
)


def test_format_wrap_insertion():
    doc = parse(WRAPPED)
    resolve(doc.root, WRAP, accept=False)
    assert serialize(doc) == "<p>here is some underlined text</p>"
    doc = parse(WRAPPED)
    resolve(doc.root, WRAP, accept=True)
    assert serialize(doc) == "<p>here is some <u>underlined</u> text</p>"


SPLIT = "6d2300e0-2954-4c65-8394-a5e13ac57bdc"


def split_doc(between=""):
    return (
        f"<body><p>cc<?ezd-review-start {SPLIT}:ct-split:reviewer@example.com:1717593012098?>"
        f"</p>{between}<p><?ezd-review-end {SPLIT}?> split into two</p></body>"
    )


def test_split():
    doc = parse(split_doc())
    resolve(doc.root, SPLIT, accept=True)
    assert body(doc) == "<p>cc</p><p> split into two</p>"
    doc = parse(split_doc())
    resolve(doc.root, SPLIT, accept=False)
    assert body(doc) == "<p>cc split into two</p>"


def test_rejecting_a_split_keeps_content_added_between_the_parts():
    # Heretto's reject drops the list; it's kept here.
    doc = parse(split_doc("<ol><li>aa</li></ol>"))
    resolve(doc.root, SPLIT, accept=False)
    assert body(doc) == "<p>cc split into two</p><ol><li>aa</li></ol>"


def test_resolving_needs_a_tracked_change():
    doc = parse(f"<p>{start('comment')}x{END}</p>")
    with pytest.raises(ContentError, match="comment"):
        resolve(doc.root, ID, accept=True)
    with pytest.raises(ContentError, match="No tracked change"):
        resolve(doc.root, "nope", accept=True)


def test_typing_just_before_own_insertion_joins_it():
    def edit(m, d, txn):
        txn()
        m.insert_text(xp(d, "p/text()"), 1, "A")
        txn()
        m.insert_text(xp(d, "p/text()[1]"), 1, "B")

    check("<p>xyz</p>", edit, "<p>xBAyz</p>", "<p>x<?INS?>BA<?END?>yz</p>")


def test_deleting_own_inserted_text_withdraws_it():
    def edit(m, d, txn):
        txn()
        m.insert_text(xp(d, "p/text()"), 1, "AB")
        txn()
        node = next(t for t in xp(d, "p").children if "AB" in getattr(t, "value", ""))
        m.remove_text(node, node.value.index("AB"), 2)

    check("<p>xyz</p>", edit, "<p>xyz</p>", "<p>xyz</p>")


def test_attribute_changes_on_own_new_content_are_not_tracked_separately():
    def edit(m, d, txn):
        m.insert_node(xp(d, "ul"), Element("li", children=[Text("new")]))
        m.set_attribute(xp(d, "ul/li[2]"), "importance", "optional")

    check(
        "<ul><li>old</li></ul>",
        edit,
        '<ul><li>old</li><li importance="optional">new</li></ul>',
        '<ul><li>old</li><?INS?><li importance="optional">new</li><?END?></ul>',
    )


def test_attribute_changes_inside_another_users_change_are_refused():
    doc = parse(
        f"<body><ul><?ezd-review-start {OTHER_ID}:ct-ins:{PAT}:1?><li>x</li>"
        f"<?ezd-review-end {OTHER_ID}?></ul></body>"
    )
    with pytest.raises(ContentError, match=PAT):
        TrackingMutator(ME, clock=Clock()).set_attribute(xp(doc, "ul/li"), "a", "b")
