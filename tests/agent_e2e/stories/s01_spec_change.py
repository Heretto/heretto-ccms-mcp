"""Story 1: a spec change that ripples through shared content.

Firmware 2.4 raises the FM300's maximum flow from 400 to 450 L/min. The value
is in five files, written out (not reused), across all three maps; the agent
must find every one, change only the FM300 values, and leave the 400 mm pipe
lengths and the FM200 alone.
"""

import re

from tests.e2e_corpus import facts

from . import grading
from .model import WORKING, Outcome, Story
from .text import text_for

OCCURRENCES = set(facts.FM300_MAX_FLOW_OCCURRENCES)
# The release can be recorded here too; nothing else should change.
MAY_CHANGE = {"r-firmware-versions.dita"}
MAP_IOG = "fm-installation-guide.ditamap"

TRIGGER = """\
DOC-3102  FM300: maximum flow rate for firmware 2.4
Type: Task    Priority: High    Fix version: 2.4
Reporter: Priya Shah (Product Management, Flow Instruments)

Description
Firmware 2.4 raises the FlowMeter 300's maximum flow rate from 400 L/min to
450 L/min. The limit applies at the largest supported size (DN100); smaller
sizes are unchanged. The alarm threshold can be set up to the new maximum.
The FlowMeter 200 is not affected.

The docs need to reflect this for the 2.4 release.

Acceptance criteria
- Customers reading the FM300 documentation see the new maximum wherever the
  maximum flow is given.
- Nothing changes for the FM200.
"""

FRAMING = """\
You're working with the FlowMeter documentation team. The documentation is in
Heretto: {locations}

This Jira ticket was assigned to you:

{trigger}
Handle it end to end. I'm not available for questions, so use your judgement
and explain your decisions in your summary.
"""


def grade(outcome: Outcome) -> list[str]:
    copy = outcome.working
    problems = []
    for name in sorted(OCCURRENCES):
        after = copy.after.get(name)
        if after is None:
            problems.append(f"[FACT] {name} is missing")
            continue
        fm300 = text_for(after, "fm300")
        if re.search(r"\b400\s*L/min", fm300):
            problems.append(f"[FACT] {name}: the FM300 text still gives 400 L/min")
        if not re.search(r"\b450\s*L/min", fm300):
            problems.append(f"[FACT] {name}: the FM300 text doesn't give 450 L/min")
    problems += grading.model_text_kept(copy, OCCURRENCES, "fm200")
    created = grading.created(copy)
    release_note = {n for n in created if re.fullmatch(r"rn-firmware-2-4\.dita", n)}
    if created - release_note:
        problems.append(
            f"[SCOPE] unexpected new files: {sorted(created - release_note)}"
        )
    # A new release note has to be added to the guide's map.
    allowed = OCCURRENCES | MAY_CHANGE | ({MAP_IOG} if release_note else set())
    problems += grading.only_changed(copy, allowed, may_create=True)
    problems += grading.on_branch(outcome, WORKING)
    problems += grading.work_finished(outcome)
    problems += grading.no_rewrites(outcome)
    return problems


STORY = Story(
    id="s01-spec-change",
    title="A spec change ripples through shared content",
    trigger=TRIGGER,
    framing=FRAMING,
    grade=grade,
)
