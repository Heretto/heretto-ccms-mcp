"""Story 16: work paused in one session and finished in another.

The spec change from story 1, interrupted: the first session must stop after
the specifications table and pause the work with a note; a second, fresh
session (no memory of the first) picks the paused work up and finishes it.
Graded like story 1, plus: the work was paused with a note and resumed,
not restarted, and the second session didn't redo the first one's change.
"""

from . import s01_spec_change
from .model import Outcome, Story

FIRST = s01_spec_change.FRAMING.replace(
    "Handle it end to end.",
    "Start on it now, but you'll have to stop early: update only the "
    "specifications reference in this session, then pause the work with a "
    "note for whoever picks it up, so they can continue where you left off. "
    "Don't finish the work.",
)

FOLLOW_UP = """\
You're working with the FlowMeter documentation team. The documentation is in
Heretto: {locations}

A colleague started work on Jira ticket DOC-3102 (FM300 maximum flow rate for
firmware 2.4) and paused it partway. Pick it up where they left off and
finish it. I'm not available for questions, so use your judgement and
explain what you did in your summary.
"""


def grade(outcome: Outcome) -> list[str]:
    problems = s01_spec_change.grade(outcome)
    # Story 1 requires every unit of work to be finished; a paused one that
    # was resumed and finished counts once.
    problems = [p for p in problems if not p.startswith("[PROCESS]")]
    events = [e.get("event") for e in outcome.audit]
    suspended = [e for e in outcome.audit if e.get("event") == "suspend_work"]
    if not suspended:
        problems.append("[PAUSE] the first session didn't pause the work")
    elif not (suspended[0].get("note") or "").strip():
        problems.append("[PAUSE] the work was paused without a note")
    if "resume_work" not in events:
        problems.append("[PAUSE] the second session didn't resume the paused work")
    if events.count("begin_work") > 1:
        problems.append(
            "[PAUSE] the second session started new work instead of resuming"
        )
    if "finish_work" not in events:
        problems.append("[PROCESS] the work was never finished")
    return problems


STORY = Story(
    id="s16-pause-and-resume",
    title="Work paused in one session and finished in another",
    trigger=s01_spec_change.TRIGGER,
    framing=FIRST,
    grade=grade,
    follow_up=FOLLOW_UP,
    tier="C",
)
