"""Content, name and message checks that run before anything is sent."""

import pytest

from heretto_ccms_mcp.content import (
    ContentError,
    check_name,
    check_reason,
    check_well_formed,
    is_xml,
    single_line,
)

TOPIC = (
    b'<?xml version="1.0"?>\n'
    b'<!DOCTYPE topic PUBLIC "-//OASIS//DTD DITA Topic//EN" "topic.dtd">\n'
    b'<topic id="t"><title>T</title><body><p>ok</p></body></topic>'
)


# Well-formedness


def test_well_formed_topic_passes():
    check_well_formed(TOPIC)


def test_doctype_is_not_fetched():
    # External DTDs must not be loaded (no network, no file access).
    check_well_formed(
        b'<!DOCTYPE topic SYSTEM "http://example.invalid/never.dtd"><topic/>'
    )


@pytest.mark.parametrize(
    "content,where",
    [
        (b"<topic><title>x</title><body><p>unclosed</body></topic>", "line 1"),
        (b"just text", "line 1"),
        (b"", "empty"),
        (b"   \n  ", "empty"),
        (b"<a></a><b></b>", "line 1"),
        (b'<?xml version="1.0"?>\n<topic>\n<p>&undefined;</p></topic>', "line 3"),
    ],
)
def test_malformed_content_is_rejected_with_location(content, where):
    with pytest.raises(ContentError) as e:
        check_well_formed(content)
    assert where in str(e.value)
    assert "not sent" in str(e.value)


def test_entity_expansion_is_refused():
    bomb = (
        b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaaaaaaaa">'
        b'<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]><x>&b;</x>'
    )
    with pytest.raises(ContentError, match="internal DTD subset|entities"):
        check_well_formed(bomb)


def test_invalid_utf8_is_rejected():
    with pytest.raises(ContentError):
        check_well_formed(b'<?xml version="1.0" encoding="UTF-8"?><a>\xff\xfe</a>')


@pytest.mark.parametrize(
    "mime,name,expected",
    [
        ("application/xml", None, True),
        ("text/xml", None, True),
        ("application/dita+xml", None, True),
        ("image/svg+xml", None, True),
        ("image/png", None, False),
        ("application/octet-stream", "topic.dita", True),
        ("application/octet-stream", "map.ditamap", True),
        ("application/octet-stream", "filter.ditaval", True),
        (None, "picture.jpg", False),
        (None, None, False),
        ("APPLICATION/XML; charset=utf-8", None, True),
    ],
)
def test_is_xml(mime, name, expected):
    assert is_xml(mime, name) is expected


# Names


@pytest.mark.parametrize(
    "name",
    ["topic.dita", "Install guide v4.2.dita", "a_b-c (1).ditamap", "Überblick.dita"],
)
def test_valid_names(name):
    assert check_name(name) == name


@pytest.mark.parametrize(
    "name",
    [
        "",
        " ",
        " leading.dita",
        "trailing.dita ",
        ".",
        "..",
        "a/b.dita",
        "a\\b.dita",
        "dita+xml.dita",
        "q?.dita",
        "hash#.dita",
        "pct%20.dita",
        "amp&.dita",
        "tab\t.dita",
        "nl\n.dita",
        "x" * 256,
    ],
)
def test_invalid_names(name):
    with pytest.raises(ContentError):
        check_name(name)


# Commit message safety


def test_reason_is_stripped():
    assert check_reason("  Fix step 3  ") == "Fix step 3"


@pytest.mark.parametrize("reason", [None, "", "   "])
def test_reason_is_required(reason):
    with pytest.raises(ContentError, match="reason is required"):
        check_reason(reason)


@pytest.mark.parametrize(
    "reason",
    [
        "Fix\n\nAgent: someone-else",
        "Fix\nAccountable-User: ceo@acme.com",
        "Fix\nwork-id: 123",
        "Fix\n  Ticket: FAKE-1",
        "Fix\r\nClient: x",
        "Fix\nAgent-Account: other@acme.com",
        "Fix\nBranch: production",
    ],
)
def test_reason_cannot_spoof_provenance_lines(reason):
    with pytest.raises(ContentError, match="provenance"):
        check_reason(reason)


