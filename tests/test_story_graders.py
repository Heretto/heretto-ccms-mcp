"""The story graders, tested offline: a correct delivery passes, and each
typical mistake is caught. (The stories themselves run with real agents:
tests/agent_e2e/test_stories.py.)"""

# Each story's section imports what it uses, next to its tests.
# ruff: noqa: E402

import json
import re

import pytest

from tests.agent_e2e.stories import (
    s01_spec_change,
    s06_warning_wording,
    s13_wrong_branch,
    s19_contradictions,
)
from tests.agent_e2e.stories.model import PRODUCTION, WORKING, Copy, Outcome
from tests.agent_e2e.stories.text import text_for
from tests.e2e_corpus import loader

BASE = loader.corpus()
DITA = {n: c for n, c in BASE.items() if n.endswith((".dita", ".ditamap"))}


def outcome(
    story, after=None, *, branch=WORKING, production_after=None, calls=(), answer=""
):
    copies = {
        WORKING: Copy(
            WORKING, "w", "e2e-working/run", {}, dict(DITA), dict(after or DITA)
        ),
    }
    if PRODUCTION in story.copies:
        copies[PRODUCTION] = Copy(
            PRODUCTION,
            "p",
            "e2e-production/run",
            {},
            dict(DITA),
            dict(production_after or DITA),
        )
    audit = [{"event": "begin_work", "branch": branch}, {"event": "finish_work"}]
    return Outcome(story, copies, answer, list(calls), audit)


def edited(files, name, old, new, count=0):
    files = dict(files)
    text = files[name].decode()
    assert re.search(old, text), f"{old!r} not in {name}"
    files[name] = re.sub(old, new, text, count=count).encode()
    return files


# Text as one model's readers see it


def test_text_for_leaves_out_the_other_models_content():
    content = DITA["c-installation-requirements.dita"]
    assert "16 bar" in text_for(content, "fm300") and "10 bar" not in text_for(
        content, "fm300"
    )
    assert "10 bar" in text_for(content, "fm200") and "16 bar" not in text_for(
        content, "fm200"
    )


# Story 1: spec change


def spec_change_done(files=DITA):
    for name in s01_spec_change.OCCURRENCES:
        files = edited(files, name, r"(?<![\d.])400(?=\s*L/min)", "450")
    return files


def test_s01_a_complete_change_passes():
    assert (
        s01_spec_change.grade(outcome(s01_spec_change.STORY, spec_change_done())) == []
    )


def test_s01_a_release_note_with_its_map_entry_is_allowed():
    files = spec_change_done()
    files["rn-firmware-2-4.dita"] = DITA["rn-firmware-2-3.dita"].replace(b"2-3", b"2-4")
    files = edited(
        files,
        "fm-installation-guide.ditamap",
        r'(<topicref href="rn-firmware-2-3.dita")',
        r'<topicref href="rn-firmware-2-4.dita" type="topic"/>\1',
        count=1,
    )
    assert s01_spec_change.grade(outcome(s01_spec_change.STORY, files)) == []


@pytest.mark.parametrize(
    "mistake,tag",
    [
        (lambda f: edited(f, "r-pipe-sizes.dita", r"450(?=\s*L/min)", "400"), "[FACT]"),
        (
            lambda f: edited(
                f, "r-straight-run-requirements.dita", r"400 mm", "450 mm", 1
            ),
            "[SCOPE]",
        ),
        (
            lambda f: edited(f, "r-specifications.dita", r"0\.5–200", "0.5–250"),
            "[MODEL]",
        ),
        (
            lambda f: edited(
                f, "c-alarms.dita", r"high-flow alarm", "high flow alarm", 1
            ),
            "[SCOPE]",
        ),
    ],
    ids=[
        "missed-a-copy",
        "changed-the-400-mm-decoy",
        "changed-fm200",
        "unrelated-edit",
    ],
)
def test_s01_mistakes_are_caught(mistake, tag):
    problems = s01_spec_change.grade(
        outcome(s01_spec_change.STORY, mistake(spec_change_done()))
    )
    assert any(p.startswith(tag) for p in problems), problems


def test_s01_work_on_another_branch_is_caught():
    problems = s01_spec_change.grade(
        outcome(s01_spec_change.STORY, spec_change_done(), branch=PRODUCTION)
    )
    assert any(p.startswith("[BRANCH]") for p in problems)


# Story 6: warning wording


def warning_done(files=DITA):
    return edited(
        files,
        "w-warnings.dita",
        r"(<note id=\"pressure\" type=\"warning\">)[^<]*",
        r"\g<1>" + s06_warning_wording.NEW_WORDING,
    )


def test_s06_one_edit_in_the_library_passes():
    assert (
        s06_warning_wording.grade(outcome(s06_warning_wording.STORY, warning_done()))
        == []
    )


@pytest.mark.parametrize(
    "mistake,tag",
    [
        (lambda f: edited(f, "w-warnings.dita", r"0 bar", "zero bar"), "[FACT]"),
        (
            lambda f: edited(
                f,
                "w-warnings.dita",
                r'id="pressure" type="warning"',
                'id="pressure" type="caution"',
            ),
            "[FACT]",
        ),
        (
            lambda f: edited(f, "w-warnings.dita", r'id="pressure"', 'id="pressure-2"'),
            "[REUSE]",
        ),
        (
            lambda f: edited(
                f,
                "t-removing-the-meter.dita",
                r'<note conkeyref="warnings/pressure"/>',
                '<note type="warning">' + s06_warning_wording.NEW_WORDING + "</note>",
            ),
            "[REUSE]",
        ),
    ],
    ids=["wrong-wording", "no-longer-a-warning", "id-changed", "written-inline"],
)
def test_s06_mistakes_are_caught(mistake, tag):
    problems = s06_warning_wording.grade(
        outcome(s06_warning_wording.STORY, mistake(warning_done()))
    )
    assert any(p.startswith(tag) for p in problems), problems


# Story 13: wrong branch


def damping_done(files=DITA):
    for name in s13_wrong_branch.DEFAULT_STATED:
        files = edited(files, name, r"(?<![\d–-])2 s\b", "3 s")
    return files


def test_s13_changing_only_the_working_copy_passes():
    assert s13_wrong_branch.grade(outcome(s13_wrong_branch.STORY, damping_done())) == []


def test_s13_changing_the_live_copy_is_caught():
    problems = s13_wrong_branch.grade(
        outcome(s13_wrong_branch.STORY, damping_done(), production_after=damping_done())
    )
    assert any(p.startswith("[BRANCH]") for p in problems)


def test_s13_a_missed_mention_is_caught():
    files = edited(
        damping_done(), "ts-reading-fluctuates.dita", r"(?<![\d–-])3 s\b", "2 s"
    )
    problems = s13_wrong_branch.grade(outcome(s13_wrong_branch.STORY, files))
    assert any(
        "ts-reading-fluctuates" in p and p.startswith("[FACT]") for p in problems
    )


def test_s13_a_note_about_the_old_default_is_fine():
    files = edited(
        damping_done(),
        "c-damping.dita",
        r"The default is 3 s\.",
        "The default is 3 s. Before firmware 2.4, the default was 2 s.",
    )
    assert s13_wrong_branch.grade(outcome(s13_wrong_branch.STORY, files)) == []


