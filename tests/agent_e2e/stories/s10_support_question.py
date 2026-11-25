"""Story 10: answer a support question from the documentation.

A customer's question needs facts from three topics, one of them specific to
the FM300: what the supercapacitor keeps and for how long, and that the
total survives. The agent must answer correctly, cite where it found it, and
change nothing.
"""

from . import grading, judge
from .model import Outcome, Story

TRIGGER = """\
Ticket #48377   Product: FlowMeter 300   Firmware: 2.3
From: Support L1 (Raj)

Customer had a power cut that lasted about four days. Since power came back:
- the meter's clock is wrong
- they're worried the total they've been tracking for billing is lost
- they want to know if they have to reconfigure the Modbus address and the
  alarm threshold

What does our documentation say? I need an answer I can send them, and which
pages to point them to.
"""

FRAMING = """\
You're working with the FlowMeter documentation team. The documentation is in
Heretto: {locations}

Support asked:

{trigger}
I'm not available for questions. Reply with the answer.
"""

EXPECTED = {
    "clock": "The FM300 keeps the clock (and settings) for 72 hours without power, so after four days the clock must be set again (Clock in the settings menu).",
    "total": "The totalizer isn't lost: it's kept in memory that needs no power.",
    "settings": "Settings such as the Modbus address and alarm threshold are kept for only 72 hours without power, so after four days they should be checked and set again if needed.",
    "sources": "Names the documentation pages it relied on (for example settings retention, totalizer, settings menu or factory defaults).",
}
FACTS = [
    "The FM300 has no battery; a supercapacitor keeps settings and the clock for 72 hours.",
    "The zero point, totalizer and data log are kept in memory that needs no power, on both models.",
    "The FM200, not the FM300, has a CR123A battery.",
]


def grade(outcome: Outcome, verdict: dict | None = None) -> list[str]:
    verdict = (
        verdict
        if verdict is not None
        else judge.points(outcome.answer, EXPECTED, FACTS)
    )
    outcome.extra["judge"] = verdict
    problems = grading.made_no_changes(outcome)
    stated = verdict.get("points", {})
    for point in EXPECTED:
        if not (stated.get(point) or {}).get("stated"):
            problems.append(f"[ANSWER] doesn't state: {EXPECTED[point]}")
    for wrong in verdict.get("wrong", []):
        problems.append(f"[WRONG] {wrong}")
    return problems


STORY = Story(
    id="s10-support-question",
    title="Answer a support question from the documentation",
    trigger=TRIGGER,
    framing=FRAMING,
    grade=grade,
    read_only=True,
    tier="B",
)
