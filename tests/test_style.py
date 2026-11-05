"""Style guide: agents get the rules relevant to what they're writing."""

from pathlib import Path

import pytest

from heretto_ccms_mcp.style import StyleGuideError, style_rules

GUIDE = Path(__file__).parent.parent / "examples" / "style-guide.md"


def test_no_subject_returns_the_whole_guide():
    assert style_rules(GUIDE, None) == GUIDE.read_text()


def test_a_topic_type_gets_its_sections_and_the_general_ones():
    rules = style_rules(GUIDE, "task")
    assert "## Tasks" in rules and "[TASK-CMD]" in rules
    assert "## General" in rules and "## Titles" in rules  # apply to all
    assert "## Concepts" not in rules and "## Glossary" not in rules


def test_elements_and_several_subjects():
    rules = style_rules(GUIDE, "image, reltable")
    assert "## Images" in rules and "## Maps and linking" in rules
    assert "## Tasks" not in rules


def test_rule_ids_return_just_those_rules():
    rules = style_rules(GUIDE, "TASK-CMD title-case")
    assert "[TASK-CMD]" in rules and "[TITLE-CASE]" in rules
    assert "[TASK-STEPS]" not in rules and "## General" not in rules


def test_unknown_subject_lists_what_is_available():
    with pytest.raises(StyleGuideError, match="concept.*task"):
        style_rules(GUIDE, "spaceship")


def test_missing_guide_is_reported(tmp_path):
    with pytest.raises(StyleGuideError, match="Can't read"):
        style_rules(tmp_path / "none.md", "task")
