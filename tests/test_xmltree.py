"""The editable XML tree: untouched parts serialize byte-for-byte as they
were read; changed parts are written in plain, escaped form."""

import pytest

from heretto_ccms_mcp.content import ContentError
from heretto_ccms_mcp.xmltree import (
    PI,
    Element,
    Text,
    element_path,
    elements,
    following_nodes,
    parse,
    parse_fragment,
    preceding_nodes,
    render,
    serialize,
    split_text,
    text_content,
)

DOC = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<!DOCTYPE task PUBLIC "-//OASIS//DTD DITA Task//EN" "task.dtd">\n'
    "<!-- a comment -->\n"
    '<task id=\'t1\'   xml:lang="en-US" class="- topic/topic task/task ">\n'
    "  <title>Cal &amp; check</title>\n"
    "  <shortdesc>Calibrate&#160;the  meter &#x2014; now.</shortdesc>\n"
    "  <taskbody>\n    <steps>\n"
    "      <step><cmd>Press <uicontrol>CAL</uicontrol> &gt; 3 s.</cmd></step>\n"
    "      <step><cmd>Wait.</cmd><info/></step>\n"
    "    </steps>\n"
    "  <?oxy_custom x?><codeblock><![CDATA[a < b]]></codeblock></taskbody>\n"
    "</task>\n<!-- after -->"
)


def find(doc, name, n=0):
    return [e for e in elements(doc.root) if e.name == name][n]


def test_round_trip_is_byte_identical():
    assert serialize(parse(DOC)) == DOC


def test_values_are_decoded():
    doc = parse(DOC)
    assert doc.root.get("id") == "t1"
    assert text_content(find(doc, "title")) == "Cal & check"
    assert text_content(find(doc, "shortdesc")) == "Calibrate the  meter — now."
    assert text_content(find(doc, "codeblock")) == "a < b"
    assert [c.target for c in find(doc, "taskbody").children if isinstance(c, PI)] == [
        "oxy_custom"
    ]


def test_attribute_values_are_normalized_like_xml():
    doc = parse('<p a="x\ty\nz" b="&#10;"/>')
    assert doc.root.get("a") == "x y z"
    assert doc.root.get("b") == "\n"


def test_changing_an_attribute_rewrites_only_that_tag():
    doc = parse(DOC)
    doc.root.set("id", "t2")
    out = serialize(doc)
    assert '<task id="t2"   xml:lang="en-US" class="- topic/topic task/task ">' in out
    assert out.replace('id="t2"', "id='t1'") == DOC


def test_new_and_removed_attributes():
    doc = parse("<p a='1'  b=\"2\">x</p>")
    doc.root.set("c", 'say "hi" & <go>')
    doc.root.remove_attr("a")
    assert serialize(doc) == '<p  b="2" c="say &quot;hi&quot; &amp; &lt;go&gt;">x</p>'


def test_self_closing_element_gains_children():
    doc = parse(DOC)
    info = find(doc, "info")
    info.insert(0, Text("More."))
    assert "<info>More.</info>" in serialize(doc)


def test_emptied_element_keeps_its_tags():
    doc = parse("<p><b>x</b></p>")
    find(doc, "b").remove(find(doc, "b").children[0])
    assert serialize(doc) == "<p><b></b></p>"


def test_splitting_text_keeps_untouched_escapes():
    doc = parse(DOC)
    short = find(doc, "shortdesc").children[0]
    second = split_text(short, len("Calibrate the "))
    assert short.value == "Calibrate the "
    assert second.value == " meter — now."
    # Both halves keep their original escaped form.
    assert serialize(doc) == DOC


def test_changed_text_is_escaped():
    doc = parse("<p>a &amp; b</p>")
    doc.root.children[0].set_value("x < y & z > w")
    assert serialize(doc) == "<p>x &lt; y &amp; z &gt; w</p>"


def test_new_pi_serializes():
    doc = parse("<p>a</p>")
    doc.root.insert(1, PI("ezd-review-end", "abc"))
    doc.root.insert(2, PI("empty", ""))
    assert serialize(doc) == "<p>a<?ezd-review-end abc?><?empty?></p>"


def test_crlf_text_is_normalized_in_values_only():
    doc = parse("<p>a\r\nb</p>")
    assert doc.root.children[0].value == "a\nb"
    assert serialize(doc) == "<p>a\r\nb</p>"


