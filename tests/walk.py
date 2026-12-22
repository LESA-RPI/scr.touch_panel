"""Walks through the real panel in the pretend room (Linux with a display; check.py runs these).

    python tests/walk.py pictures DIR       draw every page into DIR
    python tests/walk.py poke [SECONDS] [SEED]   tap at random while things break, then it must recover
    python tests/walk.py compare OLD NEW    which pictures changed; before | after goes into NEW/changed
"""
from datetime import datetime
import faulthandler
import json
import os
import random
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))
import fake_room  # noqa: E402
from room import CUT_OFF  # noqa: E402
import scr_touch_panel as panel  # noqa: E402
import weather  # noqa: E402
from help_reference import reference  # noqa: E402
from panel_common import light_problem  # noqa: E402
from panel_guides import SUPPORT  # noqa: E402
from panel_pages import ADDRESSES, Page  # noqa: E402
import panel_recovery  # noqa: E402
from panel_remote import blockers  # noqa: E402

tk = panel.tk
PASSED = []  # set only by a walk that reached its end


class Walk(panel.Panel):
    """A panel that runs `walk` (a generator yielding seconds to wait). Any error ends it as a failure."""

    def __init__(self, args):
        super().__init__(args)
        self.root.report_callback_exception = lambda kind, error, trace: self.fail(error)
        self.steps = self.walk()
        self.root.after(100, self.step)

    def step(self):
        try:
            if self.__dict__.get("loop_failures"):
                raise AssertionError("A panel loop failed: %s" % self.loop_failures)
            wait = next(self.steps)
        except StopIteration:
            PASSED.append(True)
            return self.close("walk")
        except Exception as error:  # noqa: BLE001 - everything is a failed walk
            return self.fail(error)
        self.root.after(int(wait * 1000), self.step)

    def fail(self, error):
        import traceback
        traceback.print_exception(type(error), error, error.__traceback__)
        self.report()
        self.close("walk")

    def report(self):
        print(json.dumps({"lights": self.light_state, "power": self.confirmed_power, "page": self.page,
                          "recovery": self.recovery_snapshot().get("status"), "message": self.light_message}), flush=True)

    def wait_for(self, what, done, seconds=60, nudge=lambda: None):
        until = time.monotonic() + seconds
        while not done():
            if time.monotonic() > until:
                raise AssertionError("Still waiting for " + what)
            nudge()
            yield 0.2

    def ready(self):
        return self.light_state == "ready" and not self.light_busy() and not self.ownership_blocked()

    def switch(self, power):
        """A real command through the real helper, confirmed by reading the lights back."""
        self.lights_on() if power == "on" else self.preset("Off")
        yield from self.wait_for("lights " + power, lambda: self.ready() and self.confirmed_power == power)

    def cancel_dialogs(self):
        for window in self.root.winfo_children():
            if hasattr(window, "_buttons"):
                window._buttons[0].invoke()  # Cancel


