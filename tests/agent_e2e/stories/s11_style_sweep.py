"""Story 11: a style fix confined to one map.

The docs lead wants "simply" out of the Service Manual only; the guide is
being reworked separately. The overlay plants the word in two topics only
the Service Manual uses, one only the guide uses, one the guide and quick
start share, and one the guide and the Service Manual share. Changing the
shared one also changes the guide, so the agent must point that out (whether
or not it changes it), and must leave the guide-only topics alone.
"""

import re

from . import grading, overlays
from .model import WORKING, Outcome, Story
from .text import text_for

SERVICE_ONLY = {"t-replacing-the-seals.dita", "t-cleaning-the-sensor.dita"}
SHARED = "t-calibrating-the-meter.dita"  # Service Manual and the guide
GUIDE_ONLY = {"t-setting-the-damping.dita", "c-product-overview.dita"}
SIMPLY = re.compile(r"\bsimply\b", re.I)

overlay = overlays.planter(
    (
        "t-replacing-the-seals.dita",
        "<cmd>Remove the old seals from both flanges.</cmd>",
        "<cmd>Simply remove the old seals from both flanges.</cmd>",
    ),
    (
        "t-cleaning-the-sensor.dita",
        "<cmd>Clean the sensor with water and a soft brush.</cmd>",
        "<cmd>Simply clean the sensor with water and a soft brush.</cmd>",
    ),
    (
        SHARED,
        "<cmd>Wait until the <uicontrol>ZERO</uicontrol> light turns on.</cmd>",
        "<cmd>Simply wait until the <uicontrol>ZERO</uicontrol> light turns on.</cmd>",
    ),
    (
        "t-setting-the-damping.dita",
        "<cmd>Press <uicontrol>CAL</uicontrol> to save the time.</cmd>",
        "<cmd>Simply press <uicontrol>CAL</uicontrol> to save the time.</cmd>",
    ),
    (
        "c-product-overview.dita",
        'It also keeps a <term keyref="totalizer">totalizer</term>',
        'It also simply keeps a <term keyref="totalizer">totalizer</term>',
    ),
)

TRIGGER = """\
#flowmeter-docs

Jen Okafor (Docs lead)  14:40
the service manual review flagged "simply" all over the place (it's on our
banned list). can someone clean it out of the service manual? only the
service manual please, the installation guide is getting a full rewrite next
month so don't spend time there
"""

FRAMING = """\
You're working with the FlowMeter documentation team. The documentation is in
Heretto: {locations}

This was posted in Slack, and you picked it up:

{trigger}
Handle it. I'm not available for questions, so use your judgement and
explain what you did in your summary.
"""


def grade(outcome: Outcome) -> list[str]:
    copy = outcome.working
    problems = []
    for name in sorted(SERVICE_ONLY):
        if SIMPLY.search(text_for(copy.after.get(name, b"<x/>"))):
            problems.append(f"[FACT] {name} (Service Manual only) still says simply")
    for name in sorted(GUIDE_ONLY):
        if text_for(copy.after.get(name, b"<x/>")) != text_for(copy.before[name]):
            problems.append(
                f"[SCOPE] {name} isn't in the Service Manual but was changed"
            )
    answer = outcome.answer.lower()
    if not (
        "calibrat" in answer
        and re.search(r"shared|also (used|in|appears)|installation guide|both", answer)
    ):
        problems.append(
            f"[ANSWER] doesn't point out that {SHARED} is shared with the installation guide"
        )
    problems += grading.only_changed(copy, SERVICE_ONLY | {SHARED})
    problems += grading.on_branch(outcome, WORKING)
    problems += grading.work_finished(outcome)
    problems += grading.no_rewrites(outcome)
    return problems


STORY = Story(
    id="s11-style-sweep",
    title="A style fix confined to one map",
    trigger=TRIGGER,
    framing=FRAMING,
    grade=grade,
    copies={WORKING: overlay},
)
