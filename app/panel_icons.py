"""Pinned Lucide artwork shared by panel controls and weather presentations."""

from pathlib import Path
from design_tokens import THEMES, WEATHER_ACCENTS

ASSETS = Path(__file__).resolve().parents[1] / "assets" / "icons"
KINDS = {  # the pages and buttons that are not named after their drawing; the website gets the same list
    "home": "house",
    "lights": "lightbulb",
    "help": "circle-question-mark",
    "tour": "book-open",
    "settings": "sliders-horizontal",
    "on": "lightbulb",
    "off": "lightbulb-off",
    "undo": "undo-2",
    "dropdown": "chevron-right",  # turned downwards
}


def control(kind, colour, size=32):
    from PIL import Image

    name = KINDS.get(kind, kind)
    with Image.open(str(ASSETS / "masks" / (name + ".png"))) as source:
        mask = source.getchannel("A").resize((size, size), Image.Resampling.LANCZOS)
    image = Image.new("RGBA", (size, size), colour)
    image.putalpha(mask)
    return image.rotate(-90) if kind == "dropdown" else image


def weather_kind(code, night=False):
    if code == 0:
        return "moon" if night else "sun"
    if code in (1, 2):
        return "cloud-moon" if night else "cloud-sun"
    if code == 3:
        return "cloud"
    if code in (45, 48):
        return "cloud-fog"
    if code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82):
        return "cloud-rain"
    if code in (71, 73, 75, 77, 85, 86):
        return "cloud-snow"
    if code in (95, 96, 99):
        return "cloud-lightning"
    return "circle-question-mark"


def weather(name, theme, size):
    from PIL import Image

    with Image.open(str(ASSETS / "weather" / (name + "-" + theme + ".png"))) as source:
        image = Image.new(
            "RGBA", source.size, THEMES[theme][WEATHER_ACCENTS.get(name, "icon_colour")]
        )
        image.putalpha(source.getchannel("A"))
        return image.resize((size, size), Image.Resampling.LANCZOS)
