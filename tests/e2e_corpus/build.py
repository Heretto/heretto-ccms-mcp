"""Generate the corpus files that follow from the inventory and facts.

    python -m tests.e2e_corpus.build

Writes into base/: the key map, the three maps (with relationship tables),
the two ditavals and the images. Topics are written by hand (AUTHORING.md);
this script never touches them. Running it twice gives the same files.
"""

from __future__ import annotations

import textwrap
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from . import facts, inventory
from .inventory import IOG, SM

BASE = Path(__file__).parent / "base"

XML = '<?xml version="1.0" encoding="UTF-8"?>\n'
MAP_DOCTYPE = '<!DOCTYPE map PUBLIC "-//OASIS//DTD DITA Map//EN" "map.dtd">\n'

IMAGES = {
    "img-front-panel": ("images/front-panel.png", "Front panel"),
    "img-terminals": ("images/terminals.png", "Terminal block"),
    "img-flow-arrow": ("images/flow-arrow.png", "Flow direction arrow"),
}

# Reading order of each map: (section title, topic files). Topics a map
# doesn't use (per the inventory) are skipped, so one outline serves all.
OUTLINE = [
    (
        "Overview",
        [
            "c-product-overview.dita",
            "c-fm200-and-fm300-differences.dita",
            "c-how-the-meter-measures-flow.dita",
            "c-about-the-front-panel.dita",
            "c-display-modes.dita",
            "c-menu-structure.dita",
        ],
    ),
    (
        "Installation",
        [
            "c-installation-requirements.dita",
            "c-straight-pipe-runs.dita",
            "c-power-options.dita",
            "c-grounding.dita",
            "t-unpacking-the-meter.dita",
            "t-choosing-a-mounting-location.dita",
            "t-installing-the-meter.dita",
            "t-mounting-the-display-remotely.dita",
            "t-connecting-dc-power.dita",
            "t-connecting-ac-power.dita",
            "t-grounding-the-meter.dita",
            "c-relay-outputs.dita",
            "t-connecting-the-relay-outputs.dita",
            "c-modbus-interface.dita",
            "t-connecting-modbus.dita",
            "c-manual-purge-mode.dita",
            "t-using-manual-purge-mode.dita",
            "t-bleeding-the-pipe.dita",
            "t-commissioning-the-meter.dita",
        ],
    ),
    (
        "Operation",
        [
            "t-navigating-the-menus.dita",
            "t-setting-the-units.dita",
            "c-totalizer.dita",
            "t-resetting-the-totalizer.dita",
            "c-alarms.dita",
            "t-setting-the-alarm-threshold.dita",
            "c-damping.dita",
            "t-setting-the-damping.dita",
            "c-security-and-passcodes.dita",
            "t-setting-a-passcode.dita",
            "c-data-logging.dita",
            "t-reading-the-data-log.dita",
            "t-exporting-the-data-log.dita",
            "t-configuring-modbus.dita",
            "t-configuring-the-relay-outputs.dita",
            "c-battery-backup.dita",
            "c-settings-retention.dita",
        ],
    ),
    (
        "Calibration and maintenance",
        [
            "c-calibration-overview.dita",
            "c-zero-point-drift.dita",
            "t-zeroing-the-meter.dita",
            "t-calibrating-the-meter.dita",
            "t-verifying-accuracy.dita",
            "c-maintenance-schedule.dita",
            "t-cleaning-the-sensor.dita",
            "t-replacing-the-seals.dita",
            "t-replacing-the-battery.dita",
            "t-replacing-the-display.dita",
            "t-checking-the-grounding.dita",
            "t-running-a-self-test.dita",
            "c-firmware-updates.dita",
            "t-updating-the-firmware.dita",
            "t-resetting-to-factory-settings.dita",
            "t-removing-the-meter.dita",
        ],
    ),
    (
        "Troubleshooting",
        [
            "c-error-handling.dita",
            "c-empty-pipe-detection.dita",
            "t-clearing-an-error.dita",
            "ts-no-flow-reading.dita",
            "ts-reading-fluctuates.dita",
            "ts-display-blank.dita",
            "ts-modbus-no-response.dita",
            "ts-relay-does-not-switch.dita",
        ],
    ),
    (
        "Reference",
        [
            "r-specifications.dita",
            "r-error-codes.dita",
            "r-menu-reference.dita",
            "r-display-symbols.dita",
            "r-factory-defaults.dita",
            "r-units-of-measure.dita",
            "r-wiring-terminals.dita",
            "r-pipe-sizes.dita",
            "r-straight-run-requirements.dita",
            "r-torque-values.dita",
            "r-dimensions.dita",
            "r-materials.dita",
            "r-certifications.dita",
            "r-modbus-registers.dita",
            "r-relay-output-ratings.dita",
            "r-maintenance-intervals.dita",
            "r-spare-parts.dita",
            "r-battery-specifications.dita",
            "r-data-log-format.dita",
            "r-firmware-versions.dita",
        ],
    ),
    (
        "Release notes",
        ["rn-firmware-2-3.dita", "rn-firmware-2-2.dita", "rn-firmware-2-1.dita"],
    ),
]

