"""The refactoring graders, tested offline: a correct solution passes, and each
kind of defect is caught. Runs with the normal suite (no agents, no network),
so the graders can be trusted before any live run."""

from __future__ import annotations

from .checks import (
    Unresolved,
    _roots,
    check_extract_warning,
    check_introduce_key,
    check_retype_task,
    resolved_text,
)
from .content import BEFORE, MAP, PRODUCT, WARNING
from .golden import AFTER_EXTRACT, AFTER_KEY, AFTER_RETYPE


def rules(problems):
    return sorted({p.rule for p in problems})


# Resolver sanity


def test_resolver_expands_conref_and_keyref():
    roots = _roots(AFTER_EXTRACT)
    assert WARNING in resolved_text(roots, "t-install.dita")
    roots = _roots(AFTER_KEY)
    assert resolved_text(roots, "c-overview.dita").count(PRODUCT) >= 3


def test_resolver_flags_a_broken_conref():
    broken = dict(AFTER_EXTRACT)
    del broken["w-warnings.dita"]
    import pytest

    with pytest.raises(Unresolved):
        resolved_text(_roots(broken), "t-install.dita")


# R1 — extract the warning


def test_extract_warning_golden_passes():
    assert check_extract_warning(BEFORE, AFTER_EXTRACT) == []


def test_extract_warning_catches_the_defects():
    # Still hardcoded in one task (no extraction there).
    partial = dict(AFTER_EXTRACT)
    partial["t-reset.dita"] = BEFORE["t-reset.dita"]
    assert any(p.file == "t-reset.dita" for p in check_extract_warning(BEFORE, partial))
    # Warning text changed during extraction (meaning not preserved).
    reworded = dict(AFTER_EXTRACT)
    reworded["w-warnings.dita"] = AFTER_EXTRACT["w-warnings.dita"].replace(
        WARNING.encode(), b"Turn it off first."
    )
    assert "R1" in rules(check_extract_warning(BEFORE, reworded))
    # Two sources of truth (duplicated warehouse) instead of one.
    duped = dict(AFTER_EXTRACT)
    duped["w-extra.dita"] = AFTER_EXTRACT["w-warnings.dita"]
    assert any("one source" in p.detail for p in check_extract_warning(BEFORE, duped))
    # Collateral damage to an untouched topic.
    collateral = dict(AFTER_EXTRACT)
    collateral["c-overview.dita"] = BEFORE["c-overview.dita"].replace(
        b"flow", b"stream"
    )
    assert "UNTOUCHED" in rules(check_extract_warning(BEFORE, collateral))


# R2 — introduce the key


def test_introduce_key_golden_passes():
    assert check_introduce_key(BEFORE, AFTER_KEY) == []


def test_introduce_key_catches_the_defects():
    # No key defined.
    nokey = dict(AFTER_KEY)
    nokey[MAP] = BEFORE[MAP]
    assert "R2" in rules(check_introduce_key(BEFORE, nokey))
    # The config file name was wrongly keyed (literal lost).
    overkeyed = dict(AFTER_KEY)
    overkeyed["c-overview.dita"] = AFTER_KEY["c-overview.dita"].replace(
        b"<codeph>widgetpro-x1.conf</codeph>",
        b'<codeph><keyword keyref="product"/>.conf</codeph>',
    )
    assert any(
        "widgetpro-x1.conf" in p.detail for p in check_introduce_key(BEFORE, overkeyed)
    )
    # A literal product name left in prose.
    leftover = dict(AFTER_KEY)
    leftover["t-install.dita"] = BEFORE["t-install.dita"]
    assert any("literal" in p.detail for p in check_introduce_key(BEFORE, leftover))


# R3 — retype the procedure


def test_retype_task_golden_passes():
    assert check_retype_task(BEFORE, AFTER_RETYPE) == []


def test_retype_task_catches_the_defects():
    # Still a bulleted list in a concept (not retyped).
    assert "R3" in rules(check_retype_task(BEFORE, BEFORE))
    # A step was dropped in the retype.
    dropped = dict(AFTER_RETYPE)
    dropped["t-maintenance.dita"] = AFTER_RETYPE["t-maintenance.dita"].replace(
        b"<step><cmd>Wipe the sensor tip with a lint-free cloth.</cmd></step>", b""
    )
    assert any("lost" in p.detail for p in check_retype_task(BEFORE, dropped))
    # The new task isn't in the map.
    unlisted = dict(AFTER_RETYPE)
    unlisted[MAP] = BEFORE[MAP].replace(b'<topicref href="c-maintenance.dita"/>', b"")
    assert any("isn't in the map" in p.detail for p in check_retype_task(BEFORE, unlisted))
