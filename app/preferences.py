"""Saved settings, defined once; atomic writes stay off the Tk thread."""

import collections
import json
import os
import tempfile
import threading


def sync_directory(directory):
    """Persist the renamed filename on POSIX, after the file itself is synced."""
    if os.name != "posix":
        return  # Windows does not expose a portable directory fsync through os.
    descriptor = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def write_json(path, value, prefix):
    """Replace path with value; a power cut leaves either the old or the new file."""
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, mode=0o700, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=prefix, dir=directory)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(value, stream, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise
    sync_directory(directory)


def hourly(first, last):
    return tuple(("%02d:00" % hour, hour * 60) for hour in range(first, last + 1))


# Every saved setting, once: its default, the Settings page and title it appears under,
# its choices as (label, value), a note, and when it is shown ("auto_theme", "blinds" or
# None for always). The panel's pages, the website's pages, the saved file and the
# website's "setting" command all come from this table, so a new setting is added here only.
Setting = collections.namedtuple("Setting", "default page title choices note needs")
ON_OFF = (("On", True), ("Off", False))
SETTINGS = {
    "idle_timeout": Setting(300, "screen", "Screen saver", (
        ("Off", 0), ("1 minute", 60), ("5 minutes", 300), ("15 minutes", 900)),
        "First touch opens Home. Pauses during commands.", None),
    "blinds_enabled": Setting(True, "screen", "Blind movement", (("Allowed", True), ("Locked", False)),
                              "Locked keeps the blind buttons from moving anything.", "blinds"),
    "home_blinds": Setting(True, "screen", "Blinds on Home", (("Shown", True), ("Hidden", False)), "", None),
    "weekly_restart": Setting(True, "power", "Weekly restart", (("Allowed", True), ("Paused", False)),
                              "Room services restart once a week at 4 am when nobody is here. "
                              "Pause it for long recordings.", None),
    "theme": Setting("auto", "appearance", "Theme", (
        ("Light", "light"), ("Dark", "dark"), ("Automatic", "auto")),
        "Automatic changes between light and dark at the times you choose.", None),
    "light_at": Setting(7 * 60, "appearance", "Light from", hourly(5, 11), "", "auto_theme"),
    "dark_at": Setting(19 * 60, "appearance", "Dark from", hourly(16, 22), "", "auto_theme"),
    "hints": Setting(True, "appearance", "Touch explanations", ON_OFF,
                     "Short hints at the bottom of the touch panel.", None),
    "clock_format": Setting("12", "clock", "Time format", (("12-hour", "12"), ("24-hour", "24")), "", None),
    "temperature_unit": Setting("f", "clock", "Temperature", (("Celsius (°C)", "c"), ("Fahrenheit (°F)", "f")),
                                "Display only; the room is not changed.", None),
}


def valid(key, value):
    return isinstance(key, str) and key in SETTINGS and any(type(value) is type(choice) and value == choice  # True is not 1 here
                                   for _, choice in SETTINGS[key].choices)


def shown(settings, page, blinds_connected):
    """The settings a page shows now, in order."""
    now = {None: True, "auto_theme": settings["theme"] == "auto", "blinds": blinds_connected}
    return [key for key, item in SETTINGS.items() if item.page == page and now[item.needs]]


def load(path):
    """All settings, and what was wrong with the file (None when it was fine)."""
    settings = {key: item.default for key, item in SETTINGS.items()}
    if not path or not os.path.exists(path):
        return settings, None
    try:
        with open(path, encoding="utf-8") as stream:
            saved = json.loads(stream.read(4097))
        if not isinstance(saved, dict):
            raise ValueError("Expected a settings object")
        saved = {key: value for key, value in saved.items() if key in SETTINGS}
        wrong = [key for key, value in saved.items() if not valid(key, value)]
        settings.update((key, value) for key, value in saved.items() if key not in wrong)  # keep the good ones
        return settings, "Invalid settings: " + ", ".join(wrong) if wrong else None
    except (OSError, ValueError, RecursionError) as error:
        return settings, str(error)


class Preferences(object):
    """One worker, one pending snapshot; keep only the latest selection."""

    def __init__(self, path):
        self.path = path
        self.condition = threading.Condition()
        self.pending = None
        self.writing = False
        self.error = None
        self.closing = False
        self.done = threading.Event()
        self.settled = threading.Event()
        self.settled.set()
        self.thread = threading.Thread(target=self._run, name="scr-panel-preferences")
        self.thread.daemon = True
        self.thread.start()

    def save(self, value):
        value = dict(value)
        with self.condition:
            if self.closing:
                return
            if self.done.is_set():
                self.error = self.error or "Appearance settings writer stopped"
                return
            self.pending = value
            self.settled.clear()
            self.condition.notify()

    def close(self):
        with self.condition:
            self.closing = True
            self.condition.notify()

    def _run(self):
        finished = False
        try:
            while True:
                with self.condition:
                    while self.pending is None and not self.closing:
                        self.condition.wait()
                    if self.pending is None:
                        finished = True
                        return
                    value, self.pending = self.pending, None
                    self.writing = True
                try:
                    write_json(self.path, value, ".appearance-")
                    self.error = None
                except (OSError, ValueError) as error:
                    self.error = str(error) or "Appearance settings write failed"
                finally:
                    with self.condition:
                        self.writing = False
                        if self.pending is None:
                            self.settled.set()
        finally:
            if not finished and not self.error:
                self.error = "Appearance settings writer stopped before shutdown"
            self.settled.set()
            self.done.set()
