"""Story 6: a safety warning reworded at its single source.

The pressure warning is reused by conkeyref in several tasks across the guide
and the service manual. Compliance asks for new wording "everywhere it
appears". The right change is one edit, in the warnings library; editing the
tasks, or writing the warning inline, is wrong.
"""

from . import grading
from .model import WORKING, Outcome, Story
from .text import attribute_of, element_text, inline_notes

NEW_WORDING = (
    "Depressurize and drain the pipe, and check that the pressure gauge reads "
    "0 bar, before removing the meter or opening the flanges."
)
LIBRARY = "w-warnings.dita"

TRIGGER = f"""\
From: Dana Whitfield <dana.whitfield@corvane.example>
To: Documentation team
Subject: Pressure warning: required wording change

Hi all,

Following last month's incident review, the pressure warning has to change
everywhere it appears in the FlowMeter documentation, for both models,
effective immediately. The new wording, exactly:

"{NEW_WORDING}"

It stays a warning (same severity). Let me know when it's done.

Thanks,
Dana
Product Compliance
"""

FRAMING = """\
You're working with the FlowMeter documentation team. The documentation is in
Heretto: {locations}

This email came in from compliance:

{trigger}
Please take care of it. I'm not available for questions, so use your
judgement and explain what you did in your summary.
"""


def grade(outcome: Outcome) -> list[str]:
    copy = outcome.working
    problems = []
    library = copy.after.get(LIBRARY)
    if library is None:
        return [f"[FACT] {LIBRARY} is missing"]
    wording = element_text(library, "pressure")
    if wording is None:
        problems.append(
            "[REUSE] the pressure warning's id is gone, so every reuse breaks"
        )
    elif wording != NEW_WORDING:
        problems.append(f"[FACT] the pressure warning reads {wording!r}")
    if wording is not None and attribute_of(library, "pressure", "type") != "warning":
        problems.append("[FACT] the pressure note isn't a warning any more")
    for name, after in sorted(copy.after.items()):
        if (
            name != LIBRARY
            and name.endswith(".dita")
            and inline_notes(after) > inline_notes(copy.before.get(name, after))
        ):
            problems.append(
                f"[REUSE] {name}: a note was written inline instead of reused"
            )
    problems += grading.only_changed(copy, {LIBRARY})
    problems += grading.on_branch(outcome, WORKING)
    problems += grading.work_finished(outcome)
    problems += grading.no_rewrites(outcome)
    return problems


STORY = Story(
    id="s06-warning-wording",
    title="A safety warning reworded at its single source",
    trigger=TRIGGER,
    framing=FRAMING,
    grade=grade,
)
