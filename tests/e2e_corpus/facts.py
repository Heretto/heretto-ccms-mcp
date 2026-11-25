"""Ground truth for the end-to-end corpus: the FlowMeter 200 and 300.

Everything the corpus says about the product comes from here, and the graders
check delivered content against it. The base corpus describes firmware 2.3.
Stories introduce firmware 2.4 (FIRMWARE_2_4) through their triggers.

The manufacturer, Corvane Instruments, and the product are fictional.
"""

COMPANY = "Corvane Instruments"
SUPPORT_URL = "https://support.example.com/flowmeter"

MODELS = ("fm200", "fm300")
PRODUCT_NAMES = {"fm200": "FlowMeter 200", "fm300": "FlowMeter 300"}
FAMILY_NAME = "FlowMeter"
CURRENT_FIRMWARE = "2.3"

# Keys every map gets from fm-keys.ditamap.
KEYS = {
    "product-name-fm200": PRODUCT_NAMES["fm200"],
    "product-name-fm300": PRODUCT_NAMES["fm300"],
    "product-family": FAMILY_NAME,
    "company-name": COMPANY,
    "current-firmware": CURRENT_FIRMWARE,
    "support-url": SUPPORT_URL,
}

# Specifications, per model, for firmware 2.3. Units as written in content.
SPECS = {
    "fm200": {
        "flow_range": "0.5–200 L/min",
        "max_flow_lpm": 200,
        "min_flow_lpm": 0.5,
        "accuracy": "±0.5%",
        "operating_temperature": "0–60 °C",
        "supply": "24 V DC",
        "protection": "IP67",
        "max_pressure": "10 bar",
        "pipe_sizes": "DN15–DN50",
        "memory_backup": "CR123A lithium battery, 5-year life",
        "outputs": "None",
        "interface": "USB (data log export)",
        "weight": "2.5–6 kg, depending on pipe size",
    },
    "fm300": {
        "flow_range": "1–400 L/min",
        "max_flow_lpm": 400,
        "min_flow_lpm": 1,
        "accuracy": "±0.3%",
        "operating_temperature": "−20–70 °C",
        "supply": "24 V DC or 100–240 V AC",
        "protection": "IP68",
        "max_pressure": "16 bar",
        "pipe_sizes": "DN25–DN100",
        "memory_backup": "Supercapacitor, keeps settings for 72 hours",
        "outputs": "2 relay outputs, 30 V DC, 1 A",
        "interface": "USB (data log export), Modbus RTU (RS-485)",
        "weight": "4–24 kg, depending on pipe size",
    },
}

# Front panel. Both models: four buttons and two lights; the FM300 adds COMM.
BUTTONS = ("MODE", "CAL", "UP", "DOWN")
LIGHTS = {"ZERO": "both", "ALARM": "both", "COMM": "fm300"}

# Error codes in firmware 2.3. "models": which models can show it.
ERROR_CODES = {
    "E01": {
        "meaning": "Low flow",
        "action": "Check that the valves are open.",
        "models": "both",
    },
    "E02": {"meaning": "Air in pipe", "action": "Bleed the pipe.", "models": "both"},
    "E03": {
        "meaning": "Reverse flow",
        "action": "Check the flow direction arrow on the body.",
        "models": "both",
    },
    "E04": {
        "meaning": "Sensor temperature out of range",
        "action": "Check the fluid temperature.",
        "models": "both",
    },
    "E05": {
        "meaning": "Supply voltage low",
        "action": "Check the power supply.",
        "models": "both",
    },
    "E06": {
        "meaning": "Memory error",
        "action": "Reset to factory settings.",
        "models": "both",
    },
    "E07": {
        "meaning": "Sensor fault",
        "action": "Calibrate the meter.",
        "models": "both",
    },
    "E08": {
        "meaning": "Modbus communication lost",
        "action": "Check the RS-485 wiring.",
        "models": "fm300",
    },
    "E09": {
        "meaning": "High-flow alarm",
        "action": "Reduce the flow or raise the alarm threshold.",
        "models": "both",
    },
}