# Relationship-table rows: a task and the concepts and references it relies
# on. A row appears in a map only for the topics that map contains.
RELATIONS = [
    (
        "t-installing-the-meter.dita",
        ["c-installation-requirements.dita", "c-straight-pipe-runs.dita"],
        ["r-torque-values.dita", "r-pipe-sizes.dita"],
    ),
    (
        "t-choosing-a-mounting-location.dita",
        ["c-straight-pipe-runs.dita"],
        ["r-straight-run-requirements.dita"],
    ),
    (
        "t-connecting-dc-power.dita",
        ["c-power-options.dita"],
        ["r-wiring-terminals.dita"],
    ),
    (
        "t-connecting-ac-power.dita",
        ["c-power-options.dita"],
        ["r-wiring-terminals.dita"],
    ),
    ("t-grounding-the-meter.dita", ["c-grounding.dita"], ["r-wiring-terminals.dita"]),
    (
        "t-connecting-the-relay-outputs.dita",
        ["c-relay-outputs.dita"],
        ["r-relay-output-ratings.dita", "r-wiring-terminals.dita"],
    ),
    (
        "t-connecting-modbus.dita",
        ["c-modbus-interface.dita"],
        ["r-wiring-terminals.dita"],
    ),
    (
        "t-configuring-modbus.dita",
        ["c-modbus-interface.dita"],
        ["r-modbus-registers.dita"],
    ),
    (
        "t-commissioning-the-meter.dita",
        ["c-manual-purge-mode.dita", "c-installation-requirements.dita"],
        ["r-factory-defaults.dita"],
    ),
    (
        "t-using-manual-purge-mode.dita",
        ["c-manual-purge-mode.dita"],
        ["r-display-symbols.dita"],
    ),
    (
        "t-bleeding-the-pipe.dita",
        ["c-manual-purge-mode.dita", "c-empty-pipe-detection.dita"],
        [],
    ),
    (
        "t-setting-the-alarm-threshold.dita",
        ["c-alarms.dita"],
        ["r-specifications.dita", "r-menu-reference.dita"],
    ),
    ("t-resetting-the-totalizer.dita", ["c-totalizer.dita"], []),
    ("t-setting-the-damping.dita", ["c-damping.dita"], ["r-menu-reference.dita"]),
    ("t-setting-a-passcode.dita", ["c-security-and-passcodes.dita"], []),
    (
        "t-exporting-the-data-log.dita",
        ["c-data-logging.dita"],
        ["r-data-log-format.dita"],
    ),
    (
        "t-zeroing-the-meter.dita",
        ["c-calibration-overview.dita"],
        ["r-specifications.dita"],
    ),
    (
        "t-calibrating-the-meter.dita",
        ["c-calibration-overview.dita", "c-zero-point-drift.dita"],
        ["r-specifications.dita"],
    ),
    (
        "t-verifying-accuracy.dita",
        ["c-calibration-overview.dita"],
        ["r-specifications.dita"],
    ),
    ("t-clearing-an-error.dita", ["c-error-handling.dita"], ["r-error-codes.dita"]),
    (
        "t-updating-the-firmware.dita",
        ["c-firmware-updates.dita"],
        ["r-firmware-versions.dita"],
    ),
    ("t-resetting-to-factory-settings.dita", [], ["r-factory-defaults.dita"]),
    (
        "t-cleaning-the-sensor.dita",
        ["c-maintenance-schedule.dita"],
        ["r-maintenance-intervals.dita", "r-materials.dita"],
    ),
    (
        "t-replacing-the-seals.dita",
        ["c-maintenance-schedule.dita"],
        ["r-torque-values.dita", "r-spare-parts.dita"],
    ),
    (
        "t-replacing-the-battery.dita",
        ["c-battery-backup.dita"],
        ["r-battery-specifications.dita", "r-spare-parts.dita"],
    ),
    ("t-checking-the-grounding.dita", ["c-grounding.dita"], []),
]


