"""The scenario checker: a correct deliverable passes, and each kind of defect
is caught. Runs offline, so the checker can be trusted before agents are."""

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
