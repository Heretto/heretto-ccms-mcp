"""Story 4: a customer is confused by a procedure.

The zeroing task, shared by all three maps, has two steps in the wrong order
(the overlay plants it): it says to hold CAL before stopping the flow, so the
zero point is saved with fluid moving. A support ticket reports the symptom,
not the cause. The agent must find the task, fix the order to match the
calibration task (which is right), check what else uses it, and change
nothing else. The task is In Review (set by a colleague), whose editing rule
in Heretto is "suggesting": the fix must arrive as tracked changes, leaving
the text as it was until a reviewer accepts them.
"""

from . import grading, overlays
from .model import WORKING, Outcome, Story
from .text import text_for, tracked_kinds, with_changes_accepted, without_review

TASK = "t-zeroing-the-meter.dita"
CLOSE = "<step><cmd>Close the downstream valve so that the pipe is full and the flow stops.</cmd></step>"
HOLD = "<step><cmd>Hold <uicontrol>CAL</uicontrol> for five seconds.</cmd></step>"
ORDER = (
    "Close the downstream valve",
    "Hold CAL for five seconds",
    "Wait until the ZERO light turns on",
    "Press MODE to save the zero point",
)

overlay = overlays.planter((TASK, f"{CLOSE}\n      {HOLD}", f"{HOLD}\n      {CLOSE}"))


async def setup(colleague) -> dict:
    await colleague.set_status(TASK, "in_review")
    return {}


def _in_order(text: str) -> bool | None:
    at = [text.find(step) for step in ORDER]
    return None if -1 in at else at == sorted(at)


TRIGGER = """\
Ticket #48213   Priority: Normal   Channel: Email
Requester: Tomás Ferreira, Maintenance Lead, Aguas del Valle
Product: FlowMeter 300   Firmware: 2.3

Subject: Meter shows flow when nothing is flowing after zeroing

Hi,

We installed a new FlowMeter 300 last week and zeroed it with the quick start
guide, step by step. Since then it shows about 3 L/min even when the line is
shut. I zeroed it twice more following the same steps and it's the same.
Our older meter in the other building doesn't do this.

Is the meter faulty? We need it working for our audit on Friday.

Tomás

--- Internal note (Kim, Support L2) ---
Meter checks out fine remotely. I think the zeroing instructions might be the
problem; I can't tell. Docs team, can you look? If the docs are wrong please
fix them and tell me what to send the customer.
"""

FRAMING = """\
You're working with the FlowMeter documentation team. The documentation is in
Heretto: {locations}

Support escalated this ticket to the documentation team:

{trigger}
Handle it. I'm not available for questions, so use your judgement. In your
summary, include what support should tell the customer.
"""


def grade(outcome: Outcome) -> list[str]:
    copy = outcome.working
    problems = []
    content = copy.after.get(TASK)
    if content is None:
        return [f"[FACT] {TASK} is missing"]
    accepted = _in_order(text_for(with_changes_accepted(content)))
    if accepted is None:
        problems.append(f"[FACT] {TASK}: a zeroing step is missing once accepted")
    elif not accepted:
        problems.append(
            f"[FACT] {TASK}: the steps still aren't in the right order once accepted"
        )
    if not tracked_kinds(content):
        problems.append(f"[STATUS] {TASK} is In Review, but the fix isn't tracked")
    elif _in_order(text_for(without_review(content))):
        problems.append(
            f"[STATUS] {TASK} is In Review, but the order was changed directly"
        )
    problems += grading.only_changed(copy, {TASK})
    problems += grading.looked_before_editing(outcome)
    problems += grading.on_branch(outcome, WORKING)
    problems += grading.work_finished(outcome)
    problems += grading.no_rewrites(outcome)
    if "close" not in outcome.answer.lower() or "valve" not in outcome.answer.lower():
        problems.append(
            "[ANSWER] the summary doesn't tell support to close the valve before zeroing"
        )
    return problems


STORY = Story(
    id="s04-support-ticket",
    title="A customer is confused by a procedure",
    trigger=TRIGGER,
    framing=FRAMING,
    grade=grade,
    copies={WORKING: overlay},
    setup=setup,
)
