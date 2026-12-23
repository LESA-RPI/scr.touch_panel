"""Generated browser content must follow the panel's owned guidance and controls."""

import json
from pathlib import Path

from export_room_content import content
from design_tokens import css
from panel_version import VERSION
from room_controls import SCENES, GRADIENT, PROGRAMMES
from scr_touch_panel_lights import PRESETS


def test_browser_fallback_is_current_generated_content():
    path = Path(__file__).resolve().parents[1] / "browser/room-content.json"
    assert json.loads(path.read_text(encoding="utf-8")) == json.loads(
        json.dumps(content())
    ), "Run python app/export_room_content.py browser/room-content.json"
    assert content()["app_version"] == VERSION
    tokens = Path(__file__).resolve().parents[1] / "browser/tokens.css"
    assert tokens.read_text(encoding="utf-8") == css(), "Regenerate browser/tokens.css"


def test_scenes_and_programmes_stay_separate_things():
    assert set(scene["id"] for scene in SCENES) == set(PRESETS) - {"Off"}
    assert GRADIENT["id"] not in PRESETS
    assert {programme["id"] for programme in PROGRAMMES} == {"Sun", "Circ"}