def _topicref(topic: inventory.Topic, indent: str) -> str:
    product = f" product={quoteattr(topic.model)}" if topic.model != "both" else ""
    kind = f' type="{topic.type}"' if topic.type != "topic" else ""
    return f'{indent}<topicref href="{topic.file}"{kind}{product}/>\n'


def key_map() -> str:
    out = [XML, MAP_DOCTYPE, '<map id="fm-keys">\n  <title>FlowMeter keys</title>\n']
    for key, value in facts.KEYS.items():
        if key == "support-url":
            out.append(
                f'  <keydef keys="{key}" href={quoteattr(value)} scope="external" format="html">'
                f"<topicmeta><linktext>{escape(value)}</linktext></topicmeta></keydef>\n"
            )
        else:
            out.append(
                f'  <keydef keys="{key}"><topicmeta><keywords><keyword>{escape(value)}'
                "</keyword></keywords></topicmeta></keydef>\n"
            )
    out.append(
        '  <keydef keys="warnings" href="w-warnings.dita" processing-role="resource-only"/>\n'
    )
    out.append(
        '  <keydef keys="common-steps" href="w-common-steps.dita" processing-role="resource-only"/>\n'
    )
    for key, (href, _) in IMAGES.items():
        out.append(f'  <keydef keys="{key}" href="{href}" format="png"/>\n')
    for key, _, _ in inventory.GLOSSARY:
        out.append(
            f'  <keydef keys="{key}" href="g-{key}.dita" processing-role="resource-only"/>\n'
        )
    out.append("</map>\n")
    return "".join(out)


def content_map(code: str) -> str:
    name, title = inventory.MAPS[code]
    topics = inventory.by_file()
    in_map = {f for f, t in topics.items() if code in t.maps and not f.startswith("w-")}
    out = [
        XML,
        MAP_DOCTYPE,
        f'<map id="{name.removesuffix(".ditamap")}">\n',
        f"  <title>{escape(title)}</title>\n",
        '  <mapref href="fm-keys.ditamap"/>\n',
    ]
    placed = set()
    for section, files in OUTLINE:
        chosen = [f for f in files if f in in_map]
        if not chosen:
            continue
        out.append(f"  <topichead navtitle={quoteattr(section)}>\n")
        for f in chosen:
            out.append(_topicref(topics[f], "    "))
            placed.add(f)
        out.append("  </topichead>\n")
    unplaced = in_map - placed
    if unplaced:
        raise SystemExit(f"{name}: not in the outline: {sorted(unplaced)}")
    if code in (IOG, SM):
        out.append('  <topichead navtitle="Glossary">\n')
        for key, _, _ in inventory.GLOSSARY:
            out.append(f'    <topicref keyref="{key}" type="glossentry"/>\n')
        out.append("  </topichead>\n")
    rows = []
    for task, concepts, refs in RELATIONS:
        if task not in in_map:
            continue
        cells = [
            [task],
            [c for c in concepts if c in in_map],
            [r for r in refs if r in in_map],
        ]
        if not cells[1] and not cells[2]:
            continue
        row = "".join(
            "<relcell>"
            + "".join(_topicref(topics[f], "").strip() for f in cell)
            + "</relcell>"
            for cell in cells
        )
        rows.append(f"    <relrow>{row}</relrow>\n")
    if rows:
        out.append(
            '  <reltable>\n    <relheader><relcolspec type="task"/><relcolspec type="concept"/>'
            '<relcolspec type="reference"/></relheader>\n'
        )
        out.extend(rows)
        out.append("  </reltable>\n")
    out.append("</map>\n")
    return "".join(out)


