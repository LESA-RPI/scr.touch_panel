"""The Power page: a week of readings, two outlets, and restarting the room computer."""

import datetime
import json
from types import SimpleNamespace

from helpers import RoomComputer, button, fake_room_actions, set_clock, shared_worker
from panel_pages import QUIET
from panel_room_power import KEEP, STEP_S, PowerHistory
import panel_recovery
import pytest

STATUS = {"result": "status", "power": {"watts": 160, "outlets": {"Lights": True, "TOF sensors": False, "HVAC": True}},
          "uptime_days": 56, "can_restart_computer": True}


def test_readings_become_quarter_hour_averages_and_a_week_is_kept(tmp_path):
    now = [STEP_S * 1000000.0]
    path = tmp_path / "power-history.json"
    history = PowerHistory(str(path), clock=lambda: now[0])
    assert "No readings yet" in history.charts()[0]["summary"]
    history.add(100)
    history.add(200)  # the same quarter hour
    history.save.thread.join(5)
    now[0] += 2 * STEP_S
    history.add(300)
    day, week = history.charts()
    assert day["points"][-3:] == [150, None, 300] and len(day["points"]) == 96
    assert week["points"][-1] == 225 and len(week["points"]) == 168
    assert day["top"] == 300 and day["summary"] == "150 to 300 W, average 225 W"
    history.save.thread.join(5)
    again = PowerHistory(str(path), clock=lambda: now[0])
    assert again.charts() == history.charts()
    now[0] += KEEP * STEP_S
    again.add(50)
    assert list(again.points.values()) == [[50.0, 1]]


def test_a_damaged_file_starts_a_new_history(tmp_path):
    path = tmp_path / "power-history.json"
    for text in ("{", "[]", '{"a": [1, 2]}', '{"5": 3}'):
        path.write_text(text)
        assert PowerHistory(str(path)).points == {}


def ready(view, status=STATUS):
    shared_worker(view)
    started = []
    view.room_actions = fake_room_actions(status=status, reachable=True, clock=panel_recovery.monotonic, status_at=1.0,
                                          status_observation=(panel_recovery.monotonic(), "now"),
                                          start=lambda verb: started.append(verb) or True)
    view.go("settings/power")
    view.root.update()
    return started


def confirm(view, text):
    dialog, = [w for w in view.root.winfo_children() if hasattr(w, "_buttons")]
    assert dialog._buttons[1].cget("text") == text
    return dialog


def test_an_outlet_is_switched_only_after_the_confirmation(view):
    started = ready(view)
    button(view, "Turn HVAC off").invoke()
    assert started == []
    confirm(view, "Turn HVAC off")._buttons[0].invoke()  # Cancel
    assert started == []
    button(view, "Turn TOF sensors on").invoke()
    confirm(view, "Turn TOF sensors on")._buttons[1].invoke()
    assert started == ["outlet-tof-on"]
    view.room_actions.running = "outlet-tof-on"
    view.refresh_page()
    assert button(view, "Switching…").cget("state") == "disabled"
    assert button(view, "Turn HVAC off").cget("state") == "disabled"


def test_without_a_reading_nothing_can_be_switched(view):
    started = ready(view, status=None)
    assert button(view, "HVAC").cget("state") == "disabled"
    assert button(view, "Restart room computer").cget("state") == "disabled"
    button(view, "HVAC").invoke()
    assert started == [] and not view.dialog_open()


def test_the_room_computer_restart_waits_for_a_tick_and_needs_setup(view):
    ready(view)
    view.restart_lights_blocker = lambda: None
    view.refresh_page()
    asked = []
    view.confirm_restart_lights = asked.append
    button(view, "Restart room computer").invoke()
    dialog = confirm(view, "Restart room computer")
    view.root.update()
    assert dialog._buttons[1].cget("state") == "disabled"
    button(view, QUIET).invoke()
    dialog._buttons[1].invoke()
    assert asked == ["restart-computer"]
    view.room_actions.status = dict(STATUS, can_restart_computer=False)
    view.refresh_page()
    assert button(view, "Restart room computer").cget("state") == "disabled"


def test_both_front_ends_show_the_same_power_page(view):
    ready(view)
    shown = json.loads(json.dumps(view.room_power()))
    assert shown["now"] == "160 W now" and shown["computer"] == "On for 56 days"
    assert shown["outlets"][2] == {"name": "TOF sensors", "on": False}
    assert [chart["title"] for chart in shown["charts"]] == ["Last 24 hours", "Last 7 days"]


@pytest.mark.parametrize("air, unit, text", [
    ({"temperatures_c": [16.29, 23.6, 24.3, 23.4, 15.4], "humidity": 2.35, "co2_ppm": 400.0}, "f",
     [("74°", "Temp °F"), ("400", "CO₂ ppm")]),
    ({"temperatures_c": [23.6, 24.3, 23.4], "humidity": 41.0, "co2_ppm": None}, "c", [("24°", "Temp °C"), ("41%", "Humidity")]),
    ({"temperatures_c": [15.4, 19.0, 24.3], "humidity": 0.0, "co2_ppm": 0.0}, "f", []),
    (None, "f", [])])