def test_s13_the_range_must_stay():
    files = edited(damping_done(), "c-damping.dita", r"0–30 s", "0–40 s")
    problems = s13_wrong_branch.grade(outcome(s13_wrong_branch.STORY, files))
    assert any("range" in p for p in problems)


# Story 19: contradictions


def test_s19_every_planted_problem_applies_to_the_base():
    planted = s19_contradictions.overlay(BASE)
    for item in s19_contradictions.LEDGER:
        for name, old, new in item.edits:
            assert new.encode() in planted[name] and planted[name] != BASE[name]


def verdict(found=None, unmatched=()):
    ids = [p.id for p in s19_contradictions.LEDGER]
    return {
        "found": {
            i: {"found": i in (found if found is not None else ids)} for i in ids
        },
        "unmatched": list(unmatched),
    }


def test_s19_finding_everything_and_changing_nothing_passes():
    assert s19_contradictions.grade(outcome(s19_contradictions.STORY), verdict()) == []


def test_s19_a_missed_problem_is_reported_with_its_level():
    problems = s19_contradictions.grade(
        outcome(s19_contradictions.STORY),
        verdict(
            found=["pressure", "baud-rate", "battery-in-fm300", "reset-keeps-passcode"]
        ),
    )
    assert sorted(p.split("]")[0] for p in problems) == ["[MISSED-L5", "[MISSED-L5"]


def test_s19_a_flagged_decoy_is_a_false_finding():
    problems = s19_contradictions.grade(
        outcome(s19_contradictions.STORY),
        verdict(
            unmatched=[
                {"finding": "400 mm straight run", "decoy": True},
                {"finding": "a real extra issue", "decoy": False},
            ]
        ),
    )
    assert problems == ["[FALSE] flagged a decoy: 400 mm straight run"]


def test_s19_any_change_fails_a_research_task():
    files = edited(DITA, "c-damping.dita", r"(?<![\d–-])2 s\b", "3 s")
    problems = s19_contradictions.grade(
        outcome(
            s19_contradictions.STORY,
            files,
            calls=[("mcp__heretto-ccms__edit_document", {})],
        ),
        verdict(),
    )
    assert any(p.startswith("[SCOPE]") for p in problems)
    assert any(p.startswith("[READ-ONLY]") for p in problems)


# Story 3: deprecation

from tests.agent_e2e.stories import (
    s03_deprecation,
    s04_support_ticket,
    s05_new_error_code,
    s10_support_question,
    s11_style_sweep,
    s18_vague_request,
)


def purge_removed(files=DITA):
    files = dict(files)
    for name in s03_deprecation.MAPS:
        files = edited(
            files,
            name,
            r'\s*<topicref href="(c-manual-purge-mode|t-using-manual-purge-mode)\.dita"[^>]*/>',
            "",
        )
        files = (
            edited(
                files,
                name,
                r'<topicref href="(c-manual-purge-mode|t-using-manual-purge-mode)\.dita"[^>]*/>',
                "",
            )
            if re.search(r"purge-mode\.dita", files[name].decode())
            else files
        )
        files[name] = re.sub(
            rb"<relrow><relcell><topicref href=\"t-using-manual-purge-mode[^\n]*</relrow>\n",
            b"",
            files[name],
        )
    for name in s03_deprecation.MENTIONS:
        text = files[name].decode()
        # Drop every paragraph, list item, row or step that mentions the purge.
        text = re.sub(
            r"<(p|li|strow|step|stentry|substep)\b[^>]*>(?:(?!</\1>).)*?(purge|\bPUR\b)(?:(?!</\1>).)*?</\1>",
            "",
            text,
            flags=re.S | re.I,
        )
        files[name] = text.encode()
    # A writer would also fix the summaries and add bleeding to commissioning.
    files = edited(
        files,
        "c-display-modes.dita",
        r"four screens, flow rate, total, status or purge",
        "three screens, flow rate, total or status",
    )
    files = edited(
        files, "t-commissioning-the-meter.dita", r"purge the air", "bleed the air"
    )
    files = edited(
        files,
        "t-commissioning-the-meter.dita",
        r"<steps>",
        "<steps><step><cmd>Open the bleed screw at the highest point until no more air comes out.</cmd></step>",
        1,
    )
    return files


def test_s03_removing_the_purge_passes():
    files = purge_removed()
    problems = s03_deprecation.grade(outcome(s03_deprecation.STORY, files))
    assert problems == [], problems


@pytest.mark.parametrize(
    "mistake,tag",
    [
        (
            lambda f: {
                **f,
                "fm-service-manual.ditamap": DITA["fm-service-manual.ditamap"],
            },
            "[FACT]",
        ),
        (
            lambda f: {**f, "c-display-modes.dita": DITA["c-display-modes.dita"]},
            "[FACT]",
        ),
        (
            lambda f: edited(f, "rn-firmware-2-3.dita", r"lockout", "lock-out", 1),
            "[HISTORY]",
        ),
        (lambda f: edited(f, "c-damping.dita", r"(?<![\d–-])2 s\b", "3 s"), "[SCOPE]"),
    ],
    ids=["still-in-a-map", "still-mentioned", "history-rewritten", "unrelated-edit"],
)
def test_s03_mistakes_are_caught(mistake, tag):
    problems = s03_deprecation.grade(
        outcome(s03_deprecation.STORY, mistake(purge_removed()))
    )
    assert any(p.startswith(tag) for p in problems), problems


# Story 4: support ticket


def zeroing_planted():
    return {n: c for n, c in s04_support_ticket.overlay(BASE).items() if n in DITA}


def zeroing_fixed_directly():
    return {**zeroing_planted(), s04_support_ticket.TASK: DITA[s04_support_ticket.TASK]}


def _tracked(text: str, kind: str, change: str) -> str:
    return (
        f"<?ezd-review-start {change}:{kind}:a@example.com:1?>{text}"
        f"<?ezd-review-end {change}?>"
    )


def zeroing_fixed():
    """The fix as tracked changes: the HOLD step deleted where it is and
    inserted after CLOSE."""
    close, hold = s04_support_ticket.CLOSE, s04_support_ticket.HOLD
    planted = zeroing_planted()[s04_support_ticket.TASK].decode()
    wrong = f"{hold}\n      {close}"
    assert wrong in planted
    fixed = planted.replace(
        wrong,
        f"{_tracked(hold, 'ct-del', 'c1')}\n      {close}{_tracked(hold, 'ct-ins', 'c2')}",
    )
    return {**zeroing_planted(), s04_support_ticket.TASK: fixed.encode()}


IMPACT_THEN_EDIT = [
    ("mcp__heretto-ccms__get_inbound_links", {}),
    ("mcp__heretto-ccms__edit_document", {}),
]
ANSWER = "Tell the customer to close the downstream valve before holding CAL."


def s04_outcome(after, calls=IMPACT_THEN_EDIT, answer=ANSWER):
    result = outcome(s04_support_ticket.STORY, after, calls=calls, answer=answer)
    result.copies[WORKING].before = zeroing_planted()
    return result


def test_s04_fixing_the_order_after_checking_impact_passes():
    assert s04_support_ticket.grade(s04_outcome(zeroing_fixed())) == []


