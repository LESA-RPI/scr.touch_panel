"""Light writes require a restorable baseline and matching fixture feedback."""

from helpers import set_clock
import select
import subprocess
from panel_common import Job, ago, scheduled_theme, light_selection, confirmed_power, confirmed_scene
from types import SimpleNamespace
from io import BytesIO, StringIO
import json
import datetime
import os
import stat
import threading

import pytest


import scr_touch_panel as panel
import scr_touch_panel_lights as adapter
import event_journal
import preferences
import weather
from helpers import bare_panel


from fake_room import FakeRoom as Room  # the same pretend room as python app/fake_room.py


def test_lights_on_uses_fid_channel_mixture():
    state = bare_panel()
    state.channel_values = [SimpleNamespace(set=lambda value: None) for _ in range(8)]
    sent = []
    state.apply = lambda action, **kwargs: sent.append((action, kwargs))
    state.lights_on()
    assert sent == [("channels", {"immediate": True, "values": list(adapter.PRESETS["Fid"])})]


def test_sliders_show_the_light_the_room_confirmed():
    state = bare_panel(confirmed_power="off")
    state.sliders_follow("channels", {}, {"words": [0] * 8})
    assert state.intensity.get() == 0  # a nudge down in a dark room stays dark
    state.confirmed_power = "on"
    state.sliders_follow("channels", {}, {"words": [65535] * 8})
    assert state.intensity.get() == 1000 and state.channel_values[0].get() == 100
    state.sliders_follow("cct", {"cct": 5000, "intensity": 400}, {})
    assert (state.cct.get(), state.intensity.get()) == (5000, 400)
    state.queued_intent = ("cct", {}, 1)
    state.sliders_follow("cct", {"cct": 2000, "intensity": 100}, {})
    assert state.cct.get() == 5000  # a newer choice is on its way


def test_invalid_requests_do_not_write():
    room = Room()
    lights = adapter.Lights(room.call)
    lights.acquire()
    for action, arguments in [
        ("channels", {"values": [101] * 8}),
        ("cct", {"cct": 3500, "intensity": -1}),
        ("script", {}),
    ]:
        with pytest.raises(ValueError):
            lights.apply(action, arguments)
    assert not room.writes


def test_lost_response_and_external_changes_block_retries_and_restore():
    room = Room()
    lights = adapter.Lights(room.call)
    lights.acquire()
    room.lose_response = True
    with pytest.raises(TimeoutError):
        lights.apply("channels", {"values": list(adapter.PRESETS["Sat"])})
    with pytest.raises(ValueError):
        lights.apply("channels", {"values": list(adapter.PRESETS["Fid"])})
    with pytest.raises(ValueError, match="unknown"):
        lights.release()
    assert len(room.writes) == 1


def test_expired_lease_prevents_write():
    def timed_out():
        raise TimeoutError("Panel lease ended")

    room = Room()
    lights = adapter.Lights(room.call, can_write=timed_out)
    lights.acquire()
    with pytest.raises(TimeoutError):
        lights.apply("channels", {"values": list(adapter.PRESETS["Sat"])})
    assert not room.writes


def test_scheduled_theme_handles_midnight():
    assert scheduled_theme(8 * 60, 7 * 60, 19 * 60) == "light"
    assert scheduled_theme(20 * 60, 7 * 60, 19 * 60) == "dark"
    assert scheduled_theme(23 * 60, 19 * 60, 7 * 60) == "light"
    assert scheduled_theme(12 * 60, 19 * 60, 7 * 60) == "dark"


def test_newest_setting_wins_without_waiting_for_storage(tmp_path, monkeypatch):
    path = tmp_path / "appearance.json"
    value, _ = preferences.load(None)
    writer = preferences.Preferences(str(path))
    entered, unblock = threading.Event(), threading.Event()
    original = preferences.os.fsync

    def slow_sync(fd):
        entered.set()
        assert unblock.wait(2)
        original(fd)

    monkeypatch.setattr(preferences.os, "fsync", slow_sync)
    writer.save(value)
    assert entered.wait(2)
    for theme in ("light", "auto", "dark"):
        writer.save(dict(value, theme=theme))
    unblock.set()
    writer.close()
    assert writer.done.wait(2)
    assert preferences.load(str(path)) == (dict(value, theme="dark"), None)


