"""Shared room-control labels and readiness. No hardware access or discovery."""

from scr_touch_panel_lights import PRESETS
import os

PREVIOUS_ON = {
    "label": "Warm white",
    "detail": "Ordinary office light: 3,500 K, 1,000 of 1,900.",
    "arguments": {"cct": 3500, "intensity": 1000},
}
# The sliders of Home and of White light; both front ends draw them and the website's requests are held to them.
WARM_TO_COOL = ["#f0a04b", "#f6dfb8", "#a9c8f0"]
WARMTH_WORDS = [[3700, "Warm"], [5000, "Neutral"], [99999, "Cool"]]  # what that many kelvin looks like
BRIGHTNESS = {"id": "percent", "label": "Brightness", "low": 10, "high": 100, "step": 5, "unit": "%"}
WARMTH = {"id": "kelvin", "label": "Warmth", "low": 2700, "high": 6500, "step": 100, "unit": " K",
          "words": WARMTH_WORDS, "track": WARM_TO_COOL}
WHITE_LIGHT = (
    {"id": "cct", "label": "Warmth", "low": 1600, "high": 10000, "step": 100, "unit": " K",
     "words": WARMTH_WORDS, "track": WARM_TO_COOL},
    {"id": "intensity", "label": "Brightness", "low": 0, "high": 1900, "step": 50, "unit": " of 1,900"},
)
SCENES = tuple(
    {"id": name, "label": name,
     "detail": "Everyday light, as with On." if name == "Fid" else "Room-wide colour mixture."}
    for name in PRESETS
    if name != "Off"
)
GRADIENT = {"id": "Gradient", "label": "Gradient",
            "detail": "Colours across the room."}
PROGRAMMES = (
    {"id": "Sun", "label": "Sun",
     "detail": "Colour and light-level curve, staggered across the room."},
    {"id": "Circ", "label": "Circ",
     "detail": "Colour and light-level curve across the whole room."},
)


def scaled(mix, level):
    """The same colour mix with its strongest channel at `level` percent."""
    return [round(value * level / max(mix)) for value in mix]


def scene_level(values):
    """(scene, percent) when these channels are a room scene, whole or dimmed; otherwise None."""
    level = max(values)
    return next(((name, level) for name, mix in PRESETS.items()
                 if any(mix) and level and scaled(mix, level) == list(values)), None)


def light_level(light):
    """How bright this (action, arguments) light is, in percent of full; None when it has no single level."""
    action, arguments = light or (None, None)
    if action == "cct":
        return arguments["intensity"] * 100 / WHITE_LIGHT[1]["high"]
    return max(arguments["values"]) if action == "channels" else None


def dimmed(light, percent, mix=None):
    """`light`, an (action, arguments) pair, at `percent` of full. Returns (new light, colour mix) or the
    reason there is none. The mix is kept between changes, so dimming down and back up ends at the same colour."""
    now = light_level(light)
    if now is None:
        return "This light has no single level to change."
    if not now:
        return "Turn the lights on first."
    action, arguments = light
    if action == "cct":
        return ("cct", dict(arguments, intensity=round(percent * WHITE_LIGHT[1]["high"] / 100))), None
    values = arguments["values"]
    if not mix or scaled(mix, now) != list(values):
        scene = scene_level(values)
        mix = list(PRESETS[scene[0]] if scene else values)
    return ("channels", {"values": scaled(mix, percent)}), mix


def warmed(light, kelvin):
    """Plain white of this warmth, as bright as `light` is, or the reason there is none."""
    now = light_level(light)
    if now == 0:
        return "Turn the lights on first."
    level = PREVIOUS_ON["arguments"]["intensity"] if now is None else round(now * WHITE_LIGHT[1]["high"] / 100)
    return "cct", {"cct": kelvin, "intensity": level}


UNAVAILABLE_LIGHTING = "Lighting programmes are unavailable while the room connection is not configured."
BLIND_ACTIONS = (
    ("lift", "Lift"),
    ("open", "Open slats"),
    ("close", "Close"),
)


def blind_readiness(enabled, connected, busy=False):
    if not connected:
        return {
            "enabled": bool(enabled),
            "connected": False,
            "available": False,
            "detail": "Disabled",
            "reason": "Not connected",
        }
    if not enabled:
        return {
            "enabled": False,
            "connected": bool(connected),
            "available": False,
            "detail": "Disabled",
            "reason": "Locked in settings",
        }
    if busy:
        return {
            "enabled": True,
            "connected": True,
            "available": False,
            "detail": "Busy",
            "reason": "Room controls busy",
        }
    return {
        "enabled": True,
        "connected": True,
        "available": True,
        "detail": "Ready",
        "reason": "Ready",
    }

# Room website shown as a QR code on the panel's About page. After changing it,
# regenerate the image: npx qrcode -o assets/website-qr.png -w 200 -q 2 "<address>"
WEBSITE_URL = "http://192.168.0.28:8768/"
# The room host confirmed this name. Other deployments can override it privately.
DEFAULT_ROOM_NETWORK_NAME = "SCR_AP"
ROOM_NETWORK_NAME = os.environ.get("SCR_ROOM_NETWORK_NAME", DEFAULT_ROOM_NETWORK_NAME).strip()
# Native panel display only: never export this value to browser content or state.
ROOM_NETWORK_PASSWORD = os.environ.get("SCR_ROOM_NETWORK_PASSWORD", "")
