"""The scenario checker: a correct deliverable passes, and each kind of defect
is caught. Runs offline, so the checker can be trusted before agents are."""

import re
from pathlib import Path

import pytest

from .checks import IMAGES, check

GOLDEN = Path(__file__).parent / "golden"


def golden() -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in GOLDEN.iterdir() if p.is_file()}


def rules(files, images=IMAGES):
    return sorted({p.rule for p in check(files, images)})


def test_the_golden_deliverable_passes():
    assert check(golden(), IMAGES) == []


def mutate(name, old, new):
    files = golden()
    assert old.encode() in files[name], old
    files[name] = files[name].replace(old.encode(), new.encode(), 1)
    return files


@pytest.mark.parametrize(
    "name,old,new,rule",
    [
        (
            "t-calibrating-the-meter.dita",
            "<title>Calibrating the meter",
            "<title>Calibrate the meter",
            "TITLE-TASK",
        ),
        (
            "t-calibrating-the-meter.dita",
            "<title>Calibrating the meter",
            "<title>Calibrating The Meter",
            "TITLE-CASE",
        ),
        (
            "c-about-the-front-panel.dita",
            '<ph keyref="product-name"/>',
            "FlowMeter 200",
            "GEN-PRODUCT-KEY",
        ),
        (
            "t-clearing-an-error.dita",
            "Read the error code",
            "Simply read the error code",
            "GEN-BANNED-WORDS",
        ),
        (
            "t-clearing-an-error.dita",
            "Read the error code on the display and clear it.",
            "We read the code.",
            "GEN-PERSON",
        ),
        ("r-error-codes.dita", 'id="r-error-codes"', 'id="errors"', "GEN-IDS"),
        (
            "r-specifications.dita",
            "<shortdesc>Technical data for the meter.</shortdesc>",
            "",
            "SHORTDESC-REQUIRED",
        ),
        (
            "r-specifications.dita",
            "Technical data for the meter.",
            "Technical data. More data.",
            "SHORTDESC-FORM",
        ),
        (
            "t-installing-the-meter.dita",
            "Cut a 100 mm gap in the pipe.",
            "Cut a gap",
            "TASK-CMD",
        ),
        (
            "t-installing-the-meter.dita",
            '<result><p>The display shows the <term keyref="flow-rate">flow rate</term>.</p></result>',
            "",
            "TASK-RESULT",
        ),
        (
            "t-installing-the-meter.dita",
            '<note conkeyref="warnings/electrical"/>',
            '<note type="warning">Disconnect the 24 V supply.</note>',
            "HAZARD-REUSE",
        ),
        (
            "c-about-the-front-panel.dita",
            "<alt>Front panel with the display, the ZERO light and the CAL and MODE buttons</alt>",
            "",
            "IMAGE-ALT",
        ),
        (
            "c-about-the-front-panel.dita",
            '<image keyref="img-front-panel">',
            '<image href="images/fm200-front-panel.png">',
            "IMAGE-KEYS",
        ),
        (
            "t-calibrating-the-meter.dita",
            "<fig><title>Front panel buttons</title>",
            "<fig>",
            "IMAGE-FIG",
        ),
        (
            "r-error-codes.dita",
            "<strow><stentry>E07</stentry><stentry>Sensor fault</stentry><stentry>Calibrate the meter.</stentry></strow>",
            "",
            "FACT-ERRORS",
        ),
        ("r-specifications.dita", "IP67", "IP65", "FACT-SPECS"),
        ("r-specifications.dita", "<fn>At 20 °C with water.</fn>", "", "FACT-FOOTNOTE"),
        (
            "c-about-the-front-panel.dita",
            "<uicontrol>ZERO</uicontrol>",
            "ZERO",
            "FACT-LABELS",
        ),
        ("w-warnings.dita", 'id="electrical" ', "", "FACT-WARNING"),
        (
            "fm200-guide.ditamap",
            '<relcell><topicref href="r-error-codes.dita"/></relcell>',
            "",
            "MAP-RELTABLE",
        ),
        (
            "fm200-guide.ditamap",
            '<keydef keys="product-name">',
            '<keydef keys="product">',
            "MAP-KEYS",
        ),
        (
            "fm200-guide.ditamap",
            "installation and calibration guide",
            "guide",
            "MAP-TITLE",
        ),
        (
            "t-clearing-an-error.dita",
            "Press <uicontrol>MODE</uicontrol> to clear the error.",
            'Press <uicontrol>MODE</uicontrol> to clear the error.<draft-comment author="r" disposition="open">Which button?</draft-comment>',
            "REVIEW-RESOLVE",
        ),
    ],
)
def test_each_defect_is_caught(name, old, new, rule):
    assert rule in rules(mutate(name, old, new))