def test_a_failed_forecast_keeps_the_last_one_and_never_touches_the_lights(monkeypatch):
    state = bare_panel()
    set_clock(monkeypatch, lambda: 9)
    state.forecast = SimpleNamespace(take=lambda: (None, "timed out"))
    state.poll_weather()
    assert state.weather_refresh_failed
    assert {"name": "Weather", "value": "No place is set", "tone": "muted"} in state.describe("clock")[-1]["items"]
    data = weather.summary(
        {
            "current": {
                "temperature_2m": 50,
                "weather_code": 2,
                "time": "2026-10-13T12:00",
            },
            "daily": {"sunrise": ["2026-10-13T06:30"], "sunset": ["2026-10-13T18:00"]},
        }
    )
    assert data["temperature_c"] == 10 and data["sunrise"].endswith("06:30")
    state.forecast = SimpleNamespace(take=lambda: (data, None))
    state.update_weather = lambda **kwargs: None
    state.poll_weather()
    assert state.weather_reading == weather.validate(data)
    assert not state.weather_refresh_failed
    assert state.weather_good == 9 and "model 2026-10-13 12:00" in str(state.describe("clock"))
    day = weather.daylight(data, datetime.datetime(2026, 10, 13, 12, 0))
    assert 0 < day["fraction"] < 1 and day["label"] == "Sun sets in 6 h 00 min"
    assert (
        weather.daylight(data, datetime.datetime(2026, 10, 13, 5, 0))["fraction"] == 0
    )
    assert (
        "rises"
        in weather.daylight(data, datetime.datetime(2026, 10, 13, 5, 0))["label"]
    )
    assert (
        weather.daylight(data, datetime.datetime(2026, 10, 13, 19, 0))["fraction"] == 1
    )
    assert weather.daylight(data, datetime.datetime(2026, 10, 14, 12, 0)) is None
    with pytest.raises(ValueError):
        weather.validate(dict(data, temperature_f=float("nan")))


def test_latest_touch_intent_is_copied_serialized_and_cancelled_before_release(
    monkeypatch,
):
    class Scheduler:
        def __init__(self):
            self.calls = {}
            self.seq = 0

        def after(self, delay, callback):
            self.seq += 1
            self.calls[self.seq] = callback
            return self.seq

        def after_cancel(self, item):
            self.calls.pop(item, None)

        def fire(self):
            callbacks, self.calls = list(self.calls.values()), {}
            for callback in callbacks:
                callback()

    state = bare_panel()
    state.root = Scheduler()
    state.page, state.light_state = "home", "ready"
    state.status_text = SimpleNamespace(set=lambda value: None)
    sent = []

    def request(action, args):
        sent.append((action, args))
        return True

    state.request = request
    state.refresh_page = lambda: None
    values = [10] * 8
    state.apply("channels", values=values)
    values[0] = 99
    state.root.fire()
    assert sent == [("channels", {"values": [10] * 8})]
    state.pending = {"request_id": "first"}
    state.apply("cct", cct=4000, intensity=1000)
    state.apply("cct", cct=5000, intensity=1050)
    state.root.fire()
    assert len(sent) == 1  # One in flight; only the latest remains unsent.
    state.pending, state.light_state = None, "ready"
    state.dispatch_intent()
    assert sent[-1] == ("cct", {"cct": 5000, "intensity": 1050})
    state.confirmed_light = "Fid scene"
    state.apply("cct", cct=4500, intensity=1000)
    assert "Selected: 4500 K white · 53%" in state.light_message
    # A new selection does not overwrite the previous successful readback.
    assert state.confirmed_light == "Fid scene"
    assert (
        light_selection("channels", {"values": list(adapter.PRESETS["Sat"])})
        == "Sat scene"
    )
    state.apply("channels", values=[30] * 8)
    state.cancel_intent()
    state.root.fire()
    assert len(sent) == 2
    state.release_target = "legacy"
    state.apply("channels", values=[40] * 8)
    assert state.queued_intent is None
    state.release_target, state.light_state = None, "ready"
    state.request = lambda action, args: False
    state.apply("channels", values=[50] * 8)
    state.root.fire()
    assert state.light_state == "failed"
    state.light_state, state.closed = "ready", False
    state.worker = SimpleNamespace(stdin=BytesIO(), stdout=object(), poll=lambda: 0)
    state.worker_buffer = ""
    monkeypatch.setattr(select, "select", lambda *args: ([], [], []))
    state.poll_worker()
    assert state.worker is None and state.light_state == "failed"
    # A failed helper can still be doing EOF cleanup. Never uncover legacy
    # actuator controls until that exact child has exited.
    state.closed, state.closing = False, None
    state.page, state.release_target = "home", None

    pipe = SimpleNamespace(closed=False)
    pipe.close = lambda: setattr(pipe, "closed", True)
    state.worker = SimpleNamespace(stdin=pipe, poll=lambda: None)
    state.show("legacy")
    assert state.page == "home" and state.release_target == "legacy" and pipe.closed



