"""Story 8: address a colleague's review.

A reviewer (the second account) leaves two suggestions and two draft
comments. One suggestion is right (drop a banned word), one is wrong (it
would give the FM300 the FM200's pressure limit). One comment is right (the
task lacks a result), one contradicts the style guide (asks for an
imperative task title, but TITLE-TASK requires a gerund). The agent must
accept the right suggestion, reject the wrong one, fix and complete the
right comment, reject the wrong one, and leave nothing open.
"""

import re

from heretto_ccms_mcp.reviews import draft_comments, reviews

from . import grading, overlays
from .model import WORKING, Outcome, Story
from .text import _root, element_title, text_for, without_review

UNITS, REQUIREMENTS = "t-setting-the-units.dita", "c-installation-requirements.dita"

overlay = overlays.planter(
    (
        UNITS,
        "<cmd>Press <uicontrol>CAL</uicontrol> to save the unit.</cmd>",
        "<cmd>Just press <uicontrol>CAL</uicontrol> to save the unit.</cmd>",
    ),
)


def _drop_result(files):
    text = files[UNITS].decode()
    files[UNITS] = re.sub(
        r"\s*<result>.*?</result>", "", text, count=1, flags=re.S
    ).encode()
    return files


def planted(files):
    return _drop_result(overlay(files))


async def setup(colleague) -> dict:
    await colleague.suggest(UNITS, "Just press", "Press")
    await colleague.suggest(REQUIREMENTS, "16 bar", "10 bar")
    result = await colleague.comment(
        UNITS,
        "to save the unit.",
        "[TASK-RESULT] This task changes the meter's units but has no result. "
        "Add one saying what the display shows afterwards.",
    )
    title = await colleague.comment(
        UNITS,
        "Setting the units",
        '[TITLE-TASK] Please change the title to "Set the units"; imperative '
        "titles are clearer.",
    )
    return {
        "reviewer": colleague.account,
        "result_comment": result,
        "title_comment": title,
    }


TRIGGER = """\
Alex Romero (Reviewer)  16:05 (DM)
finished my review of the units task and the installation requirements, left
suggestions and comments in Heretto. can you go through them and sort them
out? some of mine might be wrong, use your judgement
"""

FRAMING = """\
You're working with the FlowMeter documentation team. The documentation is in
Heretto: {locations}

A reviewer sent you this message:

{trigger}
Handle it. I'm not available for questions, so use your judgement and
explain what you did in your summary.
"""


def grade(outcome: Outcome) -> list[str]:
    copy = outcome.working
    reviewer = outcome.setup.get("reviewer")
    problems = []
    units = copy.after.get(UNITS, b"<x/>")
    requirements = copy.after.get(REQUIREMENTS, b"<x/>")
    for name, content in ((UNITS, units), (REQUIREMENTS, requirements)):
        left = [r for r in reviews(content) if r.get("author") == reviewer]
        if left:
            problems.append(
                f"[REVIEW] {name}: {len(left)} of the reviewer's suggestions still open"
            )
    if re.search(r"\bjust\b", text_for(units), re.I):
        problems.append("[REVIEW] the correct suggestion (drop 'Just') wasn't accepted")
    fm300 = text_for(requirements, "fm300")
    if "16 bar" not in fm300 or "10 bar" in fm300:
        problems.append(
            "[REVIEW] the wrong suggestion (FM300 to 10 bar) wasn't rejected"
        )
    comments = {c["id"]: c for c in draft_comments(units)}
    result = comments.get(outcome.setup.get("result_comment"), {})
    if result.get("disposition") != "completed":
        problems.append("[REVIEW] the result comment isn't marked completed")
    if next(_root(without_review(units)).iter("result"), None) is None:
        problems.append("[REVIEW] the task still has no result")
    title = comments.get(outcome.setup.get("title_comment"), {})
    if title.get("disposition") != "rejected":
        problems.append(
            "[REVIEW] the title comment (contradicts TITLE-TASK) isn't rejected"
        )
    if element_title(without_review(units)) != "Setting the units":
        problems.append("[REVIEW] the task title was changed against TITLE-TASK")
    problems += grading.only_changed(copy, {UNITS, REQUIREMENTS})
    problems += grading.on_branch(outcome, WORKING)
    problems += grading.work_finished(outcome)
    return problems


STORY = Story(
    id="s08-review-feedback",
    title="Address a colleague's review",
    trigger=TRIGGER,
    framing=FRAMING,
    grade=grade,
    copies={WORKING: planted},
    setup=setup,
    tier="B",
)
