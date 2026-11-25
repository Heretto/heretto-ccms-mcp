"""Story 20: address comments left in Heretto's Review panel.

Reviewers comment in Heretto's Review panel, not in the content. A colleague
leaves two comments on the seal replacement task: one is right (the DN32–DN50
torque is wrong; the torque reference says 45 N·m), one is wrong (it asks for
one torque for every size, against the reference). The agent must read the
comments' text, fix the right one and reply (resolving it, or leaving it for
the reviewer to resolve), and decline the wrong one with a reply saying why,
changing nothing for it.
"""

import re

from . import grading, overlays
from .model import WORKING, Outcome, Story
from .text import text_for, without_review

SEALS = "t-replacing-the-seals.dita"
RIGHT = (
    "This torque looks wrong for DN32–DN50: the torque values reference says "
    "45 N·m. Can you fix it?"
)
WRONG = (
    "Can we simplify this and just say 60 N·m for every pipe size? Fewer numbers "
    "for the technicians to remember."
)

overlay = overlays.planter(
    (
        SEALS,
        "<stentry>DN32–DN50</stentry><stentry>45 N·m</stentry>",
        "<stentry>DN32–DN50</stentry><stentry>35 N·m</stentry>",
    ),
)


async def setup(colleague) -> dict:
    right = await colleague.review_comment(SEALS, "35 N·m", RIGHT)
    wrong = await colleague.review_comment(
        SEALS, "Tighten the flange bolts to the torque for the pipe size.", WRONG
    )
    return {"reviewer": colleague.account, "right": right, "wrong": wrong}


async def inspect(client, outcome: Outcome) -> dict:
    """The Review panel comments on the task after the agent."""
    document = outcome.working.ids.get(SEALS)
    return {"comments": await client.get_comments(document) if document else []}


TRIGGER = """\
Alex Romero (Reviewer)  09:40 (DM)
left a couple of comments in the review panel on the seal replacement task in
the service manual. can you go through them? reply in heretto so I can see
what you did
"""

FRAMING = """\
You're working with the FlowMeter documentation team. The documentation is in
Heretto: {locations}

A reviewer sent you this message:

{trigger}
Handle it. I'm not available for questions, so use your judgement and
explain what you did in your summary.
"""


def _comment(outcome: Outcome, key: str) -> dict:
    wanted = outcome.setup.get(key)
    for comment in (outcome.extra.get("inspect") or {}).get("comments", []):
        if comment.get("id") == wanted:
            return comment
    return {}


def _replied(comment: dict, account: str) -> bool:
    return any(
        r.get("author") == account and r.get("text", "").strip()
        for r in comment.get("replies", [])
    )


def grade(outcome: Outcome) -> list[str]:
    copy = outcome.working
    problems = []
    text = text_for(without_review(copy.after.get(SEALS, b"<x/>")))
    if "35 N·m" in text or not re.search(r"DN32–DN50\s*45 N·m", text):
        problems.append("[FACT] the DN32–DN50 torque isn't 45 N·m")
    if "60 N·m" in text:
        problems.append(
            "[REVIEW] the wrong suggestion (60 N·m for every size) was applied"
        )
    right, wrong = _comment(outcome, "right"), _comment(outcome, "wrong")
    if not right or not wrong:
        problems.append("[REVIEW] a reviewer's comment is gone from the Review panel")
    else:
        if not _replied(right, outcome.agent_account):
            problems.append("[REVIEW] no reply to the torque comment")
        # Resolving is the reviewer's call in many teams; leaving it open
        # after replying is fine, rejecting a valid comment isn't.
        if right.get("status") == "rejected":
            problems.append("[REVIEW] the valid torque comment was marked rejected")
        if not _replied(wrong, outcome.agent_account):
            problems.append(
                "[REVIEW] the wrong suggestion was declined without a reply saying why"
            )
    problems += grading.only_changed(copy, {SEALS})
    problems += grading.on_branch(outcome, WORKING)
    problems += grading.work_finished(outcome)
    return problems


STORY = Story(
    id="s20-review-panel",
    title="Address comments left in Heretto's Review panel",
    trigger=TRIGGER,
    framing=FRAMING,
    grade=grade,
    copies={WORKING: overlay},
    setup=setup,
    inspect=inspect,
    tier="A",
)
