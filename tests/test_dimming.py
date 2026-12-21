"""Dimmer and Brighter: one step at a time, the same colour all the way."""

import pytest

from helpers import button, shared_worker
from room_controls import nudged, scaled
from scr_touch_panel_lights import PRESETS

FID = ("channels", {"values": list(PRESETS["Fid"])})


def test_dimming_down_and_back_up_ends_at_the_same_colour():
    for mix in (list(PRESETS["Fid"]), [13, 0, 7, 90, 41, 3, 0, 55]):
        light, kept = ("channels", {"values": mix}), None
        levels = []
        while not isinstance(nudged(light, -1, kept), str):
            light, kept = nudged(light, -1, kept)
            levels.append(max(light[1]["values"]))
        assert levels[-1] == 10 and all(level % 10 == 0 for level in levels)
        while max(light[1]["values"]) < max(mix):
            light, kept = nudged(light, 1, kept)
        assert light[1]["values"] == mix


def test_white_light_keeps_its_colour_temperature():
    light = ("cct", {"cct": 3500, "intensity": 1000})
    assert nudged(light, -1)[0] == ("cct", {"cct": 3500, "intensity": 950})
    assert nudged(light, 1)[0] == ("cct", {"cct": 3500, "intensity": 1140})
    assert "brightest" in nudged(("cct", {"cct": 3500, "intensity": 1900}), 1)
    assert "dimmest" in nudged(("cct", {"cct": 3500, "intensity": 100}), -1)


@pytest.mark.parametrize("light, reason", [
    (None, "no single level"), (("gradient", {}), "no single level"),
    (("channels", {"values": [0] * 8}), "Turn the lights on"), (FID, "brightest")])
def test_the_reason_a_step_is_not_possible(light, reason):
    assert reason in nudged(light, 1)


def test_home_buttons_step_from_the_confirmed_light(view):
    shared_worker(view)
    sent = []
    view.request = lambda action, arguments=None: sent.append((action, arguments)) or True
    view.open_home()
    view.room_intent = FID
    view.update_light_buttons()
    view.root.update()
    dimmer, brighter = button(view, "Dimmer"), button(view, "Brighter")
    assert dimmer.winfo_height() >= 44
    assert (dimmer.cget("state"), brighter.cget("state")) == ("normal", "disabled")
    dimmer.invoke()
    assert sent == [("channels", {"values": [35, 5, 22, 50, 51, 90, 3, 5]})]
    view.recovery.mark_uncertain("An earlier result is not confirmed")
    view.update_light_buttons()
    assert dimmer.cget("state") == "disabled"
    view.worker = None


@pytest.mark.parametrize("light, power, text", [
    (("channels", {"values": scaled(PRESETS["Fid"], 60)}), "on", "60%"),
    (("cct", {"cct": 4500, "intensity": 950}), "on", "50%"),
    (("channels", {"values": [0] * 8}), "off", "Off"),
    (("gradient", {}), "on", "–"),
    (("channels", {"values": [60] * 8}), None, "–")])  # not confirmed: no number to trust
def test_home_shows_the_confirmed_level(view, light, power, text):
    view.room_intent, view.confirmed_power, view.light_state = light, power, "ready"
    assert view.level_text() == text
