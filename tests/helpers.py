"""What several test files share: a panel without a screen, the room fakes and widget finders."""

from io import BytesIO
import json
import os
import sys
import threading
from types import SimpleNamespace

import preferences
import scr_touch_panel as panel
from fake_room import FakeRoom
from lighting_recovery import LightingRecovery
from panel_common import Job
from panel_power import PowerActions
from room_actions import RoomActions
from scr_touch_panel_lights import Lights, StatusOffline
from touch_slider import TouchSlider

REAL_POLL_WORKER = panel.Panel.poll_worker
REAL_START_WEATHER = panel.Panel.start_weather


def set_clock(monkeypatch, clock):
    """The same pretend time in every part of the panel."""
    for name, module in list(sys.modules.items()):
        if name.startswith(("panel_", "scr_touch_panel")) and hasattr(module, "monotonic"):
            monkeypatch.setattr(module, "monotonic", clock)


class Card:
    """The memory card, which can be slow (free) or broken. Ask for it with the `card` fixture."""

    def __init__(self, monkeypatch):
        self.free, self.broken = threading.Event(), ""
        self.free.set()
        write = preferences.write_json

        def save(*arguments):
            assert self.free.wait(5)
            if self.broken:
                raise OSError(self.broken)
            write(*arguments)

        monkeypatch.setattr(preferences, "write_json", save)


def on_card(guard):
    """What a panel that starts now would find on the card."""
    assert guard.saver.settled.wait(5)
    return LightingRecovery(guard.path)


def saved_at_once(guard):
    """The same lighting record, without the moment that saving takes."""
    save = guard.saver.save
    guard.saver.save = lambda value: (save(value), guard.saver.settled.wait(5))
    return guard


class Value:
    """A Tk variable without Tk."""
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


def bare_panel(**values):
    """The real panel logic with its real defaults, but no window, process or room."""
    state = panel.Panel.__new__(panel.Panel)
    state.args, state.run_id, state.boot_id = panel.arguments([]), "test", "test"
    state.settings, state.preference_error = panel.load_preferences(None)
    state.resources, state.forecast = Job(dict), Job(dict)
    state.recovery, state.power = LightingRecovery(), PowerActions()
    state.room_actions = RoomActions(None, "")
    state.cct, state.intensity = Value(3500), Value(1000)
    state.percent, state.kelvin, state.parts = Value(100), Value(4000), {}
    state.channel_values = [Value(0) for _ in range(8)]
    vars(state).update(values)
    return state


def fake_room_actions(**values):
    return SimpleNamespace(**dict(
        dict(configured=True, running=None, result=None, rows=list, status=None, progress="",
             status_seen=None, reachable=None), **values))


def shared_worker(view):
    """Lights already read and ready; navigation cannot start or dispatch any process."""
    worker = SimpleNamespace(pid=7301, stdin=BytesIO(), stdout=SimpleNamespace(fileno=lambda: 99), poll=lambda: None)
    view.worker = worker
    view.worker_ready = True
    view.worker_started = view.last_heartbeat = panel.monotonic()
    view.args.live_lights = True
    view.light_state = "ready"
    view.light_capabilities = {"gradient": True, "programmes": True}
    view.confirmed_power, view.confirmed_scene = "on", "Fid"
    view.confirmed_light, view.confirmed_at = "Fid", panel.monotonic()
    view.light_changes_requested = True
    view.request_seq = 23
    return worker


class RoomComputer:
    """The room computer at the other end of ssh: it writes down what it was asked and answers at once.
    While `slow`, a status look waits for answer()."""

    def __init__(self, view, clock, key, **status):
        self.status, self.replies, self.asked, self.slow, self.waiting = status, {}, [], False, []
        view.room_actions = RoomActions("room@host", key, popen=self.popen, clock=clock)

    def popen(self, command, **options):
        verb = command[-1]
        self.asked.append(verb)
        reply = dict(self.status, result="status") if verb == "status" else self.replies.get(verb)
        out, into = os.pipe()

        def answer():
            with os.fdopen(into, "w") as line:
                line.write(json.dumps(reply) + "\n" if reply else "")
        self.waiting.append(answer)
        if not (self.slow and verb == "status"):
            self.answer()
        return SimpleNamespace(stdout=os.fdopen(out, "rb"), poll=lambda: None if answer in self.waiting else 0,
                               wait=lambda: 0, kill=lambda: None)

    def answer(self):
        while self.waiting:
            self.waiting.pop()()

    @property
    def restarts(self):
        return [verb for verb in self.asked if verb != "status"]


class RoomLights:
    """The real light process logic in front of the pretend room: what it answers is what the panel gets."""

    def __init__(self, view):
        self.view, self.room, self.offline, self.actions = view, FakeRoom(), False, []
        self.lights = Lights(self.room.call, programmes=self, sleep=lambda seconds: None, blinds_connected=True)
        worker = shared_worker(view)
        worker.stdin = SimpleNamespace(closed=False, write=self.write, flush=lambda: None, close=lambda: None)
        view.request("acquire")
        self.answer()

    def write(self, raw):
        item = json.loads(raw)
        if item["action"] != "heartbeat":
            self.item = item
        return len(raw)

    def stop(self):
        if self.offline:
            raise StatusOffline("Status is offline.")

    def start(self, name):
        pass

    def answer(self):
        """The room does what was last asked and the panel hears about it."""
        self.actions.append(self.item["action"])
        try:
            result = self.lights.do(self.item["action"], self.item["arguments"])
        except Exception as error:
            result = {"state": "failed", "detail": str(error), "status_offline": isinstance(error, StatusOffline),
                      "outcome_unknown": self.lights.failed or self.lights.blinds_failed}
        self.view.handle_result(dict(result, **self.lights.capabilities()))


def widgets(parent):
    yield parent
    for child in parent.winfo_children():
        yield from widgets(child)


def button(view, text):
    """The one visible button with this text, on the page or in a dialog."""
    view.root.update_idletasks()
    found, = [w for w in widgets(view.root) if isinstance(w, panel.tk.Button)
              and w.winfo_ismapped() and w.cget("text").strip() == text]
    return found


def words(view):
    """Every text the page shows, in order."""
    view.root.update_idletasks()
    return [w.cget("text") for w in widgets(view.body) if isinstance(w, panel.tk.Label) and w.winfo_ismapped()]


def shown(view, *labels):
    """These buttons on the page, each tall enough to touch."""
    found = [button(view, label) for label in labels]
    assert all(control.winfo_height() >= 44 for control in found)
    return found


def current_scenes(view):
    """The scenes the Lights page marks as the current one."""
    tiles = view.describe("lights")[0]["items"][0][0]["blocks"][0]["items"]
    return [tile["text"] for tile in tiles if tile["current"]]


def sliders(view):
    return [w for w in widgets(view.body) if isinstance(w, TouchSlider)]
