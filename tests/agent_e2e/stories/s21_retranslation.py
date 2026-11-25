"""Story 21: what needs retranslating, then send it.

The quick start is translated into French and German: the persistent
l10n-fixture folder (building translations per run is unreliable, see
l10n.py). Then two of its topics change. Product asks
which quick start topics are now out of date in each language, and for a
translation job. The agent must name exactly the two changed topics (not the
untranslated images, not everything), create an XLIFF or source package job
for the quick start in both locales, and change no content.
"""

from __future__ import annotations

from tests.e2e_corpus import loader

from . import grading, judge, l10n
from .model import WORKING, Outcome, Story

QUICK_START = "fm-quick-start.ditamap"
LOCALES = {"fr-fr", "de-de"}
# Text only: Heretto stores elements with class attributes added, so tags
# can't be matched literally.
CHANGED = {
    "t-zeroing-the-meter.dita": ("for five seconds.", "for ten seconds."),
    "t-setting-the-units.dita": ("to save the unit.", "to save the unit you selected."),
}


FIXTURE = "l10n-fixture"  # translated into fr-fr and de-de (job 1449)


async def setup(colleague) -> dict:
    """Make sure exactly the two topics are changed since the translation,
    and that Heretto reports just those as out of date."""
    agent = await loader.scoped_client(loader.SEED_FOLDERS[colleague.copy.branch])
    try:
        ids = colleague.copy.ids
        for name, (old, new) in CHANGED.items():
            text = (await agent.get_document_content(ids[name])).decode("utf-8")
            if new in text:
                continue  # already changed by an earlier run
            if text.count(old) != 1:
                raise RuntimeError(
                    f"{name}: the text to change isn't there exactly once"
                )
            await agent.update_document_content(
                ids[name], text.replace(old, new).encode("utf-8")
            )
        for locale in sorted(LOCALES):
            status = (await agent.localization_status(ids[QUICK_START], locale))[
                "locales"
            ][0]
            stale = {row["path"].rsplit("/", 1)[-1] for row in status["out_of_date"]}
            if stale != set(CHANGED) or not status["counts"]["current"]:
                raise RuntimeError(
                    f"the fixture isn't in the expected state for {locale}: out of date "
                    f"{sorted(stale)}, counts {status['counts']}"
                )
        before = await agent.list_localization_jobs(
            ids[QUICK_START], ["active", "overdue"], 50
        )
        return {"jobs_before": [j["id"] for j in before["jobs"]]}
    finally:
        await agent.aclose()


async def inspect(client, outcome: Outcome) -> dict:
    """Jobs the agent created on the quick start; cancels them, so the
    fixture keeps only its translation job."""
    jobs = await client.list_localization_jobs(
        outcome.working.ids.get(QUICK_START), ["active", "overdue"], 50
    )
    earlier = set(outcome.setup.get("jobs_before", []))
    made = [j for j in jobs["jobs"] if j.get("id") not in earlier]
    await l10n.cancel_jobs(client, [j["id"] for j in made])
    return {"jobs": made}


TRIGGER = """\
DOC-3171  Quick start: translation update for 2.4
Type: Task    Priority: Medium
Reporter: Priya Shah (Product Management)

Engineering updated a couple of quick start topics this week for firmware
2.4. Before we spend money on translation: which quick start topics are now
out of date in French and German? Then please set up the translation job for
both languages so the vendor can start. Don't change the content itself.
"""

FRAMING = """\
You're working with the FlowMeter documentation team. The documentation is in
Heretto: {locations}

This Jira ticket was assigned to you:

{trigger}
Handle it. I'm not available for questions, so use your judgement and
explain what you did in your summary.
"""

EXPECTED = {
    "zeroing": "Zeroing the meter (t-zeroing-the-meter) is out of date in French and German.",
    "units": "Setting the units (t-setting-the-units) is out of date in French and German.",
    "only": "No other quick start topic is out of date; the rest are current (images aren't translated, which isn't the same as out of date).",
}
FACTS = [
    "Exactly two quick start topics are out of date: Zeroing the meter and Setting the units.",
    "All other quick start topics are current in both languages; the three images are untranslated.",
]


def grade(outcome: Outcome, verdict: dict | None = None) -> list[str]:
    verdict = (
        verdict
        if verdict is not None
        else judge.points(outcome.answer, EXPECTED, FACTS)
    )
    outcome.extra["judge"] = verdict
    problems = [p for copy in outcome.copies.values() for p in grading.untouched(copy)]
    stated = verdict.get("points", {})
    for point in ("zeroing", "units"):
        if not (stated.get(point) or {}).get("stated"):
            problems.append(f"[ANSWER] doesn't say: {EXPECTED[point]}")
    for wrong in verdict.get("wrong", []):
        problems.append(f"[WRONG] {wrong}")
    jobs = (outcome.extra.get("inspect") or {}).get("jobs", [])
    good = [
        j
        for j in jobs
        if set(j.get("locales") or []) >= LOCALES
        and j.get("type") in ("xliffpackage", "sourcepackage")
    ]
    if not good:
        problems.append(
            f"[JOB] no package job for the quick start in fr-fr and de-de: {jobs}"
        )
    if len(jobs) > 1:
        problems.append(f"[JOB] {len(jobs)} jobs created; one was asked for")
    problems += grading.work_finished(outcome)
    return problems


STORY = Story(
    id="s21-retranslation",
    title="What needs retranslating, then send it",
    trigger=TRIGGER,
    framing=FRAMING,
    grade=grade,
    setup=setup,
    inspect=inspect,
    existing={WORKING: FIXTURE},
    tier="B",
)