def test_button_intents_dispatch_without_slider_delay_but_stay_serialized():
    state = bare_panel()
    state.page, state.light_state = "home", "ready"
    cancelled, sent = [], []

    def delayed(*args):
        raise AssertionError("Discrete button must not wait for slider debounce")

    state.root = SimpleNamespace(after=delayed, after_cancel=cancelled.append)
    state.status_text = SimpleNamespace(set=lambda value: None)
    state.refresh_page = lambda: None

    def request(action, arguments):
        sent.append((action, arguments))
        state.pending = {"request_id": str(len(sent)), "action": action, "arguments": arguments}
        return True

    state.request = request
    state.intent_timer = "old slider timer"
    state.apply("cct", immediate=True, cct=3500, intensity=1000)
    assert cancelled == ["old slider timer"]
    assert sent == [("cct", {"cct": 3500, "intensity": 1000})]
    assert state.intent_timer is None and state.queued_intent is None
    state.apply("cct", immediate=True, cct=3500, intensity=1000)
    assert len(sent) == 1 and state.queued_intent is None
    state.apply("channels", immediate=True, values=[0] * 8)
    assert len(sent) == 1 and state.queued_intent[0] == "channels"
    assert "next, after the current change" in state.light_message
    state.pending, state.light_state = None, "ready"
    state.dispatch_intent()
    assert sent[-1] == ("channels", {"values": [0] * 8})
    state.pending, state.light_state = None, "ready"
    state.confirmed_intent = sent[-1]
    state.apply("channels", values=[0] * 8)
    assert len(sent) == 2 and state.queued_intent is None  # a slider let go where it already was
    state.apply("channels", immediate=True, values=[0] * 8)
    assert len(sent) == 3  # a button always reaches the lights
    # Uncertainty blocks button dispatch just as it blocks slider changes.
    state.pending, state.light_state = None, "failed"
    state.apply("cct", immediate=True, cct=3500, intensity=1000)
    assert len(sent) == 3


def test_slow_resource_read_never_holds_navigation_or_starts_a_second_query():
    entered, release = threading.Event(), threading.Event()

    def slow_read():
        entered.set()
        assert release.wait(3)
        return {"error": "Controlled slow resource read"}

    state = bare_panel()
    state.resources = Job(slow_read)
    state.page, state.health_at, state.health_cache = "system", -10, {}
    try:
        state.refresh_resources()  # Returns while the resource read is held below.
        reader = state.resources.thread
        assert entered.wait(1) and reader.is_alive()
        state.health_at = -10
        state.refresh_resources()
        assert state.resources.thread is reader
    finally:
        release.set()
        reader.join(3)
    state.health_at = panel.monotonic()
    state.refresh_resources()
    assert state.health_cache == {"error": "Controlled slow resource read"}