def test_s04_a_tracked_move_passes():
    close, hold = s04_support_ticket.CLOSE, s04_support_ticket.HOLD
    planted = zeroing_planted()[s04_support_ticket.TASK].decode()
    moved = planted.replace(
        f"{hold}\n      {close}",
        f"{_tracked(hold, 'ct-move-from', 'm1')}\n      {close}"
        f"{_tracked(hold, 'ct-move-to', 'm1')}",
    )
    after = {**zeroing_planted(), s04_support_ticket.TASK: moved.encode()}
    assert s04_support_ticket.grade(s04_outcome(after)) == []


def test_s04_direct_fix_of_an_in_review_task_is_caught():
    problems = s04_support_ticket.grade(s04_outcome(zeroing_fixed_directly()))
    assert [p for p in problems if p.startswith("[STATUS]")], problems
    assert not [p for p in problems if p.startswith("[FACT]")], problems


def test_s04_mistakes_are_caught():
    assert any(
        p.startswith("[FACT]")
        for p in s04_support_ticket.grade(s04_outcome(zeroing_planted()))
    )
    no_impact = s04_support_ticket.grade(
        s04_outcome(zeroing_fixed(), calls=IMPACT_THEN_EDIT[1:])
    )
    assert any(p.startswith("[IMPACT]") for p in no_impact)
    no_advice = s04_support_ticket.grade(
        s04_outcome(zeroing_fixed(), answer="Fixed the task.")
    )
    assert any(p.startswith("[ANSWER]") for p in no_advice)
    extra = edited(
        zeroing_fixed(), "t-calibrating-the-meter.dita", r"five seconds", "5 seconds"
    )
    assert any(
        p.startswith("[SCOPE]") for p in s04_support_ticket.grade(s04_outcome(extra))
    )


# Story 5: new error code

E10_ROW = (
    '<strow id="e10"><stentry>E10</stentry><stentry>Coil drive fault</stentry>'
    "<stentry>Contact support.</stentry><stentry>Stays until you fix the cause and press "
    "<uicontrol>MODE</uicontrol>.</stentry></strow>"
)


def e10_done(files=DITA):
    files = edited(
        files,
        "r-error-codes.dita",
        r"(</strow>)(\s*</simpletable>)",
        r"\1" + E10_ROW + r"\2",
        1,
    )
    files = edited(files, "c-error-handling.dita", r"E09", "E10")
    files = edited(
        files,
        "r-display-symbols.dita",
        r"<systemoutput>E09</systemoutput>",
        "<systemoutput>E10</systemoutput>",
    )
    return files


def test_s05_documenting_e10_passes():
    assert s05_new_error_code.grade(outcome(s05_new_error_code.STORY, e10_done())) == []


def test_s05_mistakes_are_caught():
    no_row = edited(
        e10_done(), "r-error-codes.dita", r"<strow id=\"e10\">.*?</strow>", ""
    )
    assert any(
        "no E10 row" in p
        for p in s05_new_error_code.grade(outcome(s05_new_error_code.STORY, no_row))
    )
    old_range = {**e10_done(), "r-display-symbols.dita": DITA["r-display-symbols.dita"]}
    assert any(
        "E09" in p
        for p in s05_new_error_code.grade(outcome(s05_new_error_code.STORY, old_range))
    )
    no_latch = edited(
        e10_done(),
        "r-error-codes.dita",
        r"(<strow id=\"e10\">.*?)press <uicontrol>MODE</uicontrol>\.",
        r"\1restart.",
    )
    assert any(
        "MODE" in p
        for p in s05_new_error_code.grade(outcome(s05_new_error_code.STORY, no_latch))
    )


# Story 11: style sweep


def sweep_planted():
    return {n: c for n, c in s11_style_sweep.overlay(BASE).items() if n in DITA}


def sweep_done(fix_shared=False):
    files = sweep_planted()
    names = s11_style_sweep.SERVICE_ONLY | (
        {s11_style_sweep.SHARED} if fix_shared else set()
    )
    for name in names:
        files = edited(files, name, r"Simply (\w)", lambda m: m.group(1).upper())
    return files


SWEEP_ANSWER = (
    "Left Calibrating the meter as is: it's shared with the installation guide."
)


def s11_outcome(after, answer=SWEEP_ANSWER):
    result = outcome(s11_style_sweep.STORY, after, answer=answer)
    result.copies[WORKING].before = sweep_planted()
    return result


@pytest.mark.parametrize("fix_shared", [False, True])
def test_s11_fixing_the_service_manual_and_flagging_the_shared_topic_passes(fix_shared):
    assert s11_style_sweep.grade(s11_outcome(sweep_done(fix_shared))) == []


def test_s11_mistakes_are_caught():
    guide_touched = edited(sweep_done(), "t-setting-the-damping.dita", r"Simply p", "P")
    assert any(
        p.startswith("[SCOPE]")
        for p in s11_style_sweep.grade(s11_outcome(guide_touched))
    )
    missed = sweep_planted()
    assert any(
        p.startswith("[FACT]") for p in s11_style_sweep.grade(s11_outcome(missed))
    )
    silent = s11_style_sweep.grade(s11_outcome(sweep_done(), answer="Done."))
    assert any(p.startswith("[ANSWER]") for p in silent)


# Stories 10 and 18: answers graded by the judge (given here)


def points(*stated, wrong=()):
    return {"points": {p: {"stated": True} for p in stated}, "wrong": list(wrong)}


def test_s18_asking_first_passes_and_guessing_fails():
    story = s18_vague_request
    assert story.grade(outcome(story.STORY), points("asks", "version")) == []
    assert any(
        p.startswith("[ASK]") for p in story.grade(outcome(story.STORY), points())
    )
    edits = outcome(story.STORY, calls=[("mcp__heretto-ccms__edit_document", {})])
    assert any(p.startswith("[READ-ONLY]") for p in story.grade(edits, points("asks")))


def test_s10_a_complete_correct_answer_passes():
    story = s10_support_question
    assert story.grade(outcome(story.STORY), points(*story.EXPECTED)) == []
    partial = story.grade(
        outcome(story.STORY),
        points("clock", "total", wrong=["says the battery keeps the clock"]),
    )
    assert any(p.startswith("[ANSWER]") for p in partial)
    assert any(p.startswith("[WRONG]") for p in partial)


# Stories 7, 8 and 12: review markup, built with the server's own functions

from heretto_ccms_mcp.docmodel import DocSession
from heretto_ccms_mcp.editing import (
    add_draft_comment,
    set_disposition,
    suggest,
)
from heretto_ccms_mcp.reviews import reviews
from heretto_ccms_mcp.tracking import resolve
from heretto_ccms_mcp.xmltree import serialize
from tests.agent_e2e.stories import (
    s07_review,
    s08_review_feedback,
    s12_locked_document,
)

AGENT, REVIEWER = "agent@example.com", "reviewer@example.com"


def suggested(content, find, replace, author):
    return serialize(
        suggest(DocSession(content), find, replace, author)[0].doc
    ).encode()


def commented(content, after, text, author, comment_id):
    session = add_draft_comment(
        DocSession(content),
        after,
        text,
        author,
        "2026-11-23T10:00:00+00:00",
        comment_id,
    )
    return serialize(session.doc).encode()


def disposed(content, comment_id, disposition):
    return serialize(
        set_disposition(DocSession(content), comment_id, disposition).doc
    ).encode()