class Pictures(Walk):
    def walk(self):
        os.makedirs(self.folder, exist_ok=True)
        yield from self.wait_for("the first reading", self.ready)
        yield from self.switch("off")
        yield from self.switch("on")
        self.root.tk.eval(CUT_OFF)
        cut = []
        for name, show in self.pages():
            show()
            yield 0.4
            self.save(name)
            cut += ["%-22s %s" % (name, problem) for problem in self.root.tk.splitlist(self.root.tk.call("all_cut_off"))]
        if cut:
            raise AssertionError("Text is cut off:\n" + "\n".join(cut))

    def pages(self):
        def show(address):
            return address.replace("/", "-").replace(" ", "-").replace("'", "").lower(), lambda: self.go(address)

        # From the app's own lists: a page added there is drawn and measured here without another word.
        everyday = [show(address) for address in ADDRESSES if not address.startswith("tour")] + [("clock", lambda: self.show("saver"))]
        yield from everyday + [show(address) for address in ADDRESSES if address.startswith("tour")]
        for title, _, _, commands in SUPPORT:
            guide = "settings/system/" + title
            yield from [show(guide)] + [show(guide + "/%d" % (step + 1)) for step in range(len(reference(title)["steps"]) if commands else 0)]
        yield from [
            show("settings/system"),
            ("confirm", lambda: self.press(Page(self).restart("restart-lights", ""))),
            ("confirm-cancelled", self.cancel_dialogs),
        ]
        self.sample_weather()
        self.choose("theme", "dark")
        yield from [("dark-" + name, show) for name, show in everyday]
        self.weather_reading["condition"] = "Thunderstorms"
        self.faults = {"Ceiling lights": ("8 of 10 answering", 0), "Room software": ("Sun/Circ and TV display stopped", 0)}
        yield "home-longest", self.open_home
        self.light_problem = light_problem({"silent": [[0, 0], [0, 2]]})
        self.recovery.state["status"] = "uncertain"
        yield from [("problem-" + name, open_it) for name, open_it in map(show, ("home", "lights", "settings/system"))]

    def sample_weather(self):
        today = time.strftime("%Y-%m-%d")
        self.weather_reading = weather.validate({
            "temperature_f": 41, "condition": "Partly cloudy", "code": 2, "sunrise": today + "T07:00",
            "sunset": today + "T17:00", "model_time": today + "T12:00", "feels_like_f": 36,
            "high_f": 45, "low_f": 30, "rain_chance": 20})
        self.weather_good = time.monotonic()

    def save(self, name):
        from PIL import ImageGrab

        # The same moment in every picture, so two versions can be compared.
        self.now = lambda: datetime(2026, 9, 30, 10, 30) if name.endswith("longest") else datetime(2026, 6, 1, 10, 30)
        if self.room_actions.status_seen:
            self.room_actions.status_seen = time.monotonic()
        self.refresh_page()
        self.root.update_idletasks()
        root = self.root
        box = (root.winfo_rootx(), root.winfo_rooty(), root.winfo_rootx() + root.winfo_width(),
               root.winfo_rooty() + root.winfo_height())
        ImageGrab.grab(box).save(os.path.join(self.folder, name + ".png"))


