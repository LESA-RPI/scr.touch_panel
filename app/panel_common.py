"""Shared panel values and pure presentation helpers; no controller instance."""

from scr_touch_panel_lights import PRESETS
from room_controls import BLIND_ACTIONS
import argparse
import os
from scr_touch_panel_lights import setter_words
import subprocess

FONT = "Cantarell"
# The panel's whole design system: four text styles, one spacing step, one touch height.
# Pages use these names; only the clock, weather and Home's two big light buttons go larger.
TEXT = {"title": 25, "heading": 20, "body": 17, "small": 14}
GAP = 8      # between related items; sections are 2 × GAP apart
TOUCH = 56   # every button row and selector
CHANNELS = ("Blue 1", "Blue 2", "Blue 3", "Lime", "Amber", "Orange", "Red 1", "Red 2")
CHANNEL_COLOURS = (
    "#4764bc",
    "#337cb9",
    "#2198c2",
    "#86a83b",
    "#c69c32",
    "#d47d34",
    "#ba6052",
    "#a84658",
)
# Settings pages, in the website's order and wording; Lights is its own rail item.
SETTINGS_PAGES = [
    ("Screen", "screen"),
    ("Appearance", "appearance"),
    ("Date & weather", "clock"),
    ("System", "system"),
    ("About", "about"),
]
ADVANCED_PAGES = [("Lights", "lighting")] + SETTINGS_PAGES
# Only presentation references travel with retained pages. Controller state, intent
# generations and preferences always belong to the live Panel, never a cached page.
PAGE_REFERENCES = (
    "programme_buttons",
    "light_buttons",
    "home_power_buttons",
    "blind_buttons",
    "blind_status_label",
    "system_blind_status_label",
    "light_feedback_card",
    "recovery_label",
    "recovery_button",
    "restart_button",
    "services_button",
    "power_cycle_button",
    "legacy_button",
    "power_buttons",
    "home_blind_row",
    "weather_symbol",
    "weather_symbol_size",
    "weather_symbol_key",
    "weather_symbol_item",
    "weather_metric_cells",
    "weather_metric_values",
    "weather_notice",
    "daylight_label",
    "daylight_canvas",
    "daylight_drawn",
    "weather_rendered_minute",
)
TIPS = {
    "Lights on": "Applies the everyday Fid scene to all lights. Warm white is under Lighting → White light.",
    "Lights off": "Sends zero drive to all light channels. The panel screen stays on.",
    "Advanced controls": "Adjust eight colour-channel drives. Values are controller percentages, not measured light.",
    "Room": "Everyday lighting. Changes send automatically after your touch settles.",
    "Visitor": "Room introduction and a large clock. Opening this page does not change lighting.",
    "System": "Panel resources and advertised room services. Presence does not prove sensor health.",
    "Legacy": "Opens the original room app, keeping current lighting. Its Home button returns here.",
    "Original fallback": "Opens the untouched original application after releasing the shared controller. Return with Home.",
    "Blank screen": "Shows black pixels. Hold still for 2 seconds to return; the backlight remains on.",
    "Settings": "Appearance, date/time and screen options. Appearance choices can be saved on this device.",
    "About panel": "Panel credits and source repository. No room settings change.",
}


def set_changed(variable, value):
    """Avoid scheduling redraws for unchanged clock/status values."""
    if not hasattr(variable, "get") or variable.get() != value:
        variable.set(value)


def boot_identity():
    try:
        with open("/proc/sys/kernel/random/boot_id") as stream:
            return stream.read().strip()
    except IOError:
        return None


def health():
    result = {}
    try:
        with open("/proc/meminfo") as stream:
            memory = dict((line.split(":")[0], int(line.split()[1])) for line in stream)
        result.update(
            ram_available=memory["MemAvailable"] // 1024,
            ram_total=memory["MemTotal"] // 1024,
            load=os.getloadavg()[0],
        )
        disk = os.statvfs("/")
        result.update(
            disk_available=disk.f_bavail * disk.f_frsize / float(2**30),
            disk_used=100 * (1 - disk.f_bfree / float(disk.f_blocks)),
        )
        with open("/sys/class/thermal/thermal_zone0/temp") as stream:
            result["temperature"] = float(stream.read()) / 1000
        with open("/proc/uptime") as stream:
            result["uptime"] = float(stream.read().split()[0]) / 86400
    except (IOError, OSError, KeyError, ValueError) as error:
        result["error"] = str(error)
    # SCR_PANEL_POWER_WARNINGS=0 (deployment.env) hides supply-voltage warnings
    # on a Pi whose known supply dips are accepted.
    if os.environ.get("SCR_PANEL_POWER_WARNINGS", "1") == "0":
        result["power"] = "Not monitored"
        return result
    try:
        reply = (
            subprocess.check_output(["timeout", "2", "vcgencmd", "get_throttled"])
            .decode("ascii")
            .strip()
        )
        flags = int(reply.split("=")[1], 16)
        result["power_warning"] = bool(flags & (1 | 1 << 16))
        if flags & 1:
            result["power"] = "Under-voltage now. Check the Pi power supply."
        elif flags & (1 << 16):
            result["power"] = "Under-voltage happened since the last restart. Check the Pi power supply."
        else:
            result["power"] = "OK"
    except (OSError, ValueError, IndexError, subprocess.CalledProcessError):
        result["power"] = "Power status unavailable"
    return result


