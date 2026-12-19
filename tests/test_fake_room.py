"""The pretend room answers every light action the real helper sends, so the fake panel works end to end."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import scr_touch_panel_lights as adapter  # noqa: E402
from fake_room import FakeRoom  # noqa: E402


def test_every_light_action_reads_back_in_the_fake_room():
    room = FakeRoom()
    lights = adapter.Lights(room.call, blinds_connected=True)
    assert lights.acquire()["state"] == "ready"
    for action, arguments in [("channels", {"values": list(adapter.PRESETS["Sat"])}),
                              ("cct", {"cct": 4000, "intensity": 900})]:
        assert lights.apply(action, arguments)["state"] == "completed"
    assert lights.apply_gradient()["state"] == "completed"
    assert lights.move_blinds("close")["state"] == "completed"


def test_silent_lights_show_up_as_missing():
    lights = adapter.Lights(FakeRoom(silent=2).call)
    assert lights.acquire()["state"] == "ready" and len(lights.silent) == 2


def test_simulation_needs_both_the_switch_and_the_fake_master(monkeypatch):
    monkeypatch.setenv("SCR_FAKE_ROOM", "1")
    assert adapter.fake_room(adapter.FAKE_MASTER)
    assert not adapter.fake_room("http://room-computer:11311")  # a real master is never simulated
    monkeypatch.delenv("SCR_FAKE_ROOM")
    assert not adapter.fake_room(adapter.FAKE_MASTER)