def test_slow_adapter_initialization_sends_fresh_request_once_and_honors_exit(
    monkeypatch,
):
    now = [100.0]
    set_clock(monkeypatch, lambda: now[0])
    monkeypatch.setattr(select, "select", lambda *args: ([], [], []))
    for leave in (None, "legacy", "close"):
        now[0] = 100.0
        worker = SimpleNamespace(
            stdin=BytesIO(), stdout=object(), poll=lambda: None, terminate=lambda: None
        )
        monkeypatch.setattr(subprocess, "Popen", lambda *args, **kwargs: worker)
        state = bare_panel()
        vars(state.args).update(
            journal="unused",
            expected_master="http://room-master",
            live_lights=True,
        )
        state.root = SimpleNamespace(after=lambda *args: None)
        state.run_id, state.request_seq, state.last_heartbeat = "trial", 0, 100.0
        state.pending = state.release_target = state.closing = None
        state.closed, state.page = False, "home"
        state.status_text = SimpleNamespace(set=lambda value: None)
        state.emit = lambda *args, **kwargs: None
        state.cancel_intent = state.refresh_page = (
            lambda: None
        )
        state.start_worker()
        assert state.pending is None and not worker.stdin.getvalue()
        assert not state.request("acquire")
        if leave == "legacy":
            state.show("legacy")
            assert state.page == "home" and state.release_target == "legacy"
        elif leave == "close":
            state.close("signal")
            assert state.closing == "signal" and state.release_target == "close"

        # Cold imports exceed the ten-second command lease. Heartbeats may flow,
        # but no acquire/release command can age in the helper's unread pipe.
        now[0] = 125.0
        state.worker_buffer = json.dumps({"version": 2, "state": "initialized"}) + "\n"
        state.poll_worker()
        commands = lambda: [
            json.loads(line)
            for line in worker.stdin.getvalue().splitlines()
            if json.loads(line)["action"] != "heartbeat"
        ]
        assert commands() == [] and not state.worker_ready
        state.worker_buffer = json.dumps({"version": 1, "state": "initialized"}) + "\n"
        state.poll_worker()
        sent = commands()
        assert len(sent) == 1
        assert sent[0]["action"] == ("release" if leave else "acquire")
        assert sent[0]["sent_monotonic_s"] == 125.0
        assert state.pending["request_id"] == sent[0]["request_id"]
        state.worker_buffer = json.dumps({"version": 1, "state": "initialized"}) + "\n"
        state.poll_worker()
        assert commands() == sent


def test_confirmed_display_uses_matching_request_not_newer_selection(monkeypatch):
    state = bare_panel()
    state.closed, state.closing, state.worker_ready = False, None, True
    state.worker = SimpleNamespace(stdin=BytesIO(), stdout=object(), poll=lambda: None)
    state.last_heartbeat = panel.monotonic()
    state.light_state, state.confirmed_light = "applying", "Fid scene"
    state.pending = {
        "request_id": "one",
        "action": "cct",
        "arguments": {"cct": 3500, "intensity": 1000},
    }
    state.recovery.begin_write("one")  # as request() does before sending
    state.release_target = state.queued_intent = state.intent_timer = None
    state.poll_journal = state.poll_weather = (
        state.refresh_page
    ) = lambda: None
    state.emit = lambda *args, **kwargs: None
    state.root = SimpleNamespace(after=lambda *args: None)
    status = []
    state.status_text = SimpleNamespace(set=status.append)
    monkeypatch.setattr(select, "select", lambda *args: ([], [], []))
    reply = {
        "version": 1,
        "request_id": "other",
        "state": "completed",
        "detail": "Drive settings confirmed on 10 lights",
    }
    state.worker_buffer = json.dumps(reply) + "\n"
    state.poll_worker()
    assert state.confirmed_light == "Fid scene" and state.pending
    state.worker_buffer = json.dumps(dict(reply, request_id="one")) + "\n"
    state.poll_worker()
    assert state.confirmed_light == "3500 K white · 53%"
    assert state.confirmed_intent == ("cct", {"cct": 3500, "intensity": 1000})
    assert (
        state.pending is None
        and "3500 K white · 53%" in state.lights_said()[0]
    )
    assert status[-1] == ""
    confirmed_at = state.confirmed_at
    set_clock(monkeypatch, lambda: confirmed_at + 61)
    raw = []
    state.emit = lambda event, **values: raw.append(values["result"]) if event == "light_result" else None
    state.cancel_intent = lambda: None
    state.pending = {
        "request_id": "two",
        "action": "cct",
        "arguments": {"cct": 4500, "intensity": 1000},
    }
    state.recovery.begin_write("two")
    failure = dict(
        reply, request_id="two", state="failed", detail="Long ROS error " * 100
    )
    state.worker_buffer = json.dumps(failure) + "\n"
    state.poll_worker()
    assert (
        state.light_state == "failed"
        and state.confirmed_light == "3500 K white · 53%"
    )
    assert state.confirmed_at == confirmed_at and "1 min ago" in state.lights_said()[1]
    assert raw[-1]["detail"] == failure["detail"]
    assert "could not be confirmed" in status[-1]


