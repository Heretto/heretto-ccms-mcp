"""Documents as agents see them: elements carry handles that stay valid
across the agent's own edits, are re-found after other people's edits, and
are refused when the element they named has changed."""

import pytest

from heretto_ccms_mcp.content import ContentError
from heretto_ccms_mcp.docmodel import DocSession, StaleHandle
from heretto_ccms_mcp.xmltree import Element, Text, serialize

TASK = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<!DOCTYPE task PUBLIC "-//OASIS//DTD DITA Task//EN" "task.dtd">\n'
    '<task id="cal" class="- topic/topic task/task "><title class="- topic/title ">'
    "Calibrating</title><taskbody><steps>"
    "<step><cmd>Press <uicontrol>CAL</uicontrol> for three seconds.</cmd></step>"
    "<step><cmd>Wait for the display.</cmd></step>"
    "<step><cmd>Press CAL again.</cmd></step>"
    "</steps></taskbody></task>"
).encode()


def handles(session, name):
    return [e.handle for e in session.find_xpath(f"//{name}")["elements"]]


def test_handles_are_assigned_in_document_order():
    s = DocSession(TASK)
    assert s.element("e1").name == "task"
    assert s.element("e2").name == "title"
    assert handles(s, "step") == ["e5", "e8", "e10"]


def test_render_shows_handles():
    s = DocSession(TASK)
    shown = s.render(s.element("e5"))
    assert shown == (
        '<step mcp:h="e5"><cmd mcp:h="e6">Press <uicontrol mcp:h="e7">CAL</uicontrol>'
        " for three seconds.</cmd></step>"
    )


def test_unknown_handles_are_explained():
    s = DocSession(TASK)
    with pytest.raises(ContentError, match="isn't a handle in this document"):
        s.element("e99")
    with pytest.raises(ContentError, match="isn't a handle"):
        s.element("step")


def apply_edit(session, edit):
    """Edit a copy, as edit_document does, and return the new bytes."""
    copy = session.copy()
    edit(copy)
    return serialize(copy.doc).encode(), copy


def test_own_edits_keep_handles_and_number_new_elements():
    s = DocSession(TASK)
    new_bytes, edited = apply_edit(
        s,
        lambda c: c.element("e4").insert(
            1, Element("step", children=[Element("cmd", children=[Text("New.")])])
        ),
    )
    # Heretto normalizes what it stores (it adds class attributes).
    stored = new_bytes.replace(
        b"<step><cmd>New.", b'<step class="- topic/li task/step "><cmd>New.'
    )
    edited.sync(stored, ours=True)
    assert handles(edited, "step") == ["e5", "e12", "e8", "e10"]
    assert edited.element("e8").children[0].children[0].value == "Wait for the display."


def test_other_peoples_edits_keep_unaffected_handles():
    s = DocSession(TASK)
    theirs = TASK.replace(b"Wait for the display.", b"Wait for the beep.").replace(
        b"<steps>", b"<steps><step><cmd>Unplug it.</cmd></step>"
    )
    s.sync(theirs)
    # Unchanged steps are found again, even though they moved along.
    assert s.element("e5").children[0].children[0].value == "Press "
    assert s.element("e10").children[0].children[0].value == "Press CAL again."
    # The edited step, and everything containing it, are out of date.
    for gone in ("e8", "e9", "e4", "e1"):
        with pytest.raises(StaleHandle, match="changed by someone else"):
            s.element(gone)
    # New and changed elements get new handles; none is reused.
    assert handles(s, "step") == ["e15", "e5", "e17", "e10"]


def test_identical_elements_are_matched_by_position():
    doc = b"<ul><li>x</li><li>x</li></ul>"
    s = DocSession(doc)
    s.sync(b"<ul><li>x</li><li>x</li><li>y</li></ul>")
    assert handles(s, "li") == ["e2", "e3", "e5"]


def test_sync_with_the_same_content_changes_nothing():
    s = DocSession(TASK)
    tree = s.doc
    s.sync(TASK)
    assert s.doc is tree


def test_copies_are_independent():
    s = DocSession(TASK)
    copy = s.copy()
    copy.element("e2").set("id", "x")
    assert s.element("e2").get("id") is None
    assert copy.element("e2").handle == "e2"


# Finding content