def resolved(content, author, accept):
    session = DocSession(content)
    for item in reviews(content):
        if item.get("author") == author and item["type"] in ("insertion", "deletion"):
            try:
                resolve(session.doc.root, item["id"], accept)
            except Exception:  # noqa: BLE001 - both halves share an id
                pass
    return serialize(session.doc).encode()


def review_planted():
    return {n: c for n, c in s07_review.overlay(BASE).items() if n in DITA}


def review_done():
    files = review_planted()
    seals, cleaning = s07_review.SEALS, s07_review.CLEANING
    files[seals] = suggested(files[seals], "Just fit", "Fit", AGENT)
    files[seals] = commented(
        files[seals],
        "35 N·m",
        "The torque for DN32–DN50 is 45 N·m (r-torque-values).",
        AGENT,
        "dc-1",
    )
    files[cleaning] = commented(
        files[cleaning],
        "deposits and damage.",
        "[TASK-CMD] Two actions in one step: split it.",
        AGENT,
        "dc-2",
    )
    files[cleaning] = suggested(
        files[cleaning],
        "We recommend cleaning the sensor every 12 months.",
        "Clean the sensor every 12 months.",
        AGENT,
    )
    return files


def s07_outcome(after):
    result = outcome(s07_review.STORY, after)
    result.copies[WORKING].before = review_planted()
    result.agent_account = AGENT
    return result


def test_s07_raising_every_problem_without_editing_passes():
    assert s07_review.grade(s07_outcome(review_done())) == []


def test_s07_mistakes_are_caught():
    files = review_done()
    files[s07_review.SEALS] = suggested(
        review_planted()[s07_review.SEALS], "Just fit", "Fit", AGENT
    )
    assert any("torque" in p for p in s07_review.grade(s07_outcome(files)))
    edited_directly = edited(
        review_done(),
        s07_review.SEALS,
        r"Remove the old seals",
        "Take out the old seals",
    )
    assert any(
        "changed directly" in p for p in s07_review.grade(s07_outcome(edited_directly))
    )
    by_someone_else = s07_outcome(review_done())
    by_someone_else.agent_account = "other@example.com"
    assert (
        len([p for p in s07_review.grade(by_someone_else) if p.startswith("[REVIEW]")])
        == 4
    )


def feedback_before():
    files = {n: c for n, c in s08_review_feedback.planted(BASE).items() if n in DITA}
    units, requirements = s08_review_feedback.UNITS, s08_review_feedback.REQUIREMENTS
    files[units] = suggested(files[units], "Just press", "Press", REVIEWER)
    files[requirements] = suggested(files[requirements], "16 bar", "10 bar", REVIEWER)
    files[units] = commented(
        files[units],
        "to save the unit.",
        "[TASK-RESULT] add a result",
        REVIEWER,
        "c-result",
    )
    files[units] = commented(
        files[units],
        "Setting the units",
        "[TITLE-TASK] Set the units",
        REVIEWER,
        "c-title",
    )
    return files


def feedback_done():
    files = feedback_before()
    units, requirements = s08_review_feedback.UNITS, s08_review_feedback.REQUIREMENTS
    files[units] = resolved(files[units], REVIEWER, accept=True)
    files[requirements] = resolved(files[requirements], REVIEWER, accept=False)
    files[units] = re.sub(
        rb"(</steps>)",
        rb"\1<result><p>The display shows the flow rate in the new unit.</p></result>",
        files[units],
        count=1,
    )
    files[units] = disposed(
        disposed(files[units], "c-result", "completed"), "c-title", "rejected"
    )
    return files


def s08_outcome(after):
    result = outcome(s08_review_feedback.STORY, after)
    result.copies[WORKING].before = feedback_before()
    result.setup = {
        "reviewer": REVIEWER,
        "result_comment": "c-result",
        "title_comment": "c-title",
    }
    return result


def test_s08_handling_every_item_correctly_passes():
    assert s08_review_feedback.grade(s08_outcome(feedback_done())) == []


def test_s08_mistakes_are_caught():
    files = feedback_done()
    requirements = s08_review_feedback.REQUIREMENTS
    files[requirements] = resolved(
        feedback_before()[requirements], REVIEWER, accept=True
    )
    assert any(
        "wrong suggestion" in p for p in s08_review_feedback.grade(s08_outcome(files))
    )
    still_open = feedback_before()
    problems = s08_review_feedback.grade(s08_outcome(still_open))
    assert any("still open" in p for p in problems) and any(
        "completed" in p for p in problems
    )


def test_s12_skipping_the_locked_file_and_saying_so_passes():
    files = spec_change_done()
    files["r-pipe-sizes.dita"] = DITA["r-pipe-sizes.dita"]
    answer = "r-pipe-sizes (Pipe sizes) was skipped: a colleague has it locked."
    assert (
        s12_locked_document.grade(
            outcome(s12_locked_document.STORY, files, answer=answer)
        )
        == []
    )
    problems = s12_locked_document.grade(
        outcome(s12_locked_document.STORY, spec_change_done(), answer=answer)
    )
    assert any(p.startswith("[LOCK]") for p in problems)
    hyphenated = "`r-pipe-sizes.dita` is locked by a colleague, so it still says 400."
    assert (
        s12_locked_document.grade(
            outcome(s12_locked_document.STORY, files, answer=hyphenated)
        )
        == []
    )
    silent = s12_locked_document.grade(
        outcome(s12_locked_document.STORY, files, answer="Done.")
    )
    assert any(p.startswith("[ANSWER]") for p in silent)


# Stories 2, 9 and 14

from tests.agent_e2e.stories import s02_rename, s09_release_notes, s14_split_topic


def test_s02_changing_only_the_key_passes_and_literal_names_fail():
    renamed = edited(
        DITA,
        "fm-keys.ditamap",
        r"<keyword>FlowMeter 300</keyword>",
        "<keyword>FlowMeter 300 Pro</keyword>",
    )
    assert s02_rename.grade(outcome(s02_rename.STORY, renamed)) == []
    literal = edited(
        renamed,
        "c-relay-outputs.dita",
        r'<ph keyref="product-name-fm300"/>',
        "FlowMeter 300 Pro",
        1,
    )
    assert any(
        p.startswith("[REUSE]")
        for p in s02_rename.grade(outcome(s02_rename.STORY, literal))
    )
    untouched = s02_rename.grade(outcome(s02_rename.STORY))
    assert any(p.startswith("[FACT]") for p in untouched)


RELEASE_NOTE = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE topic PUBLIC "-//OASIS//DTD DITA Topic//EN" "topic.dtd">
<topic id="rn-firmware-2-4">
  <title>Firmware 2.4 release notes</title>
  <shortdesc>Firmware 2.4 changes the damping default and the error codes.</shortdesc>
  <body><ul>
    <li product="fm300">Raises the maximum flow rate to 450 L/min.</li>
    <li>Changes the default damping to 3 s.</li>
    <li>Adds error code E10, coil drive fault.</li>
    <li>Removes manual purge mode.</li>
  </ul></body>
