"""DITA files need a DOCTYPE: Heretto types, validates and publishes by it.

Found by the 2026-11-23 agent scenario: an agent created two topics without a
DOCTYPE, Heretto never validated them, the agent read the missing result as a
pass, and the PDF publish failed with "no output generated".
"""

import pytest

from heretto_ccms_mcp.content import (
    ContentError,
    check_doctype,
    check_doctype_kept,
)

from . import test_workflow
from .test_workflow import NEW_TOPIC, begin

ccms = test_workflow.ccms
clock = test_workflow.clock
fake = test_workflow.fake
folder = test_workflow.folder
make_manager = test_workflow.make_manager
manager = test_workflow.manager
state = test_workflow.state

CONCEPT = (
    b'<?xml version="1.0" encoding="UTF-8"?>\n'
    b'<!DOCTYPE concept PUBLIC "-//OASIS//DTD DITA Concept//EN" "concept.dtd">\n'
    b'<concept id="c"><title>t</title></concept>'
)


@pytest.mark.parametrize(
    "content,advice",
    [
        (
            b'<concept id="c"><title>t</title></concept>',
            '"-//OASIS//DTD DITA Concept//EN"',
        ),
        (b"<task><title>t</title></task>", '"task.dtd"'),
        (b"<map/>", "DITA Map"),
        (b"<troubleshooting/>", "DITA Troubleshooting"),
        (b"<learningAssessment/>", "copy the DOCTYPE from an existing document"),
        (b'<!DOCTYPE concept SYSTEM "concept.dtd"><concept/>', "Concept"),
    ],
)
def test_dita_files_without_a_doctype_are_refused(content, advice):
    name = "x.ditamap" if b"<map" in content else "x.dita"
    with pytest.raises(ContentError, match="no DOCTYPE") as e:
        check_doctype(content, name)
    assert advice in str(e.value)


@pytest.mark.parametrize(
    "name,content",
    [
        ("c.dita", CONCEPT),
        ("filter.ditaval", b"<val/>"),
        ("notes.xml", b"<notes/>"),
        ("icon.svg", b"<svg/>"),
    ],
)
def test_files_that_need_no_doctype_or_have_one_pass(name, content):
    check_doctype(content, name)


def test_replacing_content_must_keep_the_doctype():
    with pytest.raises(ContentError, match="drops its DOCTYPE"):
        check_doctype_kept(CONCEPT, b"<concept/>", "c.dita")
    check_doctype_kept(CONCEPT, CONCEPT, "c.dita")
    check_doctype_kept(b"<concept/>", b"<concept/>", "c.dita")  # had none


async def test_creating_a_topic_without_a_doctype_sends_nothing(manager, fake, folder):
    await begin(manager)
    with pytest.raises(ContentError, match="no DOCTYPE"):
        await manager.create_document(folder, "n.dita", b"<concept/>", reason="New")
    assert fake.writes() == []


async def test_replacing_content_without_its_doctype_sends_nothing(
    manager, fake, folder
):
    doc = fake.add_doc(folder, "c.dita", content=CONCEPT)
    await begin(manager)
    with pytest.raises(ContentError, match="drops its DOCTYPE"):
        await manager.update_content(doc, b"<concept/>", reason="Edit")
    assert fake.docs[doc].content == CONCEPT


async def test_a_dita_file_heretto_didnt_validate_is_an_issue(
    manager, fake, folder, monkeypatch
):
    """Heretto sets no is-valid for a file it can't type; don't read that as a pass."""
    signals = fake._signals

    def without_validity(content):
        return {k: v for k, v in signals(content).items() if k != "is-valid"}

    monkeypatch.setattr(fake, "_signals", without_validity)
    doc = fake.add_doc(folder, "c.dita", content=b"<concept/>")
    await begin(manager)
    result = await manager.update_content(doc, b"<concept>x</concept>", reason="Edit")
    assert result["validation"]["is_valid"] is None
    assert "didn't validate" in result["validation"]["error"]
    report = await manager.finish_work("Done")
    assert "didn't validate" in report["validation_issues"][0]["error"]


async def test_new_topics_with_a_doctype_are_created(manager, fake, folder):
    await begin(manager)
    result = await manager.create_document(folder, "n.dita", NEW_TOPIC, reason="New")
    assert result["status"] == "committed"
    assert result["validation"]["is_valid"] is True