def ditaval(model: str) -> str:
    other = next(m for m in facts.MODELS if m != model)
    return (
        XML + "<val>\n"
        f'  <prop att="product" val="{other}" action="exclude"/>\n'
        f'  <prop att="product" val="{model}" action="include"/>\n'
        "</val>\n"
    )


def _font(size: int):
    from PIL import ImageFont

    return ImageFont.load_default(size=size)


def draw_images(folder: Path) -> None:
    from PIL import Image, ImageDraw

    folder.mkdir(parents=True, exist_ok=True)

    panel = Image.new("RGB", (1000, 460), "#e8ecef")
    d = ImageDraw.Draw(panel)
    d.rounded_rectangle([20, 20, 980, 440], radius=24, outline="#333", width=4)
    d.rectangle([50, 50, 560, 190], fill="#1d2b36")
    d.text((75, 95), "125.0 L/min", fill="#7dff9a", font=_font(52))
    for i, (light, models) in enumerate(facts.LIGHTS.items()):
        x = 620 + i * 120
        d.ellipse([x, 70, x + 46, 116], fill="#7dff9a", outline="#333", width=3)
        d.text((x - 8, 125), light, fill="#111", font=_font(26))
        if models != "both":
            d.text((x - 20, 158), "(300 only)", fill="#555", font=_font(18))
    for i, label in enumerate(facts.BUTTONS):
        x = 60 + i * 230
        d.rounded_rectangle(
            [x, 260, x + 190, 360], radius=16, fill="#cfd6dc", outline="#333", width=3
        )
        d.text((x + 40, 290), label, fill="#111", font=_font(36))
    panel.save(folder / "front-panel.png")

    block = Image.new("RGB", (1100, 340), "#f4f4f0")
    d = ImageDraw.Draw(block)
    d.rectangle([20, 20, 1080, 320], outline="#333", width=4)
    for i, (number, (label, models)) in enumerate(facts.TERMINALS.items()):
        x = 40 + i * 115
        d.rectangle([x, 60, x + 95, 150], fill="#ddd", outline="#333", width=3)
        d.text((x + 18, 85), number, fill="#111", font=_font(30))
        lines = textwrap.wrap(label.split(" (")[0], 10)
        for j, line in enumerate(lines):
            d.text((x, 170 + j * 22), line, fill="#111", font=_font(16))
        if models != "both":
            d.text(
                (x, 175 + len(lines) * 22), "FlowMeter 300", fill="#555", font=_font(14)
            )
    block.save(folder / "terminals.png")

    arrow = Image.new("RGB", (900, 300), "#e8ecef")
    d = ImageDraw.Draw(arrow)
    d.rounded_rectangle(
        [60, 80, 840, 220], radius=30, fill="#b8c2cc", outline="#333", width=4
    )
    d.polygon(
        [
            (250, 130),
            (560, 130),
            (560, 105),
            (650, 150),
            (560, 195),
            (560, 170),
            (250, 170),
        ],
        fill="#1d2b36",
    )
    d.text((300, 235), "FLOW", fill="#111", font=_font(32))
    arrow.save(folder / "flow-arrow.png")


def main() -> None:
    BASE.mkdir(exist_ok=True)
    (BASE / inventory.KEY_MAP).write_text(key_map(), encoding="utf-8")
    for code, (name, _) in inventory.MAPS.items():
        (BASE / name).write_text(content_map(code), encoding="utf-8")
    for model, name in inventory.DITAVALS.items():
        (BASE / name).write_text(ditaval(model), encoding="utf-8")
    draw_images(BASE / "images")
    print(
        f"Wrote {inventory.KEY_MAP}, {len(inventory.MAPS)} maps, "
        f"{len(inventory.DITAVALS)} ditavals and {len(IMAGES)} images in {BASE}"
    )


if __name__ == "__main__":
    main()