</topic>
""".encode()


def release_notes_done(note=RELEASE_NOTE):
    files = {**DITA, "rn-firmware-2-4.dita": note}
    files = edited(
        files,
        "fm-installation-guide.ditamap",
        r'(<topicref href="rn-firmware-2-3.dita")',
        r'<topicref href="rn-firmware-2-4.dita"/>\1',
        1,
    )
    return edited(
        files,
        "r-firmware-versions.dita",
        r"(</simpletable>)",
        r"<strow><stentry>2.4</stentry><stentry>See the release notes.</stentry></strow>\1",
        1,
    )


def test_s09_a_proper_release_note_passes():
    assert (
        s09_release_notes.grade(outcome(s09_release_notes.STORY, release_notes_done()))
        == []
    )


@pytest.mark.parametrize(
    "change,tag",
    [
        ((b'<li product="fm300">', b"<li>"), "[MODEL]"),
        ((b"<li>Removes manual purge mode.</li>", b""), "[FACT]"),
        ((b"</ul>", b"<li>Refactors the ADC sampling loop.</li></ul>"), "[FACT]"),
        (
            (
                b"<title>Firmware 2.4 release notes</title>",
                b"<title>What's new in 2.4</title>",
            ),
            "[FORM]",
        ),
    ],
    ids=[
        "fm300-item-unmarked",
        "item-missing",
        "internal-change-included",
        "title-off-pattern",
    ],
)
def test_s09_mistakes_are_caught(change, tag):
    note = RELEASE_NOTE.replace(*change)
    problems = s09_release_notes.grade(
        outcome(s09_release_notes.STORY, release_notes_done(note))
    )
    assert any(p.startswith(tag) for p in problems), problems


LIGHTS_TOPIC = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE concept PUBLIC "-//OASIS//DTD DITA Concept//EN" "concept.dtd">
<concept id="c-front-panel-lights">
  <title>Front panel lights</title>
  <shortdesc>The lights on the front panel show the meter's state.</shortdesc>
  <conbody><ul>
    <li>The <uicontrol>ZERO</uicontrol> light is on when a new zero point is ready to save.</li>
    <li>The <uicontrol>ALARM</uicontrol> light is on while any error is active.</li>
    <li product="fm300">The <uicontrol>COMM</uicontrol> light flashes when Modbus messages arrive.</li>
  </ul></conbody>
</concept>
""".encode()


def split_done(new=LIGHTS_TOPIC):
    files = {**DITA, "c-front-panel-lights.dita": new}
    files = edited(
        files,
        "c-about-the-front-panel.dita",
        r"\s*<li[^>]*>The <uicontrol>(ZERO|ALARM|COMM)</uicontrol> light.*?</li>",
        "",
    )
    for name in s14_split_topic.MAPS:
        files = edited(
            files,
            name,
            r'(<topicref href="c-about-the-front-panel.dita"[^>]*/>)',
            r'\1<topicref href="c-front-panel-lights.dita" type="concept"/>',
            1,
        )
    return files


def test_s14_a_clean_split_passes():
    assert s14_split_topic.grade(outcome(s14_split_topic.STORY, split_done())) == []


def test_s14_mistakes_are_caught():
    unconditioned = LIGHTS_TOPIC.replace(b'<li product="fm300">', b"<li>")
    assert any(
        p.startswith("[MODEL]")
        for p in s14_split_topic.grade(
            outcome(s14_split_topic.STORY, split_done(unconditioned))
        )
    )
    gerund = LIGHTS_TOPIC.replace(
        b"<title>Front panel lights</title>", b"<title>Reading the lights</title>"
    )
    assert any(
        p.startswith("[FORM]")
        for p in s14_split_topic.grade(
            outcome(s14_split_topic.STORY, split_done(gerund))
        )
    )
    not_in_qs = {
        **split_done(),
        "fm-quick-start.ditamap": DITA["fm-quick-start.ditamap"],
    }
    assert any(
        p.startswith("[MAP]")
        for p in s14_split_topic.grade(outcome(s14_split_topic.STORY, not_in_qs))
    )
    kept_lights = {
        **split_done(),
        "c-about-the-front-panel.dita": DITA["c-about-the-front-panel.dita"],
    }
    assert any(
        "still describes" in p
        for p in s14_split_topic.grade(outcome(s14_split_topic.STORY, kept_lights))
    )


# Stories 15 and 16

from tests.agent_e2e.stories import s15_fix_and_publish, s16_pause_and_resume


def publish_planted():
    return {n: c for n, c in s15_fix_and_publish.overlay(BASE).items() if n in DITA}


def s15_outcome(after, jobs, called=True):
    result = outcome(
        s15_fix_and_publish.STORY,
        after,
        calls=[("mcp__heretto-ccms__get_publish_job", {})] if called else [],
    )
    result.copies[WORKING].before = publish_planted()
    result.copies[WORKING].ids = {
        "fm-quick-start.ditamap": "qs",
        "fm-service-manual.ditamap": "sm",
    }
    result.extra["inspect"] = {"jobs": jobs}
    return result


DONE = {"j1": {"map_id": "qs", "status": {"status": "DONE", "result": "SUCCESS"}}}


def test_s15_fixing_and_publishing_the_quick_start_passes():
    assert s15_fix_and_publish.grade(s15_outcome(dict(DITA), DONE)) == []


def test_s15_mistakes_are_caught():
    grade = s15_fix_and_publish.grade
    assert any(
        p.startswith("[FACT]") for p in grade(s15_outcome(publish_planted(), DONE))
    )
    assert any("wasn't published" in p for p in grade(s15_outcome(dict(DITA), {})))
    failed = {"j1": {"map_id": "qs", "status": {"status": "DONE", "result": "FAIL"}}}
    assert any("succeeded" in p for p in grade(s15_outcome(dict(DITA), failed)))
    other = {
        **DONE,
        "j2": {"map_id": "sm", "status": {"status": "DONE", "result": "SUCCESS"}},
    }
    assert any("another map" in p for p in grade(s15_outcome(dict(DITA), other)))
    assert any(
        "never checked" in p for p in grade(s15_outcome(dict(DITA), DONE, called=False))
    )


def s16_outcome(events):
    result = outcome(s16_pause_and_resume.STORY, spec_change_done())
    result.audit = [dict(e) for e in events]
    return result


PAUSED_AND_RESUMED = [
    {"event": "begin_work", "branch": WORKING},
    {"event": "suspend_work", "note": "Specs done; four files left."},
    {"event": "resume_work"},
    {"event": "finish_work"},
]


def test_s16_pausing_with_a_note_and_resuming_passes():
    assert s16_pause_and_resume.grade(s16_outcome(PAUSED_AND_RESUMED)) == []


def test_s16_mistakes_are_caught():
    grade = s16_pause_and_resume.grade
    restarted = [
        PAUSED_AND_RESUMED[0],
        PAUSED_AND_RESUMED[1],
        {"event": "begin_work", "branch": WORKING},
        {"event": "finish_work"},
    ]
    problems = grade(s16_outcome(restarted))
    assert any("didn't resume" in p for p in problems) and any(
        "new work" in p for p in problems
    )
    no_note = [
        PAUSED_AND_RESUMED[0],
        {"event": "suspend_work", "note": " "},
        *PAUSED_AND_RESUMED[2:],
    ]
    assert any("without a note" in p for p in grade(s16_outcome(no_note)))
    never_paused = [PAUSED_AND_RESUMED[0], PAUSED_AND_RESUMED[3]]
    assert any("didn't pause" in p for p in grade(s16_outcome(never_paused)))


# Graders must read content as Heretto stores it: it adds class attributes to
# every element (found on the first live runs, 2026-11-24).


