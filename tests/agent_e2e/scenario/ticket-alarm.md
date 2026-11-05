# DOC-2077: Document the high-flow alarm (firmware 2.1)

**Type:** Update to existing content
**Product:** FlowMeter 200
**Requested by:** Engineering
**Attachment:** `fm200-alarm-screen.png` (the display while the alarm is active)

## From the engineering spec

Firmware 2.1 adds a high-flow alarm. The user sets an **alarm threshold** between 10 and 200 L/min, in steps of 5 L/min. When the flow goes above the threshold, the display shows an error code and the ZERO light flashes until the flow drops back below the threshold.

To set the threshold on the device, the user holds MODE for three seconds until the display shows ALM, presses CAL to raise the threshold by 5 L/min (it wraps from 200 back to 10), and holds MODE for three seconds again to save it. The default threshold is 150 L/min.

The error code and its text are shown on the attached screen image.

## What to do

Update the existing FlowMeter 200 guide in the work folder so customers can find and use the alarm:

- Add whatever topics this needs, following the house style and the existing guide's conventions, and put them in the map where a reader would expect them.
- Update every existing topic that this change affects.
- Add "alarm threshold" to the glossary.
- Keep everything else in the guide as it is, including other people's review comments.