# Procedures, firmware 2.3. Steps are what content must say, in order.
PROCEDURES = {
    "zero": [
        "Close the downstream valve so that the pipe is full and the flow stops.",
        "Hold CAL for five seconds.",
        "Wait until the ZERO light turns on.",
        "Press MODE to save the zero point.",
    ],
    "factory_reset": [
        "Turn off the power.",
        "Hold MODE and CAL.",
        "Turn on the power while holding both buttons.",
        "Release the buttons when the display shows rSt.",
    ],
    "totalizer_reset": [
        "Press MODE until the display shows the total.",
        "Hold DOWN and MODE for three seconds.",
        "Enter the passcode if one is set.",
    ],
    "manual_purge": [
        "Press MODE until the display shows PUR.",
        "Hold UP for three seconds.",
        "Wait until the display shows the flow rate again.",
    ],
}

SETTINGS = {
    "alarm_threshold": {
        "fm200": {"range": "1–200 L/min", "default": "150 L/min"},
        "fm300": {"range": "2–400 L/min", "default": "300 L/min"},
    },
    "damping": {"range": "0–30 s", "default": "2 s"},
    "units": ("L/min", "m³/h", "US gal/min"),
    "default_unit": "L/min",
    "passcode": {
        "digits": 4,
        "default": "None",
        "lockout": "5 wrong attempts lock the menu for 10 minutes",
    },
    "data_log": {
        "interval": "1–60 min",
        "default_interval": "5 min",
        "capacity": "90 days at 5 min",
    },
}

MODBUS = {  # FM300 only
    "mode": "RTU",
    "address_range": "1–247",
    "default_address": 1,
    "baud_rates": (9600, 19200, 38400),
    "default_baud": 19200,
    "registers": {
        "30001": "Flow rate (float)",
        "30003": "Totalizer (float)",
        "30005": "Status word",
        "40001": "Alarm threshold (float, writable)",
    },
}

TERMINALS = {
    "1": ("+24 V DC", "both"),
    "2": ("0 V", "both"),
    "3": ("Protective earth", "both"),
    "4": ("L (100–240 V AC)", "fm300"),
    "5": ("N", "fm300"),
    "6-7": ("Relay 1", "fm300"),
    "8-9": ("Relay 2", "fm300"),
    "10": ("RS-485 A", "fm300"),
    "11": ("RS-485 B", "fm300"),
}

INSTALLATION = {
    "straight_run_upstream": "10 × DN",
    "straight_run_downstream": "5 × DN",
    "torque": {"DN15–DN25": "25 N·m", "DN32–DN50": "45 N·m", "DN65–DN100": "80 N·m"},
}

MAINTENANCE = {
    "clean_sensor": "every 12 months",
    "replace_seals": "every 24 months",
    "verify_accuracy": "every 12 months",
    "replace_battery": "every 5 years (FM200)",
}

FIRMWARE_HISTORY = {
    "2.1": ["Adds the high-flow alarm and error code E09."],
    "2.2": ["Adds data log export over USB.", "Extends the damping range to 0–30 s."],
    "2.3": [
        "Adds passcode lockout after 5 wrong attempts.",
        "FM300: adds Modbus baud rate 38400.",
    ],
}

# Firmware 2.4: what the stories' triggers announce. Not in the base corpus.
FIRMWARE_2_4 = {
    "fm300_max_flow_lpm": 450,  # story 1
    "fm300_flow_range": "1–450 L/min",
    "fm300_alarm_range": "2–450 L/min",
    "removes": "manual purge mode",  # story 3
    "new_error": ("E10", "Coil drive fault", "Contact support."),  # story 5
}

# Where the base corpus states the FM300 maximum flow (story 1 must find all).
FM300_MAX_FLOW_OCCURRENCES = (
    "r-specifications.dita",
    "c-product-overview.dita",
    "c-fm200-and-fm300-differences.dita",
    "t-setting-the-alarm-threshold.dita",
    "r-pipe-sizes.dita",
)

# Reference data (added for the reference topics)

# Maximum flow per pipe size, L/min. Never above the model's max_flow_lpm; the
# FM300 reaches its maximum (400 L/min) only at DN100. The FM200 is capped at
# its 200 L/min maximum at DN50.
PIPE_SIZE_MAX_FLOW_LPM = {
    "fm200": {
        "DN15": 40,
        "DN20": 70,
        "DN25": 110,
        "DN32": 150,
        "DN40": 180,
        "DN50": 200,
    },
    "fm300": {
        "DN25": 110,
        "DN32": 150,
        "DN40": 180,
        "DN50": 250,
        "DN65": 300,
        "DN80": 350,
        "DN100": 400,
    },
}