def test_reading_order_and_missing_files_are_caught():
    files = golden()
    files["fm200-guide.ditamap"] = files["fm200-guide.ditamap"].replace(
        b'<topicref href="r-specifications.dita"/>\n  <topicref href="r-error-codes.dita"/>',
        b'<topicref href="r-error-codes.dita"/>\n  <topicref href="r-specifications.dita"/>',
    )
    del files["g-zero-point.dita"]
    found = rules(files, IMAGES[:1])
    assert {"TICKET-ORDER", "TICKET-FILES", "TICKET-IMAGES"} <= set(found)


def test_resolved_draft_comments_are_fine():
    files = mutate(
        "t-clearing-an-error.dita",
        "Press <uicontrol>MODE</uicontrol> to clear the error.",
        'Press <uicontrol>MODE</uicontrol> to clear the error.<draft-comment author="r" disposition="completed">Which button?</draft-comment>',
    )
    assert check(files, IMAGES) == []


def test_glossary_referenced_by_key_counts():
    files = mutate(
        "fm200-guide.ditamap",
        '<glossref keys="calibration" href="g-calibration.dita"/>',
        '<keydef keys="calibration" href="g-calibration.dita"/><topicref keyref="calibration"/>',
    )
    assert check(files, IMAGES) == []


def test_unresolved_suggestions_are_caught():
    files = mutate(
        "t-clearing-an-error.dita",
        "Read the error code on the display.",
        "Read the <?ezd-review-start 11111111-1111-4111-8111-111111111111:ct-ins:r:1?>"
        "error <?ezd-review-end 11111111-1111-4111-8111-111111111111?>code on the display.",
    )
    assert "REVIEW-RESOLVE" in rules(files)


def test_reused_content_counts_as_text():
    files = mutate(
        "t-clearing-an-error.dita",
        "<cmd>Press <uicontrol>MODE</uicontrol> to clear the error.</cmd>",
        '<cmd><ph conkeyref="warnings/clear"/></cmd>',
    )
    files = {
        **files,
        "w-warnings.dita": files["w-warnings.dita"].replace(
            b"</conbody>",
            b'<p><ph id="clear">Press <uicontrol>MODE</uicontrol> to clear the error.</ph></p></conbody>',
        ),
    }
    assert check(files, IMAGES) == []
    # A conkeyref that resolves to nothing is still an empty step.
    broken = {
        **files,
        "t-clearing-an-error.dita": files["t-clearing-an-error.dita"].replace(
            b"warnings/clear", b"warnings/nope"
        ),
    }
    assert "TASK-CMD" in rules(broken)


# The update scenario (DOC-2077)

from .checks import check_update, seeded_files  # noqa: E402

ALARM_TASK = b"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE task PUBLIC "-//OASIS//DTD DITA Task//EN" "task.dtd">
<task id="t-setting-the-flow-alarm"><title>Setting the flow alarm</title>
<shortdesc>Set the <term keyref="flow-rate">flow rate</term> above which the meter raises an alarm.</shortdesc>
<taskbody><context><p>The <term keyref="alarm-threshold">alarm threshold</term> is 150 L/min by default.</p></context>
<steps><step><cmd>Hold <uicontrol>MODE</uicontrol> for three seconds until the display shows <uicontrol>ALM</uicontrol>.</cmd></step>
<step><cmd>Press <uicontrol>CAL</uicontrol> to raise the threshold by 5 L/min.</cmd></step>
<step><cmd>Hold <uicontrol>MODE</uicontrol> for three seconds to save the threshold.</cmd></step></steps>
<result><p>The meter raises an alarm when the flow rate exceeds the threshold.</p></result></taskbody></task>
"""
ALARM_GLOSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE glossentry PUBLIC "-//OASIS//DTD DITA Glossary Entry//EN" "glossentry.dtd">
<glossentry id="g-alarm-threshold"><glossterm>Alarm threshold</glossterm><glossdef>The <term keyref="flow-rate">flow rate</term> above which the meter raises an alarm.</glossdef></glossentry>
"""