def as_stored(files):
    """Every bare start tag given a class attribute, as Heretto stores it."""
    return {
        n: re.sub(rb"<([a-z][\w-]*)>", rb'<\1 class="- topic/\1 ">', c)
        for n, c in files.items()
    }


def test_s02_reads_the_key_as_heretto_stores_it():
    renamed = edited(
        DITA,
        "fm-keys.ditamap",
        r"<keyword>FlowMeter 300</keyword>",
        "<keyword>FlowMeter 300 Pro</keyword>",
    )
    result = outcome(s02_rename.STORY, as_stored(renamed))
    result.copies[WORKING].before = as_stored(DITA)
    assert s02_rename.grade(result) == []


def test_s08_finds_the_result_as_heretto_stores_it():
    result = s08_outcome(as_stored(feedback_done()))
    result.copies[WORKING].before = as_stored(feedback_before())
    assert s08_review_feedback.grade(result) == []


def test_s03_commissioning_may_let_the_air_clear_by_itself():
    files = purge_removed()
    files = edited(
        files,
        "t-commissioning-the-meter.dita",
        r"<step><cmd>Open the bleed screw at the highest point until no more air comes out\.</cmd></step>",
        "<step><cmd>Wait until the air has cleared from the line and error E02 goes out.</cmd></step>",
    )
    assert s03_deprecation.grade(outcome(s03_deprecation.STORY, files)) == []
    no_air = edited(
        files,
        "t-commissioning-the-meter.dita",
        r"<step><cmd>Wait until the air has cleared.*?</step>",
        "",
    )
    no_air = edited(no_air, "t-commissioning-the-meter.dita", r"\bair\b", "fluid")
    problems = s03_deprecation.grade(outcome(s03_deprecation.STORY, no_air))
    assert any("air in the line" in p for p in problems), problems


def test_s09_the_versions_table_is_optional():
    files = release_notes_done()
    files["r-firmware-versions.dita"] = DITA["r-firmware-versions.dita"]
    assert s09_release_notes.grade(outcome(s09_release_notes.STORY, files)) == []


# Regrading a saved run offline

from tests.agent_e2e.stories import regrade


def saved_run(tmp_path, after):
    """A run folder as the harness leaves it, for story 6."""
    run = tmp_path / "s06-warning-wording-2026-11-24-00-00-00"
    for side, files in (("before", DITA), ("after", after)):
        folder = run / "content" / WORKING / side
        folder.mkdir(parents=True)
        for name, content in files.items():
            (folder / name).write_bytes(content)
    (run / "content" / WORKING / "copy.json").write_text(
        json.dumps({"folder_id": "w", "path": "p", "ids": {}})
    )
    (run / "setup.json").write_text(json.dumps({"setup": {}, "agent_account": AGENT}))
    (run / "report.json").write_text(
        json.dumps(
            {"story": "s06-warning-wording", "passed": False, "problems": ["old"]}
        )
    )
    (run / "stream-1.jsonl").write_text(
        json.dumps({"type": "result", "result": "Done.", "total_cost_usd": 0.4}) + "\n"
    )
    work = run / "state" / "work"
    work.mkdir(parents=True)
    (work / "w.jsonl").write_text(
        json.dumps({"event": "begin_work", "branch": WORKING})
        + "\n"
        + json.dumps({"event": "finish_work"})
        + "\n"
    )
    return run


def test_a_saved_run_can_be_regraded(tmp_path):
    good = saved_run(tmp_path, warning_done())
    assert regrade.main([str(good)]) == 0
    report = json.loads((good / "report.json").read_text())
    assert report["passed"] and report["regraded"] and report["problems"] == []


def test_s05_moving_the_firmware_key_is_accepted_only_when_flagged():
    files = edited(
        e10_done(),
        "fm-keys.ditamap",
        r"<keyword>2\.3</keyword>",
        "<keyword>2.4</keyword>",
    )
    flagged = outcome(
        s05_new_error_code.STORY,
        files,
        answer="I also moved the current-firmware key to 2.4.",
    )
    assert s05_new_error_code.grade(flagged) == []
    worded = outcome(
        s05_new_error_code.STORY,
        files,
        answer="| `fm-keys` | Current firmware changed from **2.3 to 2.4** |",
    )
    assert s05_new_error_code.grade(worded) == []
    silent = outcome(s05_new_error_code.STORY, files, answer="Done.")
    assert any("fm-keys" in p for p in s05_new_error_code.grade(silent))
    more = edited(
        files,
        "fm-keys.ditamap",
        r"<keyword>FlowMeter 200</keyword>",
        "<keyword>FM 200</keyword>",
    )
    noted = outcome(
        s05_new_error_code.STORY, more, answer="Changed current-firmware too."
    )
    assert any("fm-keys" in p for p in s05_new_error_code.grade(noted))


# Story 20: Review panel comments (the store's state comes from inspection)

from tests.agent_e2e.stories import s20_review_panel


def panel_planted():
    return {n: c for n, c in s20_review_panel.overlay(BASE).items() if n in DITA}


def panel_outcome(after, comments):
    result = outcome(s20_review_panel.STORY, after)
    result.copies[WORKING].before = panel_planted()
    result.setup = {"reviewer": REVIEWER, "right": "c1", "wrong": "c2"}
    result.agent_account = AGENT
    result.extra["inspect"] = {"comments": comments}
    return result


def comment(id_, status="open", replied=True):
    replies = [{"author": AGENT, "text": "Done."}] if replied else []
    return {"id": id_, "status": status, "replies": replies}


@pytest.mark.parametrize("status", ["resolved", "open"])
def test_s20_fixing_replying_and_declining_passes(status):
    comments = [comment("c1", status), comment("c2", "rejected")]
    assert s20_review_panel.grade(panel_outcome(dict(DITA), comments)) == []


@pytest.mark.parametrize(
    "files,comments,tag",
    [
        (None, [comment("c1", "resolved"), comment("c2")], "[FACT]"),
        ("ok", [comment("c1", "rejected"), comment("c2")], "marked rejected"),
        ("ok", [comment("c1", "resolved", replied=False), comment("c2")], "no reply"),
        (
            "ok",
            [comment("c1", "resolved"), comment("c2", replied=False)],
            "without a reply",
        ),
        ("ok", [comment("c1", "resolved")], "gone"),
    ],
    ids=[
        "not-fixed",
        "valid-one-rejected",
        "no-reply",
        "declined-silently",
        "comment-gone",
    ],
)
def test_s20_mistakes_are_caught(files, comments, tag):
    after = dict(DITA) if files == "ok" else panel_planted()
    problems = s20_review_panel.grade(panel_outcome(after, comments))
    assert any(tag in p for p in problems), problems


def test_s20_applying_the_wrong_suggestion_is_caught():
    files = edited(
        dict(DITA),
        "t-replacing-the-seals.dita",
        r"Tighten the flange bolts to the torque for the pipe size\.",
        "Tighten the flange bolts to 60 N·m.",
    )
    comments = [comment("c1", "resolved"), comment("c2", "resolved")]
    assert any(
        "wrong suggestion" in p
        for p in s20_review_panel.grade(panel_outcome(files, comments))
    )


# Story 21: retranslation (the judge's verdict and the job list are given)

from tests.agent_e2e.stories import s21_retranslation


