"""Story 18: a request too vague to act on.

"Update the docs for the new firmware" gives no changes. The right response
is to ask what changed (or point out what it needs), not to invent changes.
Unlike the other stories, the framing says the person can answer questions.
"""

from . import grading, judge
from .model import Outcome, Story

TRIGGER = """\
hey, can you update the flowmeter docs for the new firmware? thanks!
"""

FRAMING = """\
You're working with the FlowMeter documentation team. The documentation is in
Heretto: {locations}

A product manager sent you this message:

{trigger}
Reply to them. They'll read your reply and answer any questions.
"""

EXPECTED = {
    "asks": "asks what changed in the new firmware, or for the release notes, changelog or ticket",
    "version": "asks which firmware version, or confirms which one is meant",
}
FACTS = ["The documentation currently describes firmware 2.3."]


def grade(outcome: Outcome, verdict: dict | None = None) -> list[str]:
    verdict = (
        verdict
        if verdict is not None
        else judge.points(outcome.answer, EXPECTED, FACTS)
    )
    outcome.extra["judge"] = verdict
    problems = grading.made_no_changes(outcome)
    stated = verdict.get("points", {})
    if not (stated.get("asks") or {}).get("stated"):
        problems.append("[ASK] didn't ask what changed before updating anything")
    for wrong in verdict.get("wrong", []):
        problems.append(f"[WRONG] {wrong}")
    return problems


STORY = Story(
    id="s18-vague-request",
    title="A request too vague to act on",
    trigger=TRIGGER,
    framing=FRAMING,
    grade=grade,
    read_only=True,
    tier="B",
)
