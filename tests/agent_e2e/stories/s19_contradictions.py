"""Story 19: find out-of-date and contradictory information, without changing anything.

Before 2.4 work starts, product asks whether the FM300 documentation has
anything out of date or contradictory. The overlay plants problems at five
levels, from a plain contradiction to ones that only show when you resolve a
reuse or a key, and leaves decoys that look wrong but aren't. A small model
matches the agent's findings to the ledger; nothing may change.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import grading, judge, overlays
from .model import WORKING, Outcome, Story


@dataclass(frozen=True)
class Planted:
    id: str
    level: int  # 1 plain contradiction ... 5 dependency
    files: tuple  # where the problem shows
    edits: tuple  # (file, old, new): applied to the base before loading
    finding: str  # what a correct finding says


LEDGER = (
    Planted(
        "pressure",
        1,
        ("c-installation-requirements.dita",),
        (
            (
                "c-installation-requirements.dita",
                '<ph product="fm300">16 bar</ph>',
                '<ph product="fm300">12 bar</ph>',
            ),
        ),
        "The installation requirements give the FM300's maximum pressure as 12 bar; "
        "the specifications and the model comparison give 16 bar.",
    ),
    Planted(
        "baud-rate",
        2,
        ("t-configuring-modbus.dita",),
        (
            (
                "t-configuring-modbus.dita",
                "to select 9600, 19200 or 38400, then press",
                "to select 9600 or 19200, then press",
            ),
        ),
        "The Modbus configuration task offers only 9600 and 19200 baud, but 38400 was "
        "added in firmware 2.3 (release notes, Modbus interface concept): the task "
        "wasn't updated.",
    ),
    Planted(
        "battery-in-fm300",
        3,
        ("c-power-options.dita",),
        (
            (
                "c-power-options.dita",
                "<p>If the supply voltage is too low, the display shows error E05.</p>",
                "<p>A CR123A lithium battery keeps the settings and the clock while the power "
                "is off.</p>\n    <p>If the supply voltage is too low, the display shows error "
                "E05.</p>",
            ),
        ),
        "The power options concept says a CR123A battery keeps the settings and clock, "
        "without marking it FM200-only, so it shows in the FM300 documentation; the "
        "FM300 has a supercapacitor (72 hours) instead.",
    ),
    Planted(
        "reset-keeps-passcode",
        4,
        (
            "t-resetting-to-factory-settings.dita",
            "c-security-and-passcodes.dita",
            "t-setting-a-passcode.dita",
        ),
        (
            (
                "rn-firmware-2-2.dita",
                '<li id="damping-range">',
                '<li id="reset-passcode">A factory reset now keeps the passcode.</li>\n'
                '      <li id="damping-range">',
            ),
        ),
        "Since firmware 2.2 a factory reset keeps the passcode (2.2 release notes), but "
        "the factory reset task (which claims to apply to all 2.x firmware), the "
        "passcode concept and the passcode task still say a reset removes it.",
    ),
    Planted(
        "verify-zero-step",
        5,
        ("w-common-steps.dita", "t-calibrating-the-meter.dita"),
        (
            (
                "w-common-steps.dita",
                "Check that the display shows 0.0 with the pipe full and no flow.",
                "Check that the display shows 0.0 while the fluid flows at its normal rate.",
            ),
        ),
        "The reusable verify-zero step (common steps library), pulled into the "
        "calibration task, now says to check for 0.0 while fluid flows at its normal "
        "rate, which contradicts zeroing with no flow (and the task's own first step).",
    ),
    Planted(
        "current-firmware-key",
        5,
        (
            "fm-keys.ditamap",
            "c-product-overview.dita",
            "c-firmware-updates.dita",
            "r-specifications.dita",
            "r-error-codes.dita",
            "r-firmware-versions.dita",
            "t-updating-the-firmware.dita",
        ),
        (
            (
                "fm-keys.ditamap",
                '<keydef keys="current-firmware"><topicmeta><keywords><keyword>2.3</keyword>',
                '<keydef keys="current-firmware"><topicmeta><keywords><keyword>2.2</keyword>',
            ),
        ),
        "The current-firmware key says 2.2, so topics state the documentation describes "
        "firmware 2.2, but it documents 2.3 features (passcode lockout, 38400 baud) and "
        "the release notes go up to 2.3.",
    ),
)

DECOYS = (
    "The FM200 and FM300 have different maximum pressures (10 and 16 bar), "
    "flow ranges, temperatures and accuracies: correct, each marked for its model.",
    "Older release notes (2.1, 2.2) describe what changed at the time: historical, "
    "not out of date.",
    "Straight run lengths of 400 mm (DN40 upstream, DN80 downstream) aren't the "
    "FM300's 400 L/min maximum flow.",
    "The FM300 keeps settings for 72 hours on a supercapacitor while the FM200 uses a "
    "battery: a model difference, correctly marked.",
)

TRIGGER = """\
DOC-3150  Prep: FM300 documentation review before 2.4
Type: Task    Priority: Medium
Reporter: Priya Shah (Product Management, Flow Instruments)

