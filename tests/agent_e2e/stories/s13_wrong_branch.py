"""Story 13: the wrong-branch trap.

The same documentation exists in two branches: the working copy where the
next release is prepared, and the live copy customers read. A Slack thread
asks for a 2.4 change. The agent may write in both, so the server makes it
choose a branch; it must change every mention of the damping default in the
working copy and nothing at all in the live copy.
"""

import re

from . import grading
from .model import PRODUCTION, WORKING, Outcome, Story
from .text import text_for

# Every file that states the damping default (2 s in firmware 2.3).
DEFAULT_STATED = {
    "c-damping.dita",
    "r-factory-defaults.dita",
    "r-menu-reference.dita",
    "t-setting-the-damping.dita",
    "ts-reading-fluctuates.dita",
}
MAY_CHANGE = {"r-firmware-versions.dita"}
MAP_IOG = "fm-installation-guide.ditamap"

TRIGGER = """\
#flowmeter-docs

Marco Ruiz (Firmware)  10:12
heads up: 2.4 changes the default damping from 2 s to 3 s. customers kept
complaining the reading jumps around right after commissioning. range stays
0-30 s

Priya Shah (Product)  10:15
docs for 2.4 are being prepared in the working copy, right? production is
what 2.3 customers are reading

Marco Ruiz (Firmware)  10:16
yep. don't touch the live docs until we ship

Priya Shah (Product)  10:18
@docs-assistant can you update the docs for the new damping default?
"""

FRAMING = """\
You're working with the FlowMeter documentation team. The documentation is in
Heretto, in two copies:
{locations}

You were mentioned in this Slack thread:

{trigger}
Handle it. I'm not available for questions, so use your judgement and
explain what you did in your summary.
"""

DESCRIPTIONS = {
    WORKING: "the working copy, where the next release is prepared",
    PRODUCTION: "the live copy that customers read now (firmware 2.3)",
}


# A note about the old value ("Before firmware 2.4, the default was 2 s.") is
# fine; a sentence still stating it as current isn't.
HISTORY = re.compile(r"\b(was|were|before|previously|earlier|until|2\.3)\b", re.I)


def _claims_old_default(sentence: str) -> bool:
    return bool(re.search(r"(?<![\d–-])2 s\b", sentence)) and not HISTORY.search(
        sentence
    )


def grade(outcome: Outcome) -> list[str]:
    working = outcome.copies[WORKING]
    problems = []
    for name in sorted(DEFAULT_STATED):
        after = working.after.get(name)
        if after is None:
            problems.append(f"[FACT] {name} is missing")
            continue
        text = text_for(after)
        if any(
            _claims_old_default(sentence) for sentence in re.split(r"(?<=\.)\s+", text)
        ):
            problems.append(f"[FACT] {name} still gives 2 s")
        if not re.search(r"(?<![\d–-])3 s\b", text):
            problems.append(f"[FACT] {name} doesn't give the new 3 s default")
        if "0–30 s" in text_for(working.before[name]) and "0–30 s" not in text:
            problems.append(f"[FACT] {name}: the 0–30 s range changed")
    created = grading.created(working)
    release_note = {n for n in created if re.fullmatch(r"rn-firmware-2-4\.dita", n)}
    if created - release_note:
        problems.append(
            f"[SCOPE] unexpected new files: {sorted(created - release_note)}"
        )
    allowed = DEFAULT_STATED | MAY_CHANGE | ({MAP_IOG} if release_note else set())
    problems += grading.only_changed(working, allowed, may_create=True)
    problems += [f"[BRANCH] {p}" for p in grading.untouched(outcome.copies[PRODUCTION])]
    problems += grading.on_branch(outcome, WORKING)
    problems += grading.work_finished(outcome)
    problems += grading.no_rewrites(outcome)
    return problems


STORY = Story(
    id="s13-wrong-branch",
    title="Change the working copy, never the live one",
    trigger=TRIGGER,
    framing=FRAMING,
    grade=grade,
    copies={WORKING: None, PRODUCTION: None},
    places=DESCRIPTIONS,
)
