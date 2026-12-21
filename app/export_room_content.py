"""Export the panel-owned guide/help text for browser fallback and offline review."""

import argparse
import json
from pathlib import Path
from panel_guides import DEMO, SUPPORT, GUIDE_SECTIONS
from panel_twin import web_twin
from preferences import SETTINGS
from design_tokens import css
from help_reference import reference
from room_actions import RESTART_NAMES, RESTART_NOTES, WEBSITE_RESTARTS
from room_controls import (
    SCENES,
    GRADIENT,
    PROGRAMMES,
    BLIND_ACTIONS,
    PRESETS,
    PREVIOUS_ON,
    WHITE_LIGHT,
    DEFAULT_ROOM_NETWORK_NAME,
)
from panel_version import VERSION
from panel_common import CHANNELS, CHANNEL_COLOURS
import xml.etree.ElementTree as ET


def content():
    names = {
        "tools": "sliders-horizontal",
        "home": "house",
        "lighting": "lightbulb",
        "white": "lightbulb",
        "off": "lightbulb-off",
        "scenes": "layers",
        "sensors": "flask-conical",
        "appearance": "sun-moon",
        "clock": "calendar-days",
        "screen": "monitor",
        "system": "activity",
        "about": "info",
        "guide": "book-open",
        "help": "circle-question-mark",
        "tour": "book-open",
        "legacy": "external-link",
    }
    names.update(
        {
            "weather-" + name: name
            for name in (
                "sun",
                "moon",
                "cloud-sun",
                "cloud-moon",
                "cloud",
                "cloud-rain",
                "cloud-snow",
                "cloud-lightning",
                "cloud-fog",
                "circle-question-mark",
            )
        }
    )
    folder = Path(__file__).resolve().parents[1] / "assets/icons/svg"
    names.update({path.stem: path.stem for path in sorted(folder.glob("*.svg"))})
    icons = {}
    for key, name in names.items():
        svg = ET.parse(
            Path(__file__).resolve().parents[1] / "assets/icons/svg" / (name + ".svg")
        ).getroot()
        icons[key] = [
            {"tag": node.tag.split("}")[-1], "attributes": node.attrib} for node in svg
        ]
    return {
        "version": 1,
        "app_version": VERSION,
        "icons": icons,
        "scenes": SCENES,
        "gradient": GRADIENT,
        "programmes": PROGRAMMES,
        "presets": PRESETS,
        "previous_on": PREVIOUS_ON,
        "white_light": WHITE_LIGHT,
        "blind_actions": BLIND_ACTIONS,
        "network_name": DEFAULT_ROOM_NETWORK_NAME,
        "channels": [{"label": name, "colour": colour} for name, colour in zip(CHANNELS, CHANNEL_COLOURS)],
        "settings": [dict(item._asdict(), key=key) for key, item in SETTINGS.items()],
        "restarts": [{"verb": verb, "label": RESTART_NAMES[verb], "text": RESTART_NOTES[verb]}
                     for verb in WEBSITE_RESTARTS],
        "guide": list(DEMO),
        "guide_sections": GUIDE_SECTIONS,
        "twin": web_twin(),
        "help": [
            {
                "title": title,
                "text": text,
                "commands": commands,
                "reference": reference(title),
            }
            for title, kind, text, commands in SUPPORT
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output")
    args = parser.parse_args()
    Path(args.output).write_text(
        "{\n" + ",\n".join('"%s": %s' % (key, json.dumps(value, ensure_ascii=False, separators=(",", ":")))
                            for key, value in content().items()) + "\n}\n", encoding="utf-8"
    )  # one line per topic: small to load, and a change shows which topic changed
    # The website's design tokens come from the same source as the panel's.
    Path(args.output).with_name("tokens.css").write_text(css(), encoding="utf-8")