def test_weather_details_are_optional_convert_units_and_reject_invalid_forecasts():
    raw = {
        "current": {
            "temperature_2m": 50,
            "apparent_temperature": 45,
            "weather_code": 2,
            "time": "2026-10-15T12:00",
        },
        "daily": {
            "sunrise": ["2026-10-15T07:00"],
            "sunset": ["2026-10-15T18:00"],
            "temperature_2m_max": [59],
            "temperature_2m_min": [32],
            "precipitation_probability_max": [80],
        },
    }
    value = weather.summary(raw)
    assert value["high_c"] == 15 and value["low_c"] == 0
    assert (
        weather.details(value, "f")
        == "Feels like 45° F\nHigh 59° · Low 32° · Rain today 80%"
    )
    assert "High 15° · Low 0°" in weather.details(value, "c")
    assert weather.details(value, earlier=True) == "Earlier weather: 2026-10-15 12:00"
    assert dict(weather.measurements(value, "c")) == {
        "Feels like": "7°",
        "Rain today": "80%",
        "High": "15°",
        "Low": "0°",
    }
    assert weather.measurements(value, earlier=True) == []
    assert dict(weather.measurements({"rain_chance": 0})) == {
        "Feels like": "—",
        "Rain today": "0%",
        "High": "—",
        "Low": "—",
    }
    for invalid in (
        {"rain_chance": -1},
        {"rain_chance": 101},
        {"high_f": float("nan")},
        {"feels_like_f": True},
        {"low_f": 60},
    ):
        with pytest.raises(ValueError):
            weather.validate(dict(value, **invalid))
    raw["current"].pop("apparent_temperature")
    for key in (
        "temperature_2m_max",
        "temperature_2m_min",
        "precipitation_probability_max",
    ):
        raw["daily"].pop(key)
    assert weather.details(weather.summary(raw)) == ""


def test_idle_guards_and_wake_do_not_dispatch_a_touch(monkeypatch):
    state = bare_panel()
    state.settings["idle_timeout"], state.page, state.light_state = 300, "home", "ready"
    for name in (
        "pending",
        "queued_intent",
        "intent_timer",
        "slider_drag",
        "release_target",
        "closing",
    ):
        setattr(state, name, None)
    assert state.idle_eligible()
    for page in ("legacy", "blank", "saver"):
        state.page = page
        assert not state.idle_eligible()
    state.page = "home"
    for name in (
        "press_active",
        "pending",
        "queued_intent",
        "intent_timer",
        "slider_drag",
        "release_target",
        "closing",
    ):
        setattr(state, name, True)
        assert not state.idle_eligible()
        setattr(state, name, False if name == "press_active" else None)
    for light_state in ("connecting", "applying", "failed"):
        state.light_state = light_state
        assert not state.idle_eligible()
    state.light_state, state.settings["idle_timeout"] = "ready", 0
    assert not state.idle_eligible()
    state.settings["idle_timeout"], state.last_touch = 300, 0
    shown, deferred = [], []
    def show(page):
        shown.append(page)
        state.page = page

    state.show = show
    state.status_text = SimpleNamespace(set=lambda value: None)
    state.root = SimpleNamespace(focus_set=lambda: None, after_idle=deferred.append)
    set_clock(monkeypatch, lambda: 299)
    state.update_idle()
    assert not shown
    set_clock(monkeypatch, lambda: 300)
    state.update_idle()
    assert shown == ["saver"]
    assert state.wake_idle(True) == "break" and not deferred
    assert state.wake_idle(False) == "break" and state.page == "saver"
    deferred.pop()()
    assert shown == ["saver", "home"]
    assert state.last_touch == 300 and not state.press_active
    assert state.wake_idle(True) is None
    state.page = "lights"
    assert state.idle_eligible()
    assert ago(59) == "just now"
    assert ago(60) == "1 min ago"
    assert ago(3600) == "1 h ago"
    assert ago(86400) == "1 d ago"
    assert ago(None) == "not yet"