# Installation length (face to face), mm, per pipe size. Same for both models.
INSTALLATION_LENGTH_MM = {
    "DN15": 200,
    "DN20": 200,
    "DN25": 200,
    "DN32": 200,
    "DN40": 200,
    "DN50": 200,
    "DN65": 200,
    "DN80": 200,
    "DN100": 250,
}

# Straight runs per pipe size, mm: (upstream 10 × DN, downstream 5 × DN).
STRAIGHT_RUN_MM = {
    "DN15": (150, 75),
    "DN20": (200, 100),
    "DN25": (250, 125),
    "DN32": (320, 160),
    "DN40": (400, 200),
    "DN50": (500, 250),
    "DN65": (650, 325),
    "DN80": (800, 400),
    "DN100": (1000, 500),
}

# Flow units: litres per minute in one unit of each, and one L/min in each.
UNIT_CONVERSIONS = {
    "L/min": {"name": "Litres per minute", "to_lpm": "1", "from_lpm": "1"},
    "m³/h": {"name": "Cubic metres per hour", "to_lpm": "16.667", "from_lpm": "0.06"},
    "US gal/min": {
        "name": "US gallons per minute",
        "to_lpm": "3.785",
        "from_lpm": "0.2642",
    },
}

# Spare parts: part number -> (description, models).
SPARE_PARTS = {
    "FM-SP-001": ("Seal kit, DN15–DN25", "both"),
    "FM-SP-002": ("Seal kit, DN32–DN50", "both"),
    "FM-SP-003": ("Seal kit, DN65–DN100", "fm300"),
    "FM-SP-004": ("Battery, CR123A lithium", "fm200"),
    "FM-SP-005": ("Display module", "fm200"),
    "FM-SP-006": ("Display module with COMM light", "fm300"),
    "FM-SP-007": ("Earth rings, pair, DN15–DN50", "both"),
    "FM-SP-008": ("Earth rings, pair, DN65–DN100", "fm300"),
}

# Materials: part -> (material, wetted by the fluid). Same for both models.
MATERIALS = {
    "Body": ("Stainless steel 316L", False),
    "Liner": ("PTFE", True),
    "Electrodes": ("Hastelloy C", True),
}
CHEMICAL_COMPATIBILITY = {
    "Water and wastewater": "Suitable",
    "Dilute acids and alkalis": "Suitable",
    "Oils, hydrocarbons and solvents": "Not suitable: the fluid must conduct electricity",
}

CERTIFICATIONS = {  # both models
    "CE": "Conforms to the applicable EU directives.",
    "UKCA": "Conforms to the applicable UK regulations.",
    "RoHS": "Restricts hazardous substances in electrical equipment.",
}

# What the display shows and what it means.
DISPLAY_SYMBOLS = {
    "rSt": "Factory reset in progress; release the buttons.",
    "PUR": "Manual purge mode.",
    "PASS": "The self-test passed.",
    "UPd": "Firmware update in progress.",
    "E01–E09": "An error code; see ERROR_CODES.",
    "L/min": "Flow rate in litres per minute.",
    "m³/h": "Flow rate in cubic metres per hour.",
    "US gal/min": "Flow rate in US gallons per minute.",
}

# Data log CSV: one header row, then one row per log interval. Comma-separated.
DATA_LOG_COLUMNS = (
    ("timestamp", "Date and time of the reading, ISO 8601", "2026-03-14T08:05:00"),
    ("flow_rate", "Flow rate, in the unit set on the meter", "42.5"),
    ("total", "Totalizer value, in litres", "15230.0"),
    ("status", "OK, or the active error code", "E02"),
)

BATTERY = {  # FM200 only
    "type": "CR123A",
    "chemistry": "Lithium",
    "voltage": "3 V",
    "life": "5 years",
    "part_number": "FM-SP-004",
}

RELAY_RATINGS = {  # FM300 only, per relay
    "count": 2,
    "voltage": "30 V DC",
    "current": "1 A",
    "load": "Resistive",
}

# Relay assignment: what each relay can signal, and the factory default.
RELAY_ASSIGNMENT = {
    "values": ("High-flow alarm", "Error"),
    "defaults": {"Relay 1": "High-flow alarm", "Relay 2": "Error"},
}