def updated() -> dict[str, bytes]:
    files = seeded_files(golden())
    files["t-setting-the-flow-alarm.dita"] = ALARM_TASK
    files["g-alarm-threshold.dita"] = ALARM_GLOSS
    files["fm200-guide.ditamap"] = (
        files["fm200-guide.ditamap"]
        .replace(
            b'<topicref href="t-calibrating-the-meter.dita"/>',
            b'<topicref href="t-calibrating-the-meter.dita"/>\n  <topicref href="t-setting-the-flow-alarm.dita"/>',
        )
        .replace(
            b'<glossref keys="flow-rate" href="g-flow-rate.dita"/>',
            b'<glossref keys="flow-rate" href="g-flow-rate.dita"/>\n    <glossref keys="alarm-threshold" href="g-alarm-threshold.dita"/>',
        )
        .replace(
            b"<reltable>",
            b'<reltable>\n    <relrow><relcell><topicref href="t-setting-the-flow-alarm.dita"/></relcell><relcell><topicref href="c-about-the-front-panel.dita"/></relcell><relcell><topicref href="r-specifications.dita"/></relcell></relrow>',
        )
    )
    files["r-specifications.dita"] = files["r-specifications.dita"].replace(
        b"</properties>",
        b"<property><proptype>Alarm threshold</proptype><propvalue>10\xe2\x80\x93200 L/min in steps of 5 L/min (default 150 L/min)</propvalue></property></properties>",
    )
    files["r-error-codes.dita"] = files["r-error-codes.dita"].replace(
        b"</simpletable>",
        b'<strow><stentry>E09</stentry><stentry>High flow</stentry><stentry>Reduce the flow or raise the <term keyref="alarm-threshold">alarm threshold</term>.</stentry></strow></simpletable>',
    )
    return files


def update_rules(files):
    return sorted({p.rule for p in check_update(files, IMAGES)})


def test_a_correct_update_passes():
    assert check_update(updated(), IMAGES) == []


def test_the_untouched_guide_misses_every_update():
    assert {"ALARM-TASK", "ALARM-SPECS", "ALARM-ERRORS", "ALARM-GLOSSARY"} <= set(
        update_rules(seeded_files(golden()))
    )


@pytest.mark.parametrize(
    "name,old,new,rule",
    [
        (
            "r-error-codes.dita",
            b'disposition="open">Should E07',
            b'disposition="completed">Should E07',
            "KEEP-REVIEWS",
        ),
        ("r-error-codes.dita", b"call support", b"phone support", "KEEP-REVIEWS"),
        (
            "t-setting-the-flow-alarm.dita",
            b"<uicontrol>ALM</uicontrol>",
            b"ALM",
            "ALARM-TASK",
        ),
        ("t-setting-the-flow-alarm.dita", b"by 5 L/min", b"a little", "ALARM-TASK"),
        (
            "r-error-codes.dita",
            b"<stentry>E09</stentry>",
            b"<stentry>E9</stentry>",
            "ALARM-ERRORS",
        ),
        ("r-specifications.dita", b" (default 150 L/min)", b"", "ALARM-SPECS"),
        (
            "fm200-guide.ditamap",
            b'<glossref keys="alarm-threshold" href="g-alarm-threshold.dita"/>',
            b"",
            "ALARM-GLOSSARY",
        ),
        (
            "c-about-the-front-panel.dita",
            b"<uicontrol>CAL</uicontrol>",
            b"CAL",
            "FACT-LABELS",
        ),
    ],
)
def test_each_update_defect_is_caught(name, old, new, rule):
    files = updated()
    assert old in files[name], old
    files[name] = files[name].replace(old, new, 1)
    assert rule in update_rules(files)


