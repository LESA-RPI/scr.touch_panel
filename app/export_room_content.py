"""Export the panel-owned guide/help text for browser fallback and offline review."""

import argparse
import json
from pathlib import Path
from panel_icons import KINDS
from panel_pages import START, offline_pages
from panel_twin import web_twin
from design_tokens import css
from panel_version import VERSION
import xml.etree.ElementTree as ET


def content():
    folder = Path(__file__).resolve().parents[1] / "assets/icons/svg"
    names = dict({path.stem: path.stem for path in sorted(folder.glob("*.svg"))}, **KINDS)
    icons = {}
    for key, name in names.items():
        svg = ET.parse(folder / (name + ".svg")).getroot()
        icons[key] = [
            {"tag": node.tag.split("}")[-1], "attributes": node.attrib} for node in svg
        ]
    return {
        "version": 1,
        "app_version": VERSION,
        "icons": icons,
        "start": START,
        "twin": web_twin(),
        # What can still be read while the panel does not answer; otherwise it sends the page itself.
        "pages": offline_pages(),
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
