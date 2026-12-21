"""Shared panel values and pure presentation helpers; no controller instance."""

from scr_touch_panel_lights import PRESETS
import design_tokens
from room_controls import BLIND_ACTIONS, light_level, scene_level
import os
from scr_touch_panel_lights import setter_words
import subprocess
import threading

FONT = "Cantarell"
# The panel's whole design system: six text sizes by name, one spacing step, one touch height.
# There is no other way to set a size, so a page cannot bring its own.
TEXT = design_tokens.TEXT["panel"]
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
    ("Power", "power"),
    ("About", "about"),
]
SETTINGS = [name for _, name in SETTINGS_PAGES]
TIPS = {
    "Lights on": "Applies the everyday Fid scene to all lights. Warm white is under Lights → White light.",
    "Lights off": "Turns every ceiling light off. This screen stays on.",
    "System": "How the panel and the room are doing, and what to press when something is stuck.",
    "Legacy": "Opens the original room app, keeping current lighting. Its Home button returns here.",
    "Blank screen": "Shows black pixels. Hold still for 2 seconds to return; the backlight remains on.",
    "Settings": "Appearance, date/time and screen options. Appearance choices can be saved on this device.",
}


def set_changed(variable, value):
    """Avoid scheduling redraws for unchanged clock/status values."""
    if variable.get() != value:
        variable.set(value)


def alive(widget):
    return widget is not None and bool(widget.winfo_exists())


def update(widget, **options):
    """The one way a tick changes a widget: only if it is still there and really differs."""
    if alive(widget):
        changed = {key: value for key, value in options.items() if str(widget.cget(key)) != str(value)}
        if changed:
            widget.config(**changed)


class Job:
    """A slow reading (the forecast, this Pi's sensors) taken off the screen's thread, one at a time."""
    def __init__(self, work):
        self.work, self.thread, self.answer = work, None, None

    def start(self, *arguments):
        if self.thread is None or not self.thread.is_alive():
            self.thread = threading.Thread(target=self._run, args=arguments, daemon=True)
            self.thread.start()

    def _run(self, *arguments):
        try:
            self.answer = self.work(*arguments), None
        except Exception as error:
            self.answer = None, str(error) or type(error).__name__

    def take(self):
        """(result, error) once after each run, otherwise None."""
        answer, self.answer = self.answer, None
        return answer


def enabled(yes):
    return "normal" if yes else "disabled"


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
UNDOABLE = ("cct", "channels", "gradient")  # one light setting: confirmed by readback, undoable
LIGHT_WRITES = UNDOABLE + ("programme",)  # change the lights
WRITES = LIGHT_WRITES + ("blind",)  # change the room: blocked by the restart interlock, saved first


def light_selection(action, arguments):
    """The chosen light in a few words: a setting, never a measurement."""
    if action == "gradient":
        return "Gradient scene"
    if action == "programme":
        return "Stop programmes" if arguments["name"] == "Stop" else arguments["name"] + " programme"
    if action == "blind":
        return dict(BLIND_ACTIONS)[arguments["name"]]
    if action == "cct":
        return "%d K white · %d%%" % (arguments["cct"], round(light_level((action, arguments))))
    if not any(arguments["values"]):
        return "Off scene"
    scene = scene_level(arguments["values"])
    if scene:
        return scene[0] + (" scene" if scene[1] == 100 else " · %d%%" % scene[1])
    return "Own colour mix"


def clock_time(when, style):
    """A time of day in the chosen 12 or 24 hour style."""
    return when.strftime("%H:%M") if style == "24" else when.strftime("%I:%M %p").lstrip("0")


def ago(seconds):
    """A reading's age in words, the same on every page."""
    if seconds is None:
        return "not yet"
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
            return "%d,%d" % tuple(value)
        return None

    fixture = position(response.get("fixture")) if response.get("state") == "failed" else None
    if fixture:
        return "Light %s did not answer. Check its power and network cable." % fixture
    silent = response.get("silent")
    if not isinstance(silent, list):
        return previous
    names = [position(value) for value in silent[:10]]
    if not names or None in names:
        return ""
    if len(names) == 1:
        return "Light %s is not answering. Check its power and network cable." % names[0]
    which = "%d lights" % len(names) if len(names) > 3 else "Lights " + " and ".join(names)
    return which + " are not answering. Check their power and network cable."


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