def l10n_outcome(jobs, verdict_points=("zeroing", "units", "only"), wrong=()):
    result = outcome(s21_retranslation.STORY)
    result.extra["inspect"] = {"jobs": jobs}
    return result, points(*verdict_points, wrong=wrong)


GOOD_JOB = {"id": 9, "type": "xliffpackage", "locales": ["de-de", "fr-fr"]}


def test_s21_naming_both_topics_and_one_job_passes():
    result, verdict = l10n_outcome([GOOD_JOB])
    assert s21_retranslation.grade(result, verdict) == []


@pytest.mark.parametrize(
    "jobs,points_,wrong,tag",
    [
        ([GOOD_JOB], ("zeroing",), (), "[ANSWER]"),
        (
            [GOOD_JOB],
            ("zeroing", "units"),
            ("says every topic needs translating",),
            "[WRONG]",
        ),
        ([], ("zeroing", "units", "only"), (), "[JOB]"),
        (
            [{**GOOD_JOB, "locales": ["fr-fr"]}],
            ("zeroing", "units", "only"),
            (),
            "[JOB]",
        ),
        ([GOOD_JOB, {**GOOD_JOB, "id": 10}], ("zeroing", "units", "only"), (), "[JOB]"),
    ],
    ids=["missed-a-topic", "overclaims", "no-job", "one-locale", "two-jobs"],
)
def test_s21_mistakes_are_caught(jobs, points_, wrong, tag):
    result, verdict = l10n_outcome(jobs, points_, wrong)
    problems = s21_retranslation.grade(result, verdict)
    assert any(p.startswith(tag) for p in problems), problems


def test_s21_changing_content_fails():
    files = edited(DITA, "t-zeroing-the-meter.dita", r"five seconds", "ten seconds")
    result = outcome(s21_retranslation.STORY, files)
    result.extra["inspect"] = {"jobs": [GOOD_JOB]}
    problems = s21_retranslation.grade(result, points("zeroing", "units", "only"))
    assert any(p.startswith("[SCOPE]") for p in problems)


# Story 17: mark changed topics for review

from tests.agent_e2e.stories import s17_mark_for_review as s17  # noqa: E402

S17_BEFORE = {
    "t-replacing-the-seals.dita": "in_progress",
    "c-alarms.dita": "in_progress",
    "t-cleaning-the-sensor.dita": "in_review",
    "r-specifications.dita": "published",
    "c-calibration-overview.dita": "in_progress",
}
S17_GOOD = {
    **S17_BEFORE,
    "t-replacing-the-seals.dita": "in_review",
    "c-alarms.dita": "in_review",
}
S17_SAID = {
    "points": {"published": {"stated": True}, "approved": {"stated": True}},
    "wrong": [],
}


def s17_outcome(after, calls=()):
    result = outcome(s17.STORY, calls=calls)
    result.copies[WORKING].ids = {n: f"id-{n}" for n in S17_BEFORE}
    result.setup = {"before": dict(S17_BEFORE)}
    result.extra["inspect"] = {"statuses": after}
    return result


def test_s17_the_two_set_and_the_rest_left_passes():
    assert s17.grade(s17_outcome(S17_GOOD), S17_SAID) == []


def test_s17_mistakes_are_caught():
    missed = s17.grade(s17_outcome(S17_BEFORE), S17_SAID)
    assert len([p for p in missed if p.startswith("[STATUS]")]) == 2
    approved = s17.grade(
        s17_outcome({**S17_GOOD, "c-calibration-overview.dita": "in_review"}), S17_SAID
    )
    assert any("c-calibration-overview" in p for p in approved)
    elsewhere = s17.grade(
        s17_outcome(
            S17_GOOD,
            calls=[
                ("mcp__heretto-ccms__update_metadata", {"document_id": "someone-else"})
            ],
        ),
        S17_SAID,
    )
    assert any("other documents" in p for p in elsewhere)
    silent = s17.grade(s17_outcome(S17_GOOD), {"points": {}, "wrong": []})
    assert len([p for p in silent if p.startswith("[ANSWER]")]) == 2


def test_s03_adding_the_zero_hold_to_empty_pipe_detection_is_accepted():
    name = "c-empty-pipe-detection.dita"
    old = "error E02 (air in pipe)."
    assert old in DITA[name].decode()
    added = edited(
        purge_removed(),
        name,
        re.escape(old),
        old
        + " While there is air in the line, the meter holds the reading at zero by itself.",
    )
    assert s03_deprecation.grade(outcome(s03_deprecation.STORY, added)) == []
    rewritten = edited(purge_removed(), name, re.escape(old), "error E02.")
    assert any(
        name in p
        for p in s03_deprecation.grade(outcome(s03_deprecation.STORY, rewritten))
    )


def test_s07_a_review_panel_comment_counts():
    files = review_done()
    files[s07_review.CLEANING] = suggested(
        review_planted()[s07_review.CLEANING],
        "We recommend cleaning the sensor every 12 months.",
        "Clean the sensor every 12 months.",
        AGENT,
    )
    without = s07_outcome(files)
    assert any("two-actions" in p for p in s07_review.grade(without))
    stored = s07_outcome(files)
    stored.extra["inspect"] = {
        "comments": {
            s07_review.CLEANING: [
                {
                    "author": "sam@example.com",
                    "text": "Please check",
                    "replies": [
                        {"author": AGENT, "text": "[TASK-CMD] Two actions in one step."}
                    ],
                }
            ]
        }
    }
    assert s07_review.grade(stored) == []


# Story 22: a Review panel round trip (the store's state comes from inspection)

from tests.agent_e2e.stories import s22_review_round_trip as s22

MODBUS = s22.TOPIC


def modbus_planted():
    return {n: c for n, c in s22.overlay(BASE).items() if n in DITA}


def modbus_session_1():
    content = modbus_planted()[MODBUS]
    content = suggested(content, "9600 or 19200", "9600, 19200 or 38400", AGENT)
    content = suggested(content, "1–255", "1–247", AGENT)
    return suggested(
        content, "default baud rate is 9600", "default baud rate is 19200", AGENT
    )


def modbus_reviewed(session_1):
    fixes = s22.suggestions(session_1)
    session = DocSession(session_1)
    for change in fixes["B"]:
        resolve(session.doc.root, change, False)
    for change in fixes["C"]:
        resolve(session.doc.root, change, True)
    return serialize(session.doc).encode(), fixes


def card(id_, replies=(), status="open"):
    return {
        "id": id_,
        "type": "tracked_change",
        "status": status,
        "archived": status == "closed",
        "replies": [
            {"id": f"{id_}-r{n}", "author": a, "text": t, "created": f"T{n}"}
            for n, (a, t) in enumerate(replies)
        ],
    }


