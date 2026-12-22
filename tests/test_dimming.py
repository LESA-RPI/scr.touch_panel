"""Home's Brightness and Warmth: dimming keeps the colour, warmth keeps the brightness."""

import pytest

from helpers import shared_worker, shown, sliders
from room_controls import BRIGHTNESS, dimmed, light_level, scaled, warmed
from scr_touch_panel_lights import PRESETS

FID = ("channels", {"values": list(PRESETS["Fid"])})


def test_dimming_down_and_back_up_ends_at_the_same_colour():
    for mix in (list(PRESETS["Fid"]), [13, 0, 7, 90, 41, 3, 0, 55]):
        light, kept = ("channels", {"values": mix}), None
        for percent in (70, 20, BRIGHTNESS["low"], 45, max(mix)):
            light, kept = dimmed(light, percent, kept)
            assert light_level(light) == percent
        assert light[1]["values"] == mix


def test_white_light_keeps_its_warmth_when_dimmed_and_its_brightness_when_warmed():
    assert dimmed(("cct", {"cct": 3500, "intensity": 1000}), 50)[0] == ("cct", {"cct": 3500, "intensity": 950})
    assert warmed(("cct", {"cct": 3500, "intensity": 950}), 5000) == ("cct", {"cct": 5000, "intensity": 950})
    assert warmed(("channels", {"values": scaled(PRESETS["Fid"], 50)}), 5000) == ("cct", {"cct": 5000, "intensity": 950})


@pytest.mark.parametrize("light, reason", [
    (None, "no single level"), (("gradient", {}), "no single level"), (("channels", {"values": [0] * 8}), "Turn the lights on")])
def test_the_reason_the_light_cannot_be_dimmed(light, reason):
    assert reason in dimmed(light, 50)


def test_home_sliders_change_the_confirmed_light(view):
    shared_worker(view)
    sent = []
    view.request = lambda action, arguments=None: sent.append((action, arguments)) or True
    view.room_intent = FID
    view.refresh_page()
    view.root.update()
    brightness, warmth = sliders(view)
    assert brightness.variable.get() == 100 and not view.press_active
    view.set_level(50, True)
    assert sent.pop() == ("channels", {"values": scaled(PRESETS["Fid"], 50)})
    view.pending, view.light_state = None, "ready"
    view.set_warmth(5000, True)
    assert sent.pop()[1]["cct"] == 5000
    view.recovery.mark_uncertain("An earlier result is not confirmed")
    view.refresh_page()
    view.root.update()
    assert [slider.cget("state") for slider in sliders(view)] == ["disabled"]  # what helps takes Warmth's place
    shown(view, "Check connection")
    view.worker = None


@pytest.mark.parametrize("light, power, level, words", [
    (("channels", {"values": scaled(PRESETS["Fid"], 60)}), "on", 60, ""),
    (("cct", {"cct": 4500, "intensity": 950}), "on", 50, ""),
    (("channels", {"values": [0] * 8}), "off", BRIGHTNESS["low"], "Off"),
    (("gradient", {}), "on", BRIGHTNESS["low"], "–"),
    (("channels", {"values": [60] * 8}), None, BRIGHTNESS["low"], "–")])  # not confirmed: no number to trust
def test_home_shows_the_confirmed_level(view, light, power, level, words):
    view.room_intent, view.confirmed_power, view.light_state = light, power, "ready"
    assert view.brightness_now() == (level, words)
