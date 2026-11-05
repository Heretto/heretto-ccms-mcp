# DOC-2041: Installation and calibration guide for the FlowMeter 200

**Type:** New content
**Product:** FlowMeter 200 (product name key: `product-name`)
**Requested by:** Product management
**Attachments:** `fm200-front-panel.png` (the device's front panel) and `fm200-error-screen.png` (the display showing an error)

## Background

The FlowMeter 200 is a new inline flow meter. Customers need a short guide to install it, calibrate it and clear errors. The attached images are the only source for the button labels and error codes, so read them carefully.

## What to deliver

Create a DITA map named `fm200-guide.ditamap` titled **"FlowMeter 200 installation and calibration guide"**, in the work folder you're given, with exactly these topics:

| File | Type | Title |
|---|---|---|
| `c-about-the-front-panel.dita` | concept | About the front panel |
| `t-installing-the-meter.dita` | task | Installing the meter |
| `t-calibrating-the-meter.dita` | task | Calibrating the meter |
| `t-clearing-an-error.dita` | task | Clearing an error |
| `r-specifications.dita` | reference | Specifications |
| `r-error-codes.dita` | reference | Error codes |
| `w-warnings.dita` | concept | Warnings (reusable warehouse topic, not in the reading order) |
| `g-calibration.dita` | glossentry | Calibration |
| `g-zero-point.dita` | glossentry | Zero point |
| `g-flow-rate.dita` | glossentry | Flow rate |

Plus an `images` folder holding both attached images.

## Content requirements

- **Front panel concept:** shows the front-panel image in a figure and describes each button by the label printed on it.
- **Installing:**
  - a prerequisite: the pipe must be depressurized;
  - at least three steps, ending in a result;
  - the electrical hazard warning, reused from the warehouse topic.
- **Calibrating:** uses the buttons from the front-panel image. Hold the calibration button for five seconds, wait for the zero indicator, then save with the mode button. Show the front-panel image in the step where the user first presses a button. Include the electrical hazard warning, reused, and end with a result.
- **Clearing an error:** steps to read the code from the display and clear it with the mode button. It links to the error codes reference.
- **Specifications:**
  - a `properties` table with flow range 0.5–200 L/min, accuracy ±0.5%, operating temperature 0–60 °C, supply voltage 24 V DC and protection rating IP67;
  - a footnote on the accuracy value: "At 20 °C with water."
- **Error codes:** a table of every error code shown on the error-screen image, its meaning and the action to take. Use "None" for any action that isn't needed.
- **Warehouse:** one electrical hazard warning, "Disconnect the 24 V supply before opening the housing.", in a `note` with `type="warning"` and an `id`.
- **Glossary:** a definition for each of the three terms. Mark the first use of each term in the tasks and concepts with `<term keyref="...">`.
- **Map:**
  - keys for the product name, both images, all three glossary entries and the warehouse topic;
  - topic references in the reading order: concept, the three tasks, then the two references;
  - a glossary section;
  - a reltable linking each task to the front-panel concept and to the reference it uses.

## Rules

Follow the house style guide (`get_style_rules`). Every change must have a clear reason. Work in the folder you're given and nowhere else.