@pytest.mark.parametrize(
    "bad",
    [
        "<p>&nbsp;</p>",  # undefined entity: can't be kept on rewrite
        "<p>",
        "not xml",
        "<p></q>",
    ],
)
def test_refuses_what_it_cannot_keep(bad):
    with pytest.raises(ContentError):
        parse(bad)


def test_fragment_parsing():
    nodes = parse_fragment("text <b>bold</b> <?pi d?>more")
    assert [type(n).__name__ for n in nodes] == [
        "Text",
        "Element",
        "Text",
        "PI",
        "Text",
    ]
    assert serialize(nodes[1]) == "<b>bold</b>"
    with pytest.raises(ContentError):
        parse_fragment("<b>unclosed")
    with pytest.raises(ContentError):
        parse_fragment("<!DOCTYPE x><b/>")


def test_document_order_helpers():
    doc = parse("<a><b>1<c/></b><d>2</d></a>")
    d = find(doc, "d")
    names = [n.name if isinstance(n, Element) else n.value for n in preceding_nodes(d)]
    assert names == ["c", "1", "b", "a"]
    b = find(doc, "b")
    names = [n.name if isinstance(n, Element) else n.value for n in following_nodes(b)]
    assert names == ["d", "2"]
    assert element_path(find(doc, "c")) == "/a/b/c"
    doc = parse("<a><b/><b><c/></b></a>")
    assert element_path(find(doc, "c")) == "/a/b[2]/c"


def test_render_shows_handles_and_hides_class():
    doc = parse(
        '<steps class="- topic/ol "><step class="x" importance="optional">'
        "<cmd>Go &amp; see</cmd></step></steps>"
    )
    for n, e in enumerate(elements(doc.root)):
        e.handle = f"e{n + 1}"
    assert render(doc.root) == (
        '<steps mcp:h="e1"><step mcp:h="e2" importance="optional">'
        '<cmd mcp:h="e3">Go &amp; see</cmd></step></steps>'
    )


def test_render_collapses_to_fit():
    body = "".join(f"<p>{'word ' * 50}</p>" for _ in range(40))
    doc = parse(f"<topic><title>T</title><body>{body}</body></topic>")
    for n, e in enumerate(elements(doc.root)):
        e.handle = f"e{n + 1}"
    full = render(doc.root)
    assert len(full) > 5000
    short = render(doc.root, limit=5000)
    assert len(short) <= 5000
    assert '<title mcp:h="e2">T</title>' in short
    assert 'mcp:collapsed="' in short


# Fixes from review


def test_edits_never_create_a_cdata_end_or_merge_line_breaks():
    from heretto_ccms_mcp.xmltree import delete_text, merge_text

    doc = parse("<p>]]x></p>")
    delete_text(doc.root.children[0], 2, 1)
    assert serialize(doc) == "<p>]]&gt;</p>"
    doc = parse("<p>a]]<b/>></p>")
    doc.root.remove(doc.root.children[1])
    merge_text(doc.root)
    assert serialize(doc) == "<p>a]]&gt;</p>"
    doc = parse("<p>a\r<b/>\nb</p>")
    doc.root.remove(doc.root.children[1])
    merge_text(doc.root)
    assert parse(serialize(doc)).root.children[0].value == "a\n\nb"


def test_a_byte_order_mark_is_kept():
    doc = parse("﻿<p>x</p>")
    assert serialize(doc) == "﻿<p>x</p>"


def test_very_deep_nesting_is_refused_clearly():
    with pytest.raises(ContentError, match="nested"):
        parse("<a>" * 300 + "</a>" * 300)


@pytest.mark.parametrize(
    "source,offset,text",
    [
        ("<p>a\rb</p>", 2, "\n"),  # a newline right after a literal CR
        ("<p>a&#13;b</p>", 1, "x"),  # a CR character reference
        ("<p>ab</p>", 1, "\r"),  # a CR inserted
    ],
)
def test_carriage_returns_survive_text_edits(source, offset, text):
    from heretto_ccms_mcp.xmltree import insert_text, parse, serialize, text_content

    doc = parse(source)
    node = doc.root.children[0]
    insert_text(node, offset, text)
    assert text_content(parse(serialize(doc)).root) == text_content(doc.root)