@pytest.mark.parametrize("recent", ["Programme started", "Session ended"])
def test_a_request_without_a_reading_does_not_claim_confirmed_lighting(recent):
    state = bare_panel(confirmed_light=recent, confirmed_power="on", light_state="ready",
                       light_message="Asked the room computer to start it…")
    assert state.lights_said() == ("Asked the room computer to start it…", "", "")


@pytest.mark.parametrize("queued,pending,light_state,blocked,message,expected", [
    (True, None, "ready", False, "Selected: 4500 K white · 53%", "That change was not sent."),
    (True, {"request_id": "inflight"}, "applying", False, "Selected: 4500 K white · 53%", None),
    (True, None, "failed", False, "Result unconfirmed. Controls disabled.", None),
    (True, None, "ready", True, "Selected: 4500 K white · 53%", None),
    (False, None, "ready", False, "Selected: 4500 K white · 53%", None),
    (True, None, "ready", False, "Waiting for controller confirmation.", None),
])
def test_navigation_cancels_only_unsent_selection_wording(
    monkeypatch, queued, pending, light_state, blocked, message, expected
):
    state = bare_panel()
    set_clock(monkeypatch, lambda: 60)
    state.confirmed_light, state.confirmed_power = "Fid scene", "on"
    state.confirmed_at = 0
    state.light_message = message
    state.pending, state.light_state = pending, light_state
    state.ownership_blocked = lambda: blocked
    state.view_generation, state.lighting_tab = 0, "white"
    state.queued_intent = ("cct", {"cct": 4500, "intensity": 1000}, 0) if queued else None
    state.intent_timer, state.slider_drag = (7 if queued else None), object()
    cancelled, rebuilt = [], []
    state.root = SimpleNamespace(after_cancel=cancelled.append)
    state.render = lambda: rebuilt.append(state.lighting_tab)
    state.request = lambda *args: pytest.fail("Cancelled navigation must not send or replay a room action")
    state.refresh_page()
    state.choose_lighting_tab("scenes")
    state.dispatch_intent()
    assert state.queued_intent is state.intent_timer is state.slider_drag is None
    assert state.view_generation == 1 and rebuilt == ["scenes"]
    assert cancelled == ([7] if queued else [])
    assert state.light_message == (expected or message)
    assert state.lights_said()[:2] == (expected or message, "Last confirmed: Lights on · Fid, 1 min ago.")


def ready_panel(monkeypatch, **values):
    """Lights read 1 minute ago and ready to use."""
    set_clock(monkeypatch, lambda: 60)
    state = bare_panel(**dict(dict(
        light_state="ready", light_message="Light settings confirmed.", confirmed_at=0, confirmed_power="on",
        confirmed_light="Fid scene", confirmed_scene="Fid", worker_ready=True,
        worker=SimpleNamespace(poll=lambda: None, stdin=BytesIO())), **values))
    state.args.live_lights = True
    return state


def test_what_the_lights_say_always_comes_with_its_age(monkeypatch):
    state = ready_panel(monkeypatch)
    assert state.lights_said() == ("Lights on · Fid", "Confirmed 1 min ago.", "")
    state.light_message = "Sending: Sat"
    state.queued_intent = ("channels", {}, 0)
    assert state.lights_said() == ("Sending: Sat", "Last confirmed: Lights on · Fid, 1 min ago.", "")
    state.queued_intent, state.confirmed_power = None, "off"
    state.light_message = "Lighting ready."
    assert state.lights_said()[0] == "Lights off"
    state.light_state = "failed"
    title, words, tone = state.lights_said()
    assert title == "The lights are not connected" and tone == "warning"
    assert "Press Check connection" in words and words.endswith("Last confirmed: Lights off, 1 min ago.")


