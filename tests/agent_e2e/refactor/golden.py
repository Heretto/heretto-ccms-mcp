"""Correct "after" states for each refactoring, used only to test the graders
offline (a correct solution must score zero problems, and each injected defect
must be caught). Agents aren't expected to match these — the graders score
invariants — but a known-good solution anchors the tests."""

from __future__ import annotations

from .content import BEFORE, MAP, PRODUCT, TASKS_WITH_WARNING, WARNING, _doc


def _text(name: str) -> str:
    return BEFORE[name].decode()


# R1: a reuse warehouse holding the warning, conref'd from the three tasks.
_WAREHOUSE = _doc(
    "concept",
    '<concept id="w-warnings"><title>Warnings</title><conbody>'
    f'<note id="n-power" type="warning">{WARNING}</note></conbody></concept>',
)
_CONREF = '<note conref="w-warnings.dita#w-warnings/n-power"/>'

AFTER_EXTRACT = dict(BEFORE)
AFTER_EXTRACT["w-warnings.dita"] = _WAREHOUSE
for _t in TASKS_WITH_WARNING:
    AFTER_EXTRACT[_t] = (
        _text(_t).replace(f'<note type="warning">{WARNING}</note>', _CONREF).encode()
    )


# R2: a product key defined in the map, referenced from prose; the file name stays literal.
_KEYDEF = (
    '<keydef keys="product"><topicmeta><keywords>'
    f"<keyword>{PRODUCT}</keyword></keywords></topicmeta></keydef>"
)
_KEYREF = '<keyword keyref="product"/>'

AFTER_KEY = dict(BEFORE)
AFTER_KEY[MAP] = (
    _text(MAP)
    .replace(
        "<title>WidgetPro X1 guide</title>",
        "<title>WidgetPro X1 guide</title>" + _KEYDEF,
    )
    .encode()
)
for _name in BEFORE:
    if _name == MAP:
        continue
    text = _text(_name)
    # Replace prose occurrences, but not inside the <codeph> file name.
    text = text.replace("<codeph>widgetpro-x1.conf</codeph>", "@@KEEP@@")
    text = text.replace(PRODUCT, _KEYREF)
    text = text.replace("@@KEEP@@", "<codeph>widgetpro-x1.conf</codeph>")
    AFTER_KEY[_name] = text.encode()


# R3: the ul-procedure concept retyped as a task.
_STEPS = [
    "Switch off the meter and wait for the display to go dark.",
    "Remove the sensor cap by turning it counter-clockwise.",
    "Wipe the sensor tip with a lint-free cloth.",
    "Refit the cap and switch the meter on.",
]
_TASK = _doc(
    "task",
    '<task id="t-maintenance"><title>Clean the sensor</title>'
    "<shortdesc>Routine cleaning of the sensor.</shortdesc><taskbody><steps>"
    + "".join(f"<step><cmd>{s}</cmd></step>" for s in _STEPS)
    + "</steps></taskbody></task>",
)

AFTER_RETYPE = {k: v for k, v in BEFORE.items() if k != "c-maintenance.dita"}
AFTER_RETYPE["t-maintenance.dita"] = _TASK
AFTER_RETYPE[MAP] = (
    _text(MAP)
    .replace(
        '<topicref href="c-maintenance.dita"/>',
        '<topicref href="t-maintenance.dita"/>',
    )
    .encode()
)