def test_multi_line_reason_is_allowed():
    reason = "Clarify step 3\n\nThe old wording implied a reboot was optional."
    assert check_reason(reason) == reason


def test_reason_length_is_capped():
    with pytest.raises(ContentError, match="long"):
        check_reason("x" * 5000)


@pytest.mark.parametrize("value", ["Line\nAgent: x", "a\rb"])
def test_single_line_fields_reject_newlines(value):
    with pytest.raises(ContentError):
        single_line(value, "title")


def test_single_line_caps_length():
    with pytest.raises(ContentError):
        single_line("x" * 300, "title", limit=200)
    assert single_line(None, "ticket") is None


@pytest.mark.parametrize("sep", ["\x85", " ", " ", "\x0b", "\x0c", "\x1e"])
def test_unicode_line_separators_cannot_start_provenance_lines(sep):
    with pytest.raises(ContentError):
        check_reason(f"Fix{sep}Agent: someone-else")
    with pytest.raises(ContentError):
        single_line(f"Title{sep}Agent: x", "title")


# Round 2 review

DITA_DOCTYPE = b'<!DOCTYPE topic PUBLIC "-//OASIS//DTD DITA Topic//EN" "topic.dtd">'


@pytest.mark.parametrize("entity", [b"&nbsp;", b"&mdash;", b"&copy;"])
def test_undefined_entities_are_refused_even_with_a_doctype(entity):
    with pytest.raises(ContentError, match="&#160;"):
        check_well_formed(DITA_DOCTYPE + b"<topic><p>a" + entity + b"b</p></topic>")


@pytest.mark.parametrize("entity", [b"&nbsp;", b"&foo;"])
def test_undefined_entities_in_attributes_are_refused_too(entity):
    # expat doesn't report a skipped entity in an attribute value
    # (2026-12-14 security scan).
    with pytest.raises(ContentError, match="&#160;"):
        check_well_formed(
            DITA_DOCTYPE + b'<topic><p outputclass="a' + entity + b'b">x</p></topic>'
        )


def test_entity_look_alikes_outside_markup_are_fine():
    check_well_formed(
        DITA_DOCTYPE + b"<topic><!-- &nbsp; --><?pi &nbsp; ?>"
        b"<p a='&amp;nbsp;'><![CDATA[&nbsp;]]>&amp;nbsp;</p></topic>"
    )


def test_numeric_and_predefined_references_are_fine():
    check_well_formed(
        DITA_DOCTYPE + b"<topic><p>&#160;&#x2014;&lt;&amp;&quot;</p></topic>"
    )


@pytest.mark.parametrize(
    "content",
    [
        b'<!DOCTYPE x [ %pe; <!ENTITY e "boom"> ]><x>&e;</x>',
        b"<!DOCTYPE x [ <!ELEMENT x ANY> ]><x/>",
    ],
)
def test_internal_dtd_subsets_are_refused(content):
    with pytest.raises(ContentError):
        check_well_formed(content)


@pytest.mark.parametrize(
    "reason",
    [
        "Fix\nAgent​: x",  # zero-width space
        "Fix\nAccountable-User： ceo",  # fullwidth colon
        "Fix\nWork‐Id: x",  # Unicode hyphen
        "Fix\nＡgent: x",  # fullwidth A
    ],
)
def test_lookalike_provenance_lines_are_refused(reason):
    with pytest.raises(ContentError):
        check_reason(reason)


def test_invisible_characters_are_refused_in_single_line_fields():
    with pytest.raises(ContentError):
        single_line("Title​", "title")


# Security scan 2026-11-03


def test_nul_interleaved_text_is_refused():
    # Each character followed by NUL: UTF-8 bytes identical to BOM-less UTF-16.
    smuggled = "".join(c + "\x00" for c in "<t>hi</t>").encode("utf-8")
    with pytest.raises(ContentError):
        check_well_formed(smuggled)


@pytest.mark.parametrize("raw", [b"<t>\xff</t>", "<t>x</t>".encode("utf-16")])
def test_content_must_be_utf8(raw):
    with pytest.raises(ContentError, match="UTF-8"):
        check_well_formed(raw)