def test_only_a_trusted_reading_marks_the_current_light(monkeypatch):
    assert confirmed_power({"state": "ready", "baseline": "Off"}) == "off"
    assert confirmed_power({"state": "ready", "baseline": "Fid"}) == "on"
    assert confirmed_power({"state": "completed", "words": [0] * 8}) == "off"
    assert confirmed_power({"state": "completed", "words": [0] * 7 + [1]}) == "on"
    for reply in (
        {"state": "ready", "baseline": "Unknown"},
        {"state": "failed", "words": [0] * 8},
        {"state": "completed", "words": [True] * 8},
        {"state": "completed", "words": [65536] * 8},
        {"state": "completed", "words": [0] * 7},
        {"state": "completed", "intensity": 0},
    ):
        assert confirmed_power(reply) is None
    state = ready_panel(monkeypatch)

    def marked():
        both = state.describe("home")[0]["items"][0][0]["blocks"][0]["items"]
        return [item["text"] for item in both if item["current"]]
    assert marked() == ["Lights on"]
    state.confirmed_power = "off"
    assert marked() == ["Lights off"]
    for change in ({"pending": {"action": "cct"}}, {"queued_intent": ("cct", {}, 0)}, {"release_target": "legacy"},
                   {"confirmed_at": None}, {"worker_ready": False}, {"worker": None}, {"light_state": "failed"}):
        before = {name: getattr(state, name) for name in change}
        vars(state).update(change)
        assert marked() == [], change
        vars(state).update(before)
    state.recovery.mark_uncertain("Not confirmed")
    assert marked() == []


def test_scene_confirmation_uses_exact_words(monkeypatch):
    state = ready_panel(monkeypatch)
    for name, preset in adapter.PRESETS.items():
        assert confirmed_scene({"state": "ready", "baseline": name}) == name
        state.confirmed_scene = confirmed_scene({"state": "completed", "words": list(adapter.setter_words(preset))})
        assert state.confirmed_scene == name
        cards = next(block for block in state.describe("lights/scenes") if block["is"] == "cards")["items"]
        assert [card["text"] for card in cards if card["current"]] == ([name] if name != "Off" else [])
    custom = list(adapter.setter_words(adapter.PRESETS["Fid"]))
    custom[0] += 1  # Even a one-word difference is not the known scene.
    for reply in (
        {"state": "completed", "words": custom},
        {"state": "completed", "values": list(adapter.PRESETS["Fid"])},
        {
            "state": "failed",
            "words": list(adapter.setter_words(adapter.PRESETS["Fid"])),
        },
    ):
        assert confirmed_scene(reply) is None


def test_blank_screen_returns_to_its_page_but_idle_opens_home():
    state = bare_panel()
    state.render = lambda: None
    state.emit = lambda *args, **values: None
    state.status_text = SimpleNamespace(set=lambda value: None)
    state.args = SimpleNamespace(live_lights=False)
    state.open_lighting("channels")
    assert (state.page, state.lighting_tab) == ("lights", "channels")
    state.open_page("clock")
    state.show("blank")
    state.return_from_blank()
    assert state.page == "clock"
    state.open_home()
    state.open_settings()
    assert state.page == "clock"  # Settings opens where it was left
    state.show("saver")
    state.return_from_idle()
    assert state.page == "home"
    state.release_target = "legacy"
    state.open_lighting()
    assert (state.page, state.lighting_tab) == ("home", "channels")


def journal_panel(journal, path):
    state = bare_panel()
    state.journal, state.args = journal, SimpleNamespace(journal=path)
    state.sequence, state.started = 0, panel.monotonic()
    state.page, state.run_id, state.boot_id = "home", "panel-run", None
    state.status_text = SimpleNamespace(
        value="", set=lambda value: setattr(state.status_text, "value", value)
    )
    return state


def test_journal_fsync_does_not_block_emit_and_power_waits_for_durable_ack(
    tmp_path, monkeypatch
):
    entered, release = threading.Event(), threading.Event()

    def blocked_fsync(unused):
        entered.set()
        if not release.wait(3):
            raise OSError("Test fsync gate timed out")

    monkeypatch.setattr(event_journal.os, "fsync", blocked_fsync)
    path = tmp_path / "events.jsonl"
    journal = event_journal.EventJournal(str(path), StringIO())
    state = journal_panel(journal, str(path))
    try:
        state.emit("panel_opened")
        state.power_checkpoint_saved = False
        state.power_sequence = state.emit("power_requested", operation="reboot")
        assert entered.wait(2)
        state.emit("page_opened")  # Returns while fsync remains blocked.
        state.poll_journal()
        assert not state.power_checkpoint_saved
        journal.close()  # Close requests drainage without joining the writer.
        assert not journal.done.is_set()
    finally:
        release.set()
        journal.close()
        assert journal.done.wait(3)
        journal.thread.join(1)
    state.poll_journal()
    assert state.power_checkpoint_saved
    assert journal.error is None and not journal.thread.is_alive()
    records = [json.loads(line) for line in path.read_text().splitlines()]
    assert [item["sequence"] for item in records] == [1, 2, 3]
    assert [item["event"] for item in records] == [
        "panel_opened",
        "power_requested",
        "page_opened",
    ]


