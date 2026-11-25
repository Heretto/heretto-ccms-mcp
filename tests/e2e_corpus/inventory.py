"""Every file in the base corpus: type, title, maps, model and what it covers.

Maps: "iog" Installation and Operation Guide, "sm" Service Manual, "qs" Quick
Start. "model" is "both", "fm200" or "fm300": a single-model topic is marked
with product="..." on its topicref; content inside a topic that applies to one
model is marked with product="..." on the element.

"covers" says what the topic must contain, in terms of facts.py. "reuse" lists
what it must pull from a single source instead of writing it out.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Topic:
    file: str
    type: str  # concept, task, reference, glossentry, troubleshooting, topic
    title: str
    maps: tuple
    model: str = "both"
    covers: str = ""
    reuse: tuple = field(default_factory=tuple)

    @property
    def id(self) -> str:
        return self.file.removesuffix(".dita")


MAPS = {
    "iog": (
        "fm-installation-guide.ditamap",
        "FlowMeter installation and operation guide",
    ),
    "sm": ("fm-service-manual.ditamap", "FlowMeter service manual"),
    "qs": ("fm-quick-start.ditamap", "FlowMeter quick start"),
}
KEY_MAP = "fm-keys.ditamap"
DITAVALS = {"fm200": "fm200.ditaval", "fm300": "fm300.ditaval"}

IOG, SM, QS = "iog", "sm", "qs"
W = "warnings/"  # conkeyref prefix for the warnings library

# Notes in the warnings library (w-warnings.dita), by id.
WARNINGS = {
    "electrical": (
        "warning",
        "Disconnect the power supply before opening the housing.",
    ),
    "mains": (
        "danger",
        "Mains voltage. Only a qualified electrician may connect the 100–240 V AC supply.",
    ),
    "pressure": (
        "warning",
        "Depressurize and drain the pipe before removing the meter.",
    ),
    "hot-fluid": (
        "caution",
        "The meter body can be hot. Let it cool below 40 °C before touching it.",
    ),
    "lifting": ("caution", "Use two people to lift a meter larger than DN50."),
    "esd": (
        "notice",
        "Touch the earth terminal before handling the circuit board, to discharge static.",
    ),
    "battery": (
        "warning",
        "Use only a CR123A lithium battery. Other batteries can overheat.",
    ),
    "chemicals": (
        "notice",
        "Don't clean the sensor with solvents. Use water and a soft brush.",
    ),
}

# Reusable steps (w-common-steps.dita), by step id.
COMMON_STEPS = {
    "isolate": "Turn off the power supply and lock it off.",
    "depressurize": "Close the upstream and downstream valves, then open the drain valve.",
    "verify-zero": "Check that the display shows 0.0 with the pipe full and no flow.",
}

GLOSSARY = (
    # (key, term, definition)
    (
        "flow-rate",
        "flow rate",
        "The volume of fluid passing the meter per unit of time.",
    ),
    ("zero-point", "zero point", "The reading the meter treats as no flow."),
    (
        "calibration",
        "calibration",
        "Setting the zero point so the meter reads 0.0 with no flow.",
    ),
    (
        "totalizer",
        "totalizer",
        "The running total of the volume measured since the last reset.",
    ),
    (
        "alarm-threshold",
        "alarm threshold",
        "The flow rate above which the meter shows the high-flow alarm.",
    ),
    (
        "turndown-ratio",
        "turndown ratio",
        "The ratio of the maximum to the minimum measurable flow rate.",
    ),
    (
        "damping",
        "damping",
        "Averaging of the reading over a set time, to steady the display.",
    ),
    (
        "nominal-diameter",
        "nominal diameter",
        "The standard size of a pipe, written DN followed by a number.",
    ),
    (
        "modbus",
        "Modbus",
        "A serial protocol the FlowMeter 300 uses to send readings to a controller.",
    ),
    (
        "relay-output",
        "relay output",
        "A switched contact the FlowMeter 300 closes on the high-flow alarm or an error.",
    ),
    (
        "empty-pipe-detection",
        "empty pipe detection",
        "The check that stops measurement when the pipe isn't full.",
    ),
    (
        "k-factor",
        "K-factor",
        "The number of pulses per litre the electronics produce from the sensor signal.",
    ),
)

TOPICS = [
    # Warehouse topics (no topicref in a map's reading order; keys only)
    Topic(
        "w-warnings.dita",
        "concept",
        "Warnings",
        (IOG, SM, QS),
        covers="Every note in WARNINGS, each with its id and type. Nothing else.",
    ),
    Topic(
        "w-common-steps.dita",
        "task",
        "Common steps",
        (IOG, SM),
        covers="One step per COMMON_STEPS entry, each with its id. Context: reused by conkeyref.",
    ),
    # Concepts
    Topic(
        "c-product-overview.dita",
        "concept",
        "Product overview",
        (IOG, QS),
        covers="What the FlowMeter family measures; the two models and their flow ranges "
        "(write the FM300's 1–400 L/min literally in a product='fm300' phrase); who it's for.",
    ),
    Topic(
        "c-fm200-and-fm300-differences.dita",
        "concept",
        "Differences between the models",
        (IOG,),
        covers="A table comparing the models: flow range (literal values), accuracy, pressure, "
        "operating temperature, protection, pipe sizes, weight, supply, outputs, interface, "
        "memory backup; the FM300 also has the COMM light.",
    ),
    Topic(
        "c-how-the-meter-measures-flow.dita",
        "concept",
        "Flow measurement",
        (IOG, SM),
        covers="Electromagnetic principle; needs a full pipe and a conductive fluid; K-factor; "
        "turndown ratio.",
    ),
    Topic(
        "c-about-the-front-panel.dita",
        "concept",
        "About the front panel",
        (IOG, QS),
        covers="The four buttons and the lights; COMM is FM300 only. Image key img-front-panel in a fig.",
    ),
    Topic(
        "c-display-modes.dita",
        "concept",
        "Display modes",
        (IOG,),
        covers="The four screens in SCREENS; pressing MODE moves to the next.",
    ),
    Topic(
        "c-menu-structure.dita",
        "concept",
        "Menu structure",
        (IOG,),
        covers="Settings menu: units, damping, alarm, passcode, data log; Modbus and relays (FM300).",
    ),
    Topic(
        "c-totalizer.dita",
        "concept",
        "Totalizer",
        (IOG,),
        covers="What the totalizer counts; it survives power loss; reset needs the passcode if set.",
    ),
    Topic(
        "c-alarms.dita",
        "concept",
        "Alarms",
        (IOG, SM),
        covers="High-flow alarm (E09) since firmware 2.1; the ALARM light; relays switch on FM300.",
    ),
    Topic(
        "c-relay-outputs.dita",
        "concept",
        "Relay outputs",
        (IOG,),
        model="fm300",
        covers="Two relays, ratings, what they can signal.",
    ),
    Topic(
        "c-modbus-interface.dita",
        "concept",
        "Modbus interface",
        (IOG,),
        model="fm300",
        covers="RTU over RS-485; addresses; baud rates including 38400 since firmware 2.3.",
    ),
    Topic(
        "c-power-options.dita",
        "concept",
        "Power options",
        (IOG,),
        covers="24 V DC both; 100–240 V AC FM300 only (product-conditioned).",
    ),
    Topic(
        "c-battery-backup.dita",
        "concept",
        "Battery backup",
        (IOG, SM),
        model="fm200",
        covers="CR123A keeps settings and the clock when power is off; 5-year life.",
    ),
    Topic(
        "c-settings-retention.dita",
        "concept",
        "Settings retention",
        (IOG, SM),
        model="fm300",
        covers="Supercapacitor keeps settings for 72 hours without power.",
    ),
    Topic(
        "c-installation-requirements.dita",
        "concept",
        "Installation requirements",
        (IOG, QS),
        covers="Full pipe, straight runs, pressure limits per model, temperature limits per model, earth.",
    ),
    Topic(
        "c-straight-pipe-runs.dita",
        "concept",
        "Straight pipe runs",
        (IOG,),
        covers="Why straight runs matter; 10 × DN upstream and 5 × DN downstream.",
    ),
    Topic(
        "c-grounding.dita",
        "concept",
        "Grounding",
        (IOG, SM),
        covers="Why the meter must be earthed; terminal 3; plastic pipes need earth rings.",
    ),
    Topic(
        "c-calibration-overview.dita",
        "concept",
        "Calibration",
        (IOG, SM),
        covers="Zero calibration vs accuracy verification; when to calibrate; maintenance interval.",
    ),
    Topic(
        "c-zero-point-drift.dita",
        "concept",
        "Zero point drift",
        (SM,),
        covers="Causes of drift (deposits, temperature, earthing) and how it shows.",
    ),
    Topic(
        "c-maintenance-schedule.dita",
        "concept",
        "Maintenance schedule",
        (SM,),
        covers="Overview of routine maintenance; points to r-maintenance-intervals.",
    ),
    Topic(
        "c-firmware-updates.dita",
        "concept",
        "Firmware updates",
        (IOG, SM),
        covers="Firmware is updated over USB; settings are kept; current firmware key.",
    ),
    Topic(
        "c-security-and-passcodes.dita",
        "concept",
        "Passcodes",
        (IOG,),
        covers="4-digit passcode protects settings and totalizer reset; lockout since firmware 2.3.",
    ),
    Topic(
        "c-damping.dita",
        "concept",
        "Damping",
        (IOG,),
        covers="What damping does; range 0–30 s since firmware 2.2; default 2 s.",
    ),
    Topic(
        "c-empty-pipe-detection.dita",
        "concept",
        "Empty pipe detection",
        (IOG, SM),
        covers="Measurement stops and E02 shows when the pipe isn't full.",
    ),
    Topic(
        "c-error-handling.dita",
        "concept",
        "Error handling",
        (IOG, SM),
        covers="How errors show (code on display, ALARM light); some clear themselves; link to codes.",
    ),
    Topic(
        "c-data-logging.dita",
        "concept",
        "Data logging",
        (IOG,),
        covers="Interval, capacity, export over USB since firmware 2.2.",
    ),
    Topic(
        "c-manual-purge-mode.dita",
        "concept",
        "Manual purge mode",
        (IOG, SM),
        covers="Holds the reading at zero while air is purged from the line; used when commissioning.",
    ),
    # Tasks: installation
    Topic(
        "t-unpacking-the-meter.dita",
        "task",
        "Unpacking the meter",
        (IOG, QS),
        covers="Check contents and damage; lifting caution for large meters.",
        reuse=(W + "lifting",),
    ),
    Topic(
        "t-choosing-a-mounting-location.dita",
        "task",
        "Choosing a mounting location",
        (IOG,),
        covers="Steps using straight runs and full pipe; avoid pump outlets.",
    ),
    Topic(
        "t-installing-the-meter.dita",
        "task",
        "Installing the meter",
        (IOG, QS),
        covers="Flange bolts with torque values by size; flow arrow; depressurize first.",
        reuse=(W + "pressure", "common-steps/depressurize"),
    ),
    Topic(
        "t-mounting-the-display-remotely.dita",
        "task",
        "Mounting the display remotely",
        (IOG,),
        model="fm300",
        covers="Remote display bracket and cable up to 10 m.",
        reuse=(W + "electrical",),
    ),
    Topic(
        "t-connecting-dc-power.dita",
        "task",
        "Connecting DC power",
        (IOG, QS),
        covers="Terminals 1 and 2; earth to 3.",
        reuse=(W + "electrical",),
    ),
    Topic(
        "t-connecting-ac-power.dita",
        "task",
        "Connecting AC power",
        (IOG,),
        model="fm300",
        covers="Terminals 4 and 5; earth to 3.",
        reuse=(W + "mains",),
    ),
    Topic(
        "t-grounding-the-meter.dita",
        "task",
        "Grounding the meter",
        (IOG, SM),
        covers="Earth wire to terminal 3; earth rings on plastic pipe.",
        reuse=(W + "electrical",),
    ),
    Topic(
        "t-connecting-the-relay-outputs.dita",
        "task",
        "Connecting the relay outputs",
        (IOG,),
        model="fm300",
        covers="Terminals 6–9; ratings.",
        reuse=(W + "electrical",),
    ),
    Topic(
        "t-connecting-modbus.dita",
        "task",
        "Connecting Modbus",
        (IOG,),
        model="fm300",
        covers="Terminals 10 and 11; termination resistor at the end of the line.",
        reuse=(W + "electrical",),
    ),
    Topic(
        "t-commissioning-the-meter.dita",
        "task",
        "Commissioning the meter",
        (IOG, QS),
        covers="Fill the pipe, purge air with manual purge mode (steps from PROCEDURES), zero, set units.",
    ),
    # Tasks: operation
    Topic(
        "t-navigating-the-menus.dita",
        "task",
        "Navigating the settings menu",
        (IOG, QS),
        covers="Hold MODE three seconds to enter or leave; MODE next item; UP and DOWN change; CAL saves; MENU_TIMEOUT.",
    ),
    Topic(
        "t-setting-the-units.dita",
        "task",
        "Setting the units",
        (IOG, QS),
        covers="Choose L/min, m³/h or US gal/min; default L/min.",
    ),
    Topic(
        "t-setting-the-alarm-threshold.dita",
        "task",
        "Setting the alarm threshold",
        (IOG,),
        covers="Ranges and defaults per model, written literally (FM300 2–400 L/min) in product-conditioned text.",
    ),
    Topic(
        "t-resetting-the-totalizer.dita",
        "task",
        "Resetting the totalizer",
        (IOG,),
        covers="PROCEDURES['totalizer_reset'].",
    ),
    Topic(
        "t-setting-the-damping.dita",
        "task",
        "Setting the damping",
        (IOG,),
        covers="Range 0–30 s, default 2 s.",
    ),
    Topic(
        "t-setting-a-passcode.dita",
        "task",
        "Setting a passcode",
        (IOG,),
        covers="4 digits; lockout after 5 wrong attempts.",
    ),
    Topic(
        "t-reading-the-data-log.dita",
        "task",
        "Reading the data log",
        (IOG,),
        covers="View logged values on the display.",
    ),
    Topic(
        "t-exporting-the-data-log.dita",
        "task",
        "Exporting the data log",
        (IOG, SM),
        covers="USB stick; CSV file; format in r-data-log-format.",
    ),
    Topic(
        "t-configuring-modbus.dita",
        "task",
        "Configuring Modbus",
        (IOG,),
        model="fm300",
        covers="Address and baud rate; defaults 1 and 19200.",
    ),
    Topic(
        "t-configuring-the-relay-outputs.dita",
        "task",
        "Configuring the relay outputs",
        (IOG,),
        model="fm300",
        covers="Assign alarm or error to each relay.",
    ),
    # Tasks: calibration and service
    Topic(
        "t-calibrating-the-meter.dita",
        "task",
        "Calibrating the meter",
        (IOG, SM),
        covers="Zero calibration: PROCEDURES['zero'], then verify-zero common step.",
        reuse=("common-steps/verify-zero",),
    ),
    Topic(
        "t-zeroing-the-meter.dita",
        "task",
        "Zeroing the meter",
        (IOG, SM, QS),
        covers="Quick zero after installation: PROCEDURES['zero'].",
    ),
    Topic(
        "t-verifying-accuracy.dita",
        "task",
        "Verifying accuracy",
        (SM,),
        covers="Compare with a reference volume; tolerance per model accuracy.",
    ),
    Topic(
        "t-clearing-an-error.dita",
        "task",
        "Clearing an error",
        (IOG, SM, QS),
        covers="Read the code, fix the cause using r-error-codes, press MODE to clear.",
    ),
    Topic(
        "t-resetting-to-factory-settings.dita",
        "task",
        "Resetting to factory settings",
        (IOG, SM),
        covers="PROCEDURES['factory_reset']; applies to all 2.x firmware; erases the passcode.",
    ),
    Topic(
        "t-updating-the-firmware.dita",
        "task",
        "Updating the firmware",
        (IOG, SM),
        covers="USB stick with the file; hold UP while powering on; settings kept.",
        reuse=(W + "electrical",),
    ),
    Topic(
        "t-replacing-the-battery.dita",
        "task",
        "Replacing the battery",
        (SM,),
        model="fm200",
        covers="CR123A; every 5 years.",
        reuse=(W + "battery", W + "esd", "common-steps/isolate"),
    ),
    Topic(
        "t-cleaning-the-sensor.dita",
        "task",
        "Cleaning the sensor",
        (SM,),
        covers="Every 12 months; water and soft brush.",
        reuse=(
            W + "pressure",
            W + "chemicals",
            W + "hot-fluid",
            "common-steps/depressurize",
        ),
    ),
    Topic(
        "t-replacing-the-seals.dita",
        "task",
        "Replacing the seals",
        (SM,),
        covers="Every 24 months; torque values.",
        reuse=(W + "pressure", "common-steps/depressurize"),
    ),
    Topic(
        "t-replacing-the-display.dita",
        "task",
        "Replacing the display",
        (SM,),
        covers="Disconnect ribbon cable.",
        reuse=(W + "electrical", W + "esd", "common-steps/isolate"),
    ),
    Topic(
        "t-removing-the-meter.dita",
        "task",
        "Removing the meter",
        (SM,),
        covers="Isolate, depressurize, unbolt.",
        reuse=(
            W + "pressure",
            W + "lifting",
            "common-steps/isolate",
            "common-steps/depressurize",
        ),
    ),
    Topic(
        "t-checking-the-grounding.dita",
        "task",
        "Checking the grounding",
        (SM,),
        covers="Measure resistance between terminal 3 and pipe: below 1 ohm.",
        reuse=(W + "electrical", "common-steps/isolate"),
    ),
    Topic(
        "t-running-a-self-test.dita",
        "task",
        "Running a self-test",
        (SM,),
        covers="Hold CAL and UP for three seconds; display shows PASS or an error code.",
    ),
    Topic(
        "t-using-manual-purge-mode.dita",
        "task",
        "Using manual purge mode",
        (IOG, SM),
        covers="PROCEDURES['manual_purge'].",
    ),
    Topic(
        "t-bleeding-the-pipe.dita",
        "task",
        "Bleeding the pipe",
        (IOG, SM),
        covers="Open the bleed screw at the highest point; uses manual purge mode.",
    ),
    # References
    Topic(
        "r-specifications.dita",
        "reference",
        "Specifications",
        (IOG, SM, QS),
        covers="SPECS for both models in one properties table, each value product-conditioned.",
    ),
    Topic(
        "r-error-codes.dita",
        "reference",
        "Error codes",
        (IOG, SM, QS),
        covers="ERROR_CODES; E08 product='fm300'.",
    ),
    Topic(
        "r-menu-reference.dita",
        "reference",
        "Menu reference",
        (IOG,),
        covers="Each menu item, its values and default (SETTINGS).",
    ),
    Topic(
        "r-display-symbols.dita",
        "reference",
        "Display symbols",
        (IOG,),
        covers="Symbols and short codes: rSt, PUR, PASS, the unit symbols.",
    ),
    Topic(
        "r-factory-defaults.dita",
        "reference",
        "Factory defaults",
        (IOG, SM),
        covers="Defaults from SETTINGS and MODBUS.",
    ),
    Topic(
        "r-units-of-measure.dita",
        "reference",
        "Units of measure",
        (IOG,),
        covers="The three units and their conversion factors.",
    ),
    Topic(
        "r-modbus-registers.dita",
        "reference",
        "Modbus registers",
        (IOG, SM),
        model="fm300",
        covers="MODBUS['registers'].",
    ),
    Topic(
        "r-relay-output-ratings.dita",
        "reference",
        "Relay output ratings",
        (IOG,),
        model="fm300",
        covers="30 V DC, 1 A, resistive load.",
    ),
    Topic(
        "r-wiring-terminals.dita",
        "reference",
        "Wiring terminals",
        (IOG, SM, QS),
        covers="TERMINALS; FM300-only rows product-conditioned.",
    ),
    Topic(
        "r-pipe-sizes.dita",
        "reference",
        "Pipe sizes",
        (IOG,),
        covers="Supported DN per model and the maximum flow for each size; FM300 DN100 is 400 L/min (literal).",
    ),
    Topic(
        "r-straight-run-requirements.dita",
        "reference",
        "Straight run requirements",
        (IOG,),
        covers="Table of upstream/downstream lengths per DN.",
    ),
    Topic(
        "r-maintenance-intervals.dita",
        "reference",
        "Maintenance intervals",
        (SM,),
        covers="MAINTENANCE; battery row product='fm200'.",
    ),
    Topic(
        "r-spare-parts.dita",
        "reference",
        "Spare parts",
        (SM,),
        covers="Seal kit, battery (FM200), display module, earth rings, with part numbers FM-SP-001…",
    ),
    Topic(
        "r-torque-values.dita",
        "reference",
        "Torque values",
        (IOG, SM),
        covers="INSTALLATION['torque'].",
    ),
    Topic(
        "r-dimensions.dita",
        "reference",
        "Dimensions",
        (IOG,),
        covers="Lengths per DN; weights from SPECS.",
    ),
    Topic(
        "r-materials.dita",
        "reference",
        "Materials and chemical compatibility",
        (IOG, SM),
        covers="Body stainless steel 316L; liner PTFE; electrodes Hastelloy C.",
    ),
    Topic(
        "r-certifications.dita",
        "reference",
        "Certifications",
        (IOG,),
        covers="CE, UKCA and RoHS for both.",
    ),
    Topic(
        "r-firmware-versions.dita",
        "reference",
        "Firmware versions",
        (IOG, SM),
        covers="FIRMWARE_HISTORY as a table: version and changes.",
    ),
    Topic(
        "r-battery-specifications.dita",
        "reference",
        "Battery specifications",
        (SM,),
        model="fm200",
        covers="CR123A, 3 V, lithium, 5-year life.",
    ),
    Topic(
        "r-data-log-format.dita",
        "reference",
        "Data log format",
        (IOG, SM),
        covers="CSV columns: timestamp, flow rate, total, status.",
    ),
    # Troubleshooting (shared by the guide and the service manual)
    Topic(
        "ts-no-flow-reading.dita",
        "troubleshooting",
        "No flow reading",
        (IOG, SM),
        covers="Causes: empty pipe (E02), valves closed (E01), wrong direction (E03).",
    ),
    Topic(
        "ts-reading-fluctuates.dita",
        "troubleshooting",
        "The reading fluctuates",
        (IOG, SM),
        covers="Causes: poor earthing, too little straight run, damping too low.",
    ),
    Topic(
        "ts-display-blank.dita",
        "troubleshooting",
        "The display is blank",
        (IOG, SM),
        covers="Causes: no power (E05 when low), failed display.",
    ),
    Topic(
        "ts-modbus-no-response.dita",
        "troubleshooting",
        "Modbus doesn't respond",
        (IOG, SM),
        model="fm300",
        covers="Causes: address or baud mismatch, A/B swapped, no termination; E08.",
    ),
    Topic(
        "ts-relay-does-not-switch.dita",
        "troubleshooting",
        "A relay doesn't switch",
        (IOG, SM),
        model="fm300",
        covers="Causes: relay assigned to a different event than expected, wiring, overload.",
    ),
    # Release notes (topic type), firmware history
    Topic(
        "rn-firmware-2-1.dita",
        "topic",
        "Firmware 2.1 release notes",
        (IOG,),
        covers="FIRMWARE_HISTORY['2.1'].",
    ),
    Topic(
        "rn-firmware-2-2.dita",
        "topic",
        "Firmware 2.2 release notes",
        (IOG,),
        covers="FIRMWARE_HISTORY['2.2'].",
    ),
    Topic(
        "rn-firmware-2-3.dita",
        "topic",
        "Firmware 2.3 release notes",
        (IOG,),
        covers="FIRMWARE_HISTORY['2.3'].",
    ),
]

GLOSSARY_FILES = [f"g-{key}.dita" for key, _, _ in GLOSSARY]


def by_file() -> dict:
    return {t.file: t for t in TOPICS}


def shared() -> list:
    """Topics used by two or more maps (warehouse topics excluded)."""
    return [t for t in TOPICS if len(t.maps) > 1 and not t.file.startswith("w-")]