class Poke(Walk):
    """Someone taps everything while the light helper dies, lights vanish and the room computer talks nonsense."""

    def walk(self):
        self.taps = []
        panel_recovery.COMPUTER_LOOK_S = 2  # the pretend computer is back at once
        pick = random.Random(self.seed)
        yield from self.wait_for("the first reading", self.ready)
        until, trouble, kills = time.monotonic() + self.seconds, time.monotonic() + 3, 0
        while time.monotonic() < until:
            self.tap(pick)
            if time.monotonic() > trouble:
                trouble = time.monotonic() + pick.uniform(2, 6)
                os.environ["SCR_FAKE_SILENT"] = str(pick.choice([0, 0, 1, 10]))
                fake_room.STATUS["result"] = pick.choice(["status", "status", "nonsense"])
                if self.worker is not None:
                    self.worker.kill()
                    kills += 1
            yield 0.05
        # The room is well again: without a restart, the panel must get back to working lights.
        os.environ["SCR_FAKE_SILENT"], fake_room.STATUS["result"] = "0", "status"
        self.cancel_dialogs()
        self.open_home()
        yield from self.wait_for("the panel to recover", self.ready, nudge=self.nudge)
        yield from self.switch("off")
        yield from self.switch("on")
        # Two lights are lost; the one button brings them back.
        os.environ["SCR_FAKE_SILENT"] = "2"
        self.worker.kill()
        yield from self.wait_for("the lost lights to be noticed", lambda: not self.ready())
        yield from self.wait_for("Fix the lights to be possible", lambda: not blockers(self)["fix"])
        self.fix_lights()
        yield from self.wait_for("Fix the lights", lambda: self.fixing is None and self.ready())
        assert os.environ["SCR_FAKE_SILENT"] == "0"
        # And once from the bottom: the whole computer restarts, and the panel starts the room software on it.
        yield from self.wait_for("a restart to be possible", lambda: not self.restart_lights_blocker())
        self.confirm_restart_lights("restart-computer")
        assert self.restarting() == "restart-computer"
        yield from self.wait_for("the room computer", self.ready)
        assert fake_room.STATUS["ros_master"]
        print("Poked %d times, helper killed %d times, seed %d: recovered." % (len(self.taps), kills, self.seed))

    def nudge(self):
        """What the page tells people to do: Check connection, when it is offered."""
        if self.recovery_snapshot().get("can_check") and not self.light_busy() and self.light_state != "connecting":
            self.check_connection()

    def tap(self, pick):
        window = self.root.grab_current() or self.root

        def below(widget):
            for child in widget.winfo_children():
                if child.winfo_ismapped() and child.winfo_toplevel() == window:
                    yield child
                    yield from below(child)

        targets = [w for w in below(window) if isinstance(w, (tk.Button, tk.Scale, tk.OptionMenu, tk.Canvas))
                   and (isinstance(w, tk.Canvas) or w.cget("state") != "disabled")]
        if not targets:
            return
        widget = pick.choice(targets)
        name = widget.cget("text") if isinstance(widget, (tk.Button, tk.OptionMenu)) else widget.winfo_class()
        self.taps.append(name)
        if isinstance(widget, tk.OptionMenu):
            menu = widget["menu"]
            return menu.invoke(pick.randint(0, menu.index("end")))
        x, y = pick.randrange(max(1, widget.winfo_width())), widget.winfo_height() // 2
        for event in ("<Enter>", "<ButtonPress-1>", "<ButtonRelease-1>"):
            if widget.winfo_exists():
                widget.event_generate(event, x=x, y=y)

    def report(self):
        super().report()
        print("Seed %d, last taps: %s" % (self.seed, self.taps[-20:]), flush=True)


def compare(old, new):
    from PIL import Image, ImageChops

    names = sorted(name for name in os.listdir(new) if name.endswith(".png"))
    before = set(os.listdir(old)) if os.path.isdir(old) else set()
    changed = []
    for name in names:
        if name in before:
            a, b = (Image.open(os.path.join(folder, name)).convert("RGB") for folder in (old, new))
            if a.size == b.size and ImageChops.difference(a, b).getbbox() is None:
                continue
            os.makedirs(os.path.join(new, "changed"), exist_ok=True)
            pair = Image.new("RGB", (a.width + b.width + 20, max(a.height, b.height)), "red")
            pair.paste(a, (0, 0))
            pair.paste(b, (a.width + 20, 0))
            pair.save(os.path.join(new, "changed", name))
            changed.append(name[:-4])
    lines = ["### %s" % new, "%d pages drawn, %d changed since the last good run." % (len(names), len(changed))]
    for title, items in (("Changed (before and after are in the %s download)" % new, changed),
                         ("New", [n[:-4] for n in names if n not in before]),
                         ("Gone", sorted(n[:-4] for n in before - set(names) if n.endswith(".png")))):
        if items:
            lines.append("- %s: %s" % (title, ", ".join(items)))
    print("\n".join(lines))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
            stream.write("\n".join(lines) + "\n")


def main(argv):
    if argv[0] == "compare":
        compare(*argv[1:])
        return 0
    faulthandler.dump_traceback_later(240, exit=True)  # a stuck walk fails, and says where
    if argv[0] == "pictures":
        Pictures.folder = argv[1]
        fake_room.run(Pictures)
    else:
        Poke.seconds = float(argv[1]) if len(argv) > 1 else 45
        Poke.seed = int(argv[2]) if len(argv) > 2 else random.randrange(10000)
        fake_room.run(Poke)
    return 0 if PASSED else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