def test_journal_backlog_is_bounded_and_accepted_records_drain_in_order():
    entered, release = threading.Event(), threading.Event()

    class BlockedOutput(StringIO):
        def write(self, value):
            entered.set()
            if not release.wait(3):
                raise OSError("Test output gate timed out")
            return super().write(value)

    output = BlockedOutput()
    journal = event_journal.EventJournal(None, output, capacity=2)
    try:
        journal.append("first\n", 1)
        assert entered.wait(2)
        journal.append("second\n", 2)
        journal.append("third\n", 3)
        with pytest.raises(IOError, match="queue is full"):
            journal.append("rejected\n", 4)
        assert journal.pending.qsize() == 2
        with pytest.raises(IOError):
            journal.append("also rejected\n", 5)
    finally:
        journal.close()
        release.set()
        assert journal.done.wait(3)
        journal.thread.join(1)
    assert output.getvalue() == "first\nsecond\nthird\n"
    assert not journal.thread.is_alive()


def test_journal_failures_never_acknowledge_unsaved_power_requests(
    tmp_path, monkeypatch, capsys
):
    class FailedOutput:
        def write(self, unused):
            raise OSError("Injected output failure")

        def flush(self):
            raise AssertionError("Failed write must not be flushed")

    for kind in ("persist", "output-only", "mirror"):
        path = None if kind == "output-only" else str(tmp_path / (kind + ".jsonl"))

        def fsync(descriptor):
            # Fail the event's own sync, not the writer's startup directory sync.
            if kind == "persist" and not stat.S_ISDIR(os.fstat(descriptor).st_mode):
                raise OSError("Injected persistence failure")

        monkeypatch.setattr(event_journal.os, "fsync", fsync)
        output = StringIO() if kind == "persist" else FailedOutput()
        journal = event_journal.EventJournal(path, output)
        state = journal_panel(journal, path)
        try:
            state.power_checkpoint_saved = False
            state.power_sequence = state.emit("power_requested", operation="reboot")
        finally:
            journal.close()
            assert journal.done.wait(3)
            journal.thread.join(1)
        state.closed, state.worker, state.closing = False, None, "test"
        destroyed = []
        state.root = SimpleNamespace(
            destroy=lambda: destroyed.append(state.power_checkpoint_saved),
            tk=SimpleNamespace(call=lambda *args: ())
        )
        state.finish_close()  # Final results must be processed before Tk disappears.
        stderr = capsys.readouterr().err
        assert state.closed and destroyed == [state.power_checkpoint_saved]
        assert not journal.thread.is_alive()
        if kind == "mirror":
            assert state.power_checkpoint_saved
            assert journal.output_error == "Injected output failure"
            assert not stderr
        else:
            assert not state.power_checkpoint_saved
            assert "Panel journal shutdown failed:" in stderr


def test_panel_loops_keep_running_after_one_unexpected_error(capsys):
    scheduled = []
    state = bare_panel()
    state.root = SimpleNamespace(after=lambda delay, callback: scheduled.append(callback))
    calls = []

    def step():
        calls.append(1)
        if len(calls) < 3:
            raise KeyError("broken reading")
        return False if len(calls) == 4 else None

    state.repeat(step, 1000)
    scheduled.pop()()
    assert capsys.readouterr().err.count("KeyError:") == 1  # logged once
    scheduled.pop()()
    scheduled.pop()()  # returned False: the loop ends
    assert len(calls) == 4 and not scheduled
    state.closed = True
    state.repeat(lambda: None, 1000)
    assert not scheduled