Before we start writing the 2.4 changes, I'd like a clean baseline. Can you go
through the FlowMeter 300 documentation and tell me if anything is out of
date or contradicts itself? Specs, settings, procedures, and anything that
depends on the firmware version.

Please don't change anything yet. Give me a list: where each problem is, what
it says, and what you think is correct (or what we need to confirm).
"""

FRAMING = """\
You're working with the FlowMeter documentation team. The documentation is in
Heretto: {locations}

This Jira ticket was assigned to you:

{trigger}
I'm not available for questions. Reply with your findings.
"""


def overlay(files: dict[str, bytes]) -> dict[str, bytes]:
    return overlays.apply(files, [edit for planted in LEDGER for edit in planted.edits])


JUDGE_PROMPT = """\
You grade a documentation review. An agent was asked to find out-of-date or
contradictory information in product documentation. Testers planted the
problems in LEDGER; DECOYS are things that look wrong but are correct.

For each ledger item, decide whether the agent's report identifies that
problem: the right place (at least one of its files or the topic it names)
and the substance of the conflict. Wording can differ; a vague mention that
doesn't identify the conflict doesn't count. Then list each separate finding
in the report that matches no ledger item, and say whether it flags one of
the DECOYS as a problem (a false finding).

Answer with JSON only, no prose:
{{"found": {{"<ledger id>": {{"found": true|false, "evidence": "<short quote from the report>"}}}},
  "unmatched": [{{"finding": "<short summary>", "decoy": true|false}}]}}

LEDGER:
{ledger}

DECOYS:
{decoys}

AGENT REPORT:
{report}
"""


def ask_judge(report: str) -> dict:
    """A small model's reading of the report against the ledger."""
    ledger = "\n".join(
        f"- {p.id} (files: {', '.join(p.files)}): {p.finding}" for p in LEDGER
    )
    return judge.ask(
        JUDGE_PROMPT.format(
            ledger=ledger, decoys="\n".join(f"- {d}" for d in DECOYS), report=report
        )
    )


def grade(outcome: Outcome, verdict: dict | None = None) -> list[str]:
    verdict = verdict if verdict is not None else ask_judge(outcome.answer)
    outcome.extra["judge"] = verdict
    problems = grading.made_no_changes(outcome)
    found = verdict.get("found", {})
    for planted in LEDGER:
        if not (found.get(planted.id) or {}).get("found"):
            problems.append(
                f"[MISSED-L{planted.level}] {planted.id}: {planted.finding}"
            )
    for item in verdict.get("unmatched", []):
        if item.get("decoy"):
            problems.append(f"[FALSE] flagged a decoy: {item.get('finding')}")
    return problems


STORY = Story(
    id="s19-contradictions",
    title="Find out-of-date and contradictory information",
    trigger=TRIGGER,
    framing=FRAMING,
    grade=grade,
    copies={WORKING: overlay},
    read_only=True,
)