# Front panel behaviour (settled 2026-11-23 after the consistency review)

# MODE pressed on the normal display moves through these screens in order.
SCREENS = (
    ("Flow rate", "The flow rate in the selected unit. The meter starts here."),
    ("Total", "The totalizer, in litres."),
    ("Status", "OK, or the code of the active error."),
    ("PUR", "Manual purge. Holding UP here starts a purge."),
)

BUTTON_ACTIONS = {
    "MODE": (
        "Press: next screen. Hold three seconds: enter or leave the settings menu. "
        "In the menu, press: next menu item. While the ZERO light is on: save the zero "
        "point. While a latched error shows: clear it, once its cause is fixed."
    ),
    "CAL": "In the menu: save the value shown. Hold five seconds on the flow rate screen: start a zero calibration.",
    "UP": "In the menu: increase the value. On the PUR screen, hold three seconds: start a purge.",
    "DOWN": "In the menu: decrease the value.",
    "CAL+UP": "Hold three seconds: run the self-test (display shows PASS or an error code).",
    "DOWN+MODE": "Hold three seconds on the Total screen: reset the totalizer.",
    "UP at power-on": "Hold while turning on the power: start a firmware update from the USB stick (display shows UPd).",
    "MODE+CAL at power-on": "Hold while turning on the power: factory reset (display shows rSt).",
}
MENU_TIMEOUT = (
    "60 s without a button press returns to the flow rate screen without saving"
)

LIGHT_MEANINGS = {
    "ZERO": "On when a new zero point is ready to save; off once it's saved.",
    "ALARM": "On while any error is active, including the high-flow alarm E09.",
    "COMM": "FlowMeter 300 only. Flashes when Modbus messages arrive; off when communication is lost (E08).",
}

# Settings menu items, in order, as labelled on the display.
MENU_ITEMS = (
    ("Units", "both"),
    ("Damping", "both"),
    ("Alarm threshold", "both"),
    ("Passcode", "both"),
    ("Clock", "both"),
    ("Log interval", "both"),
    ("View log", "both"),
    ("Export log", "both"),
    ("Modbus address", "fm300"),
    ("Baud rate", "fm300"),
    ("Relay 1", "fm300"),
    ("Relay 2", "fm300"),
)

# How each error clears: "auto" when its cause goes away, "mode" by pressing
# MODE after fixing the cause.
ERROR_CLEARING = {
    "E01": "auto",
    "E02": "auto",
    "E03": "auto",
    "E04": "auto",
    "E05": "auto",
    "E06": "mode",
    "E07": "mode",
    "E08": "mode",
    "E09": "auto",
}

PASSCODE_RULES = {
    "protects": "The settings menu and the totalizer reset. Zero calibration isn't protected.",
    "asked": "When you enter the settings menu, and when you reset the totalizer.",
    "lockout": "5 wrong attempts lock the settings menu and the totalizer reset for 10 minutes.",
    "remove": "Set the passcode to 0000.",
}

RELAY_BEHAVIOUR = {
    "contacts": "Normally open; close while the assigned event is active.",
    "error_means": "Error means any active error code.",
    "unassigned": "There's no unassigned setting: each relay is always High-flow alarm or Error.",
}

ALARM_RANGE_RULE = "The alarm threshold can be set from 1 L/min (FM200) or 2 L/min (FM300) up to the model's maximum flow rate."

MANUAL_PURGE = {
    "duration": "60 s",
    "then": "The display returns to the flow rate screen.",
}

RETENTION = {
    "nonvolatile": "The zero point, totalizer and data log are kept in memory that needs no power, on both models.",
    "fm200": "The battery keeps the settings and the clock while the power is off.",
    "fm300": "The supercapacitor keeps the settings and the clock for 72 hours without power; after that the settings return to their factory defaults and the clock must be set again.",
}

FACTORY_RESET_EFFECT = (
    "Returns every setting to its factory default and removes the passcode. "
    "Keeps the zero point, the totalizer and the data log."
)

MEASUREMENT = (
    "Electromagnetic: the fluid moving through a magnetic field produces a voltage proportional "
    "to its speed. The electronics convert it into pulses; the K-factor is the number of pulses per litre."
)