def test_climate_shows_only_what_can_be_believed(remote_owner, air, unit, text):
    remote_owner.settings["temperature_unit"] = unit
    remote_owner.room_actions = SimpleNamespace(reachable=True, status={"climate": air})
    assert remote_owner.climate() == text


@pytest.fixture
def room(remote_owner, monkeypatch, tmp_path):
    """The panel's real restart code, with a pretend room computer and a clock that only the test moves."""
    now, key = [100000.0], tmp_path / "key"
    key.write_text("test key")
    owner = remote_owner
    set_clock(monkeypatch, lambda: now[0])
    owner.last_touch, owner.confirmed_at = now[0], now[0]
    owner.legacy_active, owner.said = lambda: False, []
    owner.lighting_feedback, owner.refresh_page = owner.said.append, lambda: None
    owner.check_connection = lambda **how: None
    computer = RoomComputer(owner, lambda: now[0], str(key), uptime_days=3, ros_master=True, light_service=True)

    def wait(seconds, step=5):
        for _ in range(0, seconds, step):
            now[0] += step
            owner.poll_room_actions()

    computer.wait = wait
    return computer


def test_after_a_power_cut_the_room_software_is_started_once(remote_owner, room):
    room.wait(600)
    room.status.update(ros_master=False)  # stopped by hand on a running computer: leave it
    room.wait(600)
    assert room.restarts == []
    remote_owner.programme = "Sun"
    room.replies["restart-services"] = {"result": "done"}
    room.status.update(uptime_days=0)
    room.wait(400)
    assert room.restarts == ["restart-services"] and remote_owner.programme is None


def test_a_failed_start_waits_for_a_person_and_never_acts_on_an_old_reading(remote_owner, room):
    room.replies["restart-services"] = {"result": "failed", "detail": "It did not start."}
    room.status.update(uptime_days=0, ros_master=False)
    room.wait(2 * 3600)
    assert room.restarts == ["restart-services"] and remote_owner.recovery.restart_pending
    assert room.asked.count("status") > 20  # the panel keeps looking
    room.status.update(ros_master=True)  # somebody starts it at the computer
    room.wait(200)
    remote_owner.recovery.finish_restart_check()  # and the lights answer
    remote_owner.light_state = "ready"
    room.wait(3600)
    assert room.restarts == ["restart-services"]

def test_home_says_what_stays_down_and_since_when(remote_owner, monkeypatch):
    import panel_room_power
    now = [datetime.datetime(2026, 12, 21, 14, 15).timestamp()]
    monkeypatch.setattr(panel_room_power, "time", lambda: now[0])
    rows = [{"name": "Ceiling lights", "state": "missing", "text": "9 of 10 answering"},
            {"name": "Power strip", "state": "missing", "text": "Off: HVAC"}]
    owner = remote_owner
    owner.settings["clock_format"] = "12"
    owner.room_actions = SimpleNamespace(rows=lambda: rows)
    owner.note_faults()
    assert owner.fault_text() == ""  # one missed answer is not news
    now[0] += 900
    owner.note_faults()
    assert "Ceiling lights: 9 of 10 answering since " in owner.fault_text() and "2:15 PM" in owner.fault_text()
    assert "HVAC" not in owner.fault_text()  # switched off by someone, not broken
    rows[0]["state"] = "listed"
    owner.note_faults()
    assert owner.fault_text() == ""


def test_room_services_start_once_the_computer_is_back(remote_owner, room):
    room.replies = {"restart-computer": {"result": "done"}, "restart-services": {"result": "done"}}
    remote_owner.confirm_restart_lights("restart-computer")
    room.wait(30)
    assert room.asked == ["restart-computer"]  # it needs a moment to go down first
    room.wait(60)
    assert remote_owner.restarting() == "restart-computer" and room.restarts == ["restart-computer"]  # it answered before it went down
    room.status.update(uptime_days=0, ros_master=False)
    room.wait(100)
    assert room.restarts == ["restart-computer", "restart-services"] and not remote_owner.restarting()
    room.wait(3600)  # the light check never came back, and the old reading does not count
    assert len(room.restarts) == 2


def test_a_room_computer_that_stays_away_gives_the_panel_back(remote_owner, room):
    room.replies["restart-computer"] = {"result": "done"}
    remote_owner.confirm_restart_lights("restart-computer")
    room.wait(700)
    assert not remote_owner.restarting() and "did not come back" in remote_owner.said[-1]


def test_an_error_while_a_restart_answers_does_not_lock_the_panel(remote_owner, room, monkeypatch):
    room.replies["restart-lights"] = {"result": "done"}
    with monkeypatch.context() as broken:
        broken.setattr(remote_owner, "restart_answered", lambda result: 1 / 0)
        remote_owner.confirm_restart_lights()
        with pytest.raises(ZeroDivisionError):
            room.wait(5)
    room.wait(5)
    assert remote_owner.restart is None and not remote_owner.restarting()
    assert remote_owner.restart_lights_blocker() is None  # another one may be tried
