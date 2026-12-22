"""Opens every page of the website in Chrome and presses its main buttons (check.py website runs this).

    python tests/website.py DIR    pictures go into DIR: phone, tablet and desktop, light and dark

No room and no panel window: the real panel rules and command table answer the real website server.
"""
import datetime
import json
import os
import shutil
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, folder) for folder in ("app", "browser", "tests")]
from helpers import bare_panel, fake_room_actions, shared_worker  # noqa: E402
import panel_remote  # noqa: E402
from panel_room_power import PowerHistory, STEP_S  # noqa: E402
import serve  # noqa: E402
from panel_common import light_selection  # noqa: E402
from panel_control import command  # noqa: E402
from scr_touch_panel_lights import GRADIENT, PRESETS, setter_words  # noqa: E402

FIXTURES = sorted(GRADIENT)
BROWSERS = ("google-chrome", "chromium", r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")


class Room:
    """The panel's side of the website: real state and rules; the lights confirm at once."""

    def __init__(self, status="normal", available=True):
        self.available = available
        self.panel = panel = bare_panel(
            run_id="website-check", emit=lambda *args, **kw: None, activity=lambda *args: None,
            theme="light", worker_buffer="", render=lambda: None, blinds_connected=True, apply=self.apply,
            health_cache={"power": "OK", "temperature": 48, "ram_available": 500, "ram_total": 900,
                          "disk_available": 20.0, "uptime": 3.0},
            power_history=PowerHistory(None),
            room_actions=fake_room_actions(status_observation=(time.monotonic(), "now"), reachable=True, status={
                "uptime_days": 12, "climate": {"temperatures_c": [23.6, 24.3, 23.4], "co2_ppm": 620.0}, "power": {"watts": 160, "outlets": {"Lights": True, "TOF sensors": True, "HVAC": False}}},
                                           rows=lambda: [
                {"name": "Ceiling lights", "state": "listed", "text": "10 of 10 answering"},
                {"name": "Room computer memory", "state": "listed", "text": "5.9 GB free"}]))
        shared_worker(panel)
        now = int(time.time() // STEP_S)
        panel.power_history.points = {now - i: [150 + i * 37 % 60 + (i // 40 % 2) * 80, 3] for i in range(500) if i % 90 > 8 or i == 4}
        panel.args.timezone, panel.args.weather_name = "America/New_York", "Troy, NY"
        panel.recovery.state["status"] = status
        if status != "normal":
            panel.faults = {"Ceiling lights": ("8 of 10 answering", time.time() - 3600)}
        self.apply("channels", values=PRESETS["Fid"])
        today = "2026-06-01"
        panel.weather_reading = {
            "temperature_f": 71, "temperature_c": 22, "feels_like_f": 70, "feels_like_c": 21, "high_f": 78,
            "high_c": 26, "low_f": 55, "low_c": 13, "condition": "Partly cloudy", "code": 2, "rain_chance": 20,
            "model_time": today + "T10:00", "sunrise": today + "T05:20", "sunset": today + "T20:25"}
        panel.weather_good = time.monotonic()
        panel.weather_is_earlier = lambda: False
        panel.now = lambda: datetime.datetime(2026, 6, 1, 10, 30)  # the same moment in every picture

    def apply(self, action, immediate=False, **values):
        if action == "channels":
            words = list(setter_words(values["values"]))
        else:
            words = [20000 if values.get("intensity", 1) else 0] * 8
        reply = {"state": "completed", "fixtures": 10, "words": words, "fixture_words": [[light, words] for light in FIXTURES]}
        self.panel.light_message = "Light settings confirmed."
        self.panel.set_confirmed(light_selection(action, values), reply)
        self.panel.remember_for_undo(action, values, reply)
        self.panel.sliders_follow(action, values, reply)

    def read(self, page):
        if not self.available:
            return {"available": False, "detail": "Panel controller unavailable. Controls are disabled."}
        value = dict(panel_remote.snapshot(self.panel, page), available=True, receipts=[])
        return value

    def exchange(self, value):
        try:
            return dict(panel_remote.execute(self.panel, command(value)), id=value["id"])
        except (RuntimeError, ValueError) as error:
            return {"ok": False, "code": 409, "detail": str(error), "id": value["id"]}


def serve_room(room):
    server = serve.RoomServer(("127.0.0.1", 0), serve.Handler)
    server.allowed_clients = serve.client_network("127.0.0.0/8")
    server.expected_host = "%s:%d" % server.server_address
    server.controller = room
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return "http://" + server.expected_host


def main(folder):
    browser = next(filter(None, map(shutil.which, BROWSERS)), None)
    if not browser or not shutil.which("node"):
        sys.exit("The website check needs Chrome and Node 22.")
    os.makedirs(folder, exist_ok=True)
    urls = {"ready": serve_room(Room()), "pressed": serve_room(Room()), "problem": serve_room(Room(status="uncertain")),
            "offline": serve_room(Room(available=False))}
    return subprocess.call(["node", os.path.join(ROOT, "tests", "website.mjs"), browser, folder, json.dumps(urls)],
                           timeout=240)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
