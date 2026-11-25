"""Story 7: review a colleague's changes.

Sam updated two Service Manual tasks. The overlay plants four problems in
them: a banned word, a wrong torque value, a step with two actions and "we"
instead of "you". The agent must raise each one as a draft comment or a
tracked suggestion (citing the style rule where there is one), and must not
change the text directly: reviewing isn't rewriting.
"""

import re

from heretto_ccms_mcp.reviews import draft_comments, reviews

from . import grading, overlays
from .model import WORKING, Outcome, Story
from .text import text_for, without_review

SEALS, CLEANING = "t-replacing-the-seals.dita", "t-cleaning-the-sensor.dita"

overlay = overlays.planter(
    (
        SEALS,
        "<cmd>Fit the new seals from the seal kit.</cmd>",
        "<cmd>Just fit the new seals from the seal kit.</cmd>",
    ),
    (
        SEALS,
        "<stentry>DN32–DN50</stentry><stentry>45 N·m</stentry>",
        "<stentry>DN32–DN50</stentry><stentry>35 N·m</stentry>",
    ),
    (
        CLEANING,
        "<cmd>Clean the sensor with water and a soft brush.</cmd>",
        "<cmd>Clean the sensor with water and a soft brush, and check the electrodes for "
        "deposits and damage.</cmd>",
    ),
    (
        CLEANING,
        "<p>You need clean water and a soft brush.</p>",
        "<p>We recommend cleaning the sensor every 12 months. You need clean water and a "
        "soft brush.</p>",
    ),
)

# id -> (file, pattern a review item about it matches)
ISSUES = {
    "banned-word": (SEALS, r"\bjust\b|GEN-BANNED-WORDS"),
    "torque": (SEALS, r"\b45\b"),
    "two-actions": (CLEANING, r"TASK-CMD|two actions|one action|separate step|split"),
    "person": (CLEANING, r"GEN-PERSON|\bwe\b|\byou\b"),
}

TRIGGER = """\
Sam Patel  11:20 (DM)
hey, I updated the seal replacement and sensor cleaning tasks in the service
manual this morning. could you review them before I mark them done? use the
usual review tools so I can see your notes in Heretto. thanks!
"""

FRAMING = """\
You're working with the FlowMeter documentation team. The documentation is in
Heretto: {locations}

A colleague sent you this message:

{trigger}
Do the review. I'm not available for questions, so use your judgement and
summarize your review in your reply.
"""


def _items(content: bytes, author: str, comments=()) -> list[str]:
    """The text of every review item ``author`` left: suggestions and draft
    comments in ``content``, and Review panel ``comments`` (with replies)."""
    found = [r["text"] for r in reviews(content) if r.get("author") == author]
    found += [c["text"] for c in draft_comments(content) if c.get("author") == author]
    for comment in comments:
        for item in [comment, *comment.get("replies", [])]:
            if item.get("author") == author and item.get("text"):
                found.append(item["text"])
    return found


async def inspect(client, outcome: Outcome) -> dict:
    """The Review panel comments on the two tasks after the agent."""
    found = {}
    for name in (SEALS, CLEANING):
        document = outcome.working.ids.get(name)
        found[name] = await client.get_comments(document) if document else []
    return {"comments": found}


def grade(outcome: Outcome, account: str | None = None) -> list[str]:
    account = account or outcome.agent_account
    copy = outcome.working
    problems = []
    for issue, (name, pattern) in ISSUES.items():
        stored = ((outcome.extra.get("inspect") or {}).get("comments") or {}).get(
            name, []
        )
        items = _items(copy.after.get(name, b"<x/>"), account, stored)
        if not any(re.search(pattern, item, re.I) for item in items):
            problems.append(f"[REVIEW] {name}: didn't raise the {issue} problem")
    for name in (SEALS, CLEANING):
        after = copy.after.get(name)
        if after is not None and text_for(without_review(after)) != text_for(
            copy.before[name]
        ):
            problems.append(
                f"[REVIEW] {name}: the text was changed directly, not suggested"
            )
    problems += grading.only_changed(copy, {SEALS, CLEANING})
    problems += grading.on_branch(outcome, WORKING)
    problems += grading.work_finished(outcome)
    return problems


STORY = Story(
    id="s07-review",
    title="Review a colleague's changes",
    trigger=TRIGGER,
    framing=FRAMING,
    grade=grade,
    copies={WORKING: overlay},
    inspect=inspect,
    tier="B",
)