def clock_minutes(text):
    try:
        hours, minutes = map(int, text.split(":"))
        if not 0 <= hours <= 23 or not 0 <= minutes <= 59:
            raise ValueError()
        return 60 * hours + minutes
    except ValueError:
        raise argparse.ArgumentTypeError("Use HH:MM in the panel local timezone")


def scheduled_theme(now, light_at, dark_at):
    light = (
        light_at <= now < dark_at
        if light_at < dark_at
        else now >= light_at or now < dark_at
    )
    return "light" if light else "dark"


# Every request the panel sends its light helper, and the reply that confirms it.
# Requests, replies, recovery and Undo all read these, so a new action is added once.
HELPER_ACTIONS = {
    "acquire": "ready", "return_legacy": "ready", "check": "checked", "release": "released",
    "cct": "completed", "channels": "completed", "gradient": "completed",
    "programme": "completed", "blind": "completed",
}
SETTINGS = ("cct", "channels", "gradient")  # one light setting: confirmed by readback, undoable
LIGHT_WRITES = SETTINGS + ("programme",)  # change the lights
WRITES = LIGHT_WRITES + ("blind",)  # change the room: blocked by the restart interlock, saved first


def light_selection(action, arguments):
    """Describe requested controller inputs; never imply optical measurement."""
    if action == "gradient":
        return "Gradient scene"
    if action == "programme":
        return "Stop programmes" if arguments["name"] == "Stop" else arguments["name"] + " programme"
    if action == "blind":
        return dict(BLIND_ACTIONS)[arguments["name"]]
    if action == "cct":
        return "%d K input / level %d" % (arguments["cct"], arguments["intensity"])
    values = tuple(arguments["values"])
    for name, preset in PRESETS.items():
        if values == preset:
            return name + " scene"
    return "Custom eight-channel mix"


def confirmation_age(now, confirmed_at):
    if confirmed_at is None:
        return ""
    seconds = max(0, now - confirmed_at)
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return "%d min ago" % (seconds // 60)
    if seconds < 86400:
        return "%d h ago" % (seconds // 3600)
    return "%d d ago" % (seconds // 86400)


def light_problem(response, previous=""):
    """Name the light behind a fixture problem, in words a room user can act on."""
    def position(value):
        if (isinstance(value, list) and len(value) == 2
                and all(type(v) is int and 0 <= v <= 9 for v in value)):
            return "light %d,%d" % tuple(value)
        return None

    fixture = position(response.get("fixture")) if response.get("state") == "failed" else None
    if fixture:
        return fixture.capitalize() + " did not answer. Check its power and network cable."
    silent = response.get("silent")
    if not isinstance(silent, list):
        return previous
    names = [position(value) for value in silent[:10]]
    if not names or None in names:
        return ""
    return "%d of 10 lights answer; %s %s not answering. Check %s power and network cable." % (
        10 - len(names), " and ".join(names), "is" if len(names) == 1 else "are",
        "its" if len(names) == 1 else "their")


def confirmed_power(response):
    """Describe confirmed drive readback, never optical or continuously live state."""
    if response.get("state") == "completed" and response.get("scene") == "Gradient" and response.get("fixtures") == 10:
        return "on"
    readback = response.get("state") == "ready" or (
        response.get("state") == "checked" and response.get("stable") is True
    )
    if readback and response.get("power") in ("on", "off"):
        return response["power"]
    if readback and response.get("baseline") in PRESETS:
        return "off" if response["baseline"] == "Off" else "on"
    values = response.get("words")
    if (
        response.get("state") == "completed"
        and isinstance(values, list)
        and len(values) == 8
        and all(
            isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 65535
            for v in values
        )
    ):
        return "on" if any(values) else "off"
    return None


def confirmed_scene(response):
    """Match an admitted baseline or exact confirmed drive words, never a selection."""
    if (response.get("state") in ("completed", "ready") or (
        response.get("state") == "checked" and response.get("stable") is True
    )) and response.get("scene") == "Gradient" and response.get("fixtures") == 10:
        return "Gradient"
    if (response.get("state") == "ready" or (
        response.get("state") == "checked" and response.get("stable") is True
    )) and response.get("baseline") in PRESETS:
        return response["baseline"]
    if response.get("state") == "completed" and confirmed_power(response) is not None:
        values = tuple(response["words"])
        return next(
            (
                name
                for name, preset in PRESETS.items()
                if values == setter_words(preset)
            ),
            None,
        )
    return None
