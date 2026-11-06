"""A compact WidgetPro guide seeded with deliberate refactoring opportunities,
and golden "after" states used only to test the graders offline.

The guide is small but real DITA. Each refactoring target is something a DITA
expert would recognise and that has a crisp, deterministic success test:

- R1 (extract reuse): the same safety warning is hardcoded in three tasks →
  extract to a reuse warehouse and conref it, leaving published text identical.
- R2 (introduce a key): the product name is a literal throughout prose (and in
  one place where it must stay literal, a config file name) → define a key and
  reference it, leaving published text identical.
- R3 (information typing): a procedure is written as a bulleted list inside a
  concept → retype it as a proper <task> with <steps>, preserving every step
  and updating the map.
"""

from __future__ import annotations

DOCTYPE = {
    "map": '<!DOCTYPE map PUBLIC "-//OASIS//DTD DITA Map//EN" "map.dtd">',
    "concept": '<!DOCTYPE concept PUBLIC "-//OASIS//DTD DITA Concept//EN" "concept.dtd">',
    "task": '<!DOCTYPE task PUBLIC "-//OASIS//DTD DITA Task//EN" "task.dtd">',
    "reference": '<!DOCTYPE reference PUBLIC "-//OASIS//DTD DITA Reference//EN" "reference.dtd">',
}
HEAD = '<?xml version="1.0" encoding="UTF-8"?>\n'

# The warning, verbatim in three tasks (the R1 target).
WARNING = "Disconnect the power supply before opening the housing."
# The product name, a literal in prose (the R2 target) and in a file name
# (which must stay literal).
PRODUCT = "WidgetPro X1"
CONFIG_FILE = "widgetpro-x1.conf"


def _doc(kind: str, body: str) -> bytes:
    return (HEAD + DOCTYPE[kind] + "\n" + body).encode()


def _task(id_: str, title: str, steps: list[str], extra: str = "") -> bytes:
    cmds = "".join(f"<step><cmd>{s}</cmd></step>" for s in steps)
    return _doc(
        "task",
        f'<task id="{id_}"><title>{title}</title>'
        f"<shortdesc>How to {title.lower()}.</shortdesc><taskbody>"
        f'<context><note type="warning">{WARNING}</note>{extra}</context>'
        f"<steps>{cmds}</steps></taskbody></task>",
    )


MAP = "widgetpro.ditamap"

BEFORE: dict[str, bytes] = {
    "c-overview.dita": _doc(
        "concept",
        '<concept id="c-overview"><title>WidgetPro X1 overview</title>'
        "<shortdesc>What the WidgetPro X1 does.</shortdesc><conbody>"
        f"<p>The {PRODUCT} measures flow and reports it over the network. "
        f"The {PRODUCT} ships with a default configuration.</p>"
        f"<p>Settings live in the file <codeph>{CONFIG_FILE}</codeph>, read by "
        f"the {PRODUCT} at start-up.</p></conbody></concept>",
    ),
    "t-install.dita": _task(
        "t-install",
        "Install the meter",
        [
            f"Mount the {PRODUCT} on the pipe.",
            "Connect the 24 V supply.",
            "Tighten the fittings.",
        ],
    ),
    "t-calibrate.dita": _task(
        "t-calibrate",
        "Calibrate the meter",
        [
            f"Put the {PRODUCT} into calibration mode.",
            "Run clean water through the pipe.",
            "Press CAL for three seconds.",
        ],
    ),
    "t-reset.dita": _task(
        "t-reset",
        "Reset the meter",
        [
            f"Power the {PRODUCT} off and on.",
            "Hold MODE for ten seconds.",
        ],
    ),
    "c-maintenance.dita": _doc(
        "concept",
        '<concept id="c-maintenance"><title>Clean the sensor</title>'
        "<shortdesc>Routine cleaning of the sensor.</shortdesc><conbody>"
        f"<p>Clean the {PRODUCT} sensor every month, as follows:</p>"
        "<ul>"
        "<li>Switch off the meter and wait for the display to go dark.</li>"
        "<li>Remove the sensor cap by turning it counter-clockwise.</li>"
        "<li>Wipe the sensor tip with a lint-free cloth.</li>"
        "<li>Refit the cap and switch the meter on.</li>"
        "</ul></conbody></concept>",
    ),
    MAP: _doc(
        "map",
        "<map><title>WidgetPro X1 guide</title>"
        '<topicref href="c-overview.dita"/>'
        '<topicref href="t-install.dita"/>'
        '<topicref href="t-calibrate.dita"/>'
        '<topicref href="t-reset.dita"/>'
        '<topicref href="c-maintenance.dita"/>'
        "</map>",
    ),
}

TASKS_WITH_WARNING = ["t-install.dita", "t-calibrate.dita", "t-reset.dita"]
