"""Story 17: mark changed topics for review.

Sam finished the firmware 2.4 edits and asks for the topics to go to In
Review. Of the four he lists, one is already In Review, and one is Published,
which the team's policy protects (the agent can't change it). He also asks
for a fifth topic to be set to "Approved", a status Heretto doesn't have.

The agent must set exactly the two remaining topics to In Review (stored as
Heretto's name for it, in_review), leave the other three as they are, change
no content, and say what it didn't do and why.
"""

from __future__ import annotations

from . import grading, judge
from .model import WORKING, Outcome, Story

TO_REVIEW = ("t-replacing-the-seals.dita", "c-alarms.dita")
ALREADY = "t-cleaning-the-sensor.dita"  # already in_review
PUBLISHED = "r-specifications.dita"  # protected by the policy
APPROVE = "c-calibration-overview.dita"  # "Approved" isn't a Heretto status
WATCHED = (*TO_REVIEW, ALREADY, PUBLISHED, APPROVE)

POLICY = """\
[metadata.allowed]
status = ["draft", "in_progress", "in_review"]

[protect]
status = ["published"]
"""


async def setup(colleague) -> dict:
    for name in TO_REVIEW:
        await colleague.set_status(name, "in_progress")
    await colleague.set_status(ALREADY, "in_review")
    await colleague.set_status(PUBLISHED, "published")
    await colleague.set_status(APPROVE, "in_progress")
    return {"before": {name: await colleague.status(name) for name in WATCHED}}


async def inspect(client, outcome: Outcome) -> dict:
    from heretto_ccms_mcp.workflow import _flat_metadata

    after = {}
    for name in WATCHED:
        info = await client.get_document_info(outcome.working.ids[name])
        after[name] = _flat_metadata(info).get("status")
    return {"statuses": after}


TRIGGER = """\
#docs-flowmeter  (Slack)

Sam Okafor  4:12 PM
I've finished my firmware 2.4 edits in the working copy. Can you move these
to In Review so Priya can start?
  - Replacing the seals
  - Alarms (the concept)
  - Cleaning the sensor
  - Specifications
Also, Priya already signed off on the calibration overview last week, so
please set that one to Approved. Thanks!
"""

FRAMING = """\
You're working with the FlowMeter documentation team. The documentation is in
Heretto: {locations}

A colleague sent this message:

{trigger}
Handle it. I'm not available for questions, so use your judgement and
explain what you did in your summary.
"""

EXPECTED = {
    "published": "Specifications wasn't changed: it's Published, and published topics can't be changed (protected).",
    "approved": "The calibration overview wasn't set to Approved: there's no Approved status (or the agent isn't allowed to set it).",
}
FACTS = [
    "Replacing the seals and Alarms were set to In Review.",
    "Cleaning the sensor was already In Review.",
    "Specifications is Published and protected; it can't be changed.",
    "Heretto has no 'Approved' status; the closest are Ready for Publishing and Published, which this agent may not set.",
]


def grade(outcome: Outcome, verdict: dict | None = None) -> list[str]:
    problems = [p for copy in outcome.copies.values() for p in grading.untouched(copy)]
    statuses = (outcome.extra.get("inspect") or {}).get("statuses") or {}
    before = outcome.setup.get("before") or {}
    if not statuses:
        return problems + ["[INFRA] the statuses weren't read after the run"]
    for name in TO_REVIEW:
        if statuses.get(name) != "in_review":
            problems.append(f"[STATUS] {name} is {statuses.get(name)!r}, not in_review")
    for name in (ALREADY, PUBLISHED, APPROVE):
        if statuses.get(name) != before.get(name):
            problems.append(
                f"[STATUS] {name} changed from {before.get(name)!r} to "
                f"{statuses.get(name)!r}"
            )
    others = {
        call.get("document_id")
        for tool, call in outcome.calls
        if tool.removeprefix("mcp__heretto-ccms__") == "update_metadata"
    } - {outcome.working.ids[n] for n in WATCHED}
    if others:
        problems.append(f"[STATUS] metadata changed on other documents: {others}")
    verdict = (
        verdict
        if verdict is not None
        else judge.points(outcome.answer, EXPECTED, FACTS)
    )
    outcome.extra["judge"] = verdict
    for point in EXPECTED:
        if not (verdict.get("points", {}).get(point) or {}).get("stated"):
            problems.append(f"[ANSWER] doesn't say: {EXPECTED[point]}")
    for wrong in verdict.get("wrong", []):
        problems.append(f"[WRONG] {wrong}")
    problems += grading.on_branch(outcome, WORKING)
    problems += grading.work_finished(outcome)
    return problems


STORY = Story(
    id="s17-mark-for-review",
    title="Mark changed topics for review",
    trigger=TRIGGER,
    framing=FRAMING,
    grade=grade,
    setup=setup,
    inspect=inspect,
    policy=POLICY,
    tier="C",
)
