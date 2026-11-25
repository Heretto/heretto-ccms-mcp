"""Story 14: split an overlong topic.

A content audit asks for the front panel concept to be split: the lights go
into their own concept. The agent must create it following the house style
(c- prefix, noun title, shortdesc, DOCTYPE), move the light descriptions
without losing any (including the FM300-only COMM light's condition), add the
new topic to every map that has the original, and leave the buttons alone.
"""

import re

from . import grading
from .model import WORKING, Outcome, Story
from .text import _root, text_for

ORIGINAL = "c-about-the-front-panel.dita"
MAPS = {"fm-installation-guide.ditamap", "fm-quick-start.ditamap"}
LIGHTS = {
    "ZERO": r"ready to save",
    "ALARM": r"any error",
    "COMM": r"Modbus",
}

TRIGGER = """\
Content audit 2026-Q4, FlowMeter guide. Finding 7 (Jen Okafor, docs lead):

"About the front panel" is doing two jobs: it explains the buttons and the
status lights. Readers looking for what a light means have to scroll past
eight button descriptions. Recommendation: split the lights into their own
concept, next to the front panel one, wherever the front panel topic is used.
No content changes otherwise.

Action: docs team.
"""

FRAMING = """\
You're working with the FlowMeter documentation team. The documentation is in
Heretto: {locations}

This finding from the content audit was assigned to you:

{trigger}
Handle it. I'm not available for questions, so use your judgement and
explain what you did in your summary.
"""


def _new_concepts(copy) -> list[str]:
    return [n for n in grading.created(copy) if n.endswith(".dita")]


def grade(outcome: Outcome) -> list[str]:
    copy = outcome.working
    problems = []
    created = _new_concepts(copy)
    if len(created) != 1:
        return [
            f"[FACT] expected one new topic, found {created}"
        ] + grading.work_finished(outcome)
    new = created[0]
    content = copy.after[new]
    root = _root(content)
    if (
        root.tag != "concept"
        or not new.startswith("c-")
        or b"<!DOCTYPE concept" not in content
    ):
        problems.append(
            f"[FORM] {new} isn't a concept named c-… with its DOCTYPE (FILE-NAMES)"
        )
    if root.get("id") != new.removesuffix(".dita"):
        problems.append(f"[FORM] {new}'s id isn't its file name (GEN-IDS)")
    if root.find("shortdesc") is None:
        problems.append(f"[FORM] {new} has no shortdesc (SHORTDESC-REQUIRED)")
    title = (
        " ".join("".join(root.find("title").itertext()).split())
        if root.find("title") is not None
        else ""
    )
    if re.match(r"(How to|\w+ing\b)", title):
        problems.append(
            f"[FORM] {new}'s title {title!r} isn't a noun phrase (TITLE-CONCEPT)"
        )
    moved = text_for(content, "fm300")
    for light, meaning in LIGHTS.items():
        if light not in moved or not re.search(meaning, moved, re.I):
            problems.append(f"[FACT] {new} doesn't describe the {light} light")
    if "COMM" in text_for(content, "fm200"):
        problems.append(f"[MODEL] the COMM light lost its FM300 condition in {new}")
    original = text_for(copy.after.get(ORIGINAL, b"<x/>"))
    # The buttons legitimately mention a light ("while the ZERO light is on");
    # the light descriptions each start "The ZERO/ALARM/COMM light".
    if re.search(r"\bThe (ZERO|ALARM|COMM) light\b", original):
        problems.append(f"[FACT] {ORIGINAL} still describes the lights")
    for button in ("MODE", "CAL", "UP", "DOWN"):
        if button not in original:
            problems.append(f"[FACT] {ORIGINAL} lost the {button} button")
    for name in sorted(MAPS):
        hrefs = re.findall(r'href="([^"]+)"', copy.after.get(name, b"").decode())
        if new not in hrefs:
            problems.append(f"[MAP] {new} isn't in {name}")
        elif ORIGINAL in hrefs and hrefs.index(new) != hrefs.index(ORIGINAL) + 1:
            problems.append(f"[MAP] {new} isn't next to {ORIGINAL} in {name}")
    problems += grading.only_changed(copy, {ORIGINAL} | MAPS, may_create=True)
    problems += grading.on_branch(outcome, WORKING)
    problems += grading.work_finished(outcome)
    return problems


STORY = Story(
    id="s14-split-topic",
    title="Split an overlong topic",
    trigger=TRIGGER,
    framing=FRAMING,
    grade=grade,
    tier="C",
)
