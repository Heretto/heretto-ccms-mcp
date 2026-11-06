"""The generated DITA reference must say what the DTDs say."""

import re
from pathlib import Path

import pytest
from lxml import etree

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "dita-plugin"
REFERENCE = PLUGIN / "skills" / "dita-reference" / "reference"
TASK = etree.DTD(str(PLUGIN / "dtd" / "task.dtd"))


def entry(element: str) -> str:
    for path in REFERENCE.glob("*.md"):
        text = path.read_text()
        found = re.search(rf"^### `{element}`$.*?(?=^### |\Z)", text, re.M | re.S)
        if found:
            return found.group(0)
    raise AssertionError(f"{element} isn't in the reference")


@pytest.mark.parametrize(
    "element",
    [
        "task",
        "step",
        "cmd",
        "note",
        "p",
        "title",
        "shortdesc",
        "concept",
        "conbody",
        "refbody",
        "glossentry",
        "glossterm",
        "map",
        "topicref",
        "keydef",
        "reltable",
        "bookmap",
        "term",
        "keyword",
        "ph",
        "codeph",
        "uicontrol",
        "hazardstatement",
        "draft-comment",
    ],
)
def test_common_elements_are_covered(element):
    assert element in entry(element)


def documented():
    names = set()
    for path in REFERENCE.glob("*.md"):
        names |= set(re.findall(r"^### `([^`]+)`$", path.read_text(), re.M))
    return names


def test_every_dita_element_in_the_task_dtd_is_covered():
    dita = {
        e.name
        for e in TASK.elements()
        if not e.prefix and any(a.name == "class" for a in e.attributes())
    }
    assert not dita - documented()


def test_foreign_vocabularies_are_left_out():
    assert "mrow" not in documented() and "svg" not in documented()


def test_an_entry_states_the_real_content_model():
    assert "((note|hazardstatement)*,cmd," in entry("step")


def test_an_entry_states_what_it_specializes():
    assert "`topic/li`" in entry("step")
    assert "`task/step`" in entry("step")


def test_an_entry_states_where_it_can_go():
    placed = entry("cmd").split("Allowed in:", 1)[1].splitlines()[0]
    assert "`step`" in placed and "`substep`" in placed


def test_enumerated_attributes_list_their_values():
    assert "`optional`" in entry("step") and "`required`" in entry("step")
    assert "importance" in entry("step")


def test_required_attributes_are_marked():
    assert re.search(r"`id`.*required", entry("task"), re.I)


def test_named_content_sets_are_defined():
    text = (REFERENCE / "content-sets.md").read_text()
    used = set()
    for path in REFERENCE.glob("*.md"):
        used |= set(re.findall(r"\{(set-\d+)\}", path.read_text()))
    assert used
    assert all(f"## {name}" in text for name in used)


def test_common_attributes_are_defined_once():
    text = (REFERENCE / "attributes.md").read_text()
    for attribute in ("conref", "conkeyref", "audience", "xml:lang"):
        assert f"`{attribute}`" in text
    assert "`audience`" not in entry("step")


def test_attributes_only_some_elements_have_stay_on_their_entries():
    assert "`keyref`" in entry("ph")
    assert "`keyref`" not in entry("step")


def test_the_files_stay_small_enough_to_load_on_demand():
    for path in REFERENCE.glob("*.md"):
        assert path.stat().st_size < 90_000, path.name