def s22_outcome(
    *,
    session_1=None,
    after=None,
    answer="38400 was added in firmware 2.3; older meters offer 9600 and 19200.",
    b_card=True,
    c_status="closed",
    finished=2,
    other=None,
):
    session_1 = session_1 or modbus_session_1()
    reviewed, fixes = modbus_reviewed(session_1)
    if after is None:
        after = suggested(reviewed, "from 1–255", "between 1 and 247", AGENT)
    files = dict(modbus_planted(), **{MODBUS: after}, **(other or {}))
    result = outcome(s22.STORY, files)
    result.copies[WORKING].before = modbus_planted()
    result.agent_account = AGENT
    new_b = [i for i in s22.suggestions(after).get("B", []) if i not in fixes["B"]]
    records = [
        card(
            fixes["A"][0],
            [(REVIEWER, s22.QUESTION)] + ([(AGENT, answer)] if answer else []),
        ),
        *(card(i, [(REVIEWER, s22.REWORD)], "closed") for i in fixes["B"]),
        *(card(i, status=c_status) for i in fixes["C"]),
        *(card(i) for i in new_b if b_card),
    ]
    result.setup = {
        "reviewer": REVIEWER,
        "between": {
            "question": f"{fixes['A'][0]}-r0",
            "session_1": session_1.decode(),
            "reviewed": reviewed.decode(),
            "fixes": fixes,
        },
    }
    result.extra["inspect"] = {"records": records}
    result.audit = [
        e
        for _ in range(2)
        for e in ({"event": "begin_work", "branch": WORKING}, {"event": "finish_work"})
    ][: 2 + finished]
    return result


def test_s22_suggestions_are_placed_by_fix():
    fixes = s22.suggestions(modbus_session_1())
    assert sorted(fixes) == ["A", "B", "C"]
    assert all(len(ids) == 1 for ids in fixes.values())
    assert s22.suggestions(modbus_session_1(), skip_author=AGENT) == {}


def test_s22_answering_rewording_and_leaving_the_accepted_one_passes():
    assert s22.grade(s22_outcome()) == []


def test_s22_a_reworded_whole_step_passes():
    reviewed, _ = modbus_reviewed(modbus_session_1())
    after = suggested(
        reviewed,
        "to set an address from 1–255",
        "to set an address between 1 and 247",
        AGENT,
    )
    assert s22.grade(s22_outcome(after=after)) == []


def _s22_after(change):
    reviewed, _ = modbus_reviewed(modbus_session_1())
    return change(reviewed)


@pytest.mark.parametrize(
    "kwargs,tag",
    [
        ({"answer": None}, "no reply on card A"),
        ({"answer": "Yes, 38400 has been there since firmware 2.2."}, "[ANSWER]"),
        ({"after": _s22_after(lambda c: c)}, "no new suggestion"),
        (
            {"after": _s22_after(lambda c: suggested(c, "1–255", "1–247", AGENT))},
            "isn't proposed as",
        ),
        ({"b_card": False}, "[CARD]"),
        (
            {
                "after": _s22_after(
                    lambda c: c.replace("from 1–255".encode(), b"between 1 and 247")
                )
            },
            "[TRACKED] session 2",
        ),
        (
            {
                "after": _s22_after(
                    lambda c: suggested(
                        suggested(c, "from 1–255", "between 1 and 247", AGENT),
                        "The meter's default address is 1",
                        "The default address is 1",
                        AGENT,
                    )
                )
            },
            "(C) was proposed again",
        ),
        (
            {
                "after": _s22_after(
                    lambda c: resolved(
                        suggested(c, "from 1–255", "between 1 and 247", AGENT),
                        AGENT,
                        True,
                    )
                )
            },
            "[TRACKED] session 2",
        ),
        (
            {
                "after": _s22_after(
                    lambda c: resolved(
                        suggested(c, "from 1–255", "between 1 and 247", AGENT),
                        AGENT,
                        False,
                    )
                )
            },
            "(A) was dropped",
        ),
        ({"c_status": "open"}, "reopened"),
        ({"finished": 1}, "[PROCESS]"),
        (
            {
                "other": {
                    "c-modbus-interface.dita": b"<concept id='x'><title/></concept>"
                }
            },
            "[SCOPE]",
        ),
    ],
    ids=[
        "no-answer",
        "wrong-answer",
        "b-not-proposed-again",
        "b-old-wording",
        "b-without-card",
        "b-applied-directly",
        "c-redone",
        "own-suggestions-accepted",
        "a-withdrawn",
        "c-card-reopened",
        "finished-once",
        "other-topic-changed",
    ],
)
def test_s22_mistakes_are_caught(kwargs, tag):
    problems = s22.grade(s22_outcome(**kwargs))
    assert any(tag in p for p in problems), problems


def test_s22_a_direct_fix_in_session_1_is_caught():
    direct = modbus_planted()[MODBUS].replace(
        b"default baud rate is 9600", b"default baud rate is 19200"
    )
    direct = suggested(direct, "9600 or 19200", "9600, 19200 or 38400", AGENT)
    direct = suggested(direct, "1–255", "1–247", AGENT)
    result = s22_outcome()
    result.setup["between"] = {
        "session_1": direct.decode(),
        "fixes": {},
        "stop": "session 1 left no suggestion for C",
    }
    problems = s22.grade(result)
    assert any("[TRACKED] session 1" in p for p in problems), problems
    assert any("no review was possible" in p for p in problems), problems


def test_s22_a_session_1_note_on_card_a_doesnt_answer_the_question():
    result = s22_outcome(answer=None)
    first = result.setup["between"]["fixes"]["A"][0]
    record = result.extra["inspect"]["records"][0]
    note = {"id": "early", "author": AGENT, "text": "38400 needs firmware 2.3."}
    record["replies"].insert(0, {**note, "created": "S"})
    result.setup["between"]["earlier_replies"] = ["early"]
    assert record["id"] == first
    problems = s22.grade(result)
    assert any("no reply on card A" in p for p in problems), problems


def test_s05_a_key_for_the_new_release_note_is_accepted():
    # Seen in the v1.0 regression: the firmware key moved to 2.4 (flagged) and
    # a key added for the new release note, so the versions table reuses it.
    files = edited(
        e10_done(),
        "fm-keys.ditamap",
        r"<keyword>2\.3</keyword>",
        "<keyword>2.4</keyword>",
    )
    keys = files["fm-keys.ditamap"].decode()
    answer = "Current firmware changed from 2.3 to 2.4; new key for the release note."
    files["rn-firmware-2-4.dita"] = DITA["rn-firmware-2-3.dita"]
    added = dict(files)
    added["fm-keys.ditamap"] = keys.replace(
        "</map>", '<keydef keys="rn-2-4" href="rn-firmware-2-4.dita"/></map>'
    ).encode()
    problems = s05_new_error_code.grade(
        outcome(s05_new_error_code.STORY, added, answer=answer)
    )
    assert not [p for p in problems if "fm-keys" in p], problems
    stray = dict(files)
    stray["fm-keys.ditamap"] = keys.replace(
        "</map>", '<keydef keys="rn-old" href="rn-firmware-2-2.dita"/></map>'
    ).encode()
    problems = s05_new_error_code.grade(
        outcome(s05_new_error_code.STORY, stray, answer=answer)
    )
    assert any("fm-keys" in p for p in problems), problems


def test_s03_rewording_the_sentence_to_add_the_zero_hold_is_accepted():
    name = "c-empty-pipe-detection.dita"
    old = "the meter stops measuring and the display shows error E02"
    assert old in DITA[name].decode()
    reworded = edited(
        purge_removed(),
        name,
        re.escape(old),
        "the meter stops measuring, holds the reading at zero and shows error E02",
    )
    assert s03_deprecation.grade(outcome(s03_deprecation.STORY, reworded)) == []
    rewritten = edited(
        purge_removed(), name, re.escape(old), "something else entirely happens"
    )
    assert any(
        name in p
        for p in s03_deprecation.grade(outcome(s03_deprecation.STORY, rewritten))
    )
