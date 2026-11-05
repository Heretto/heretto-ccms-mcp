"""The ticket's attachments, drawn so the test knows exactly what they show.

The labels and error codes here are the facts the agents must read from the
images and carry into the content.
"""

from pathlib import Path

BUTTONS = ["CAL", "MODE"]
INDICATOR = "ZERO"
ERROR_CODES = {
    "E01": "LOW FLOW",
    "E02": "AIR IN PIPE",
    "E07": "SENSOR FAULT",
}
ALARM_CODE = ("E09", "HIGH FLOW")
ALARM_LIMIT = "150 L/min"


def _font(size: int):
    from PIL import ImageFont

    return ImageFont.load_default(size=size)


def front_panel(path: Path) -> None:
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (900, 420), "#e8ecef")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle([20, 20, 880, 400], radius=24, outline="#333", width=4)
    draw.text((50, 40), "FlowMeter 200", fill="#111", font=_font(40))
    draw.rectangle([50, 110, 500, 230], fill="#1d2b36")
    draw.text((70, 150), "12.5 L/min", fill="#7dff9a", font=_font(48))
    # The zero indicator light, labelled under it.
    draw.ellipse([600, 140, 650, 190], fill="#7dff9a", outline="#333", width=3)
    draw.text((588, 200), INDICATOR, fill="#111", font=_font(28))
    for i, label in enumerate(BUTTONS):
        x = 120 + i * 260
        draw.rounded_rectangle(
            [x, 280, x + 190, 360], radius=14, fill="#d6dde3", outline="#333", width=3
        )
        draw.text((x + 60, 302), label, fill="#111", font=_font(34))
    image.save(path)


def error_screen(path: Path) -> None:
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (900, 420), "#1d2b36")
    draw = ImageDraw.Draw(image)
    draw.text((40, 30), "FlowMeter 200  -  ERROR LOG", fill="#ffcc66", font=_font(36))
    for i, (code, meaning) in enumerate(ERROR_CODES.items()):
        draw.text(
            (60, 120 + i * 80), f"{code}   {meaning}", fill="#ff8080", font=_font(40)
        )
    image.save(path)


def write_attachments(folder: Path) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    panel, errors = folder / "fm200-front-panel.png", folder / "fm200-error-screen.png"
    front_panel(panel)
    error_screen(errors)
    return [panel, errors]


def alarm_screen(path: Path) -> None:
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (900, 420), "#1d2b36")
    draw = ImageDraw.Draw(image)
    draw.text((40, 30), "ALARM ACTIVE", fill="#ffcc66", font=_font(40))
    draw.text(
        (60, 140), f"{ALARM_CODE[0]}   {ALARM_CODE[1]}", fill="#ff8080", font=_font(48)
    )
    draw.text(
        (60, 240),
        f"LIMIT {ALARM_LIMIT}   FLOW 172.5 L/min",
        fill="#7dff9a",
        font=_font(34),
    )
    image.save(path)


def write_alarm_attachment(folder: Path) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "fm200-alarm-screen.png"
    alarm_screen(path)
    return [path]