def test_xpath_finds_elements_attributes_and_text():
    s = DocSession(TASK)
    found = s.find_xpath("//step[2]/cmd")
    assert [e.handle for e in found["elements"]] == ["e9"]
    found = s.find_xpath("//task/@id")
    assert [(e.handle, a) for e, a in found["attributes"]] == [("e1", "id")]
    found = s.find_xpath("//uicontrol/text()")
    assert [e.handle for e in found["elements"]] == ["e7"]
    # Text after an inline element belongs to its parent.
    found = s.find_xpath("//uicontrol/following-sibling::text()")
    assert [e.handle for e in found["elements"]] == ["e6"]
    assert s.find_xpath("count(//step)")["value"] == 3.0


@pytest.mark.parametrize("bad", ["//step[", "re:test(., 'x')", "x" * 3000])
def test_bad_xpath_is_refused(bad):
    with pytest.raises(ContentError, match="XPath"):
        DocSession(TASK).find_xpath(bad)


def test_text_search_finds_the_innermost_element():
    s = DocSession(TASK)
    found = s.find_text("press cal")
    assert [(e.handle, n) for e, n in found] == [("e6", 1), ("e11", 1)]
    found = s.find_text("CAL", match_case=True)
    assert [(e.handle, n) for e, n in found] == [("e7", 1), ("e11", 1)]
    assert s.find_text("press cal", match_case=True) == []


def test_large_documents_render_as_an_outline():
    body = "".join(f"<p>{'word ' * 100}</p>" for _ in range(100))
    s = DocSession(f"<topic><title>T</title><body>{body}</body></topic>".encode())
    shown = s.render(s.element("e1"), limit=4000)
    assert len(shown) <= 4000
    assert 'mcp:collapsed="' in shown


def test_sessions_keep_handles_between_calls():
    from heretto_ccms_mcp.docmodel import Sessions

    sessions = Sessions(limit=2)
    first = sessions.get("a", TASK)
    assert sessions.get("a", TASK) is first
    changed = TASK.replace(b"Wait for the display.", b"Wait.")
    assert sessions.get("a", changed).element("e5").name == "step"
    sessions.get("b", TASK)
    sessions.get("c", TASK)
    assert sessions.get("a", TASK) is not first  # dropped, so read afresh


def test_ambiguous_identical_elements_become_stale_rather_than_guessed():
    s = DocSession(b"<ul><li>x</li><li>x</li><li>y</li></ul>")
    # Someone removed one of the two identical items: which one is unknowable.
    s.sync(b"<ul><li>x</li><li>y</li></ul>")
    for handle in ("e2", "e3"):
        with pytest.raises(StaleHandle):
            s.element(handle)
    assert s.element("e4").children[0].value == "y"


def test_xpath_has_a_time_limit():
    import asyncio

    from heretto_ccms_mcp.documents import Documents

    class Client:
        async def get_document_content(self, document_id):
            return TASK

    documents = Documents(Client())
    documents.xpath_timeout = 0
    expensive = "count(//*[count(//*[count(//*) > 0]) > 0])"
    with pytest.raises(ContentError, match="too long"):
        asyncio.run(documents.find("d", xpath=expensive))


def test_a_runaway_xpath_is_stopped_at_the_time_limit():
    import multiprocessing
    import threading
    import time

    doc = "<topic>" + "<p>x</p>" * 3000 + "</topic>"
    s = DocSession(doc.encode())
    threads = threading.active_count()
    started = time.monotonic()
    with pytest.raises(ContentError, match="too long"):
        s.find_xpath("//*[count(//*[count(//*)>0])>0]", timeout=1)
    assert time.monotonic() - started < 5
    assert threading.active_count() == threads
    assert multiprocessing.active_children() == []


def test_xpath_errors_still_come_back_from_the_worker():
    s = DocSession(b"<topic><p>x</p></topic>")
    with pytest.raises(ContentError, match="Invalid XPath"):
        s.find_xpath("//p[", timeout=10)


def test_identical_elements_that_moved_go_stale():
    old = b"<topic><sec><p>Note</p><p>A</p></sec><sec><p>B</p></sec></topic>"
    new = b"<topic><sec><p>A</p></sec><sec><p>B</p><p>Note</p></sec></topic>"
    # An identical <p>Note</p> exists elsewhere in both versions.
    old = old.replace(b"</topic>", b"<p>Note</p></topic>")
    new = new.replace(b"</topic>", b"<p>Note</p></topic>")
    s = DocSession(old)
    moved = s.find_xpath("/topic/sec[1]/p[1]")["elements"][0].handle
    s.sync(new)
    with pytest.raises(StaleHandle):
        s.element(moved)
