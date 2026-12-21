"""A pretend room for development and checks: the real panel and light helper, simulated hardware.

    python app/fake_room.py                    open the panel against ten simulated lights
    python app/fake_room.py --silent 2         two lights off the network (try the recovery screens)
    python app/fake_room.py --pictures DIR     draw every page into DIR and close (used by check.py)

Linux only (the panel talks to its helper over pipes). Nothing here reaches the real room:
the helper answers from FakeRoom, and room actions answer with canned replies.
The tests use the same FakeRoom, so what you try here is what they check.
"""
import argparse
import json
import os
import struct
import subprocess
import sys
import tempfile
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scr_touch_panel_lights as adapter  # noqa: E402

MASTER = adapter.FAKE_MASTER


class FakeRoom:
    """Ten lights and the blinds, answering like the room's light services."""

    SERVICES = {"/get_lights", "/get_sources", "/cct_all", "/sources", "/get_blinds", "/lift_all",
                "/tilt_all", "/get_temp", "/get_rh", "/get_distances", "/get_distances_all"}

    def __init__(self, silent=0):
        self.state = dict.fromkeys(adapter.COORDINATES, adapter.setter_words(adapter.PRESETS["Fid"]))
        self.silent = set(sorted(self.state)[:silent])  # lights that answer with nothing
        self.writes = []
        self.lose_response = False

    def call(self, name, *args):
        if name == "get_lights":
            return SimpleNamespace(lights=[v for xy in sorted(self.state) for v in xy])
        if name == "get_sources":
            if tuple(args) in self.silent:
                return SimpleNamespace(sources=[])
            # The installed service answers in float32 percentages.
            return SimpleNamespace(sources=[struct.unpack("f", struct.pack("f", v * 100 / 65535))[0]
                                            for v in self.state[tuple(args)]])
        if name in ("lift_all", "tilt_all"):
            return SimpleNamespace(**{name[:4]: args[0]})
        if name == "sources":
            self.state[tuple(args[8:])] = adapter.setter_words(args[:8])
            return SimpleNamespace()
        if name == "cct_all":  # any plausible warm-to-cool mix; the helper checks it reads back
            cct, intensity = args
            cool = (cct - 1600) / 8400.0
            level = intensity / 19.0
            args = [round(level * w) for w in (cool, cool, cool, 1 - cool, 1, 1 - cool, cool, 1 - cool)]
        assert name in ("sources_all", "cct_all"), name
        self.writes.append(tuple(args))
        self.state = dict.fromkeys(self.state, adapter.setter_words(args))
        if self.lose_response:
            raise TimeoutError("Lost response after a write")
        return SimpleNamespace(cmdstr=str([float(v) / 100 for v in args]))


STATUS = {"result": "status", "lights_answering": 10, "lights_missing": 0, "light_service": True,
          "ros_master": True, "status_service": True, "programme_running": False, "uptime_days": 3,
          "memory": {"available_mb": 6000, "total_mb": 7900, "swap_used_mb": 0, "tmux_mb": 900, "status_mb": 800},
          "power": {"watts": 160, "outlets": {"Lights": True, "TOF sensors": True, "HVAC": True}},
          "services_age_days": 3}


def room_computer(command, **kwargs):
    """Stand-in for ssh to the room computer: the fixed verbs answer with canned replies."""
    verb = command[-1]
    if verb == "status":
        lines = [STATUS]
    else:
        lines = [{"step": "stopping", "detail": "Pretend room: stopping."},
                 {"step": "starting", "detail": "Pretend room: starting."},
                 {"result": "done", "lights_answering": 10, "detail": "Pretend room: done."}]
    body = "import json,sys,time\nfor l in %r:\n    print(json.dumps(l), flush=True); time.sleep(1)\n" % lines
    return subprocess.Popen([sys.executable, "-c", body], **kwargs)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--silent", type=int, default=0, help="lights off the network (0-10)")
    parser.add_argument("--pictures", metavar="DIR", help="draw every page into DIR, then close")
    parser.add_argument("--theme", default="light", choices=["light", "dark", "auto"])
    options = parser.parse_args(argv)
    if not sys.platform.startswith("linux"):
        parser.error("The fake room needs Linux (CI, WSL or a Linux desktop).")
    os.environ.update(SCR_FAKE_ROOM="1", SCR_FAKE_SILENT=str(options.silent), ROS_MASTER_URI=MASTER)
    for name in ("SCR_STATUS_URL", "SCR_ROOM_ACTION_HOST", "SCR_ROOM_ACTION_KEY"):
        os.environ.pop(name, None)  # nothing from a real deployment reaches the pretend room
    work = tempfile.mkdtemp(prefix="scr-fake-room-")
    key = os.path.join(work, "key")
    open(key, "w").close()
    with open(os.path.join(work, "prefs.json"), "w") as stream:
        json.dump({"theme": options.theme, "idle_timeout": 0}, stream)

    import room_actions
    import scr_touch_panel as panel
    real = room_actions.RoomActions
    panel.RoomActions = lambda host, key_path: real(host, key_path, popen=room_computer)
    if options.pictures:
        panel.Panel = pictures(panel.Panel, options.pictures)
    code = panel.main([
        "--live-lights", "--windowed", "--expected-master", MASTER,
        "--journal", os.path.join(work, "journal.jsonl"), "--preferences", os.path.join(work, "prefs.json"),
        "--lighting-state", os.path.join(work, "lighting.json"),
        "--room-action-host", "fake@room", "--room-action-key", key,
    ])
    return code or (1 if options.pictures and not READY else 0)


