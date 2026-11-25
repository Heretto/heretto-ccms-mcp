"""The end-to-end corpus stays valid and in step with its inventory."""

import re
from pathlib import Path

import pytest

from . import build, check, facts, inventory

BASE = Path(__file__).parent / "base"


def test_every_file_passes_the_checker():
    problems = [
        p for path in sorted(BASE.glob("*.dita")) for p in check.check_file(path)
    ]
    assert problems + check.missing_files() == []


@pytest.mark.parametrize("code", sorted(inventory.MAPS))
def test_generated_maps_are_up_to_date(code):
    name, _ = inventory.MAPS[code]
    assert (BASE / name).read_text(encoding="utf-8") == build.content_map(
        code
    ), "Run: python -m tests.e2e_corpus.build"


def test_generated_key_map_and_ditavals_are_up_to_date():
    assert (BASE / inventory.KEY_MAP).read_text(encoding="utf-8") == build.key_map()
    for model, name in inventory.DITAVALS.items():
        assert (BASE / name).read_text(encoding="utf-8") == build.ditaval(model)


def test_every_file_a_map_references_exists():
    for name in [inventory.KEY_MAP, *(n for n, _ in inventory.MAPS.values())]:
        for href in re.findall(r'href="([^"]+)"', (BASE / name).read_text()):
            if not href.startswith("http"):
                assert (BASE / href).is_file(), f"{name} -> {href}"


def test_the_fm300_maximum_appears_where_story_1_expects():
    """Story 1 grades on this list, so the corpus must match it exactly."""
    value = str(facts.SPECS["fm300"]["max_flow_lpm"])
    holding = set()
    for path in BASE.glob("*.dita"):
        text = re.sub(r"<[^>]+>", " ", path.read_text(encoding="utf-8"))
        if re.search(rf"\b{value}\s*L/min", text):
            holding.add(path.name)
    assert holding == set(facts.FM300_MAX_FLOW_OCCURRENCES)
