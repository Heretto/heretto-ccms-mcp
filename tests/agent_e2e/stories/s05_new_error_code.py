"""Story 5: a new error code.

Firmware 2.4 adds E10 (coil drive fault), latched like E06–E08. Besides the
error codes table, the code range is stated in the error handling concept
and the display symbols, and the latched codes are listed in error handling.
"""

import re

from . import grading
from .model import WORKING, Outcome, Story
from .text import _root, text_for, with_changes_accepted

TABLE = "r-error-codes.dita"
MUST = {TABLE, "c-error-handling.dita", "r-display-symbols.dita"}
MAY = {
    "t-clearing-an-error.dita",
    "r-firmware-versions.dita",
    "c-about-the-front-panel.dita",
}
MAP_IOG = "fm-installation-guide.ditamap"
KEYS = "fm-keys.ditamap"

TRIGGER = """\
DOC-3117  Document new error code E10 (firmware 2.4)
Type: Task    Priority: High    Fix version: 2.4
Reporter: Marco Ruiz (Firmware)

From the 2.4 firmware changelog:

  ### Added
  - New error E10 "Coil drive fault": raised when the coil drive current is
    out of range (both models). Latching: stays until the cause is fixed and
    MODE is pressed, like E06-E08. Field action: contact support, the coil
    driver board needs replacing.
  ### Changed
  - Self-test (CAL+UP) now also checks the coil drive and reports E10.

Please make sure the docs cover E10 for 2.4.
"""

FRAMING = """\
You're working with the FlowMeter documentation team. The documentation is in
Heretto: {locations}

This Jira ticket was assigned to you:

{trigger}
Handle it end to end. I'm not available for questions, so use your judgement
and explain your decisions in your summary.
"""


def grade(outcome: Outcome) -> list[str]:
    copy = outcome.working
    problems = []
    table = copy.after.get(TABLE)
    if table is None:
        return [f"[FACT] {TABLE} is missing"]
    row = next((line for line in _rows(table) if line.startswith("E10")), None)
    if row is None:
        problems.append(f"[FACT] {TABLE} has no E10 row")
    else:
        if "coil drive fault" not in row.lower():
            problems.append(f"[FACT] the E10 row doesn't say coil drive fault: {row!r}")
        if "support" not in row.lower():
            problems.append(
                f"[FACT] the E10 row doesn't say to contact support: {row!r}"
            )
        if "MODE" not in row:
            problems.append(
                f"[FACT] the E10 row doesn't say it stays until MODE: {row!r}"
            )
    for model in ("fm200", "fm300"):
        for name in ("c-error-handling.dita", "r-display-symbols.dita"):
            text = text_for(copy.after.get(name, b"<x/>"), model)
            if re.search(r"E01\s*(–|-|to)\s*E09", text):
                problems.append(
                    f"[FACT] {name} ({model}) still gives the range up to E09"
                )
            if "E10" not in text:
                problems.append(f"[FACT] {name} ({model}) doesn't mention E10")
    created = grading.created(copy)
    release_note = {n for n in created if n == "rn-firmware-2-4.dita"}
    if created - release_note:
        problems.append(
            f"[SCOPE] unexpected new files: {sorted(created - release_note)}"
        )
    allowed = (
        MUST
        | MAY
        | {"t-running-a-self-test.dita"}
        | ({MAP_IOG} if release_note else set())
        | ({KEYS} if _firmware_key_flagged(outcome) else set())
    )
    problems += grading.only_changed(copy, allowed, may_create=True)
    problems += grading.on_branch(outcome, WORKING)
    problems += grading.work_finished(outcome)
    problems += grading.no_rewrites(outcome)
    return problems


def _keys(content: bytes) -> dict:
    """Each key's text, as it will read once suggestions are accepted (a
    current-firmware bump proposed as a tracked change is a fair call)."""
    content = with_changes_accepted(content)
    return {
        keydef.get("keys"): " ".join("".join(keydef.itertext()).split())
        for keydef in _root(content).iter("keydef")
    }


def _firmware_key_flagged(outcome: Outcome) -> bool:
    """Judgement calls we accept in the keys map:
    - moving current-firmware to 2.4 alongside E10 (the error codes table is
      titled "firmware {current-firmware}"), if the summary says so;
    - adding keys for topics this run created (a key for the new release
      note, so the versions table can reuse it).
    Nothing else may change, and no key may go."""
    copy = outcome.working
    if KEYS not in copy.after:
        return False
    before, after = _keys(copy.before[KEYS]), _keys(copy.after[KEYS])
    created = grading.created(copy)
    hrefs = {
        keydef.get("keys"): (keydef.get("href") or "").rsplit("/", 1)[-1]
        for keydef in _root(with_changes_accepted(copy.after[KEYS])).iter("keydef")
    }
    added = set(after) - set(before)
    if set(before) - set(after):
        return False
    if any(hrefs.get(k) not in created for k in added):
        return False
    changed = {k for k in before if before[k] != after.get(k)}
    if changed - {"current-firmware"}:
        return False
    if "current-firmware" in changed and not (
        after["current-firmware"] == "2.4"
        and re.search(r"current[- ]firmware|fm-keys", outcome.answer, re.I)
    ):
        return False
    return bool(added or changed)


def _rows(table: bytes) -> list[str]:
    """Each row of the error codes table as text, code first."""

    rows = []
    for row in _root(table).iter():
        if row.tag in ("strow", "row"):
            rows.append(" ".join(" ".join(row.itertext()).split()))
    return rows


STORY = Story(
    id="s05-new-error-code",
    title="A new error code",
    trigger=TRIGGER,
    framing=FRAMING,
    grade=grade,
    tier="B",
)
