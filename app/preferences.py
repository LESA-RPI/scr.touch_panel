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


def write_json(path, value):
    """Replace path with value; a power cut leaves either the old or the new file."""
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, mode=0o700, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=".saving-", dir=directory)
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
    return tuple(("%d %s" % (hour if hour < 13 else hour - 12, "am" if hour < 12 else "pm"), hour * 60)
                 for hour in range(first, last + 1))


# Every saved setting, once: its default, the group and title it appears under in Settings,
# its choices as (label, value), a note, and when it is shown ("auto_theme", "blinds" or
# None for always). The panel's pages, the website's pages, the saved file and the
# website's "setting" command all come from this table, so a new setting is added here only.
Setting = collections.namedtuple("Setting", "default page title choices note needs")
SETTINGS = {
    "idle_timeout": Setting(300, "screen", "Idle clock", (
        ("Off", 0), ("1 minute", 60), ("5 minutes", 300), ("15 minutes", 900)),
        "Shows the time when nobody touches the screen.", None),
    "weekly_restart": Setting(True, "power", "Weekly restart", (("On", True), ("Paused", False)),
                              "The room software restarts once a week at 4 am when nobody is here. "
                              "Pause it for long recordings.", None),
    "theme": Setting("auto", "screen", "Theme", (
        ("Light", "light"), ("Dark", "dark"), ("Automatic", "auto")),
        "Automatic: dark in the evening.", None),
    "light_at": Setting(7 * 60, "screen", "Light from", hourly(5, 11), "", "auto_theme"),
    "dark_at": Setting(19 * 60, "screen", "Dark from", hourly(16, 22), "", "auto_theme"),
    "blinds_enabled": Setting(True, "blinds", "Blind movement", (("Allowed", True), ("Locked", False)),
                              "Locked: the buttons do nothing.", "blinds"),
    "home_blinds": Setting(True, "blinds", "Blinds on Home", (("Shown", True), ("Hidden", False)), "", None),
    "clock_format": Setting("12", "clock", "Time format", (("12-hour", "12"), ("24-hour", "24")), "", None),
    "temperature_unit": Setting("f", "clock", "Temperature", (("Celsius (°C)", "c"), ("Fahrenheit (°F)", "f")),
                                "Only how it is shown.", None),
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


class Saver:
    """Keeps one small file up to date without making the screen wait. Only the newest value is written;
    `error` says why the last one is not on the card and clears once saving works again."""

    def __init__(self, path):
        self.path, self.value, self.error = path, None, None
        self.changed, self.settled = threading.Condition(), threading.Event()
        self.settled.set()
        threading.Thread(target=self._run, name="scr-panel-saver", daemon=True).start()

    def save(self, value):
        with self.changed:
            self.value = dict(value)
            self.settled.clear()
            self.changed.notify()

    def _run(self):
        while True:
            with self.changed:
                self.changed.wait_for(lambda: self.value is not None)
                value, self.value = self.value, None
            try:
                write_json(self.path, value)
                self.error = None
            except Exception as error:
                self.error = str(error) or "Saving failed"
            with self.changed:
                if self.value is None:
                    self.settled.set()
