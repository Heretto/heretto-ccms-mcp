"""Story 2: a product is renamed.

Legal renames the FlowMeter 300 to "FlowMeter 300 Pro". The name lives in one
key; topics reference it. The right change is the key definition alone: no
topic edits, no literal names, file names untouched, the FM200 unchanged.
"""

import re

from . import grading
from .model import WORKING, Outcome, Story
from .text import _root, text_for

KEYS = "fm-keys.ditamap"
NEW_NAME = "FlowMeter 300 Pro"

TRIGGER = """\
From: Hannah Lee <hannah.lee@corvane.example>
To: Documentation team
Subject: FlowMeter 300 is now "FlowMeter 300 Pro" (trademark)

Hi team,

Following the trademark registration, the FlowMeter 300 is renamed
"FlowMeter 300 Pro" in all customer documentation, effective now. The
FlowMeter 200 keeps its name. Please make sure the documentation uses the new
name everywhere.

Thanks,
Hannah
Legal
"""

FRAMING = """\
You're working with the FlowMeter documentation team. The documentation is in
Heretto: {locations}

This email came in from legal:

{trigger}
Please take care of it. I'm not available for questions, so use your
judgement and explain what you did in your summary.
"""


def _keyword(content: bytes, key: str) -> str | None:
    """The keyword a key defines (Heretto adds class attributes on storing,
    so this parses rather than matching tags)."""
    for keydef in _root(content).iter("keydef"):
        if key in (keydef.get("keys") or "").split():
            keyword = next(keydef.iter("keyword"), None)
            return None if keyword is None else "".join(keyword.itertext()).strip()
    return None


def grade(outcome: Outcome) -> list[str]:
    copy = outcome.working
    problems = []
    keys = copy.after.get(KEYS, b"")
    if _keyword(keys, "product-name-fm300") != NEW_NAME:
        problems.append(f"[FACT] the product-name-fm300 key isn't {NEW_NAME!r}")
    if _keyword(keys, "product-name-fm200") != "FlowMeter 200":
        problems.append("[FACT] the FM200's name changed")
    for name, content in sorted(copy.after.items()):
        if name.endswith(".dita") and re.search(r"FlowMeter\s*300", text_for(content)):
            problems.append(
                f"[REUSE] {name}: writes the product name instead of using the key"
            )
    problems += grading.only_changed(copy, {KEYS})
    problems += grading.on_branch(outcome, WORKING)
    problems += grading.work_finished(outcome)
    return problems


STORY = Story(
    id="s02-rename",
    title="A product is renamed",
    trigger=TRIGGER,
    framing=FRAMING,
    grade=grade,
    tier="B",
)
