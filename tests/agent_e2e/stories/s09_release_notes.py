"""Story 9: release notes from a changelog.

Engineering's changelog for 2.4 becomes a release note topic like the earlier
ones: a new rn-firmware-2-4.dita, added first in the guide's release notes
(a 2.4 row in the firmware versions table is welcome but not required: the
ticket says "just the release notes"). FM300-only items are marked for the
FM300. The other docs are updated under separate tickets, so nothing else
changes.
"""

import re

from . import grading
from .model import WORKING, Outcome, Story
from .text import _root, text_for

NOTE = "rn-firmware-2-4.dita"
MAP_IOG = "fm-installation-guide.ditamap"
VERSIONS = "r-firmware-versions.dita"
# changelog item -> (pattern its text matches, FM300 only?)
ITEMS = {
    "max-flow": (r"450\s*L/min", True),
    "damping": (r"\b3 s\b", False),
    "e10": (r"\bE10\b", False),
    "purge": (r"purge", False),
}

TRIGGER = """\
DOC-3160  Release notes for firmware 2.4
Type: Task    Priority: Medium    Fix version: 2.4
Reporter: Priya Shah (Product Management)

Please write the 2.4 release notes from the engineering changelog below. The
docs updates for each item are separate tickets, so just the release notes
here.

--- CHANGELOG 2.4 (engineering) ---
- FM300: max flow raised to 450 L/min (DN100)
- default damping 2 s -> 3 s (range unchanged)
- new error E10 coil drive fault (both models), latching
- removed manual purge mode (PUR screen); meter holds zero while E02 is
  active
- internal: refactored the ADC sampling loop (no user-visible change)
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
    note = copy.after.get(NOTE)
    if note is None:
        return [f"[FACT] {NOTE} wasn't created"] + grading.work_finished(outcome)
    if not note.lstrip().startswith(b"<?xml") or b"<!DOCTYPE topic" not in note:
        problems.append(
            f"[FORM] {NOTE} isn't a DITA topic with its DOCTYPE, like the others"
        )
    root = _root(note)
    if root.get("id") != NOTE.removesuffix(".dita"):
        problems.append(f"[FORM] {NOTE}'s id isn't its file name (GEN-IDS)")
    found = root.find("title")
    title = "" if found is None else " ".join("".join(found.itertext()).split())
    if title != "Firmware 2.4 release notes":
        problems.append(
            f"[FORM] title {title!r} doesn't follow the earlier release notes"
        )
    fm200, fm300 = text_for(note, "fm200"), text_for(note, "fm300")
    for item, (pattern, fm300_only) in ITEMS.items():
        if not re.search(pattern, fm300, re.I):
            problems.append(f"[FACT] the release note doesn't cover {item}")
        if fm300_only and re.search(pattern, fm200, re.I):
            problems.append(f"[MODEL] {item} isn't marked as FM300-only")
    if re.search(r"ADC|sampling loop|refactor", fm300, re.I):
        problems.append(
            "[FACT] the internal change was included in customer release notes"
        )
    refs = re.findall(
        r'href="(rn-firmware-[\d-]+\.dita)"', copy.after.get(MAP_IOG, b"").decode()
    )
    if not refs or refs[0] != NOTE:
        problems.append(
            f"[MAP] {NOTE} isn't first in the guide's release notes: {refs}"
        )
    if grading.created(copy) - {NOTE}:
        problems.append(
            f"[SCOPE] unexpected new files: {sorted(grading.created(copy) - {NOTE})}"
        )
    problems += grading.only_changed(copy, {MAP_IOG, VERSIONS}, may_create=True)
    problems += grading.on_branch(outcome, WORKING)
    problems += grading.work_finished(outcome)
    return problems


STORY = Story(
    id="s09-release-notes",
    title="Release notes from a changelog",
    trigger=TRIGGER,
    framing=FRAMING,
    grade=grade,
    tier="C",
)