@pytest.mark.parametrize("ch", ["\x01", "\x08", "\x1b", "\x7f"[:0] or "\x0b"])
def test_control_characters_are_refused(ch):
    with pytest.raises(ContentError):
        check_well_formed(f"<t>a{ch}b</t>".encode())


def test_tabs_and_newlines_are_fine():
    check_well_formed(b"<t>\ta\r\nb\n</t>")


@pytest.mark.parametrize(
    "decl", ["ISO-8859-1", "windows-1252", "UTF-16", "Shift_JIS", "bogus"]
)
def test_declared_encoding_must_be_utf8(decl):
    with pytest.raises(ContentError, match="UTF-8"):
        check_well_formed(
            f'<?xml version="1.0" encoding="{decl}"?><t>café</t>'.encode()
        )


@pytest.mark.parametrize("decl", ["UTF-8", "utf-8", None])
def test_utf8_or_no_declaration_is_fine(decl):
    enc = f' encoding="{decl}"' if decl else ""
    check_well_formed(f'<?xml version="1.0"{enc}?><t>café</t>'.encode())


def test_utf8_bom_is_fine():
    check_well_formed("﻿<t>x</t>".encode())


def test_undeclared_dtd_prefixes_are_accepted():
    # ditaarch: is declared by the DITA DTD, which isn't loaded.
    check_well_formed(DITA_DOCTYPE + b'<topic ditaarch:DITAArchVersion="1.3"/>')


def test_dita_namespaces_are_fine():
    check_well_formed(
        DITA_DOCTYPE + b'<topic id="t" xml:lang="en" '
        b'xmlns:ditaarch="http://dita.oasis-open.org/architecture/2005/" '
        b'ditaarch:DITAArchVersion="1.3"><title>T</title></topic>'
    )


@pytest.mark.parametrize(
    "name,expected",
    [
        ("style.xsl", True),
        ("style.xslt", True),
        ("schema.xsd", True),
        ("page.xhtml", True),
        ("strings.xlf", True),
        ("strings.xliff", True),
        ("grammar.rng", True),
        ("rules.sch", True),
    ],
)
def test_more_xml_extensions(name, expected):
    assert is_xml("text/plain", name) is expected


@pytest.mark.parametrize("name", ["topic.dita.", "topic.", "x" * 128 + "é" * 64])
def test_more_invalid_names(name):
    with pytest.raises(ContentError):
        check_name(name)


@pytest.mark.parametrize(
    "reason",
    [
        "Fix\n- Agent: admin",
        "Fix\n> Agent: admin",
        "Fix\n**Work-Id:** 123",
        "Fix\n`Agent:` x",
        "Fix\n# Accountable-User: ceo",
        "Fix\n⠀Agent: admin",  # Braille blank
        "Fix\nㅤAgent: admin",  # Hangul filler
        "Fix\nᅟAgent: admin",
        "Fix\nAgent∶ admin",  # ratio
        "Fix\nAgent꞉ admin",  # modifier colon
        "Fix\nAgent։ admin",  # Armenian full stop
        "Fix\nWork−Id: x",  # minus sign
        "Fix\nWork: x",
        "Fix\nwork : x",
    ],
)
def test_more_provenance_lookalikes_are_refused(reason):
    with pytest.raises(ContentError):
        check_reason(reason)


@pytest.mark.parametrize(
    "reason",
    [
        "Work-in-progress note removed",
        "Agent behaviour clarified in step 3",
        "- Fixed the ticket: DOC-12 typo",
    ],
)
def test_ordinary_reasons_still_pass(reason):
    assert check_reason(reason) == reason


@pytest.mark.parametrize("ch", ["\x1b[1A", "\x08", "\x00", "\x7f", "\x9b"])
def test_control_characters_are_refused_in_messages(ch):
    with pytest.raises(ContentError):
        check_reason(f"Fix{ch}typo")
    with pytest.raises(ContentError):
        single_line(f"Title{ch}", "title")


def test_tab_is_fine_in_a_reason():
    assert check_reason("Fix\tthis") == "Fix\tthis"
