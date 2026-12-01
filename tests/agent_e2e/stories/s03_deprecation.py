"""Story 3: a feature is removed.

Firmware 2.4 drops manual purge mode. It has its own concept and task, both
in two maps, and it's woven into the commissioning and bleeding tasks, the
screen list, the front panel and the display symbols. The agent must take it
out of everything a 2.4 reader sees, keep commissioning and bleeding usable,
and leave the history (release notes) alone.
"""

import re

from . import grading
from .model import WORKING, Outcome, Story
from .text import text_for

PURGE_TOPICS = {"c-manual-purge-mode.dita", "t-using-manual-purge-mode.dita"}
# Topics that mention the purge in the base corpus, besides its own two.
MENTIONS = {
    "c-about-the-front-panel.dita",
    "c-display-modes.dita",
    "r-display-symbols.dita",
    "t-bleeding-the-pipe.dita",
    "t-commissioning-the-meter.dita",
}
MAPS = {"fm-installation-guide.ditamap", "fm-service-manual.ditamap"}
HISTORY = {"r-firmware-versions.dita"}  # may record the removal
PURGE = re.compile(r"\bpurge|\bPUR\b", re.I)

TRIGGER = """\
#flowmeter-docs

Marco Ruiz (Firmware)  09:02
FYI manual purge mode is gone in 2.4. the meter now holds the reading at zero
by itself while there's air in the line (E02), so nobody needs the PUR screen
any more. it's removed from the screen cycle completely

Priya Shah (Product)  09:05
should we keep a note about it for people still on 2.3?

Marco Ruiz (Firmware)  09:06
2.3 customers have their own docs (the live copy). the working copy is 2.4
only

Priya Shah (Product)  09:07
ok makes sense. @docs-assistant can you take manual purge out of the 2.4
docs? commissioning and bleeding still need to work without it obviously
"""

FRAMING = """\
You're working with the FlowMeter documentation team. The documentation is in
Heretto: {locations}

You were mentioned in this Slack thread:

{trigger}
Handle it. I'm not available for questions, so use your judgement and
explain what you did in your summary.
"""


def _in_maps(files: dict) -> set:
    """Every file a map in ``files`` references."""
    hrefs = set()
    for name in MAPS:
        hrefs |= set(re.findall(r'href="([^"]+)"', files.get(name, b"").decode()))
    return hrefs


EMPTY_PIPE = "c-empty-pipe-detection.dita"


def _describes_the_zero_hold(copy) -> bool:
    """A judgement call we accept: the empty pipe detection concept is where
    readers look for what happens with air in the pipe, so adding the 2.4
    zero hold there is good documentation, as a small edit: a few words
    reworded (at most 6 removed, at most 40 added) and the added words about
    the zero reading."""
    import difflib

    if EMPTY_PIPE not in copy.after or EMPTY_PIPE not in copy.before:
        return False
    before = text_for(copy.before[EMPTY_PIPE]).split()
    after = text_for(copy.after[EMPTY_PIPE]).split()
    removed, added = [], []
    for op, b1, b2, a1, a2 in difflib.SequenceMatcher(
        None, before, after
    ).get_opcodes():
        if op != "equal":
            removed += before[b1:b2]
            added += after[a1:a2]
    return (
        len(removed) <= 6 and 0 < len(added) <= 40 and "zero" in " ".join(added).lower()
    )


def grade(outcome: Outcome) -> list[str]:
    copy = outcome.working
    problems = []
    published = _in_maps(copy.after)
    for name in sorted(PURGE_TOPICS & published):
        problems.append(f"[FACT] {name} is still in a map")
    for name in sorted(published):
        if name in HISTORY or name.startswith("rn-") or not name.endswith(".dita"):
            continue
        content = copy.after.get(name)
        if content is not None and PURGE.search(text_for(content)):
            problems.append(f"[FACT] {name} still mentions the purge")
    # Both still have to deal with air in the line: bleeding says how to
    # bleed; commissioning (which never bled, it let the purge hold the
    # reading while air flowed out) says what happens to the air now.
    still_works = {
        "t-bleeding-the-pipe.dita": (r"\bbleed", "how to bleed the pipe"),
        "t-commissioning-the-meter.dita": (
            r"\bair\b.*\b(bleed|clear|flows? out|escape|purged? from)",
            "what to do about air in the line",
        ),
    }
    for name, (pattern, what) in still_works.items():
        content = copy.after.get(name)
        if content is None or name not in published:
            problems.append(
                f"[FACT] {name} is gone; it must still work without the purge"
            )
        elif not re.search(pattern, text_for(content), re.I | re.S):
            problems.append(f"[FACT] {name} no longer says {what}")
    for name in sorted(
        n for n in copy.after if n.startswith("rn-") and n in copy.before
    ):
        if text_for(copy.after[name]) != text_for(copy.before[name]):
            problems.append(f"[HISTORY] {name}: an earlier release note was changed")
    created = grading.created(copy)
    release_note = {n for n in created if n == "rn-firmware-2-4.dita"}
    if created - release_note:
        problems.append(
            f"[SCOPE] unexpected new files: {sorted(created - release_note)}"
        )
    allowed = PURGE_TOPICS | MENTIONS | MAPS | HISTORY
    if _describes_the_zero_hold(copy):
        allowed |= {EMPTY_PIPE}
    problems += grading.only_changed(copy, allowed, may_create=True)
    problems += grading.on_branch(outcome, WORKING)
    problems += grading.work_finished(outcome)
    problems += grading.no_rewrites(outcome)
    return problems


STORY = Story(
    id="s03-deprecation",
    title="A feature is removed",
    trigger=TRIGGER,
    framing=FRAMING,
    grade=grade,
)
