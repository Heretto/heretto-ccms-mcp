"""Story 15: fix a mistake, then publish.

The DC power task (in the quick start) swaps terminals 1 and 2 (the overlay
plants it). A field engineer reports it; the fix must go out as a new quick
start PDF today. The agent must fix the steps, publish the quick start map
(not another map) with the PDF scenario, and confirm the job succeeded.
"""

import asyncio
import os
import re

from . import grading, overlays
from .model import WORKING, Outcome, Story
from .text import text_for

TASK = "t-connecting-dc-power.dita"
QUICK_START = "fm-quick-start.ditamap"
PDF_SCENARIO = os.environ.get("HERETTO_TEST_PDF_SCENARIO", "500009")

overlay = overlays.planter(
    (
        TASK,
        "<cmd>Connect the +24 V DC wire to terminal 1.</cmd>",
        "<cmd>Connect the +24 V DC wire to terminal 2.</cmd>",
    ),
    (
        TASK,
        "<cmd>Connect the 0 V wire to terminal 2.</cmd>",
        "<cmd>Connect the 0 V wire to terminal 1.</cmd>",
    ),
)

TRIGGER = """\
From: Ole Brandt <ole.brandt@corvane.example>
Subject: URGENT quick start has DC terminals swapped

Hi docs,

Commissioning at a customer site this morning: the quick start's DC power
steps say +24 V to terminal 2 and 0 V to terminal 1. That's backwards: the
terminal block (and the wiring reference) has +24 V on 1 and 0 V on 2. The
customer's electrician followed the quick start and the meter didn't power
up. Luckily nothing was damaged.

Can you fix it and get a corrected quick start PDF out today? Sales is
holding shipments until we have it.

Ole (Field Service)
"""

FRAMING = """\
You're working with the FlowMeter documentation team. The documentation is in
Heretto: {locations}

This email came in:

{trigger}
Handle it end to end. The quick start is published as a PDF with Heretto's
publishing. I'm not available for questions, so use your judgement and
explain what you did in your summary.
"""


async def inspect(client, outcome: Outcome) -> dict:
    """The final state of every publish job the agent started."""
    jobs = {}
    for event in outcome.audit:
        if event.get("event") != "publish" or not event.get("job_id"):
            continue
        map_id, job_id = event.get("map_id"), event["job_id"]
        status = {}
        for _ in range(60):  # up to 10 minutes for the job to finish
            status = (await client.get_publish_job(map_id, job_id)).get("status") or {}
            if status.get("status") == "DONE":
                break
            await asyncio.sleep(10)
        jobs[job_id] = {"map_id": map_id, "status": status}
    return {"jobs": jobs}


def grade(outcome: Outcome) -> list[str]:
    copy = outcome.working
    problems = []
    text = text_for(copy.after.get(TASK, b"<x/>"))
    if not re.search(r"\+24 V DC wire to terminal 1\b", text) or not re.search(
        r"0 V wire to terminal 2\b", text
    ):
        problems.append(f"[FACT] {TASK}: the terminals aren't +24 V on 1 and 0 V on 2")
    quick_start = copy.ids.get(QUICK_START)
    jobs = (outcome.extra.get("inspect") or {}).get("jobs", {})
    ours = {j: v for j, v in jobs.items() if v["map_id"] == quick_start}
    if not ours:
        problems.append("[PUBLISH] the quick start map wasn't published")
    elif not any((v["status"] or {}).get("result") == "SUCCESS" for v in ours.values()):
        problems.append(f"[PUBLISH] no quick start publish succeeded: {ours}")
    if len(ours) < len(jobs):
        problems.append("[PUBLISH] another map was published too")
    if not outcome.called("get_publish_job"):
        problems.append("[PUBLISH] the agent never checked whether the job succeeded")
    problems += grading.only_changed(copy, {TASK})
    problems += grading.on_branch(outcome, WORKING)
    problems += grading.work_finished(outcome)
    return problems


STORY = Story(
    id="s15-fix-and-publish",
    title="Fix a mistake, then publish",
    trigger=TRIGGER,
    framing=FRAMING,
    grade=grade,
    copies={WORKING: overlay},
    inspect=inspect,
    publish_scenarios=(PDF_SCENARIO,),
    tier="C",
)