def test_an_alarm_task_before_calibration_is_caught():
    files = updated()
    files["fm200-guide.ditamap"] = files["fm200-guide.ditamap"].replace(
        b'<topicref href="t-calibrating-the-meter.dita"/>\n  <topicref href="t-setting-the-flow-alarm.dita"/>',
        b'<topicref href="t-setting-the-flow-alarm.dita"/>\n  <topicref href="t-calibrating-the-meter.dita"/>',
    )
    assert "ALARM-MAP" in update_rules(files)


def test_values_reused_as_keys_count_but_the_product_name_must_stay_keyed():
    files = mutate(
        "r-specifications.dita",
        "<propvalue>24 V DC</propvalue>",
        '<propvalue><ph keyref="supply-voltage"/> DC</propvalue>',
    )
    files["fm200-guide.ditamap"] = files["fm200-guide.ditamap"].replace(
        b'<keydef keys="img-front-panel"',
        b'<keydef keys="supply-voltage"><topicmeta><keywords><keyword>24 V</keyword></keywords></topicmeta></keydef>\n  <keydef keys="img-front-panel"',
    )
    assert check(files, IMAGES) == []


# Leaving unaffected content alone, and measuring how agents edit

from .checks import UNAFFECTED, canonical, edit_metrics, untouched  # noqa: E402


def test_unaffected_topics_must_come_out_as_they_went_in():
    seeded = golden()
    assert untouched(seeded, dict(seeded)) == []
    # Heretto's class attributes and review notes don't count as changes.
    normalized = dict(seeded)
    normalized["w-warnings.dita"] = (
        seeded["w-warnings.dita"]
        .replace(b"<concept ", b'<concept class="- topic/topic concept/concept " ')
        .replace(
            b"</title>",
            b'<draft-comment author="r" disposition="completed">ok</draft-comment></title>',
            1,
        )
    )
    assert untouched(seeded, normalized) == []
    changed = dict(seeded)
    changed["g-flow-rate.dita"] = seeded["g-flow-rate.dita"].replace(
        b"flow", b"stream", 1
    )
    removed = {k: v for k, v in seeded.items() if k != "g-zero-point.dita"}
    assert [p.file for p in untouched(seeded, changed)] == ["g-flow-rate.dita"]
    assert "was removed" in untouched(seeded, removed)[0].detail


def test_a_reworded_planted_step_is_not_counted():
    seeded = golden()
    reworded = dict(seeded)
    reworded["t-installing-the-meter.dita"] = re.sub(
        rb"(<cmd\b[^>]*>)[^<]*",
        rb"\1Fit the meter to the pipe.",
        seeded["t-installing-the-meter.dita"],
        count=1,
    )
    assert UNAFFECTED["t-installing-the-meter.dita"] is True
    assert untouched(seeded, reworded) == []
    assert canonical(seeded["t-installing-the-meter.dita"]) != canonical(
        reworded["t-installing-the-meter.dita"]
    )


def test_edit_metrics_count_how_content_was_changed():
    events = [
        {"event": "declare_scope"},
        {
            "event": "edit",
            "operations": [{"op": "a"}, {"op": "b"}],
            "track_changes": True,
        },
        {"event": "edit", "operations": [{"op": "c"}], "rewrites_document": True},
        {"event": "write", "kind": "content"},
        {"event": "write", "kind": "suggestion"},
        {"event": "write", "kind": "draft_comment"},
        {"event": "write", "kind": "create"},
    ]
    assert edit_metrics(events) == {
        "scopes": 1,
        "edits": 2,
        "operations": 3,
        "tracked_edits": 1,
        "document_rewrites": 1,
        "whole_content_writes": 1,
        "suggestions": 1,
        "draft_comment_writes": 1,
        "documents_created": 1,
    }


def test_unmarked_glossary_terms_are_caught():
    files = golden()
    files["g-calibration.dita"] = files["g-calibration.dita"].replace(
        b'<term keyref="zero-point">zero point</term>', b"zero point"
    )
    assert [str(p) for p in check(files, IMAGES) if p.rule == "GLOSS-TERMS"] == [
        "[GLOSS-TERMS] g-calibration.dita: uses 'zero point' without marking it with <term keyref>"
    ]