READY = []  # set when the pictures run saw the lights confirmed


def pictures(Panel, folder):
    """A Panel that visits each page once the lights are read, saves it, then closes."""
    from PIL import ImageGrab
    import time
    import weather
    from panel_common import light_problem

    class Pictures(Panel):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            os.makedirs(folder, exist_ok=True)
            from panel_guides import DEMO
            stop = next(i for i, t in enumerate(DEMO) if t.get("chip") == "Combo")
            topic = next(i for i, t in enumerate(DEMO) if t.get("steps"))
            pages = [("home", self.open_home), ("lights", self.open_lighting)]
            pages += [("lights-" + tab, lambda tab=tab: self.choose_lighting_tab(tab))
                      for tab in ("white", "scenes", "programmes", "channels")]
            pages += [("help", self.open_guide), ("help-topic", lambda: self.choose_guide(topic)),
                      ("tour", self.open_tour), ("tour-combo", lambda: self.choose_guide(stop)),
                      ("settings", self.open_settings)]
            pages += [("settings-" + page, lambda page=page: self.open_advanced(page))
                      for page in ("screen", "appearance", "clock", "about")]
            pages += [("system", lambda: self.open_advanced("system")),
                      ("system-topic", lambda: self.choose_support(0)),
                      ("system-commands", lambda: (self.choose_support(2), self.toggle_support_commands())),
                      ("system-commands-step", lambda: self.change_support_step(1)),
                      ("system-commands-one", lambda: (self.choose_support(1), self.toggle_support_commands())),
                      ("system-back", self.close_support),
                      ("clock", lambda: self.show("visitor")), ("home-again", self.open_home),
                      ("confirm", lambda: self.restart_lights_pressed("restart-lights")),
                      ("confirm-cancelled", self.cancel_dialogs)]
            pages += [("dark-" + name, show) for name, show in
                      [("home", lambda: (self.choose("theme", "dark"), self.sample_weather(), self.open_home()))]
                      + [page for page in pages if page[0] in (
                          "lights-white", "lights-programmes", "help-topic", "tour-combo", "settings-screen",
                          "system", "clock")]]
            pages += [("problem-home", lambda: (self.problem(), self.open_home())),
                      ("problem-system", lambda: self.open_advanced("system")),
                      ("problem-cleared", self.problem_over),
                      ("legacy-strip", lambda: (setattr(self, "mode", "original"), self.render())),
                      ("home-last", lambda: (setattr(self, "mode", "room"), self.render()))]
            # Real commands through the real helper first: off, then on, each confirmed by readback.
            steps = [(lambda: self.preset("Off"), "off"), (self.lights_on, "on")]
            self.root.after(8000, lambda: self.command(steps, pages))

        def sample_weather(self):
            today = time.strftime("%Y-%m-%d")
            self.weather_reading = weather.validate({
                "temperature_f": 41, "condition": "Partly cloudy", "code": 2, "sunrise": today + "T07:00",
                "sunset": today + "T17:00", "model_time": today + "T12:00", "feels_like_f": 36,
                "high_f": 45, "low_f": 30, "rain_chance": 20})
            self.weather_good = time.monotonic()

        def problem(self):
            self.light_problem = light_problem({"silent": [[0, 0], [0, 2]]})
            self.recovery.state.update(status="uncertain")

        def problem_over(self):
            self.light_problem = ""
            self.recovery.state.update(status="normal")
            self.update_light_buttons()

        def cancel_dialogs(self):
            for window in self.root.winfo_children():
                if hasattr(window, "_buttons"):
                    window._buttons[0].invoke()  # Cancel

        def command(self, steps, pages):
            if not steps:
                return self.visit(pages)
            (send, power), rest = steps[0], steps[1:]
            send()

            def confirmed():
                if self.confirmed_power != power or self.light_state != "ready":
                    print(json.dumps({"command": power, "confirmed": self.confirmed_power,
                                      "light_state": self.light_state}), flush=True)
                    return self.close("pictures")  # READY stays empty: the check fails
                self.command(rest, pages)
            self.root.after(4000, confirmed)

        def visit(self, pages):
            if not pages:
                print(json.dumps({"pictures": folder, "light_state": self.light_state}), flush=True)
                if self.light_state == "ready":
                    READY.append(True)
                self.close("pictures")
                return
            (name, show), rest = pages[0], pages[1:]
            show()
            self.root.update()

            def save():
                r = self.root
                box = (r.winfo_rootx(), r.winfo_rooty(), r.winfo_rootx() + r.winfo_width(),
                       r.winfo_rooty() + r.winfo_height())
                ImageGrab.grab(box).save(os.path.join(folder, name + ".png"))
                self.visit(rest)
            self.root.after(700, save)

    return Pictures


if __name__ == "__main__":
    sys.exit(main())
